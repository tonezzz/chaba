#!/usr/bin/env python3
"""cms-quantization-rollout.py — spec item 3 of card
mddb-fork-cms-write-path-backpressure: per-collection quantization
rollout for mddb-cms :11027 so vector-index checkpoints (.ann) cover
every collection instead of only chaba-glossary.

Why this works (source-verified on mddb-fork embed-storm-resilience
@7014ae66, services/mddbd):

  - QuantizedVectorIndex is the only searcher on the cms plane
    (MDDB_VECTOR_ALGORITHMS=flat,quantized) that implements
    vec.Persistable -> only collections with CollectionConfig.
    Quantization set populate it -> only those get <name>.ann
    checkpoints in <db>.ann/.
  - PUT /v1/collection-config REPLACES the whole CollectionConfig —
    this script GETs the current config and merges, never bare-PUTs.
    CollectionManager.Set re-attaches evalSet/readOnly/corpus (and nil
    quota/repository) from the stored record, so merge-PUT cannot clear
    them — the script reports such configs as notes.
  - diskOnlyVectors routes vector search through the quantized index
    plus an exact float32 rescore from the BoltDB vectors bucket —
    recall is preserved; RAM drops ~4x (int8) and boot loads only the
    quantized index for that collection.
  - collectionDiskOnly and the quantizer's per-collection type are read
    LIVE: flipping diskOnlyVectors on a collection whose quantized
    index is not yet populated breaks its vector search until the next
    restart/reindex. This script therefore applies
    {quantization:int8, diskOnlyVectors:true} and relies on the
    FOLLOWING restart to populate — do not leave the flags set on a
    healthy long-running instance without restarting promptly.
    (Safer two-step for the paranoid: apply quantization only, restart,
    then apply diskOnlyVectors — the quantized index is populated by
    then and the second PUT is live-safe. --two-step does this.)

Subcommands:

  plan                      list collections + current quantization state
  coverage                  per-collection rollout progress: quantization
                            config vs <name>.ann checkpoint present —
                            the metric to watch during the fleet pass
  apply --collection NAME   merge-PUT {quantization:int8,diskOnlyVectors}
                            for one collection (or --all minus skips)
  restart                   systemctl --user restart mddb-cms on idc03
                            and wait for /health (operator/approved use)
  verify                    list *.ann files in the checkpoint dir via
                            ssh podman unshare + /v1/vector-stats progress;
                            --expect NAME --wait SEC polls until
                            <name>.ann appears (post-restart checkpoint
                            proof — the background annLoop writes a
                            never-checkpointed collection on its first
                            2s tick once the collection's vector load is
                            ready, so no second restart is needed)
  recall [--label L]        prod-index arm of spike-cms-bge/golden_eval.py
                            --skip-doccos (recall@5/10 + mrr vs qrels) —
                            run before the pilot and after the fleet pass;
                            quantized+diskOnly keeps exact recall via the
                            float32 rescore so prod numbers should not move
  run --collection NAME     apply + restart + wait-for-.ann + verify-ann
                            for one collection (the pilot path)
  run --all                 fleet path: apply --all + restart + wait for
                            EVERY non-skip collection's .ann + coverage
                            report (the "fleet now" option; --two-step
                            applies quantization only, phase 2 = run
                            --all again without --two-step)

Env:
  MDDB_CMS_URL    default http://100.102.134.91:11027
  MDDB_CMS_SSH    ssh alias for the cms host     (default idc03)
  CMS_ANN_DIR     checkpoint dir on the host
                  (default /home/tony/.config/containers/mddb-cms/data/mddb.db.ann)
  CMS_SKIP        extra comma-separated collections to never touch
                  (job-runs is always skipped — embed-skip telemetry)
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

MDDB = os.environ.get("MDDB_CMS_URL", "http://100.102.134.91:11027").rstrip("/")
SSH_HOST = os.environ.get("MDDB_CMS_SSH", "idc03")
ANN_DIR = os.environ.get(
    "CMS_ANN_DIR",
    "/home/tony/.config/containers/mddb-cms/data/mddb.db.ann")
ALWAYS_SKIP = {"job-runs"}
EXTRA_SKIP = {c.strip() for c in os.environ.get("CMS_SKIP", "").split(",")
              if c.strip()}
SKIP = ALWAYS_SKIP | EXTRA_SKIP
# CollectionConfig fields with no PUT field — a merge-PUT clears them.
PUT_BLIND_FIELDS = ("corpus", "evalSet", "readOnly")


def _req(method, path, payload=None, timeout=30, attempts=3):
    url = MDDB + path
    data = json.dumps(payload).encode() if payload is not None else None
    err = None
    for attempt in range(attempts):
        try:
            req = urllib.request.Request(
                url, data=data, method=method,
                headers={"content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as exc:
            body = exc.read()[:400]
            raise RuntimeError(f"{method} {path} -> HTTP {exc.code}: {body}")
        except Exception as exc:
            err = exc
            if attempt + 1 < attempts:
                time.sleep(2 * (attempt + 1))
    raise err


def get(path, **kw):
    return _req("GET", path, **kw)


def put(path, payload, **kw):
    return _req("PUT", path, payload, **kw)


def post(path, payload, **kw):
    return _req("POST", path, payload, **kw)


def healthy(timeout=10):
    try:
        body = get("/health", timeout=timeout, attempts=1)
        return body.get("status") == "healthy"
    except Exception:
        return False


def wait_healthy(deadline_s=600, interval=10):
    deadline = time.time() + deadline_s
    while time.time() < deadline:
        if healthy():
            return True
        time.sleep(interval)
    return False


def collections():
    stats = get("/v1/stats", timeout=60)
    return sorted(
        (c for c in (stats.get("collections") or []) if c.get("name")),
        key=lambda c: int(c.get("documentCount") or 0))


def get_config(collection):
    return get(f"/v1/collection-config?collection={collection}",
               timeout=30)


def blind_fields(cfg):
    return [f for f in PUT_BLIND_FIELDS if cfg.get(f)]


def cmd_plan(_args):
    if not healthy():
        print(f"mddb-cms {MDDB} is not healthy — plan needs a live API",
              file=sys.stderr)
        return 1
    for c in collections():
        name = c["name"]
        if name in SKIP:
            print(f"{name:38s} docs={c.get('documentCount', 0):>7}  SKIP")
            continue
        try:
            cfg = get_config(name).get("config") or {}
        except Exception as exc:
            print(f"{name:38s} docs={c.get('documentCount', 0):>7}  "
                  f"config read failed: {exc}")
            continue
        qt = cfg.get("quantization") or "-"
        disk = "diskOnly" if cfg.get("diskOnlyVectors") else "ram"
        blind = blind_fields(cfg)
        flag = f"  PUT-BLIND:{','.join(blind)} REFUSE" if blind else ""
        print(f"{name:38s} docs={c.get('documentCount', 0):>7}  "
              f"quant={qt:8s} {disk:8s} configured={cfg}{flag}")
    return 0


def cmd_coverage(_args):
    """Rollout progress: quantization config vs .ann checkpoint per
    collection. 'covered' = collection has quantization configured AND
    its <name>.ann exists — the end state of the fleet pass."""
    if not healthy():
        print(f"mddb-cms {MDDB} is not healthy — coverage needs a live "
              "API (ann dir alone is not enough)", file=sys.stderr)
        return 1
    anns = ann_files()
    covered = configured = 0
    total = 0
    for c in collections():
        name = c["name"]
        if name in SKIP:
            continue
        total += 1
        try:
            cfg = get_config(name).get("config") or {}
        except Exception as exc:
            print(f"{name:38s} docs={c.get('documentCount', 0):>7}  "
                  f"config read failed: {exc}")
            continue
        quant = cfg.get("quantization") or "none"
        disk = "diskOnly" if cfg.get("diskOnlyVectors") else "ram"
        has_ann = f"{name}.ann" in anns
        is_cov = bool(quant and quant != "none") and has_ann
        covered += is_cov
        configured += bool(quant and quant != "none")
        print(f"{name:38s} docs={c.get('documentCount', 0):>7}  "
              f"quant={quant:8s} {disk:8s} ann={'yes' if has_ann else 'NO':3s} "
              f"{'COVERED' if is_cov else ''}")
    print(f"coverage: {covered}/{total} collections checkpoint-covered "
          f"({configured} quantization-configured)")
    return 0 if covered == total else 1


def merged_payload(name, disk_only=True):
    """GET current config, overlay the rollout fields, return PUT body.

    PUT replaces the stored CollectionConfig, but CollectionManager.Set
    re-attaches evalSet/readOnly/corpus (and nil quota/repository) from
    the stored record server-side — verified in collection_config.go, so
    merge-PUT cannot clear them. Blind fields are reported, not refused.
    """
    resp = get_config(name)
    cfg = dict(resp.get("config") or {})
    blind = blind_fields(cfg)
    if blind:
        print(f"  {name}: note — config carries {blind}; server preserves "
              f"them across PUT (CollectionManager.Set)")
    cfg["collection"] = name
    cfg["quantization"] = "int8"
    if disk_only:
        cfg["diskOnlyVectors"] = True
    return cfg


def cmd_apply(args):
    names = []
    if args.collection:
        if not healthy():
            print("mddb-cms not healthy — refusing to apply",
                  file=sys.stderr)
            return 1
        names = [args.collection]
    elif args.all:
        if not healthy():
            print("mddb-cms not healthy — refusing to apply", file=sys.stderr)
            return 1
        names = [c["name"] for c in collections() if c["name"] not in SKIP]
    else:
        print("apply needs --collection NAME or --all", file=sys.stderr)
        return 2
    if not args.yes:
        print("dry-run — pass --yes to PUT. Would apply "
              f"quantization=int8 diskOnlyVectors={args.disk_only} to: "
              + ", ".join(names))
        for n in names:
            if n in SKIP:
                print(f"  {n}: skipped (protected)")
                continue
            try:
                body = merged_payload(n, disk_only=args.disk_only)
                print(f"  {n}: OK payload keys={sorted(body)[:8]}...")
            except Exception as exc:
                print(f"  {n}: REFUSED {exc}")
        return 0
    failed = []
    for n in names:
        if n in SKIP:
            print(f"{n}: skipped (protected)")
            continue
        try:
            body = merged_payload(n, disk_only=args.disk_only)
            put("/v1/collection-config", body, timeout=30)
        except Exception as exc:
            failed.append(n)
            print(f"{n}: FAILED {exc}", file=sys.stderr)
            continue
        print(f"{n}: applied quantization=int8 "
              f"diskOnlyVectors={args.disk_only}")
    if failed:
        print(f"{len(failed)} collection(s) failed: {', '.join(failed)}",
              file=sys.stderr)
        return 1
    print("NOTE: flags are live — restart mddb-cms promptly so the "
          "quantized index populates before searches route to it.")
    return 0


def cmd_restart(args):
    if not args.yes:
        print("dry-run — would run: ssh " + SSH_HOST +
              " systemctl --user restart mddb-cms.service")
        return 0
    subprocess.run(
        ["ssh", "-o", "BatchMode=yes", SSH_HOST,
         "systemctl --user restart mddb-cms.service"], check=True)
    print("restart issued — waiting for /health "
          f"(up to {args.wait}s)")
    if wait_healthy(args.wait):
        print("healthy again")
        return 0
    print("still unhealthy after wait — check "
          f"ssh {SSH_HOST} journalctl --user -u mddb-cms.service",
          file=sys.stderr)
    return 1


def ann_files():
    out = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", SSH_HOST,
         f"podman unshare ls {ANN_DIR}/ 2>/dev/null"],
        capture_output=True, text=True, timeout=30)
    return {x for x in out.stdout.split() if x.endswith(".ann")}


def wait_checkpoint(collection, timeout_s, interval=15):
    """Poll the ann dir until <collection>.ann exists.

    Source-verified (vector_persist_checkpoint.go): the background
    annLoop ticks every 2s and annCollection.due() returns true
    immediately when lastWrite is zero — a never-checkpointed collection
    gets its first .ann on the first tick after its vector load reports
    collectionReady. So this wait covers boot-load time only; 20min is
    generous even on a saturated host.
    """
    want = f"{collection}.ann"
    deadline = time.time() + timeout_s
    while True:
        try:
            if want in ann_files():
                return True
        except Exception as exc:
            print(f"  ann poll failed: {exc}", file=sys.stderr)
        if time.time() >= deadline:
            return False
        time.sleep(interval)


def wait_checkpoints(names, timeout_s, interval=15):
    """Poll the ann dir until every <name>.ann in `names` exists.

    Same semantics as wait_checkpoint but for the fleet pass — each
    collection's first .ann lands on the first annLoop tick after ITS
    vector load reports ready, so the wait covers the slowest collection
    (job-runs-excluded boot was ~4min on 2026-12-20; 40min default-ish
    via --ann-wait is generous on a saturated host).
    """
    want = {f"{n}.ann" for n in names}
    deadline = time.time() + timeout_s
    last_report = 0.0
    while True:
        try:
            have = ann_files()
            missing = sorted(want - have)
            if not missing:
                return True
            if time.time() - last_report > 120:
                last_report = time.time()
                print(f"  waiting on {len(missing)} checkpoint(s): "
                      + ", ".join(missing[:5])
                      + (" ..." if len(missing) > 5 else ""))
        except Exception as exc:
            print(f"  ann poll failed: {exc}", file=sys.stderr)
        if time.time() >= deadline:
            try:
                still = sorted(want - ann_files())[:10]
            except Exception:
                still = sorted(want)[:10]
            print(f"  TIMEOUT — still missing: " + ", ".join(still),
                  file=sys.stderr)
            return False
        time.sleep(interval)


def cmd_verify(args):
    anns = sorted(ann_files())
    print(f"checkpoints in {ANN_DIR} on {SSH_HOST}:")
    for a in anns:
        print(f"  {a}")
    if not anns:
        print("  (none)")
    if getattr(args, "expect", None):
        if wait_checkpoint(args.expect, args.wait):
            print(f"  {args.expect}.ann PRESENT")
        else:
            print(f"  {args.expect}.ann MISSING after {args.wait}s wait",
                  file=sys.stderr)
            return 1
    try:
        stats = get("/v1/vector-stats", timeout=30)
        load = stats.get("load") or stats.get("indexLoad") or {}
        if load:
            print("vector load progress:", json.dumps(load)[:400])
    except Exception as exc:
        print(f"vector-stats unavailable: {exc}")
    return 0


def cmd_recall(args):
    """Prod-index arm of the cms golden eval — the recall gate for the
    quantization rollout. diskOnly search rescores quantized candidates
    against exact float32 vectors, so recall@5/10 + mrr should be
    unchanged; a drop means the rollout hurt search."""
    golden_eval = (Path(__file__).resolve().parent
                   / "spike-cms-bge" / "golden_eval.py")
    if not golden_eval.exists():
        print(f"golden_eval.py not found at {golden_eval}", file=sys.stderr)
        return 2
    label = args.label or time.strftime("%Y%m%d-%H%M%S")
    out = Path(args.out) if args.out else (
        Path("data") / "mddb-recall" / f"{label}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    print(f"running prod-index golden eval -> {out}")
    rc = subprocess.run(
        [sys.executable, str(golden_eval), "--skip-doccos",
         "--out", str(out)],
        env={**os.environ, "MDDB_CMS_URL": MDDB}).returncode
    if rc:
        print(f"golden_eval exited {rc}", file=sys.stderr)
        return rc
    try:
        summary = json.loads(out.read_text())
    except Exception as exc:
        print(f"could not parse {out}: {exc}", file=sys.stderr)
        return 1
    prod = ((summary.get("overall") or {}).get("prod")) or {}
    print("prod-index arm (full corpus):")
    for m in ("recall@5", "recall@10", "mrr"):
        if m in prod:
            print(f"  {m}: {prod[m]}")
    per = summary.get("per_collection") or {}
    if per:
        print("per-collection prod recall@10:")
        for coll, c in sorted(per.items()):
            p = c.get("prod") or {}
            print(f"  {coll:38s} n={c.get('n')} "
                  f"r@5={p.get('recall@5')} r@10={p.get('recall@10')} "
                  f"mrr={p.get('mrr')}")
    return 0


def cmd_run(args):
    if args.all:
        if not healthy():
            print("mddb-cms not healthy — refusing fleet run",
                  file=sys.stderr)
            return 1
        names = [c["name"] for c in collections()
                 if c["name"] not in SKIP]
        if not names:
            print("no collections to convert", file=sys.stderr)
            return 1
        print(f"fleet run: {len(names)} collections -> "
              f"quantization=int8 diskOnlyVectors={not args.two_step}")
    else:
        name = args.collection
        if name in SKIP:
            print(f"{name} is protected — refusing", file=sys.stderr)
            return 2
        names = [name]
    rc = cmd_apply(argparse.Namespace(
        collection=None if args.all else args.collection,
        all=args.all, yes=True,
        disk_only=not args.two_step))
    if rc:
        return rc
    if args.two_step:
        if args.all:
            print("two-step phase 1 applied fleet-wide (quantization "
                  "only) — restart issued; phase 2 = run --all --yes "
                  "again (adds diskOnlyVectors live-safe, second "
                  "restart) then verify coverage")
        else:
            print("two-step phase 1 applied (quantization only) — "
                  "restart issued; after it is healthy and the "
                  "quantized index is populated, run: apply --collection "
                  + name + " --yes to add diskOnlyVectors live-safe, "
                  "then restart again")
        return cmd_restart(args)
    rc = cmd_restart(args)
    if rc:
        return rc
    if args.all:
        ok = wait_checkpoints(names, args.ann_wait)
        cov_rc = cmd_coverage(argparse.Namespace())
        if not ok:
            print("fleet checkpoint wait timed out — coverage above "
                  "shows what is missing; stragglers keep serving "
                  "float32 until their quantized index populates",
                  file=sys.stderr)
            return 1
        return cov_rc
    vargs = argparse.Namespace(expect=name, wait=args.ann_wait)
    return cmd_verify(vargs)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("plan")

    sub.add_parser("coverage")

    p = sub.add_parser("apply")
    p.add_argument("--collection")
    p.add_argument("--all", action="store_true")
    p.add_argument("--yes", action="store_true",
                   help="actually PUT (default is dry-run)")
    p.add_argument("--no-disk-only", dest="disk_only",
                   action="store_false",
                   help="apply quantization=int8 only (two-step phase 1)")

    p = sub.add_parser("restart")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--wait", type=int, default=600)

    p = sub.add_parser("verify")
    p.add_argument("--expect", help="collection whose <name>.ann to wait for")
    p.add_argument("--wait", type=int, default=0,
                   help="seconds to poll for --expect (0 = single shot)")

    p = sub.add_parser("recall")
    p.add_argument("--label", help="artifact label (default timestamp)")
    p.add_argument("--out", help="results JSON path "
                   "(default data/mddb-recall/<label>.json)")

    p = sub.add_parser("run")
    p.add_argument("--collection")
    p.add_argument("--all", action="store_true",
                   help="fleet path: every non-skip collection")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--two-step", action="store_true",
                   help="phase 1 only: quantization without diskOnly")
    p.add_argument("--wait", type=int, default=600,
                   help="seconds to wait for /health after restart")
    p.add_argument("--ann-wait", type=int, default=1200,
                   help="seconds to wait for <collection>.ann after "
                        "restart (covers boot vector load)")

    args = ap.parse_args()
    if args.cmd == "plan":
        return cmd_plan(args)
    if args.cmd == "coverage":
        return cmd_coverage(args)
    if args.cmd == "apply":
        return cmd_apply(args)
    if args.cmd == "restart":
        return cmd_restart(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    if args.cmd == "recall":
        return cmd_recall(args)
    if args.cmd == "run":
        if not args.yes:
            print("dry-run — pass --yes to apply+restart+verify")
            return 0
        if bool(args.collection) == bool(args.all):
            print("run needs exactly one of --collection NAME or --all",
                  file=sys.stderr)
            return 2
        return cmd_run(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
