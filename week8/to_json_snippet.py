def to_json(intent):
    """Translate the YAML intent into JSON for wic2005-intent.yang.
    Translation only: no rule is checked here; all rules live in the YANG model."""
    if not isinstance(intent, dict):
        intent = {}

    def item(d, text_keys):
        out = {}
        for k, v in (d or {}).items():
            if v is None:
                continue
            if k in text_keys:
                v = str(v)              # YAML may read "100" as a number
            out[str(k).replace("_", "-")] = v   # unknown keys pass through, so YANG rejects them
        return out

    body = {}
    for k, v in intent.items():
        if k == "vlans":
            body["vlan"] = [item(x, ("name",)) for x in (v or [])]
        elif k == "acl":
            body["acl"] = [item(x, ("description", "action", "protocol", "src", "dst")) for x in (v or [])]
        elif k == "student_id_last4":
            body["student-id-last4"] = str(v)
        else:
            body[str(k).replace("_", "-")] = v
    return {"wic2005-intent:intent": body}
