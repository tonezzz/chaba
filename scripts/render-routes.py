#!/usr/bin/env python3
"""Render the edge route registry (ssot.routes.yml) -> apps/routes.json.

routes.json is the machine-readable contract app code consumes instead of
hardcoding hostnames (the idc01->idc03 card breakage, 2026-10-07). It is
served by the edge as /apps/routes.json and mirrored into HA www dirs as
/local/routes.json for dashboard cards — see `consumers:` in the SSOT.

Also validates: duplicate ids, prefix shadowing, upstream hygiene.
Usage: render-routes.py [--check] [--caddy[=<surface>]]
  --check           validate only, no write
  --caddy           emit every Caddy surface in CADDY_SURFACES
  --caddy=<surface> emit one surface (tony-dell-web, idc02-web-srv)
"""
import json
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
REGISTRY = REPO / "docs/ssot/infrastructure/ssot.routes.yml"
OUT = REPO / "stacks/web/public/apps/routes.json"
_TAILNET_RE = re.compile(r"^https?://[a-z0-9-]+\.taila0626a\.ts\.net")
_IP_RE = re.compile(r"^(https?://)?\d{1,3}(\.\d{1,3}){3}")


def _base(path: str) -> str:
    return path.rstrip("/*") or "/"


def build(registry: dict) -> dict:
    routes = {}
    for r in registry["routes"]:
        entry = {"kind": r["kind"], "path": _base(r["path"])}
        if r.get("owner"):
            entry["owner"] = r["owner"]
        ups = r.get("upstream")
        if isinstance(ups, list):
            ups = ups[0]
        if ups:
            if not ups.startswith(("http://", "https://")):
                ups = ("https://" if "ts.net" in ups else "http://") + ups
            host = ups.split("://", 1)[1].split("/")[0].split(":")[0]
            if host in ("127.0.0.1", "localhost", "host.containers.internal") \
                    or "." not in host:
                # loopback/docker-net upstream — consumers use same-origin path
                entry["local"] = True
            else:
                entry["http"] = ups.rstrip("/") + entry["path"].rstrip("/")
                if r.get("ws"):
                    ws_path = r["ws"] if isinstance(r["ws"], str) else "/ws"
                    entry["ws"] = ("wss://" if ups.startswith("https")
                                   else "ws://") \
                                  + ups.split("://", 1)[1].rstrip("/") \
                                  + entry["path"].rstrip("/") + ws_path
        if r.get("target"):
            entry["target"] = r["target"]
        routes[r["id"]] = entry
    return {
        "generated": datetime.now(timezone(timedelta(hours=7)))
        .strftime("%Y-%m-%d %H:%M +07"),
        "schema": registry["schema"],
        "edges": registry.get("edges", {}),
        "services": registry.get("services", {}),
        "routes": routes,
    }


def validate(registry: dict) -> list[str]:
    errs = []
    seen = set()
    paths = []
    for r in registry["routes"]:
        rid = r["id"]
        if rid in seen:
            errs.append(f"duplicate route id: {rid}")
        seen.add(rid)
        if r["kind"] not in ("proxy", "static", "alias"):
            errs.append(f"{rid}: bad kind {r['kind']}")
        if r["kind"] == "proxy" and not r.get("upstream"):
            errs.append(f"{rid}: proxy without upstream")
        ups = r.get("upstream")
        if isinstance(ups, list):
            ups = ups[0]
        if ups and _IP_RE.match(str(ups)) and "100." not in str(ups) \
                and "127." not in str(ups):
            errs.append(f"{rid}: upstream is a non-tailnet IP: {ups}")
        for p in ([r["path"]] if not r["path"].startswith("{")
                  else r["path"].strip("{}").split(",")):
            paths.append((p, rid))
    for i, (pa, ra) in enumerate(paths):
        for pb, rb in paths[i + 1:]:
            pa_, pb_ = _base(pa), _base(pb)
            if ra != rb and pa_ != "/" and pb_ != "/" and \
                    (pa_.startswith(pb_.rstrip("/") + "/")
                     or pb_.startswith(pa_.rstrip("/") + "/")):
                errs.append(f"shadow: {ra}({pa_}) vs {rb}({pb_}) — check order")
    return errs


# --- caddy emission (phase 2) --------------------------------------------
# The registry drives the whole Caddyfile. Preamble (global block, the
# :80 docs front, :8080 site head, :8081 dev block) is edge identity and
# stays as a literal template; every per-app route is emitted from the
# registry. Routes marked `custom: true` keep a hand-tuned block here.

CADDY_OUT = REPO / "stacks/web/Caddyfile.generated"
IDC02_WEBSRV_OUT = REPO / "ansible/files/idc02/web-srv/Caddyfile"

CADDY_PREAMBLE = """{
	admin localhost:2018
	auto_https off
}

# GENERATED FILE — do not edit by hand.
# Source: docs/ssot/infrastructure/ssot.routes.yml + scripts/render-routes.py

http://:80 {
	log {
		output file /data/access.log {
			roll_size 10mb
			roll_keep 5
		}
		format json
	}
	@root80 path /
	handle @root80 {
		reverse_proxy idc02.taila0626a.ts.net:8092 {
			header_up Host 127.0.0.1:8092
		}
	}
	reverse_proxy 127.0.0.1:8080 {
		header_up Host 127.0.0.1:8080
	}
}

http://127.0.0.1:8080 {
	bind 127.0.0.1
	root * /srv/public

	handle /health {
		respond "ok" 200
	}

	# Ensure PWA shell and catalog metadata are always revalidated
	@pwa_shell path_regexp (\\.(html|json|yml)|/)$
	header @pwa_shell Cache-Control "no-cache"

	# Never let the browser or any intermediary cache the service worker
	handle /apps/sw.js {
		root * /srv/public
		file_server
		header Cache-Control "no-cache, no-store, must-revalidate"
	}
"""

CADDY_POSTAMBLE = """
	# Pretty URLs: /cameras -> /cameras.json
	rewrite /cameras /cameras.json
	file_server
}

# chaba.h3 local dev root
:8081 {
	log {
		output file /data/access-8081.log {
			roll_size 5mb
			roll_keep 3
		}
		format json
	}
	root * /srv/public/chaba-h3
	file_server
}
"""

# idc02 web-srv shares the same loopback-bound :8080 site head as
# tony-dell-web (both sit behind a tailscale-serve/edge front that owns
# the tailnet IP) — the preamble is emitted verbatim for both surfaces.
# Derived from CADDY_PREAMBLE so :80/global/pwa/sw.js edits stay shared.
CADDY_IDC02_PREAMBLE = CADDY_PREAMBLE

# tony-omen web is the same route surface on a wildcard :8080 head: its
# container is bridge-networked and publishes 127.0.0.1:8080 ->
# container-IP:8080, so a container-loopback bind would be unreachable
# through the published port (and no tailscale-serve owns omen :8080).
# Derived from CADDY_PREAMBLE so :80/global/pwa/sw.js edits stay shared.
CADDY_OMEN_PREAMBLE = CADDY_PREAMBLE.replace(
    "\nhttp://127.0.0.1:8080 {\n\tbind 127.0.0.1\n",
    "\n:8080 {\n", 1)

# Edge-policy blocks emitted inside the app site for surfaces that list
# them in `extra` — deliberately NOT registry routes: a retired-app
# tombstone has no upstream/static root for check-routes.py to probe.
CADDY_YOLO_TOMBSTONE = """
	@retired_yolo path /apps/yolo /apps/yolo/*
	handle @retired_yolo {
		respond "Computer-vision YOLO has been retired." 410
	}
"""

# Caddyfile emission targets — keys match `edges:` names in
# ssot.routes.yml. A route is emitted on a surface when it has no
# `edges:` key or the surface is listed.
CADDY_SURFACES = {
    # emit target is the gitignored scratch file; the committed/deployed
    # copy is stacks/web/Caddyfile (tony-dell mount; tony-omen converges
    # the dedicated tony-omen-web surface below instead).
    "tony-dell-web": {
        "out": CADDY_OUT,
        "preamble": CADDY_PREAMBLE,
        "postamble": CADDY_POSTAMBLE,
        "extra": [CADDY_YOLO_TOMBSTONE],
    },
    # emit target IS the ansible payload — caddy-converge.yml
    # caddy_extra_targets copies it to ~/web-srv/caddy/Caddyfile.
    "idc02-web-srv": {
        "out": IDC02_WEBSRV_OUT,
        "preamble": CADDY_IDC02_PREAMBLE,
        "postamble": CADDY_POSTAMBLE,
        "extra": [CADDY_YOLO_TOMBSTONE],
    },
    # emit target IS the ansible payload — caddy-converge.yml copies it
    # to ~/chaba-bench/stacks/web/Caddyfile on the bridge-networked web
    # container (wildcard :8080 head — see CADDY_OMEN_PREAMBLE).
    "tony-omen-web": {
        "out": REPO / "ansible/files/tony-omen/web/Caddyfile",
        "preamble": CADDY_OMEN_PREAMBLE,
        "postamble": CADDY_POSTAMBLE,
        "extra": [CADDY_YOLO_TOMBSTONE],
    },
}

# Hand-tuned blocks for routes flagged `custom: true` — preserved verbatim
# from the manual Caddyfile (mixed sub-handles, multi-pattern routes).
CUSTOM_BLOCKS = {
    "yt-cache": """
	handle /apps/yt-cache {
		redir * /apps/yt-cache/ 308
	}
	handle_path /apps/yt-cache/* {
		root * /srv/media/yt-cache
		file_server browse
	}
""",
    "yt-corpus": """
	handle /apps/yt-corpus {
		redir * /apps/yt-corpus/ 308
	}
	handle_path /apps/yt-corpus/* {
		root * /srv/media/yt-corpus
		file_server browse
	}
""",
    "guac": """
	handle /apps/guac {
		redir * /apps/guac/ 308
	}
	# Guacamole webapp lives at the upstream /guacamole context. handle_path
	# strips /apps/guac, then rewrite re-prefixes /guacamole so all app
	# assets and the websocket-tunnel endpoint stay same-origin. Caddy
	# reverse_proxy upgrades the guacd websocket automatically.
	handle_path /apps/guac/* {
		rewrite * /guacamole{uri}
		reverse_proxy 127.0.0.1:8090
	}
""",
    "api-status-data": """
	handle /api {
		redir * /api/ 308
	}
	# /api/* catch-all loses sort to deeper /api/<svc> handles — exclude them
	# explicitly or /api/yomi/* and /api/ws/* get shadowed (OPS-0725 10-19 bug)
	@api_fallback {
		path /api/*
		not path /api/yomi /api/yomi/* /api/ws /api/ws/*
	}
	handle @api_fallback {
		# status-data-api migrated to idc02 2026-10-17 (OPS-0725 ph3)
		reverse_proxy idc02.taila0626a.ts.net:8000
	}
""",
    "gev-live": """
	handle /apps/gev-live {
		redir /apps/gev-live/ 308
	}
	handle_path /apps/gev-live/* {
		@ws path /ws
		handle @ws {
			reverse_proxy 100.123.163.11:8789
		}
		handle {
			root * /srv/public/apps/gev-live
			file_server
		}
	}
""",
    "gesture-live": """
	handle /apps/gesture-live {
		redir /apps/gesture-live/ 308
	}
	handle_path /apps/gesture-live/* {
		@ws path /ws
		handle @ws {
			reverse_proxy 100.123.163.11:8794
		}
		# /health (and any future plain-HTTP path) lives on the same
		# relay port — unlike gev-live there is no static side here.
		handle {
			reverse_proxy 100.123.163.11:8794
		}
	}
""",
    "gesture": """
	handle /apps/gesture {
		redir * /apps/gesture/ 308
	}
	handle_path /apps/gesture/* {
		root * /srv/public/apps/gesture
		rewrite /screen /screen.html
		file_server
	}
""",
    "trade-api": """
	handle /apps/trade/api/* {
		uri strip_prefix /apps/trade
		reverse_proxy 100.102.134.91:9002 {
			header_up Host localhost
			header_up X-Forwarded-Prefix /apps/trade
		}
	}

	handle /apps/trade/api/ws/* {
		uri strip_prefix /apps/trade
		reverse_proxy 100.102.134.91:9002 {
			header_up Host localhost
			header_up X-Forwarded-Prefix /apps/trade
			header_up Connection {>Connection}
			header_up Upgrade {>Upgrade}
		}
	}

	handle /api/ws/* {
		reverse_proxy 100.102.134.91:9002 {
			header_up Host localhost
			header_up Connection {>Connection}
			header_up Upgrade {>Upgrade}
		}
	}
""",
    "eye-mddb": """
	# MDDB write lane for /apps/eye — exposes ONLY /v1/add (bench rows
	# bench/edge-* and the eye/latest detections doc). Writes need a
	# tailnet identity; there is no read surface here (CMS scripts read
	# MDDB directly by tailnet IP).
	handle /apps/eye-mddb/v1/add {
		@anon_write_eye-mddb {
			not method GET HEAD
			not header Tailscale-User-Login *
		}
		respond @anon_write_eye-mddb "forbidden: eye-mddb writes need a tailnet identity" 403
		uri strip_prefix /apps/eye-mddb
		reverse_proxy 100.102.134.91:11023
	}
""",
    "trade": """
	handle_path /apps/trade/* {
		root * /srv/public/apps/trade
		file_server
		header Cache-Control "public, max-age=3600"
	}
""",
    "authelia-pilot": """
	# Authelia forward-auth pilot (card authelia-totp-sso-pilot, 2026-12-05):
	# password + TOTP required before the static pilot page is served.
	# Rollback = delete this block (instant revert, no other route touched).
	# Portal: https://tony-dell.taila0626a.ts.net:8446 (tailscale serve -> :9091)
	handle /apps/authelia-pilot {
		redir * /apps/authelia-pilot/ 308
	}
	# NOTE: `handle` (not handle_path) so {uri} keeps the full path for
	# X-Forwarded-Uri; header_up pins the edge-visible scheme/host because
	# the :80->:8080 hop rewrites Host and reports scheme http.
	handle /apps/authelia-pilot/* {
		forward_auth 127.0.0.1:9091 {
			uri /api/authz/forward-auth
			copy_headers Remote-User Remote-Groups Remote-Email Remote-Name
			header_up X-Forwarded-Proto "https"
			header_up X-Forwarded-Host "tony-dell.taila0626a.ts.net"
		}
		root * /srv/public
		file_server
	}
""",
    "docs": """
	@root path /
	handle @root {
		reverse_proxy idc02.taila0626a.ts.net:8092 {
			header_up Host 127.0.0.1:8092
		}
	}

	handle /new {
		redir /new/ 308
	}
	handle_path /new/* {
		reverse_proxy idc02.taila0626a.ts.net:8092 {
			header_up Host 127.0.0.1:8092
		}
	}

	handle /decisions {
		reverse_proxy idc02.taila0626a.ts.net:8092 {
			header_up Host 127.0.0.1:8092
		}
	}
	handle /decisions/* {
		reverse_proxy idc02.taila0626a.ts.net:8092 {
			header_up Host 127.0.0.1:8092
		}
	}
	handle /infrastructure {
		reverse_proxy idc02.taila0626a.ts.net:8092 {
			header_up Host 127.0.0.1:8092
		}
	}
	handle /infrastructure/* {
		reverse_proxy idc02.taila0626a.ts.net:8092 {
			header_up Host 127.0.0.1:8092
		}
	}
""",
}

HLS_BLOCK = """
		header Access-Control-Allow-Origin "*"
		header Access-Control-Allow-Headers "Origin, Range"
		header Access-Control-Expose-Headers "Content-Length, Content-Range"
		header Cache-Control "no-cache, no-store"
		@m3u8{r} path *.m3u8
		header @m3u8{r} Content-Type "application/vnd.apple.mpegurl"
		@ts{r} path *.ts
		header @ts{r} Content-Type "video/mp2t"
		@vtt{r} path *.vtt
		header @vtt{r} Content-Type "text/vtt"
"""

AUTH_WRITE_BLOCK = """		@anon_write_{r} {
			not method GET HEAD
			not header Tailscale-User-Login *
		}
		respond @anon_write_{r} "forbidden: {r} writes need a tailnet identity" 403
"""


def _emit_route(r: dict) -> str:
    rid, kind, path = r["id"], r["kind"], r["path"]
    if r.get("custom"):
        return CUSTOM_BLOCKS[rid]
    base = path.rstrip("/*")
    exact = not path.endswith("*")
    out = []
    if kind == "alias":
        tgt = r["target"]
        if "{uri}" in tgt:
            pre = tgt.replace("{uri}", "")
            out += [f"\thandle {base} {{", f"\t\tredir * {pre} 308", "\t}"]
            out += [f"\thandle_path {base}/* {{", f"\t\tredir * {tgt} 308", "\t}"]
        elif exact:
            out += [f"\thandle {base} {{", f"\t\tredir * {tgt} 308", "\t}"]
        else:
            out += [f"\thandle {base}* {{", f"\t\tredir * {tgt} 308", "\t}"]
        return "\n".join(out) + "\n"
    if kind == "static":
        if not exact:
            out += [f"\thandle {base} {{", f"\t\tredir * {base}/ 308", "\t}"]
            body = [f"	handle_path {base}/* {{"]
        else:
            body = [f"	handle {base} {{"]
        body.append(f"		root * /srv/public{base}")
        if r.get("hls"):
            body.append(HLS_BLOCK.replace("{r}", rid.replace("-", "_")).rstrip())
        for k, v in (r.get("headers") or {}).items():
            body.append(f'		header {k} "{v}"')
        body.append("		file_server")
        body.append("	}")
        out.append("\n".join(body))
        return "\n".join(out) + "\n"
    if kind == "proxy":
        strip = r.get("strip")
        use_handle_path = (not exact) and strip and strip.rstrip("/") == base
        if not exact:
            out += [f"\thandle {base} {{", f"\t\tredir * {base}/ 308", "\t}"]
        if use_handle_path:
            body = [f"	handle_path {base}/* {{"]
        elif exact and strip:
            body = [f"	handle_path {base} {{"]
        elif exact:
            body = [f"	handle {base} {{"]
        else:
            body = [f"	handle {base}/* {{"]
        if strip and not use_handle_path:
            body.append(f"		uri strip_prefix {strip}")
        if r.get("auth") == "tailnet-identity-write":
            body.append(AUTH_WRITE_BLOCK.replace("{r}", rid).rstrip())
        ups = r["upstream"]
        ups = ups if isinstance(ups, list) else [ups]
        inner = []
        if r.get("upstream_host"):
            inner.append(f"header_up Host {r['upstream_host']}")
        for header in r.get("header_drops") or []:
            inner.append(f"header_up -{header}")
        if r.get("lb"):
            inner += [f"lb_policy {r['lb']}", "lb_retries 2", "fail_duration 15s"]
        if inner:
            body.append("		reverse_proxy " + " ".join(ups) + " {")
            body += ["			" + i for i in inner]
            body.append("		}")
        else:
            body.append("		reverse_proxy " + " ".join(ups))
        body.append("	}")
        out.append("\n".join(body))
        return "\n".join(out) + "\n"
    return ""


def emit_caddy(registry: dict, surface: str = "tony-dell-web") -> str:
    s = CADDY_SURFACES[surface]
    parts = [s["preamble"]]
    for r in registry["routes"]:
        if r.get("edges") and surface not in r["edges"]:
            continue
        block = _emit_route(r)
        if block:
            parts.append(block)
    parts += s.get("extra", [])
    parts.append(s["postamble"])
    return "\n".join(parts)


def main():
    registry = yaml.safe_load(REGISTRY.read_text())
    errs = validate(registry)
    for e in errs:
        print(f"  warn: {e}", file=sys.stderr)
    if "--check" in sys.argv:
        print(f"{len(registry['routes'])} routes, "
              f"{len(errs)} warnings")
        return 0
    payload = build(registry)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(f"wrote {OUT} ({len(payload['routes'])} routes, "
          f"{len(errs)} warnings)")
    caddy = next((a for a in sys.argv
                  if a == "--caddy" or a.startswith("--caddy=")), None)
    if caddy:
        only = caddy.partition("=")[2] or None
        if only and only not in CADDY_SURFACES:
            print(f"unknown caddy surface {only!r}; known: "
                  f"{', '.join(CADDY_SURFACES)}", file=sys.stderr)
            return 2
        for name, s in CADDY_SURFACES.items():
            if only and name != only:
                continue
            s["out"].write_text(emit_caddy(registry, name))
            print(f"wrote {s['out']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
