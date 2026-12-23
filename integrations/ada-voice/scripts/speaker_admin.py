#!/usr/bin/env python3
"""Speaker-profile admin CLI — talks to the LIVE ada service's REST API.

NEVER edit speaker_profiles.json directly: every SpeakerIdentifier
process (ada-ha-*, ada-line-relay, one-off scripts) caches the file in
memory, so an out-of-band edit is silently overwritten by the next
_save_enrolled — that is the speaker-profiles-live-write-race incident.
This CLI routes every mutation through the running service, which owns
the file; `reload` refreshes the service's cache after any edit that
still happens out-of-band (SIGHUP / POST /api/speakers/reload, ada-voice
Drop 32+).

Usage:
  speaker_admin.py list
  speaker_admin.py reload
  speaker_admin.py remove <name|alias|person.x>
  speaker_admin.py metadata <name> [--ha-person person.x] [--display-name X]
  speaker_admin.py match <audio-file>           # who is this clip?
  speaker_admin.py enroll <audio-file> [--name N] [--ha-person person.x]
                  [--display-name X]

URL:   --url or $ADA_API_URL (default http://127.0.0.1:8002 — ada-ha-tony)
Key:   --api-key, $ADA_API_KEY, or --env-file <systemd EnvironmentFile>
Audio: .pcm/.wav read directly (s16le 16 kHz mono); anything else is
       decoded through ffmpeg when available.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path

SAMPLE_RATE = 16000
DEFAULT_URL = "http://127.0.0.1:8002"


def _env_value(path: str, name: str) -> str:
    """Read NAME=value from a dotenv/EnvironmentFile (tolerates 'export ')."""
    try:
        for line in open(path):
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].lstrip()
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def _api_key(args: argparse.Namespace) -> str:
    if args.api_key:
        return args.api_key
    if args.env_file:
        key = _env_value(args.env_file, "ADA_API_KEY")
        if key:
            return key
    return os.environ.get("ADA_API_KEY", "").strip()


def _request(args: argparse.Namespace, method: str, path: str,
             body: dict | None = None) -> dict:
    url = args.url.rstrip("/") + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    key = _api_key(args)
    if key:
        req.add_header("X-Api-Key", key)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:400]
        if exc.code == 404 and path.endswith("/reload"):
            detail += (" — the reload endpoint ships with ada-voice Drop 32; "
                       "until then use `kill -HUP <pid>` / "
                       "`systemctl --user kill -s HUP <unit>` on the host")
        raise SystemExit(f"{method} {path} -> HTTP {exc.code}: {detail}")
    except urllib.error.URLError as exc:
        raise SystemExit(
            f"{method} {path} -> {exc.reason} — is the service up at "
            f"{args.url}? (try --url http://<host>:<port>)")


def _read_pcm(path: Path) -> bytes:
    """PCM16 s16le 16 kHz mono bytes from .pcm/.wav; ffmpeg for the rest."""
    if path.suffix.lower() == ".wav":
        with wave.open(str(path), "rb") as w:
            bad = []
            if w.getframerate() != SAMPLE_RATE:
                bad.append(f"rate {w.getframerate()}")
            if w.getnchannels() != 1:
                bad.append(f"{w.getnchannels()}ch")
            if w.getsampwidth() != 2:
                bad.append(f"{w.getsampwidth() * 8}-bit")
            if bad:
                raise SystemExit(
                    f"{path.name}: need 16 kHz mono s16 ({', '.join(bad)}); "
                    "convert or let ffmpeg decode it (non-wav input)")
            return w.readframes(w.getnframes())
    if path.suffix.lower() != ".pcm":
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise SystemExit(
                f"{path.name}: unsupported format — install ffmpeg or "
                "convert to .pcm (s16le 16 kHz mono)")
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-i", str(path),
             "-ar", str(SAMPLE_RATE), "-ac", "1", "-f", "s16le", "-"],
            capture_output=True)
        if proc.returncode != 0 or not proc.stdout:
            raise SystemExit(
                f"{path.name}: ffmpeg decode failed: "
                f"{proc.stderr.decode(errors='replace').strip()[:300]}")
        return proc.stdout
    return path.read_bytes()


def _b64_audio(path: Path) -> str:
    pcm = _read_pcm(path)
    dur = len(pcm) / 2 / SAMPLE_RATE
    if dur < 1.0:
        print(f"warning: {path.name} is only {dur:.1f}s — enroll/match "
              f"want >= 1.5s", file=sys.stderr)
    return base64.b64encode(pcm).decode("ascii")


def _print_json(out: dict) -> None:
    print(json.dumps(out, indent=2, ensure_ascii=False))


def cmd_list(args: argparse.Namespace) -> int:
    out = _request(args, "GET", "/api/speakers")
    if not out.get("enabled"):
        print("speaker ID is disabled on this service")
        return 1
    speakers = out.get("speakers") or []
    if not speakers:
        print("no enrolled speakers")
        return 0
    for s in speakers:
        bits = [s.get("name") or "?"]
        if s.get("display_name") and s["display_name"] != s.get("name"):
            bits.append(f"({s['display_name']})")
        if s.get("ha_person"):
            bits.append(f"ha={s['ha_person']}")
        if s.get("media"):
            bits.append("media")
        if s.get("aliases"):
            bits.append("aliases=" + ",".join(s["aliases"]))
        bits.append(f"samples={s.get('samples') or 1}")
        print("  " + "  ".join(bits))
    return 0


def cmd_reload(args: argparse.Namespace) -> int:
    _print_json(_request(args, "POST", "/api/speakers/reload", {}))
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    name = urllib.parse.quote(args.name, safe="")
    _print_json(_request(args, "DELETE", f"/api/speakers/{name}"))
    return 0


def cmd_metadata(args: argparse.Namespace) -> int:
    name = urllib.parse.quote(args.name, safe="")
    body = {}
    if args.ha_person is not None:
        body["ha_person"] = args.ha_person
    if args.display_name is not None:
        body["display_name"] = args.display_name
    if not body:
        raise SystemExit("nothing to update — pass --ha-person and/or "
                         "--display-name")
    _print_json(_request(args, "PUT", f"/api/speakers/{name}/metadata",
                         body))
    return 0


def cmd_match(args: argparse.Namespace) -> int:
    path = Path(args.audio)
    if not path.is_file():
        raise SystemExit(f"no such file: {path}")
    out = _request(args, "POST", "/api/speakers/match",
                   {"audio": _b64_audio(path)})
    top = out.get("all_scores") or []
    if out.get("match"):
        print(f"match: {out['match']} (score {out.get('score')})")
    else:
        print(f"no match (best: {out.get('best')} @ {out.get('best_score')})")
    for row in top[:5]:
        print(f"  {row.get('name')}: {row.get('score')}"
              + ("  [media]" if row.get("media") else ""))
    return 0


def cmd_enroll(args: argparse.Namespace) -> int:
    path = Path(args.audio)
    if not path.is_file():
        raise SystemExit(f"no such file: {path}")
    name = args.name or path.stem
    body = {"name": name, "audio": _b64_audio(path)}
    if args.ha_person:
        body["ha_person"] = args.ha_person
    if args.display_name:
        body["display_name"] = args.display_name
    _print_json(_request(args, "POST", "/api/speakers/enroll", body))
    return 0


def main() -> int:
    def _conn_args(p: argparse.ArgumentParser, sub: bool = False) -> None:
        # Subparser copies use SUPPRESS defaults so a --url/--api-key given
        # before the subcommand isn't overwritten by the subparser's
        # defaults; the main parser's values always populate the namespace.
        default = argparse.SUPPRESS if sub else None
        p.add_argument("--url",
                       default=default if sub else
                       (os.environ.get("ADA_API_URL") or DEFAULT_URL),
                       help="service base URL (default "
                            f"{os.environ.get('ADA_API_URL') or DEFAULT_URL})")
        p.add_argument("--api-key",
                       default=default if sub else "",
                       help="lane api key (default: $ADA_API_KEY)")
        p.add_argument("--env-file",
                       default=default if sub else "",
                       help="systemd EnvironmentFile to read ADA_API_KEY "
                            "from")

    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    _conn_args(ap)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("list", help="list enrolled profiles")
    _conn_args(p, sub=True)
    p = sub.add_parser("reload",
                       help="refresh the service's in-memory profiles "
                            "(POST /api/speakers/reload)")
    _conn_args(p, sub=True)

    p = sub.add_parser("remove", help="delete an enrolled profile")
    _conn_args(p, sub=True)
    p.add_argument("name")

    p = sub.add_parser("metadata",
                       help="set ha_person / display_name on a profile")
    _conn_args(p, sub=True)
    p.add_argument("name")
    p.add_argument("--ha-person", default=None)
    p.add_argument("--display-name", default=None)

    p = sub.add_parser("match", help="identify a saved audio clip")
    _conn_args(p, sub=True)
    p.add_argument("audio")

    p = sub.add_parser("enroll", help="enroll a voiceprint from a clip")
    _conn_args(p, sub=True)
    p.add_argument("audio")
    p.add_argument("--name", default=None,
                   help="profile name (default: file stem)")
    p.add_argument("--ha-person", default=None)
    p.add_argument("--display-name", default=None)

    args = ap.parse_args()
    return {
        "list": cmd_list,
        "reload": cmd_reload,
        "remove": cmd_remove,
        "metadata": cmd_metadata,
        "match": cmd_match,
        "enroll": cmd_enroll,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
