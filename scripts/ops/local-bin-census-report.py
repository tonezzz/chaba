#!/usr/bin/env python3
"""local-bin-census-report.py — controller-side classification for the
fleet ~/.local/bin census (card local-bin-census-inventory-local-bin-fle-68ebd7).

Reads per-host collector output from <dir>/raw/<host>.json (written by
ansible/playbooks/local-bin-census.yml, or staged by hand via ssh) plus
the expected host list in <dir>/raw/_hosts.txt, then:

  1. classifies every entry's managed_by:
       ansible-files   basename exists under ansible/files/<host>/
       playbook-ref    name appears in the ansible/ tree (playbooks,
                       roles, templates, vars, inventory — deploy
                       manifests like runner-tooling playbooks count)
       repo-sync       sha256 identical to a same-named file in the repo
                       (the host's synced chaba checkout), or a symlink
                       whose target lives under a CascadeProjects path
       tool-installed  symlink into a tool dir (~/.local/share,
                       ~/.local/node, /opt, /usr), a #! shebang pointing
                       at a tool/venv/system path, a known tool binary
                       name, or a >1 MiB file with no shebang (ELF)
       host-local      none of the above — the OPS-1788 straggler class
  2. computes referenced_by from repo SSOT: ExecStart paths in
     systemd/generated/<host>/ rendered units, exec strings in
     ssot.jobs.yml jobs for the host, and ~/.local/bin paths inside the
     host's ssot.services.yml section. Collector-side live unit_refs are
     carried through separately (live_unit_refs) — the playbook/guard
     intersects them with the declared-unit set.
  3. writes <dir>/latest.json, <dir>/<host>-<date>.json,
     <dir>/digest-<date>.md and appends one line to <dir>/stats.jsonl.
  4. with --board, upserts the ada-cms-pages report `local-bin-census`
     via board-api /report.

stdlib + PyYAML (same dependency as converge-check.py / audit-hosts.py).
Run on the ansible controller after raw host docs are gathered.

Usage:
  local-bin-census-report.py [--dir reports/local-bin] [--repo .]
                             [--board]
                             [--board-api https://idc03.taila0626a.ts.net:10000]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

# inventory host -> ssot.jobs.yml config.repo key / systemd/generated dir
JOBS_KEY = {
    "tony-dell": "tony_dell",
    "tony-omen": "tony_omen",
    "tony-macbook": "macbook",
}
# inventory host -> ansible/files/<dir> payload dir
FILES_DIR = {
    "tony-dell": "tony-dell",
    "tony-omen": "tony-omen",
    "tony-macbook": "tony-macbook",
    "idc02": "idc02",
    "idc03": "idc03",
    "mn01": "mn01",
    "con01": "con01",
}
# inventory host -> ssot.audit.hosts.yml hosts: key
AUDIT_KEY = {
    "tony-dell": "tony-dell",
    "tony-omen": "tony-omen",
    "tony-macbook": "macbook",
    "idc02": "idc02",
    "idc03": "idc03",
    "mn01": "mn01",
    "con01": "con01",
}
# ssot.services.yml top-level host sections use the inventory name
# (dashes); hosts without a section simply get no services refs.
SERVICES_HOSTS = {"tony-dell", "tony-omen", "mn01", "tony-macbook"}

REPO_SKIP_DIRS = {".git", "node_modules", "reports", "backups", "data",
                  "__pycache__", ".venv", "venv", ".mypy_cache",
                  ".pytest_cache", "dist", "build"}
ANSIBLE_SKIP_DIRS = {".git", "__pycache__", "files"}

# Well-known tool binaries that legitimately live in ~/.local/bin without
# a repo copy (uv tools, pipx, distro binaries dropped by hand).
KNOWN_TOOLS = {
    "py-spy", "rclone", "restic", "uv", "uvx", "devin", "ollama",
    "node", "npm", "npx", "corepack", "deno", "eget", "barrierc",
    "crush", "agy", "lnav", "opencode", "esphome", "esptool",
    "esptool.py", "vncdo", "vncdo-replay", "vncdotool", "vnclog",
    "hf", "pytest", "py.test", "black", "blackd", "isympy", "f2py",
    "numpy-config", "kernels", "httpx2", "idna", "proton",
    "proton-viewer", "hermes", "hermes-acp", "hermes-agent",
    "agent-cost-bench", "doesitcache", "dotenv", "pip", "pip3",
    "pipx", "poetry", "pdm", "pnpm", "yarn", "bun", "cargo", "rustc",
    "go", "gcc", "g++", "clang", "java", "mvn", "gradle", "dotnet",
    "kubectl", "helm", "docker", "podman", "buildah", "skopeo", "ctr",
    "nerdctl", "terraform", "vault", "consul", "nomad", "jq", "yq",
    "rg", "fd", "bat", "eza", "exa", "zoxide", "fzf", "tmux", "screen",
    "htop", "btop", "ncdu", "tree", "wget", "curl", "rsync",
    "syncthing", "ssh", "scp", "sftp", "ffmpeg", "ffprobe", "convert",
    "magick", "pandoc", "mkdocs", "hugo", "python", "python3",
}
KNOWN_TOOL_GLOBS = ("ansible", "ansible-*")

# Symlink targets and shebang interpreter paths that mean "installed by a
# tool", not hand-placed. /usr/ and /bin/ are deliberately NOT here for
# shebangs — '#!/usr/bin/env python3' is the normal script idiom; only a
# shebang that names a tool/venv/home path directly counts.
TOOL_PATH_RE = re.compile(
    r"(/\.local/|/\.cargo/|/\.bun/|/\.deno/|/\.nvm/|/\.pyenv/|/opt/|"
    r"/snap/|/home/)")
LINK_TOOL_PATH_RE = re.compile(
    r"(/\.local/|/\.cargo/|/\.bun/|/\.deno/|/\.nvm/|/\.pyenv/|/opt/|"
    r"/snap/|/usr/|/bin/)")
REPO_PATH_RE = re.compile(r"/CascadeProjects/")
LOCAL_BIN_RE = re.compile(
    r"/\.local/bin/([A-Za-z0-9._~+-]+)(?![\w.~+-])")


def sha256_file(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def is_tool_name(name: str) -> bool:
    if name in KNOWN_TOOLS:
        return True
    return any(name.startswith(g[:-1]) if g.endswith("*") else name == g
               for g in KNOWN_TOOL_GLOBS)


def is_tool_installed(entry: dict) -> bool:
    """Evidence-based tool check: link/shebang into tool dirs, known
    binary name, or a large shebang-less blob (ELF/binary)."""
    name = entry["name"]
    if entry["type"] == "link":
        tgt = entry.get("link_target") or ""
        return bool(LINK_TOOL_PATH_RE.search(tgt))
    if is_tool_name(name):
        return True
    sb = entry.get("shebang") or ""
    # '#!/usr/bin/env X' resolves X via PATH — not tool evidence.
    # A direct interpreter path into a tool/venv/home dir is.
    if sb:
        body = sb[2:].strip()
        interp = body.split()[0] if body.split() else ""
        if interp != "/usr/bin/env" and TOOL_PATH_RE.search(body):
            return True
        if re.search(r"(venv|\.local|site-packages)", body):
            return True
    # Big files with no shebang are binaries, not hand scripts.
    if not sb and (entry.get("size") or 0) > (1 << 20):
        return True
    return False


class RepoContext:
    """Repo-side indexes built once per report run."""

    def __init__(self, repo: Path):
        self.repo = repo
        self._ansible_files: dict[str, set[str]] | None = None
        self._ansible_text: dict[str, str] | None = None
        self._repo_names: dict[str, list[str]] | None = None
        self._repo_hash: dict[str, str] = {}
        self._jobs = None
        self._services = None
        self._audit = None
        self._generated: dict[str, list[str]] = {}

    # --- ansible/files/<host>/ basename index -------------------------
    def ansible_files(self, host: str) -> set[str]:
        if self._ansible_files is None:
            self._ansible_files = {}
            base = self.repo / "ansible" / "files"
            if base.is_dir():
                for d in base.iterdir():
                    if not d.is_dir():
                        continue
                    names = set()
                    for p in d.rglob("*"):
                        if p.is_file():
                            names.add(p.name)
                    self._ansible_files[d.name] = names
        return self._ansible_files.get(FILES_DIR.get(host, host), set())

    # --- ansible/ tree text for playbook-ref ---------------------------
    def ansible_text_blob(self) -> str:
        if self._ansible_text is None:
            parts = []
            base = self.repo / "ansible"
            if base.is_dir():
                for dirpath, dirnames, filenames in os.walk(base):
                    dirnames[:] = [d for d in dirnames
                                   if d not in ANSIBLE_SKIP_DIRS]
                    for fn in filenames:
                        p = Path(dirpath) / fn
                        try:
                            if p.stat().st_size > (512 << 10):
                                continue
                            parts.append(p.read_text(
                                errors="replace"))
                        except OSError:
                            continue
            self._ansible_text = "\n".join(parts)
        return self._ansible_text

    def playbook_ref(self, name: str) -> str | None:
        """Return a short evidence pointer when the name appears in the
        ansible tree, else None. Boundary-matched so 'devin' doesn't
        match inside 'devin-dispatch'."""
        text = self.ansible_text_blob()
        if not text:
            return None
        rx = re.compile(r"(?<![\w.~+-])" + re.escape(name)
                        + r"(?![\w.~+-])")
        m = rx.search(text)
        return "ansible/" if m else None

    # --- repo basename -> paths index ----------------------------------
    def repo_paths(self, name: str) -> list[str]:
        if self._repo_names is None:
            self._repo_names = {}
            for dirpath, dirnames, filenames in os.walk(self.repo):
                dirnames[:] = [d for d in dirnames
                               if d not in REPO_SKIP_DIRS]
                for fn in filenames:
                    self._repo_names.setdefault(fn, []).append(
                        str(Path(dirpath, fn)
                            .relative_to(self.repo)))
        return self._repo_names.get(name, [])

    def repo_hash(self, rel: str) -> str | None:
        if rel not in self._repo_hash:
            self._repo_hash[rel] = sha256_file(self.repo / rel)
        return self._repo_hash[rel]

    # --- SSOT loaders ---------------------------------------------------
    def jobs_manifest(self):
        if self._jobs is None and yaml is not None:
            p = self.repo / "docs/ssot/infrastructure/ssot.jobs.yml"
            try:
                self._jobs = yaml.safe_load(p.read_text()) or {}
            except Exception:
                self._jobs = {}
        return self._jobs or {}

    def services_doc(self):
        if self._services is None and yaml is not None:
            p = self.repo / "docs/ssot/infrastructure/ssot.services.yml"
            try:
                self._services = yaml.safe_load(p.read_text()) or {}
            except Exception:
                self._services = {}
        return self._services or {}

    def audit_doc(self):
        if self._audit is None and yaml is not None:
            p = (self.repo / "docs/ssot/infrastructure"
                 / "ssot.audit.hosts.yml")
            try:
                self._audit = yaml.safe_load(p.read_text()) or {}
            except Exception:
                self._audit = {}
        return self._audit or {}

    def declared_units(self, host: str) -> set[str]:
        """Unit basenames declared for this host: rendered job units +
        ssot.audit.hosts.yml expected_services names."""
        if host not in self._generated:
            units = set()
            gdir = self.repo / "systemd" / "generated" / JOBS_KEY.get(
                host, host)
            if gdir.is_dir():
                for p in gdir.iterdir():
                    if p.suffix in (".service", ".timer", ".path",
                                    ".socket"):
                        units.add(p.name)
            # ssot.audit.hosts.yml keys are dashed, except the macbook
            # workstation which is keyed 'macbook'.
            audit_key = AUDIT_KEY.get(host, host)
            hssot = (self.audit_doc().get("hosts") or {}).get(
                audit_key) or {}
            for e in hssot.get("expected_services") or []:
                if isinstance(e, dict) and e.get("name"):
                    units.add(str(e["name"]))
            self._generated[host] = units
        return self._generated[host]


def jobs_host_key(host: str) -> str:
    return JOBS_KEY.get(host, host)


def referenced_by(ctx: RepoContext, host: str, name: str) -> list[str]:
    """SSOT evidence that a declared unit/job/service uses this script."""
    refs = []
    jkey = jobs_host_key(host)
    for job in ctx.jobs_manifest().get("jobs") or []:
        if job.get("host") != jkey:
            continue
        execs = job.get("exec")
        if isinstance(execs, str):
            execs = [execs]
        for ex in execs or []:
            if not isinstance(ex, str):
                continue
            if LOCAL_BIN_RE.search(ex) and name in ex:
                # confirm the exec actually names THIS script, not a
                # longer name sharing a prefix
                for m in LOCAL_BIN_RE.finditer(ex):
                    if m.group(1) == name:
                        refs.append(f"ssot.jobs:{job.get('id')}")
                        break
                else:
                    continue
                break
    # rendered units' ExecStart
    gdir = ctx.repo / "systemd" / "generated" / jkey
    if gdir.is_dir():
        for p in sorted(gdir.iterdir()):
            if p.suffix not in (".service", ".timer"):
                continue
            try:
                text = p.read_text(errors="replace")
            except OSError:
                continue
            for line in text.splitlines():
                if "ExecStart" not in line:
                    continue
                for m in LOCAL_BIN_RE.finditer(line):
                    if m.group(1) == name:
                        refs.append(f"generated:{p.name}")
                        break
    # ssot.services host section
    if host in SERVICES_HOSTS:
        sec = (ctx.services_doc().get(host) or {})
        try:
            text = yaml.safe_dump(sec, default_flow_style=False) \
                if yaml is not None else json.dumps(sec)
        except Exception:
            text = ""
        for m in LOCAL_BIN_RE.finditer(text):
            if m.group(1) == name:
                refs.append("ssot.services")
                break
    # de-dup preserving order
    seen = set()
    out = []
    for r in refs:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def classify(ctx: RepoContext, host: str, entry: dict) -> dict:
    name = entry["name"]
    managed = "host-local"
    detail = None

    if name in ctx.ansible_files(host):
        managed = "ansible-files"
    elif ctx.playbook_ref(name):
        managed = "playbook-ref"
        detail = ctx.playbook_ref(name)
    elif entry["type"] == "link":
        tgt = entry.get("link_target") or ""
        if LINK_TOOL_PATH_RE.search(tgt):
            managed = "tool-installed"
        elif REPO_PATH_RE.search(tgt):
            managed = "repo-sync"
            detail = tgt
    elif entry["type"] == "file":
        # repo-sync: identical content under the same basename
        if entry.get("sha256"):
            for rel in ctx.repo_paths(name):
                if ctx.repo_hash(rel) == entry["sha256"]:
                    managed = "repo-sync"
                    detail = rel
                    break
        if managed == "host-local" and is_tool_installed(entry):
            managed = "tool-installed"

    refs = referenced_by(ctx, host, name)
    # live unit evidence from the collector (declared-ness intersected
    # downstream by the guard / phase-2 decision)
    live = entry.pop("_live_refs", None)

    out = {
        "name": name,
        "type": entry["type"],
        "size": entry.get("size"),
        "mtime": entry.get("mtime"),
        "mode": entry.get("mode"),
        "sha256": entry.get("sha256"),
        "link_target": entry.get("link_target"),
        "managed_by": managed,
        "referenced_by": refs,
    }
    if detail:
        out["managed_detail"] = detail
    if live:
        out["live_unit_refs"] = live
    return out


def classify_host(ctx: RepoContext, raw_path: Path, host: str) -> dict:
    try:
        raw = json.loads(raw_path.read_text())
    except Exception as e:
        return {"host": host, "error": f"bad raw json: {e}"}
    if raw.get("error"):
        return {"host": host, "error": raw["error"]}
    # live unit_refs -> per-entry live_unit_refs
    unit_refs = raw.get("unit_refs") or {}
    declared = ctx.declared_units(host)
    entries = []
    for e in raw.get("entries") or []:
        live = unit_refs.get(e["name"])
        if live:
            e["_live_refs"] = [
                {"unit": Path(p).name,
                 "declared": Path(p).name in declared}
                for p in live]
        entries.append(classify(ctx, host, e))
    return {
        "host": host,
        "at": raw.get("at"),
        "bin_dir": raw.get("bin_dir"),
        "elapsed_s": raw.get("elapsed_s"),
        "counts": _counts(entries),
        "entries": entries,
    }


def _counts(entries: list[dict]) -> dict:
    c = {}
    for e in entries:
        c[e["managed_by"]] = c.get(e["managed_by"], 0) + 1
    c["referenced"] = sum(1 for e in entries if e["referenced_by"])
    c["host_local_referenced"] = sum(
        1 for e in entries
        if e["managed_by"] == "host-local" and e["referenced_by"])
    return c


def digest_md(doc: dict, date: str) -> str:
    lines = [
        f"# local-bin census digest — {date}",
        "",
        "| host | entries | ansible-files | playbook-ref | repo-sync "
        "| tool-installed | host-local | referenced | hl-referenced |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for h in doc.get("host_order") or []:
        hd = doc["hosts"].get(h) or {}
        if hd.get("unreachable") or hd.get("error"):
            lines.append(f"| {h} | — | — | — | — | — | — | — | — |")
            continue
        c = hd.get("counts") or {}
        lines.append(
            f"| {h} | {len(hd.get('entries') or [])} "
            f"| {c.get('ansible-files', 0)} | {c.get('playbook-ref', 0)} "
            f"| {c.get('repo-sync', 0)} | {c.get('tool-installed', 0)} "
            f"| {c.get('host-local', 0)} | {c.get('referenced', 0)} "
            f"| {c.get('host_local_referenced', 0)} |")
    lines += ["", "## host-local entries referenced by declared units",
              "(phase-2 codify candidates)", ""]
    any_row = False
    for h in doc.get("host_order") or []:
        hd = doc["hosts"].get(h) or {}
        for e in hd.get("entries") or []:
            if e.get("managed_by") == "host-local" and \
                    e.get("referenced_by") and \
                    e.get("type") in ("file", "link"):
                any_row = True
                lines.append(
                    f"- `{h}` **{e['name']}** — "
                    f"{', '.join(e['referenced_by'][:4])}")
    if not any_row:
        lines.append("- none")
    lines += ["", "## orphans (host-local, unreferenced — report only)",
              ""]
    n = 0
    for h in doc.get("host_order") or []:
        hd = doc["hosts"].get(h) or {}
        for e in hd.get("entries") or []:
            if e.get("managed_by") == "host-local" and \
                    e.get("type") in ("file", "link") and \
                    not e.get("referenced_by") and not any(
                        r.get("declared")
                        for r in e.get("live_unit_refs") or []):
                n += 1
                if n <= 200:
                    lines.append(f"- `{h}` {e['name']}")
    if n == 0:
        lines.append("- none")
    elif n > 200:
        lines.append(f"- … {n - 200} more (see latest.json)")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0])
    ap.add_argument("--dir", default="reports/local-bin")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--board", action="store_true")
    ap.add_argument("--board-api",
                    default="https://idc03.taila0626a.ts.net:10000")
    ap.add_argument("--slug", default="local-bin-census")
    args = ap.parse_args()

    out = Path(args.dir)
    raw_dir = out / "raw"
    repo = Path(args.repo).resolve()
    ctx = RepoContext(repo)

    hosts = []
    hp = raw_dir / "_hosts.txt"
    if hp.exists():
        hosts = [l.strip() for l in hp.read_text().splitlines()
                 if l.strip()]
    if not hosts:
        hosts = sorted(p.stem for p in raw_dir.glob("*.json"))

    date = datetime.now().strftime("%Y-%m-%d")
    docs = {}
    for h in hosts:
        rp = raw_dir / f"{h}.json"
        if not rp.exists():
            docs[h] = {"host": h, "unreachable": True}
            continue
        docs[h] = classify_host(ctx, rp, h)

    doc = {
        "generated_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
        "run_date": date,
        "host_order": hosts,
        "hosts": docs,
    }

    out.mkdir(parents=True, exist_ok=True)
    (out / "latest.json").write_text(json.dumps(doc, indent=1) + "\n")
    for h in hosts:
        hd = docs[h]
        if hd.get("unreachable") or hd.get("error"):
            payload = hd
        else:
            payload = {k: v for k, v in hd.items()}
        (out / f"{h}-{date}.json").write_text(
            json.dumps(payload, indent=1) + "\n")
    dg = digest_md(doc, date)
    (out / f"digest-{date}.md").write_text(dg)
    with open(out / "stats.jsonl", "a") as f:
        f.write(json.dumps({
            "at": doc["generated_at"], "date": date,
            "hosts": {h: (docs[h].get("counts") or {})
                      for h in hosts}}) + "\n")

    if args.board:
        body = json.dumps({
            "mode": "create",
            "slug": args.slug,
            "title": f"local-bin census digest {date}",
            "content_md": dg,
        }).encode()
        req = urllib.request.Request(
            f"{args.board_api.rstrip('/')}/report", data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                print(f"board /report -> {r.status}")
        except Exception as e:
            print(f"board /report failed: {e}", file=sys.stderr)
            return 1

    for h in hosts:
        hd = docs[h]
        if hd.get("unreachable") or hd.get("error"):
            print(f"{h}: unreachable/error={hd.get('error', 'unreachable')}")
        else:
            print(f"{h}: {hd['counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
