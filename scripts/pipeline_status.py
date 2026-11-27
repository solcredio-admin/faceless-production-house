"""Print pipeline pools and job counts. Run on emeruth from ~/compose/fphouse: python3 ~/fphouse-src/scripts/pipeline_status.py"""
import json, urllib.request
from collections import defaultdict

token = next(l.split("=", 1)[1].strip() for l in open(".env") if l.startswith("WORKER_TOKEN="))
d = json.load(urllib.request.urlopen(urllib.request.Request("http://100.97.186.49:3023/pipeline", headers={"Authorization": f"Bearer {token}"})))
print("jobs:", ", ".join(f"{j['kind']} {j['status']}={j['n']}" for j in d["jobs"] if j["kind"] not in ("noop", "sleep", "fail")))
pools = defaultdict(dict)
for r in d["topics"]:
    tag = {True: " qa-pass", False: " qa-fail", None: " no-qa"}[r["qa_passed"]]
    pools[r["channel_id"]][r["status"] + tag] = r["n"]
for ch, v in sorted(pools.items()):
    print(ch, dict(sorted(v.items())))
