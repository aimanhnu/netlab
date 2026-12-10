# Week 8 assignment: Give your intent a schema

Student ID ending **2206**, address block **10.6.0.0/16**.

| File | What it is |
|---|---|
| `wic2005-intent.yang` | The YANG module `wic2005-intent`, revision 2 (adds an optional `log` flag) |
| `old/wic2005-intent.yang` | Revision 1, kept for the compatibility check |
| `intent.yaml` | The intent from Week 7 |
| `validate.py` | The gate: `to_json()` translates the YAML to RFC 7951 JSON, and yanglint checks it against the model |
| `sync.py` | Week 7's sync, now calling `validate()` first. Invalid intent stops before any plan or request. |
| `tests/` | `good.yaml` plus 22 `bad-*.yaml` files, each breaking exactly one rule |
| `evidence/` | `tests.txt`, `gate.txt`, `update.txt`, `hostbits.txt` |

## How the model enforces the rules

| Rule | YANG construct |
|---|---|
| VLAN ID 2 to 4094 | `typedef vlan-id`: `uint16 { range "2..4094"; }` |
| Each VLAN ID listed once | `list vlan { key "id"; }` (a key cannot repeat) |
| At least 6 VLANs | `min-elements 6` |
| Name of 1 to 32 letters, digits, `-` or `_` | `length "1..32"` plus `pattern '[A-Za-z0-9_-]+'` |
| At least 4 ACL entries | `min-elements 4` |
| Every entry has a unique description | `list acl-entry { key "description"; }` (keys are mandatory and unique) |
| Addresses only from 10.6.0.0/16, written with a length | `typedef own-prefix`: `inet:ipv4-prefix` plus `pattern '10\.6\.…/(1[6-9]\|2[0-9]\|3[0-2])'` |
| At least one permit, one deny and one entry with a port | three `must "count(...) >= 1"` statements on `intent` |
| Ports only on tcp or udp, 1 to 65535 | `when "../protocol = 'tcp' or ../protocol = 'udp'"` plus `range "1..65535"` |
| Protocol is tcp, udp, icmp or any, defaulting to any | `enumeration` plus `default "any"` |

`to_json()` only renames keys (`vlans` becomes `vlan`, `acl` becomes `acl-entry`, `student_id_last4` becomes `student-id-last4`) and copies every value unchanged. No rule is checked in Python.

## G5 answers

### 1. Rules YANG can't express, or only awkwardly

The "own block" rule is the awkward one. YANG has no subnet arithmetic, so the model can't ask "is this prefix inside 10.6.0.0/16?". It can only match the text with a regular expression: `10\.6\.` plus a prefix length of 16 to 32. That works for a /16 but would be very clumsy for a block such as a /20. It is also hard-coded to my block, because nothing ties it to the `student-id-last4` leaf.

Host bits are the other gap. `10.6.40.5/24` matches the `ipv4-prefix` pattern, so **my model accepts it as VALID** (see `evidence/hostbits.txt`). **The lab API rejects it with 422** ("dst must be a network in CIDR form"), because `labapi.py` uses `ipaddress.ip_network(strict=True)`. So intent that passes my gate can still fail at the API.

Other rules can't be written in YANG at all, because they need meaning rather than syntax:
- an entry shadowed by an earlier, broader entry, so it never matches
- an entry whose `src` equals its `dst`
- whether a VLAN name or address is already in use elsewhere in the network

These belong in a semantic check after schema validation, in the controller or API's own business logic, or in a network verification tool such as Batfish. The model stays the first gate (structure and types), and the server stays the final authority.

### 2. One shared model for "addresses from the owner's block"

Make the owner part of the data instead of the regex: add a leaf such as `leaf nn { type uint8; }` and put a `must` on `src` and `dst`:

```yang
must "starts-with(., concat('10.', /wi:intent/wi:nn, '.'))";
```

Then every student uses the same module, and the block comes from their own data. This still only works for /16 blocks and still can't catch host bits. Two other options:
- Publish one base module and give each owner a small **deviation** module that replaces the address type with their own pattern.
- Let the server check containment against an owner-to-block table, which is the most accurate option.

### 3. `config false` data in the Week 7 API

These would be state reported by the server, not configuration a client sets:
- **The ACL entry `id`**: the server assigns it, and the OpenAPI document already marks it `readOnly`.
- **The device inventory** (`/api/v1/devices`: name, site, model, `mgmt_ip`, `os_version`): it is discovered, not configured.
- **The audit log** (`/api/v1/lab/audit`: `writes`, sequence numbers, times): a record of what happened.

Token details (`expires_in`, `role`) would also be read-only.

### 4. What a model-based rejection tells the client that the Week 7 422 couldn't

The Week 7 422 is one free-text string, such as `{"error": "id must be a VLAN number from 1 to 4094"}`, and it reports only the first problem found. A server validating against my model (as RESTCONF does, RFC 8040) would return a structured error:
- an `error-tag` such as `invalid-value`, `data-missing` or `too-few-elements`
- an `error-path` pointing at the exact node, such as `/wic2005-intent:intent/acl-entry[description='voice-sip']/port`
- the `error-message` written in the model, such as "at least one ACL entry must be a deny"

A program can act on that without parsing English. Because the client and server share the same published model, the client can also run the same check before sending anything, as `validate.py` does.

### 5. Which G4 change would break `sync.py` or another client

The breaking changes would all break my pipeline:
- **Narrowing the VLAN range to 2..1000** (my scratch change, which pyang flagged): any intent with a VLAN above 1000 becomes invalid.
- **Renaming or removing a node**, such as `acl-entry` to `rule`: `to_json()` still emits the old names, so every intent is rejected, and code that reads the field fails.
- **Changing the key** from `description` to something else.
- **Making a leaf mandatory**: every existing intent file becomes invalid until it is edited.

My revision 2 only **adds an optional leaf**, `log` (boolean, default `false`). Revision 1 intent files don't mention it, so they are still valid: `pyang --check-update-from` reports it as compatible, and all my tests still pass. `to_json()` passes through only what the YAML contains, and `sync.py` compares and sends only the fields the API knows, so neither notices the new leaf.

One caveat: if someone sets `log: true`, the model accepts it, but `sync.py` silently doesn't send it, because the lab API has no such field.

### 6. A measured round-trip time on each entry

RTT is **state, not configuration**. It is measured by the system and can't be set by an operator. In YANG it would be a `config false` leaf (shown as `ro` in `pyang -f tree`), for example:

```yang
leaf rtt {
  config false;
  type uint32;
  units "milliseconds";
}
```

Under NMDA (RFC 8342) it lives only in the **operational datastore** (`<operational>`), not in `<running>` or `<intended>`. It therefore never belongs in `intent.yaml`: `yanglint -t config` (what `validate.py` runs) would reject a file that contained it.

## AI use

**AI level 3 (Open).** I used Claude (Anthropic) as a step-by-step guide for this assignment. It:
- explained YANG constructs
- drafted the module, `to_json()`, the `validate()` call in `sync.py`, the test files and these answers
- tested them against the lab tools

I ran every step myself in the `yanglab` container. I checked the results, and the evidence files are my own runs. I have read and can explain each rule in the model, each test and each answer above.
