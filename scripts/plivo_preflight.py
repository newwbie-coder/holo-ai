import json
import re
import sys
import uuid

flow, cat = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:3])
flow, cat = flow.get("data", flow), cat.get("data", cat)
nodes, conns = flow.get("nodes") or [], flow.get("connections") or []
states = {
    t["node_type"]: {s["id"] for s in t.get("output_states") or []}
    for t in cat["objects"]
}
err, warn = [], []


def is_uuid4(v):
    try:
        return uuid.UUID(str(v)).version == 4 and str(uuid.UUID(str(v))) == v
    except ValueError:
        return False


def model(n):
    return (n.get("config") or {}).get("model") or {}


def handles(n):
    m = model(n)
    h = set(states.get(n.get("type"), ())) | {
        i.get("intent_name") for i in m.get("intents") or []
    }
    h |= {c.get("alias") for c in m.get("conditions") or []}
    if str(n.get("type")).startswith("ai_agent_v2"):
        h.discard("sent")
    return h - {None}


byid = {}
for n in nodes:
    nid, label = n.get("id"), repr(n.get("name") or n.get("id"))
    if not is_uuid4(nid):
        err.append(f"{label}: id {nid!r} is not a new UUID v4")
    elif nid in byid:
        err.append(f"{label}: id {nid} is used twice")
    byid[nid] = n
    if not re.fullmatch(r"[A-Za-z0-9 _-]+", str(n.get("name") or "")):
        err.append(f"{label}: name may use only letters, numbers, spaces, - and _")
    if n.get("type") not in states:
        err.append(f"{label}: unknown type {n.get('type')!r}")
    if n.get("left") is None or n.get("top") is None:
        warn.append(f"{label}: no left/top, so the builder draws it out of place")
    m = model(n)
    subs = (m.get("intents") or []) + (m.get("conditions") or [])
    exits = [s.get("intent_name") or s.get("alias") for s in subs]
    for sub, exit_name in zip(subs, exits):
        if not is_uuid4(sub.get("id")):
            err.append(f"{label}: {exit_name!r} needs its own UUID v4 id")
    for dup in {x for x in exits if exits.count(x) > 1}:
        err.append(f"{label}: two intents or conditions are named {dup!r}")
    for k, v in m.items():
        if v is None:
            err.append(f"{label}: config.model.{k} is null; drop it, or send [] or \"\"")
    if "first_response" in m:
        warn.append(f"{label}: first_response is dropped on save; put the greeting in instructions")

out, nxt, inc = {}, {}, set()
for c in conns:
    src, dst = str(c.get("source", "")), str(c.get("target", ""))
    (s, _, sh), (t, _, th) = src.partition("."), dst.partition(".")
    if s not in byid or t not in byid or not sh or not th:
        err.append(f"{src} -> {dst}: each end must be <node_id>.<handle> of a node in this flow")
        continue
    if th != "Input":
        err.append(f"{src} -> {dst}: the target handle is always Input")
    if sh not in handles(byid[s]):
        valid = ", ".join(sorted(handles(byid[s]))) or "none"
        err.append(f"{byid[s].get('name')!r}.{sh}: not a handle of {byid[s].get('type')}; valid: {valid}")
    out.setdefault(s, set()).add(sh)
    nxt.setdefault(s, set()).add(t)
    inc.add(t)

starts = [i for i, n in byid.items() if n.get("type") == "start"]
if len(starts) != 1:
    err.append(f"found {len(starts)} start nodes; a flow needs exactly 1")
seen, todo = set(), list(starts)
while todo:
    cur = todo.pop()
    if cur not in seen:
        seen.add(cur)
        todo += nxt.get(cur, ())
for i, n in byid.items():
    label = repr(n.get("name") or i)
    if n.get("type") != "start" and i not in inc:
        err.append(f"{label} has no incoming connection")
    elif i not in seen:
        err.append(f"{label} isn't reachable from Start")
    if handles(n) and i not in out:
        (err if n.get("type") == "start" else warn).append(f"{label} has no outgoing connection")
    for intent in model(n).get("intents") or []:
        if intent.get("intent_name") not in out.get(i, ()):
            err.append(f"{label}: intent {intent.get('intent_name')!r} isn't wired to anything")
    if str(n.get("type")).startswith("ai_agent_v2") and "error" not in out.get(i, ()):
        warn.append(f"{label}: wire its error handle")
    if n.get("type") == "start" and out.get(i, set()) - set(model(n).get("triggers") or []):
        warn.append(f"{label}: config.model.triggers must include the handle its connection uses")

for line in [f"ERROR {e}" for e in err] + [f"warn  {w}" for w in warn]:
    print(line)
print(f"{len(err)} error(s), {len(warn)} warning(s)")
sys.exit(1 if err else 0)
