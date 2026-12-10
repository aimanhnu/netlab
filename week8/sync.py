#!/usr/bin/env python3
"""Week 8: make the lab API match intent.yaml, after the YANG model has accepted it.

    export LAB_USERNAME=netops LAB_PASSWORD=netops-pass   # never in this file
    python3 sync.py intent.yaml --dry-run    # print the plan; change nothing
    python3 sync.py intent.yaml              # plan, apply, then check the result

The intent file is the complete intent: anything on the API that is not in it is
removed (except VLAN 1, the default VLAN).
"""
import argparse
import os
import random
import sys
import time
import uuid

import requests
import yaml

from validate import validate   # the gate: wic2005-intent.yang decides what is valid

API = os.environ.get("LAB_API_URL", "http://api:8000")
MAX_TRIES = 6


# ---------------------------------------------------------------- the API client
class Client:
    """A logged-in session that survives 401 (expiry), 429, 503 and lost responses."""

    def __init__(self):
        self.token = None
        self.requests = 0

    def login(self):
        try:
            user, password = os.environ["LAB_USERNAME"], os.environ["LAB_PASSWORD"]
        except KeyError:
            sys.exit("Set LAB_USERNAME and LAB_PASSWORD in the environment first.")
        r = requests.post(f"{API}/api/v1/auth/token",
                          json={"username": user, "password": password}, timeout=5)
        r.raise_for_status()
        self.token = r.json()["token"]
        print(f"logged in as {user}")

    def call(self, method, path, json=None, headers=None, ok=(200, 201, 204)):
        """Send one request and return the response once it succeeds.

        Every request sent here is safe to repeat: GET, PUT and DELETE are idempotent,
        and every POST carries an Idempotency-Key, so a retry can't add an entry twice.
        """
        if self.token is None:
            self.login()
        url = f"{API}{path}"
        tries = 0
        while True:
            h = {"Authorization": f"Bearer {self.token}", **(headers or {})}
            self.requests += 1
            try:
                r = requests.request(method, url, json=json, headers=h, timeout=5)
            except (requests.ConnectionError, requests.Timeout):
                r = None                                   # lost response
            if r is not None and r.status_code in ok:
                return r
            if r is not None and r.status_code == 401:     # token expired
                print("  token expired: logging in again")
                self.login()
                continue
            if r is not None and r.status_code == 429:     # rate limited
                time.sleep(int(r.headers.get("Retry-After", "1")))
                continue
            if r is None or r.status_code == 503:          # back off, then retry
                tries += 1
                if tries >= MAX_TRIES:
                    sys.exit(f"{method} {path}: gave up after {tries} tries")
                wait = 2 ** (tries - 1) + random.uniform(0, 0.5)
                print(f"  {method} {path}: {'no response' if r is None else '503'}, retry in {wait:.1f}s")
                time.sleep(wait)
                continue
            if method == "DELETE" and r.status_code == 404:
                return r                                   # already gone: a lost 204 we retried
            sys.exit(f"{method} {path} failed: {r.status_code} {r.text.strip()}")

    def get_items(self, path):
        items, url = [], path
        while url:
            body = self.call("GET", url).json()
            items.extend(body["items"])
            url = body["next"]
            if url and url.startswith("http"):
                url = url[url.index("/api/"):]
        return items


# ---------------------------------------------------------------- the intent
def load_intent(path):
    """Read intent.yaml. The rules are NOT checked here any more: validate() checks them
    against wic2005-intent.yang before this is called. This only fills in the defaults
    the API uses, so the plan compares like with like."""
    with open(path) as f:
        intent = yaml.safe_load(f)
    for e in intent["acl"]:
        e.setdefault("protocol", "any")
        e.setdefault("port", None)
    return intent


# ---------------------------------------------------------------- plan, apply, check
ACL_FIELDS = ("action", "src", "dst", "protocol", "port", "description")


def acl_key(e):
    return tuple(e.get(f) for f in ACL_FIELDS)


def show(e):
    port = "" if e.get("port") is None else f"/{e['port']}"
    return f"{e['action']} {e['src']} -> {e['dst']} {e['protocol']}{port} ({e['description']})"


def make_plan(intent, vlans_now, acl_now):
    """Return a list of steps: (method, path, body, text)."""
    plan = []
    want = {v["id"]: v["name"] for v in intent["vlans"]}
    have = {v["id"]: v["name"] for v in vlans_now}
    for vid, name in sorted(want.items()):
        if vid not in have:
            plan.append(("PUT", f"/api/v1/vlans/{vid}", {"name": name}, f"create VLAN {vid} {name}"))
        elif have[vid] != name:
            plan.append(("PUT", f"/api/v1/vlans/{vid}", {"name": name},
                         f"rename VLAN {vid} {have[vid]} -> {name}"))
    for vid in sorted(have):
        if vid != 1 and vid not in want:
            plan.append(("DELETE", f"/api/v1/vlans/{vid}", None, f"delete VLAN {vid} {have[vid]}"))

    # ACL order matters: keep the longest matching prefix, then rebuild the rest in order.
    want_acl = [{f: e.get(f) for f in ACL_FIELDS} for e in intent["acl"]]
    keep = 0
    while keep < min(len(want_acl), len(acl_now)) and acl_key(want_acl[keep]) == acl_key(acl_now[keep]):
        keep += 1
    for e in acl_now[keep:]:
        plan.append(("DELETE", f"/api/v1/acl/entries/{e['id']}", None, f"delete ACL entry {e['id']}: {show(e)}"))
    for e in want_acl[keep:]:
        plan.append(("POST", "/api/v1/acl/entries", e, f"add ACL entry: {show(e)}"))
    return plan


def read_state(c):
    return c.get_items("/api/v1/vlans"), c.get_items("/api/v1/acl/entries")


def main():
    ap = argparse.ArgumentParser(description="Make the lab API match an intent file.")
    ap.add_argument("intent")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and change nothing")
    args = ap.parse_args()

    # The gate: check the intent against the YANG model before any plan or API request.
    ok, why = validate(args.intent)
    if not ok:
        print(f"INVALID: {args.intent} rejected by wic2005-intent.yang; nothing planned, nothing sent")
        print(why)
        sys.exit(1)
    print(f"VALID: {args.intent} matches wic2005-intent.yang")

    intent = load_intent(args.intent)
    c = Client()
    plan = make_plan(intent, *read_state(c))

    print(f"plan: {len(plan)} change(s)")
    for _, _, _, text in plan:
        print(f"  {text}")
    if args.dry_run or not plan:
        print("dry run: nothing changed" if args.dry_run else "already matches the intent: nothing to do")
        return

    for method, path, body, text in plan:
        headers = {"Idempotency-Key": str(uuid.uuid4())} if method == "POST" else None
        c.call(method, path, json=body, headers=headers)
        print(f"  done: {text}")

    left = make_plan(intent, *read_state(c))
    print(f"{c.requests} requests sent")
    if left:
        sys.exit(f"MISMATCH: {len(left)} change(s) still needed after applying")
    print("check: the API matches the intent")


if __name__ == "__main__":
    main()
