#!/usr/bin/env python3
"""MDDB :11023 parked-residue cleanup — migrate-then-delete.

:11023 is the replication leader / memory plane. After the MEM-0545 content
split (:11027) and ops split (:11025/:11026), migrated collections left
frozen residue on :11023 that still answers queries with stale data
(the trap behind MEM-2252 / lesson-4cb72911f22e).

This script, per residue collection on :11023:
  1. streams POST /v1/export -> full NDJSON backup on local disk
  2. streams the canonical plane's export -> key set (+updatedAt)
  3. docs missing on canonical  -> /v1/add there (meta/contentMd/lang kept)
     docs on both, :11023 newer -> /v1/add (straggler write wins)
     docs on both, canonical >= -> skip (canonical is authoritative)
  4. (delete phase) POST /v1/delete-collection on :11023

Phases: plan | migrate | verify | delete | all-but-delete
Optional collection filter: any phase accepts collection names as extra
args (e.g. `plan ada-cms-pages`) to scope the run to a subset of residue.
Canonical routing mirrors backend/mddb_client.py OPS/CMS prefixes, with
host-logs*/device-telemetry pinned to :11026 (the host-logs plane).
"""
import hashlib, json, os, sys, time, urllib.request, urllib.error

PLANES = {
    "primary": "http://100.102.134.91:11023/v1",
    "ops":     "http://100.123.163.11:11025/v1",
    "logs":    "http://100.102.134.91:11026/v1",
    "content": "http://100.102.134.91:11027/v1",
}
BACKUP_DIR = "/home/tony/backups/mddb-11023-residue-20261213"

# prefix rules copied from ada-voice backend/mddb_client.py
OPS_PREFIXES = ("ada-ha-events-", "ada-ha-actions-", "ada-ha-snapshots-",
                "ada-ha-recall-summary-", "ada-ha-scenario-reports",
                "yomi-digest")
CMS_PREFIXES = ("ada-cms-", "chaba-", "kb-")
CMS_EXACT = {"documents", "infrastructure-ssot", "devin-kb", "ada-tools",
             "ada-scenario", "ada-session-audit", "ada-tool-profile", "ssot"}
LOGS_NAMES = ("host-logs", "device-telemetry")  # -> :11026


def plane_for(name):
    if name == "host-logs-state" or name.startswith("host-logs") \
            or name == "device-telemetry":
        return "logs"
    if name.startswith(OPS_PREFIXES):
        return "ops"
    if name in CMS_EXACT or name.startswith(CMS_PREFIXES):
        return "content"
    return None  # legit memory-plane collection — never touched


def post(base, path, payload, timeout=600):
    req = urllib.request.Request(
        base + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        return json.loads(body) if body else {}


def stream_export(base, collection, sink=None):
    """Yield doc dicts from /v1/export ndjson; optionally tee raw lines."""
    req = urllib.request.Request(
        base + "/export",
        data=json.dumps({"collection": collection,
                         "format": "ndjson"}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    n = 0
    with urllib.request.urlopen(req, timeout=1800) as r:
        for raw in r:
            line = raw.decode().strip()
            if not line:
                continue
            if sink:
                sink.write(line + "\n")
            n += 1
            yield json.loads(line)
    print(f"    export {collection}: {n} docs", flush=True)


def canon_index(base, collection):
    """{(key,lang): {"updatedAt":…, "sha":…}} — content hashed, not kept."""
    idx = {}
    for d in stream_export(base, collection):
        idx[(d.get("key"), d.get("lang", "en"))] = {
            "updatedAt": d.get("updatedAt") or 0,
            "sha": hashlib.sha1(
                (d.get("contentMd") or "").encode()).hexdigest(),
        }
    return idx


def doc_ts(d):
    return d.get("updatedAt") or d.get("addedAt") or 0


def add_doc(base, collection, d):
    return post(base, "/add", {
        "collection": collection, "key": d["key"],
        "lang": d.get("lang", "en"),
        "contentMd": d.get("contentMd", ""),
        "meta": d.get("meta") or {},
    }, timeout=120)


def stats(base):
    try:
        with urllib.request.urlopen(base + "/stats", timeout=120) as r:
            d = json.load(r)
        return {c["name"]: c.get("documentCount", 0)
                for c in d.get("collections", [])}
    except Exception as e:
        return {"__error__": str(e)}


def residue_collections(only=None):
    st = stats(PLANES["primary"])
    out = {}
    for name in sorted(st):
        if only and name not in only:
            continue
        p = plane_for(name)
        if p:
            out[name] = (p, st[name])
    return out


def _filter_plan(plan):
    only = set(sys.argv[2:])
    if not only:
        return plan
    return {k: v for k, v in plan.items() if k in only}


def phase_plan():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    res = residue_collections(set(sys.argv[2:]) or None)
    plan = {}
    for name, (plane, count) in res.items():
        port = PLANES[plane].split(":")[-1].split("/")[0]
        print(f"[{name}] :11023={count} -> :{port} "
              f"({count} docs to check)", flush=True)
        # backup export (full fidelity) + canonical index in one pass each
        bpath = os.path.join(BACKUP_DIR, f"{plane}__{name}.jsonl")
        canon = canon_index(PLANES[plane], name)
        missing, migrate, same, docs = [], [], 0, 0
        with open(bpath, "w") as sink:
            for d in stream_export(PLANES["primary"], name, sink=sink):
                docs += 1
                k = (d.get("key"), d.get("lang", "en"))
                cd = canon.get(k)
                if cd is None:
                    missing.append(d)
                elif doc_ts(d) > cd["updatedAt"] and \
                        hashlib.sha1(
                            (d.get("contentMd") or "").encode()
                        ).hexdigest() != cd["sha"]:
                    migrate.append(d)
                else:
                    same += 1
        to_migrate = missing + migrate
        plan[name] = {"plane": plane, "primary_docs": docs,
                      "canon_docs": len(canon), "missing": len(missing),
                      "content_diff_newer": len(migrate), "same": same,
                      "backup": bpath,
                      "missing_keys": [(d["key"], d.get("lang", "en"))
                                       for d in to_migrate],
                      "newer_keys": []}
        # persist the docs to migrate (small subset of the backup)
        mig = os.path.join(BACKUP_DIR, f"{plane}__{name}__migrate.jsonl")
        with open(mig, "w") as f:
            for d in to_migrate:
                f.write(json.dumps(d) + "\n")
        print(f"    canon={len(canon)} missing={len(missing)} "
              f"content-diff-newer={len(migrate)} same={same} -> {mig}",
              flush=True)
    with open(os.path.join(BACKUP_DIR, "plan.json"), "w") as f:
        json.dump(plan, f, indent=1)
    print(f"\nplan written: {BACKUP_DIR}/plan.json")


def phase_migrate():
    plan = _filter_plan(json.load(open(os.path.join(BACKUP_DIR, "plan.json"))))
    for name, info in plan.items():
        mig = os.path.join(BACKUP_DIR,
                           f"{info['plane']}__{name}__migrate.jsonl")
        if not os.path.exists(mig):
            continue
        base = PLANES[info["plane"]]
        n = ok = 0
        for line in open(mig):
            d = json.loads(line)
            try:
                add_doc(base, name, d)
                ok += 1
            except Exception as e:
                print(f"    ADD FAIL {name} {d.get('key')}: {e}",
                      flush=True)
            n += 1
            if n % 500 == 0:
                print(f"    {name}: {n} added", flush=True)
        print(f"  {name}: {ok}/{n} migrated -> {info['plane']}", flush=True)


def phase_verify():
    plan = _filter_plan(json.load(open(os.path.join(BACKUP_DIR, "plan.json"))))
    for name, info in plan.items():
        base = PLANES[info["plane"]]
        canon = canon_index(base, name)
        still = [k for k in info["missing_keys"] + info["newer_keys"]
                 if tuple(k) not in canon]
        print(f"  {name}: canon now {len(canon)} docs; "
              f"{len(still)} keys still missing", flush=True)


def phase_delete():
    plan = _filter_plan(json.load(open(os.path.join(BACKUP_DIR, "plan.json"))))
    for name in plan:
        try:
            r = post(PLANES["primary"], "/delete-collection",
                     {"collection": name}, timeout=900)
            print(f"  deleted :11023/{name}: {r}", flush=True)
        except Exception as e:
            print(f"  DELETE FAIL {name}: {e}", flush=True)


if __name__ == "__main__":
    phase = sys.argv[1] if len(sys.argv) > 1 else "plan"
    {"plan": phase_plan, "migrate": phase_migrate,
     "verify": phase_verify, "delete": phase_delete}[phase]()
