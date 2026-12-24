import json
import os
from pathlib import Path

temp = Path(os.environ["TEMP"])
for name in [
    "plivo_initiate_call.json",
    "plivo_ai_agent_v2.json",
    "plivo_inbound_sample.json",
    "plivo_end.json",
    "plivo_start.json",
]:
    path = temp / name
    if not path.exists():
        print(name, "MISSING")
        continue
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw[raw.find("{") :])
    payload = data.get("data", data)
    if name == "plivo_inbound_sample.json":
        print("INBOUND", payload.get("name"), payload.get("flow_type"))
        for node in payload.get("nodes") or []:
            print(" ", node.get("name"), node.get("type"))
        print(" connections", payload.get("connections"))
        continue
    schema = payload.get("json_schema") or {}
    print(name, "required=", schema.get("required"))
    props = schema.get("properties") or {}
    print(" keys=", sorted(props.keys())[:60])
