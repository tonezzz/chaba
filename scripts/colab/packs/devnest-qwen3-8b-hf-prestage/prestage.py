#!/usr/bin/env python3
"""Fetch a pinned public Qwen3 snapshot for later offline Colab inference."""
from __future__ import annotations

import argparse
import hashlib
import json
import tarfile
from pathlib import Path

import zstandard
from huggingface_hub import snapshot_download

REPO_ID = "Qwen/Qwen3-8B"
REVISION = "b968826d9c46dd6066d109eabc6255188de91218"
ALLOW_PATTERNS = [
    "config.json",
    "generation_config.json",
    "model.safetensors.index.json",
    "model-*.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
    "merges.txt",
    "vocab.json",
    "LICENSE",
]
REQUIRED = [
    "config.json",
    "generation_config.json",
    "model.safetensors.index.json",
    "model-00001-of-00005.safetensors",
    "model-00002-of-00005.safetensors",
    "model-00003-of-00005.safetensors",
    "model-00004-of-00005.safetensors",
    "model-00005-of-00005.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
    "merges.txt",
    "vocab.json",
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def progress_path(out_dir: Path) -> Path:
    """progress.json lives at the PACK root (packs/<name>/progress.json),
    not under out/ — that is the path runtime_registry.pack_progress and
    the lease reader look at. out_dir is $PACK_DIR/out."""
    return out_dir.parent / "progress.json"


def write_progress(out_dir: Path, phase: str, done: int, total: int,
                   unit: str = "prestage") -> None:
    """Checkpoint contract (docs/kb/colab-mcp-jobs.md): packs/<name>/
    progress.json, atomic tmp+os.replace. $PACK_DIR is Drive-mounted so
    the record survives VM preemption; the queue runner surfaces it via
    queue/lease and packs-index fail events."""
    import os, time
    p = progress_path(out_dir)
    payload = {"unit": unit, "phase": phase, "done": done, "total": total,
               "ts": time.time()}
    tmp = p.with_name(".progress.json.tmp")
    tmp.write_text(json.dumps(payload, sort_keys=True) + "\n",
                   encoding="utf-8")
    tmp.replace(p)


def stage(out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    model_dir = out_dir / "model"
    archive = out_dir / "qwen3-8b-hf-cache.tar.zst"
    manifest_path = out_dir / "model-manifest.json"

    # resume fast-path: archive+manifest already on Drive from a prior
    # attempt — verify non-empty and exit instead of re-downloading 15GB.
    if archive.is_file() and archive.stat().st_size > 0 \
            and manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        write_progress(out_dir, "done", len(REQUIRED), len(REQUIRED))
        return manifest

    write_progress(out_dir, "download", 0, len(REQUIRED))
    snapshot_download(
        repo_id=REPO_ID,
        revision=REVISION,
        local_dir=str(model_dir),
        allow_patterns=ALLOW_PATTERNS,
    )
    files = {}
    for i, name in enumerate(REQUIRED):
        path = model_dir / name
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"required model file missing: {name}")
        files[name] = {
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        write_progress(out_dir, "verify", i + 1, len(REQUIRED))

    manifest = {
        "schema": 1,
        "repo_id": REPO_ID,
        "revision": REVISION,
        "license": "apache-2.0",
        "quantization": "runtime bitsandbytes NF4 4-bit on Colab",
        "files": files,
        "total_bytes": sum(item["bytes"] for item in files.values()),
    }
    archive = out_dir / "qwen3-8b-hf-cache.tar.zst"
    temporary = archive.with_suffix(archive.suffix + ".incomplete")
    write_progress(out_dir, "archive", 0, len(REQUIRED))
    compressor = zstandard.ZstdCompressor(level=3)
    with temporary.open("wb") as raw:
        with compressor.stream_writer(raw, closefd=False) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|") as tar:
                for i, name in enumerate(REQUIRED):
                    tar.add(str((model_dir / name).resolve()),
                            arcname=name, recursive=False)
                    write_progress(out_dir, "archive", i + 1, len(REQUIRED))
    if not temporary.is_file() or temporary.stat().st_size == 0:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("model archive is empty")
    temporary.replace(archive)
    (out_dir / "model-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    write_progress(out_dir, "done", len(REQUIRED), len(REQUIRED))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    manifest = stage(args.out)
    print(json.dumps({
        "status": "staged",
        "repo_id": REPO_ID,
        "revision": REVISION,
        "files": len(manifest["files"]),
        "bytes": manifest["total_bytes"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
