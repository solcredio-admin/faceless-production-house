"""Create or update FPHouse n8n workflows from n8n/workflows/*.json through the n8n API.

Run on emeruth from ~/compose/fphouse:  python3 ~/fphouse-src/scripts/n8n_sync.py ~/fphouse-src/n8n/workflows
Reads N8N_API_KEY and WORKER_TOKEN from ./.env. Workflow JSON references the credential by name
("FPH worker token"); this script creates that credential once and fills in its id. No secrets in git.
"""
import json, sys, urllib.request
from pathlib import Path

env = dict(l.rstrip("\n").split("=", 1) for l in open(".env") if "=" in l and not l.startswith("#"))
N8N = "http://100.97.186.49:5678/api/v1"
H = {"X-N8N-API-KEY": env["N8N_API_KEY"], "Content-Type": "application/json", "Accept": "application/json"}
CRED = "FPH worker token"


def api(method, path, body=None):
    r = urllib.request.Request(N8N + path, json.dumps(body).encode() if body is not None else None, H, method=method)
    with urllib.request.urlopen(r, timeout=20) as resp:
        return json.loads(resp.read() or b"{}")


def credential_id():
    # The public API can't list credentials, so the id is remembered in a local state file.
    state = Path(".n8n-state.json")
    s = json.loads(state.read_text()) if state.exists() else {}
    if CRED not in s:
        c = api("POST", "/credentials", {"name": CRED, "type": "httpHeaderAuth",
                                         "data": {"name": "Authorization", "value": "Bearer " + env["WORKER_TOKEN"]}})
        s[CRED] = c["id"]
        state.write_text(json.dumps(s))
        state.chmod(0o600)
    return s[CRED]


def main(folder):
    cid = credential_id()
    existing = {w["name"]: w for w in api("GET", "/workflows?limit=250")["data"]}
    for f in sorted(Path(folder).glob("FPH-*.json")):
        wf = json.loads(f.read_text())
        for n in wf["nodes"]:
            if "httpHeaderAuth" in n.get("credentials", {}):
                n["credentials"]["httpHeaderAuth"] = {"id": cid, "name": CRED}
        body = {k: wf[k] for k in ("name", "nodes", "connections", "settings")}
        if wf["name"] in existing:
            wid = existing[wf["name"]]["id"]
            api("PUT", f"/workflows/{wid}", body)
            action = "updated"
        else:
            wid = api("POST", "/workflows", body)["id"]
            action = "created"
        if wf.get("active", True):
            api("POST", f"/workflows/{wid}/activate")
        print(action, wf["name"], wid, "active" if api("GET", f"/workflows/{wid}")["active"] else "inactive")


if __name__ == "__main__":
    main(sys.argv[1])
