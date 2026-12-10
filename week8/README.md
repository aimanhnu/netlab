# Week 8 — Give your intent a schema (student 2206, block 10.6.0.0/16)

`wic2005-intent.yang` is the schema for my Week 7 `intent.yaml`. `validate.py` turns the YAML
into JSON (`to_json()`), and yanglint checks it against the model. `sync.py` runs that check
first and stops before any API request if the intent is invalid.

```
python3 validate.py intent.yaml                 # valid / invalid + libyang error
sh run_tests.sh > evidence/tests.txt            # good.yaml + 20 bad-*.yaml
env -u LAB_USERNAME -u LAB_PASSWORD python3 sync.py tests/bad-no-deny.yaml --dry-run
```

## Where each rule lives in the model

| Rule | YANG statement |
|---|---|
| VLAN id 2–4094 | `type uint16 { range "2..4094"; }` |
| VLAN ids unique | `list vlan { key "id"; }` |
| At least 6 VLANs | `min-elements 6` |
| VLAN name 1–32 of `A-Z a-z 0-9 - _` | `length "1..32"` + `pattern '[A-Za-z0-9_-]+'`, `mandatory true` |
| At least 4 ACL entries | `min-elements 4` |
| Description required and unique | `list acl { key "description"; }` (a key is always required and unique) |
| Addresses inside 10.6.0.0/16, with a length | `typedef own-prefix`: `inet:ipv4-prefix` + `pattern '10\.6\....../(16–32)'` |
| ≥1 permit, ≥1 deny, ≥1 entry with a port | `must "count(acl[action = 'permit']) >= 1"` etc. on `container intent` |
| Port only on tcp/udp | `when "../protocol = 'tcp' or ../protocol = 'udp'"` on `port` |
| Port 1–65535 | `inet:port-number { range "1..65535"; }` |
| protocol tcp/udp/icmp/any, default any | `enumeration` + `default "any"` |

## G5 answers

**1. Rules I could not express in YANG, or only awkwardly.**
`10.6.40.5/24` passes my model: `inet:ipv4-prefix` only checks the form, and a regex cannot
easily say "the host bits must be zero" for every prefix length. The lab API
<!-- TODO: run it and write what the API did: 422? or stored as 10.6.40.0/24? -->.
"Inside 10.6.0.0/16" is also awkward: it is a regex on text, not a real subnet check, and
the `6` is hard-coded. Behaviour rules are not data rules at all — "anything not in the file
is deleted, except VLAN 1" and "POST must carry an Idempotency-Key" describe what `sync.py`
does, so they belong in `sync.py`. The host-bits and ownership checks belong on the API
server: it is the one authority every client must pass through, so it can't be skipped.

**2. One shared model for the whole class.**
Don't hard-code `10.6`. Keep `student-id-last4` in the data and derive the block from it with
XPath, e.g. on `src`/`dst`:
`must "starts-with(., concat('10.', number(substring(../../student-id-last4, 3, 2)), '.'))"`
(`number()` drops the leading zero, so 2206 → `10.6.`). Better still, the server knows who is
logged in, so it checks the block against the token owner and a student can't just change
their own id.

**3. What would be `config false` in the Week 7 API.**
(a) the device inventory from `GET /api/v1/devices` (and `X-Total-Count`), which the lab
reports and nobody sets; (b) the audit log from `GET /api/v1/lab/audit` — a record of what
happened; (c) VLAN 1, which the API creates and owns, and server-made fields such as an ACL
entry's assigned id or timestamps.

**4. What a model-based 422 would tell the client.**
Today a 422 just says "this request is invalid". With the model behind it, the reply would be
a RESTCONF-style error: `error-tag invalid-value`, an `error-path` pointing at the exact node
(e.g. `/wic2005-intent:intent/vlan[id='5000']/id`) and the model's `error-message`. The client
would know *which* field broke *which* rule — and since the schema is shared, it could have
caught it before sending, which is exactly what my gate does.

**5. Which G4 change would break a client, and why mine didn't.**
The breaking change in my scratch copy renamed `protocol` to `proto`. pyang flagged it
("the leaf 'protocol' ... is illegally removed"). My `sync.py` sends and reads `protocol`, so
its data would stop matching the model. My real revision 2 only *adds* an optional leaf
`log` with `default "false"`: old intents are still valid, old clients never send it, and
nothing that existed was removed, renamed, narrowed or made mandatory.

**6. A measured value such as round-trip time.**
It is state, not configuration: the device measures it, nobody sets it. YANG marks it
`config false` (shown as `ro` in the tree). Under NMDA you read it from the
`<operational>` datastore, not `<running>` or `<intended>`.

## AI use
Level 3 (Open). Tool: Claude (Anthropic). Role: explained YANG statements, helped draft the
first version of `wic2005-intent.yang`, `to_json()`, the bad test files and these answers. I
ran every command myself, checked every output in `evidence/`, and can explain each rule in
the model.
