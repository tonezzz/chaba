#!/usr/bin/env python3
"""omni-video-extend — extend an mp4 via Gemini Omni 1.2 Flash Interactions API.

One-off job script for card ada-kk-dance-party-video-longer (approved path
omni-extend-720p, 2026-11-30). NOT the durable lane — OPS-1553 owns porting
this flow into ada-voice backend/tools.d/ada_render_video.py.

Flow (all REST, no SDK):
  1. Files API resumable upload of the source mp4 -> poll until ACTIVE.
  2. Turn 1: POST /v1beta/interactions {model, input:[video,text],
     response_format:{type:video, aspect_ratio, resolution, duration}}
     -> ~input+10s mp4 (base64 in steps[]) + interaction id.
  3. Turn 2: POST /v1beta/interactions {model, previous_interaction_id,
     input: text-only continuation prompt, response_format:{...duration}}
     -> ~input+20s mp4 total (30s hard cap).

Env:
  GEMINI_API_KEY / GOOGLE_API_KEY / OMNI_API_KEY — paid-tier key required
  OMNI_MODEL        — default gemini-omni-1.2-flash
  OMNI_API_BASE     — default https://generativelanguage.googleapis.com

Usage:
  omni-video-extend.py <src.mp4> <out_prefix> [--turns 2] [--secs 10]
      [--res 720p] [--prompt1 TEXT] [--prompt2 TEXT] [--state FILE]

Prints a JSON summary line per step; artifacts land next to out_prefix.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.parse
from pathlib import Path

import httpx

API_BASE = os.environ.get(
    "OMNI_API_BASE", "https://generativelanguage.googleapis.com").rstrip("/")
MODEL = os.environ.get("OMNI_MODEL", "gemini-omni-1.2-flash")


def api_key() -> str:
    return (os.environ.get("OMNI_API_KEY")
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY") or "")


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def upload_file(client: httpx.Client, path: Path, key: str) -> dict:
    """Files API resumable upload -> file resource dict (state ACTIVE)."""
    size = path.stat().st_size
    start = client.post(
        f"{API_BASE}/upload/v1beta/files?key={urllib.parse.quote(key)}",
        headers={
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(size),
            "X-Goog-Upload-Header-Content-Type": "video/mp4",
            "Content-Type": "application/json",
        },
        json={"file": {"display_name": path.name}},
        timeout=60,
    )
    start.raise_for_status()
    upload_url = start.headers.get("x-goog-upload-url")
    if not upload_url:
        raise RuntimeError(f"no upload URL in start response: {start.text[:300]}")
    log(f"upload started ({size} bytes) -> {upload_url[:80]}…")
    data = path.read_bytes()
    fin = client.post(
        upload_url,
        headers={
            "X-Goog-Upload-Command": "upload, finalize",
            "X-Goog-Upload-Offset": "0",
            "Content-Type": "video/mp4",
        },
        content=data,
        timeout=600,
    )
    fin.raise_for_status()
    fobj = fin.json()
    if isinstance(fobj, dict) and isinstance(fobj.get("file"), dict):
        fobj = fobj["file"]  # finalize wraps the File resource
    name = fobj.get("name") or ""
    log(f"uploaded file name={name} state={fobj.get('state')}")
    deadline = time.time() + 600
    while fobj.get("state") == "PROCESSING":
        if time.time() > deadline:
            raise RuntimeError("file stuck in PROCESSING >10min")
        time.sleep(8)
        g = client.get(
            f"{API_BASE}/v1beta/{name}?key={urllib.parse.quote(key)}",
            timeout=30)
        g.raise_for_status()
        fobj = g.json()
        if isinstance(fobj, dict) and isinstance(fobj.get("file"), dict):
            fobj = fobj["file"]
        log(f"file state={fobj.get('state')}")
    if fobj.get("state") != "ACTIVE":
        raise RuntimeError(f"file state={fobj.get('state')}: {fobj}")
    return fobj


def create_interaction(client: httpx.Client, key: str, body: dict,
                       timeout_s: float = 900.0) -> dict:
    """POST /v1beta/interactions — synchronous unary; returns the
    interaction object (steps[] carries the base64 video)."""
    r = client.post(
        f"{API_BASE}/v1beta/interactions?key={urllib.parse.quote(key)}",
        json=body, timeout=timeout_s)
    try:
        payload = r.json()
    except Exception:
        payload = {"raw": r.text[:2000]}
    if r.status_code >= 400:
        raise RuntimeError(
            f"interactions HTTP {r.status_code}: "
            f"{json.dumps(payload)[:800]}")
    return payload


def extract_video(interaction: dict) -> tuple[str, str, dict | None]:
    """-> (mime, base64 data, usage-ish dict). REST shape: steps[].
    content[] items with type=video carry data (base64 mp4)."""
    usage = None
    for key in ("usage", "usage_metadata", "billing", "cost"):
        if isinstance(interaction.get(key), dict):
            usage = interaction[key]
    for step in interaction.get("steps") or []:
        for item in step.get("content") or []:
            if item.get("type") == "video" and item.get("data"):
                return (item.get("mime_type") or "video/mp4",
                        item["data"], usage)
    # SDK-style convenience field (in case the API returns it)
    ov = interaction.get("output_video") or {}
    if ov.get("data"):
        return (ov.get("mime_type") or "video/mp4", ov["data"], usage)
    raise RuntimeError(
        f"no video in interaction {interaction.get('id')}: "
        f"{json.dumps(interaction)[:800]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out_prefix")
    ap.add_argument("--turns", type=int, default=2)
    ap.add_argument("--secs", default="10s",
                    help="extension seconds per turn (3s-10s)")
    ap.add_argument("--res", default="720p")
    ap.add_argument("--aspect", default="16:9")
    ap.add_argument("--prompt1", default=(
        "Extend this video: continue the wild party scene — KK keeps "
        "dancing energetically in front of the shop with bigger moves, "
        "flashing party lights and confetti in the air, upbeat music "
        "energy, same style and setting. No dialogue."))
    ap.add_argument("--prompt2", default=(
        "Extend this video: the dance party continues — KK dances another "
        "fun sequence with the same energy and style, party atmosphere "
        "keeps going. No dialogue."))
    ap.add_argument("--state", default="",
                    help="json state file: resumes turn2 from a saved "
                         "interaction id instead of re-running turn1")
    ap.add_argument("--turn1-only", action="store_true",
                    help="stop after turn 1 (upload + first extension)")
    args = ap.parse_args()

    key = api_key()
    if not key:
        print("no API key (OMNI_API_KEY/GEMINI_API_KEY/GOOGLE_API_KEY)",
              file=sys.stderr)
        return 2

    src = Path(args.src).expanduser()
    prefix = Path(args.out_prefix).expanduser()
    prefix.parent.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=120.0, follow_redirects=True) as client:
        # --- optional resume: state file carries turn-1 interaction id
        state_path = Path(args.state).expanduser() if args.state else None
        prev_id = None
        file_uri = None
        if state_path and state_path.exists():
            st = json.loads(state_path.read_text())
            prev_id = st.get("interaction_id")
            file_uri = st.get("file_uri")
            log(f"resuming from state: prev_id={prev_id} file={file_uri}")

        if prev_id is None:
            fobj = upload_file(client, src, key)
            file_uri = fobj.get("uri")
            if not file_uri:
                raise RuntimeError(f"file resource has no uri: {fobj}")
            log(f"file ACTIVE uri={file_uri}")

            body1 = {
                "model": MODEL,
                "input": [
                    {"type": "video", "uri": file_uri},
                    {"type": "text", "text": args.prompt1},
                ],
                "response_format": {
                    "type": "video",
                    "aspect_ratio": args.aspect,
                    "resolution": args.res,
                    "duration": args.secs,
                },
            }
            log(f"turn1: extend uploaded video +{args.secs} "
                f"({args.res}) — prompt: {args.prompt1[:80]}…")
            t0 = time.time()
            inter = create_interaction(client, key, body1)
            log(f"turn1 done in {time.time()-t0:.0f}s "
                f"id={inter.get('id')} status={inter.get('status')}")
            mime, b64, usage = extract_video(inter)
            out1 = prefix.with_name(prefix.name + "-t1.mp4")
            out1.write_bytes(base64.b64decode(b64))
            log(f"turn1 video -> {out1} ({out1.stat().st_size} bytes)")
            if usage:
                log(f"turn1 usage: {json.dumps(usage)[:400]}")
            prev_id = inter.get("id")
            if state_path:
                state_path.write_text(json.dumps({
                    "interaction_id": prev_id, "file_uri": file_uri,
                    "turn1_out": str(out1)}))
            if args.turn1_only or args.turns < 2:
                print(json.dumps({"ok": True, "turns": 1,
                                  "interaction_id": prev_id,
                                  "file": str(out1)}))
                return 0

        # --- turn 2: multi-turn extension via previous_interaction_id
        body2 = {
            "model": MODEL,
            "previous_interaction_id": prev_id,
            "input": args.prompt2,
            "response_format": {
                "type": "video",
                "resolution": args.res,
                "duration": args.secs,
            },
        }
        log(f"turn2: previous_interaction_id={prev_id} +{args.secs} — "
            f"prompt: {args.prompt2[:80]}…")
        t0 = time.time()
        inter2 = create_interaction(client, key, body2)
        log(f"turn2 done in {time.time()-t0:.0f}s "
            f"id={inter2.get('id')} status={inter2.get('status')}")
        mime2, b64_2, usage2 = extract_video(inter2)
        out2 = prefix.with_name(prefix.name + "-t2.mp4")
        out2.write_bytes(base64.b64decode(b64_2))
        log(f"turn2 video -> {out2} ({out2.stat().st_size} bytes)")
        if usage2:
            log(f"turn2 usage: {json.dumps(usage2)[:400]}")
        print(json.dumps({"ok": True, "turns": 2,
                          "interaction_id": inter2.get("id"),
                          "prev_interaction_id": prev_id,
                          "file": str(out2)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
