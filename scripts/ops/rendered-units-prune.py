#!/usr/bin/env python3
"""rendered-units-prune — remove foreign rendered job units (OPS-1938).

render-jobs.py --install without --host used to dump EVERY host's units
into the local ~/.config/systemd/user — foreign timers then fired
(mddb-backup ran on idc02, embed-lane-news double-fired, etc.). The
render-jobs guard now prevents new pollution; this script removes the
existing foreign units: any *.service/*.timer containing the
"rendered from ssot.jobs.yml" marker whose name is NOT in this host's
expected set (render_host output for --host-key).

Hand-written units (no marker) are never touched. Run on each exec host:

  python3 scripts/ops/rendered-units-prune.py --host-key idc02 --dry-run
  python3 scripts/ops/rendered-units-prune.py --host-key idc02
"""
import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
UNIT_DIR = Path.home() / ".config/systemd/user"
MARKER = "rendered from ssot.jobs.yml"


def load_render_jobs():
    spec = importlib.util.spec_from_file_location(
        "render_jobs", REPO / "scripts" / "render-jobs.py")
    rj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rj)
    return rj


def is_rendered(path: Path) -> bool:
    try:
        return MARKER in path.read_text(errors="replace")[:2000]
    except OSError:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host-key", required=True,
                    help="ssot.jobs.yml repo key (idc02, tony_dell, ...)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    rj = load_render_jobs()
    man = rj.load_manifest(rj.MANIFEST)
    expected = set(rj.render_host(man, args.host_key))

    candidates = sorted(UNIT_DIR.glob("*.service")) + \
        sorted(UNIT_DIR.glob("*.timer"))
    foreign = [p for p in candidates
               if p.name not in expected and is_rendered(p)]

    removed = []
    for p in foreign:
        if args.dry_run:
            print(f"would remove {p.name}")
            continue
        # stop by full unit name — p.stem would resolve foo.timer to
        # foo.service and leave the timer active (learned OPS-1938 run)
        subprocess.run(["systemctl", "--user", "stop", p.name],
                       capture_output=True, timeout=30)
        try:
            p.unlink()
        except OSError as e:
            print(f"! could not remove {p.name}: {e}", file=sys.stderr)
            continue
        # drop dangling wants symlinks
        for w in UNIT_DIR.glob(f"*/{p.name}"):
            try:
                if w.is_symlink():
                    w.unlink()
            except OSError:
                pass
        removed.append(p.name)

    if removed and not args.dry_run:
        subprocess.run(["systemctl", "--user", "daemon-reload"],
                       capture_output=True, timeout=30)
        # units deleted while active stay loaded until stopped — sweep
        # any loaded unit whose fragment path no longer exists
        out = subprocess.run(
            ["systemctl", "--user", "list-units", "--type=timer",
             "--type=service", "--all", "--no-legend"],
            capture_output=True, text=True, timeout=60).stdout
        import re
        for m in set(re.findall(r"[^\s]+\.(?:timer|service)", out)):
            fp = subprocess.run(
                ["systemctl", "--user", "show", m, "-p", "FragmentPath",
                 "--value"],
                capture_output=True, text=True, timeout=15).stdout.strip()
            if fp and not Path(fp).exists():
                subprocess.run(["systemctl", "--user", "stop", m],
                               capture_output=True, timeout=30)
        subprocess.run(["systemctl", "--user", "daemon-reload"],
                       capture_output=True, timeout=30)
        subprocess.run(["systemctl", "--user", "reset-failed"],
                       capture_output=True, timeout=30)

    print(f"rendered-units-prune[{args.host_key}]: expected={len(expected)} "
          f"foreign_found={len(foreign)} removed={len(removed)}"
          + (" (dry-run)" if args.dry_run else ""))
    for n in removed:
        print(f"  removed {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
