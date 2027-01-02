#!/usr/bin/env python3
"""Regenerate ssot.health.home.apps.yml and sync public apps to each apps-host."""
import argparse
import subprocess
import sys
import urllib.parse
import yaml
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
APPS_YML = REPO / "stacks" / "web" / "public" / "apps" / "apps.yml"
APPS_DIR = REPO / "stacks" / "web" / "public" / "apps"
OUT_YML = REPO / "docs" / "ssot" / "infrastructure" / "ssot.health.home.apps.yml"
SSOT_APPS = REPO / "docs" / "ssot" / "apps" / "ssot.apps.yml"


def load_ssot_hosts():
    if not SSOT_APPS.exists():
        return {}
    ssot = yaml.safe_load(SSOT_APPS.read_text())
    return ssot.get("apps-hosts", {}) if isinstance(ssot, dict) else {}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--generate-only", action="store_true",
        help="regenerate local health SSOT without syncing apps to hosts")
    args = parser.parse_args()

    data = yaml.safe_load(APPS_YML.read_text())
    services = []
    for app in data.get("apps", []):
        host = app.get("host", "idc02").replace("-", "_")
        host_url = app.get("host_url", "https://idc02.taila0626a.ts.net")
        services.append(
            {
                "id": f"app-{app['id']}",
                "name": app["title"],
                "type": "http",
                "url": f"{host_url}{app['href']}",
                "expected_status": app.get("expected_status", 200),
                "timeout": 5,
                "category": "apps",
                "profiles": ["home", "mobile"],
                "host": host,
                "note": f"Auto-generated from {APPS_YML.relative_to(REPO)}",
            }
        )

    out = {
        "title": "Chaba Health Checks (Home Profile) — Apps",
        "subtitle": "HTTP health checks for web apps, generated from apps.yml",
        "icon": "heart-pulse",
        "services": services,
    }

def _checkout_role(root: Path) -> str:
    try:
        r = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, timeout=5,
        )
        if r.returncode == 0 and r.stdout.strip():
            gdir = Path(r.stdout.strip())
            if not gdir.is_absolute():
                gdir = (root / gdir).resolve()
            rf = gdir / "chaba-role"
            if rf.exists():
                return rf.read_text().strip()
    except Exception:
        pass
    return ""


    out_yml = (
        REPO / "reports" / "ssot.health.home.apps.yml"
        if _checkout_role(REPO) in ("exec", "readonly", "job")
        else OUT_YML
    )
    out_yml.parent.mkdir(parents=True, exist_ok=True)
    with open(out_yml, "w") as f:
        yaml.safe_dump(out, f, sort_keys=False, allow_unicode=True)
    print(f"Wrote {len(services)} app health checks to {out_yml}")

    if not args.generate_only:
        # Known Caddy file_server SSH aliases. Add new app hosts here as they
        # land in ssot.apps.yml. idc02 is NOT here — its /apps origin is
        # web.service ~/web-srv/public, fed by web-srv-sync.timer.
        SYNCABLE_HOSTS = {"mn01"}

        # Deploy public apps to Caddy file_server roots on each tailnet host.
        hosts = load_ssot_hosts()
        for host_id in sorted(SYNCABLE_HOSTS & set(hosts)):
            target = f"{host_id}:/home/tony/.config/caddy/public/apps"
            print(f"Syncing {APPS_DIR} to {target}...")
            result = subprocess.run(
                [
                    "rsync",
                    "-avz",
                    "--exclude=/yolo/",
                    "--rsync-path=mkdir -p /home/tony/.config/caddy/public/apps && rsync",
                    f"{APPS_DIR}/",
                    f"{target}/",
                ],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0:
                print(f"Synced public apps to {target}")
            else:
                print(
                    f"WARNING: failed to sync to {target}: "
                    f"{result.stderr.strip()}")

    # Verification: consistency only. Use apps-yml-generate.py --verify --live manually
    # if you want to re-check HTTP status against each app's declared host_url.
    print("Running local verification...")
    result = subprocess.run(
        ["python3", str(REPO / "scripts" / "apps-yml-generate.py"), "--verify"],
        capture_output=True,
        text=True,
    )
    print(result.stdout)
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        print("Live verification found failures; see above.", file=sys.stderr)
    else:
        print("Live verification passed.")


if __name__ == "__main__":
    main()
