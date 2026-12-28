#!/usr/bin/env bash
# mirror-to-ha-www.sh — publish doc-archive pages to tony-ha www/documents/
# so casted /local/documents/<slug>/<page> URLs actually render on screens
# (the reported A-68 cast failed with a broken image because this tree did
# not exist). Runs on idc03 from ~/.local/share/doc-archive/ (deployed by
# deploy.sh); rsyncs over tailscale ssh to tony-dell.
#
# Incremental (OPS-3528, 2026-12-28): the stage is persistent and each page
# carries a manifest sha256 — unchanged pages are skipped instead of
# refetched from Google Drive every run. This is what lets the job survive
# on a host with a slow Drive path (con01 timed out at 60m once the catalog
# outgrew the budget); with skips, a typical hourly run only pulls deltas.
set -euo pipefail

ENV_FILE="${DOC_ARCHIVE_ENV:-$HOME/.config/secrets/doc-archive.env}"
PORT=$(grep -oP 'DOC_ARCHIVE_PORT=\K.*' "$ENV_FILE")
BIND=$(grep -oP 'DOC_ARCHIVE_BIND=\K.*' "$ENV_FILE")
KEY=$(grep -oP 'API_KEY=\K.*' "$ENV_FILE")
MDDB="${MDDB_BASE:-http://100.102.134.91:11027}"
# tony-dell-m2m = ssh alias → 100.68.142.13:8222 (socket-activated sshd, key
# auth only) — bypasses tailscale-ssh :22 check mode which gates automation on
# periodic browser re-auth. See ssot.learning.idc01-warp-tailscaled.2026-09-24.
TARGET_HOST="${HA_WWW_HOST:-tony-dell-m2m}"
TARGET_DIR="${HA_WWW_DIR:-.config/home-assistant/www/documents}"

# Persistent stage + sha256 state. Stage holds the actual files that get
# rsynced; state records which manifest sha256 each staged file satisfies.
STAGE="${DOC_MIRROR_STAGE:-$HOME/.local/share/doc-archive/mirror-stage}"
STATE="${DOC_MIRROR_STATE:-$HOME/.local/state/doc-mirror/sha256}"
mkdir -p "$STAGE" "$STATE"

# Bound every curl so an unavailable/hung MDDB or doc-archive cannot stall the
# hourly run forever (TimeoutStartSec in the unit is the outer backstop).
# Two budgets: search/manifest are small JSON (fail them fast and retry), but
# a page is a full-size PDF streamed from Google Drive — 2010-sup-catalog/page/1
# is 22MB and takes ~1 min even on idc03. A too-short page budget aborts the
# transfer, leaves the server busy with the half-finished request, and the
# following connects time out in a cascade (Nov 2026 curl exit 28). -S keeps
# the actual curl error in the journal instead of a bare exit code.
META_CURL=(curl -sfS --connect-timeout 10 --max-time 60 --retry 3 --retry-delay 2 --retry-connrefused)
PAGE_CURL=(curl -sfS --connect-timeout 15 --max-time 300 --retry 2 --retry-delay 2 --retry-connrefused)

slugs=$("${META_CURL[@]}" -X POST "$MDDB/v1/search" -H 'content-type: application/json' \
  -d '{"collection":"documents","query":"","limit":100}' \
  | python3 -c 'import json,sys
d=json.load(sys.stdin)
docs = d if isinstance(d, list) else d.get("docs", d.get("results", []))
print(" ".join(x["key"] for x in docs if x.get("key")))')

SKIPPED=0
FETCHED=0
FAILED=0

# page record: name <TAB> sha256 <TAB> bytes — one python call per manifest
# emits all pages so the shell loop never re-parses JSON per page.
for slug in $slugs; do
  # abort the whole run if a manifest fetch fails — a missing manifest means
  # we cannot know which pages should exist; continuing could GC live pages
  manifest=$("${META_CURL[@]}" -H "X-API-Key: $KEY" "http://$BIND:$PORT/v1/archive/$slug") || {
    echo "doc-mirror: manifest fetch failed for $slug — aborting" >&2
    exit 1
  }
  mkdir -p "$STAGE/$slug" "$STATE/$slug"
  # reject unsafe page names before they touch the filesystem
  mapfile -t pages < <(printf '%s' "$manifest" | python3 -c 'import json,sys
for p in json.load(sys.stdin)["manifest"]["pages"]:
    n = p.get("name") or ""
    if n and "/" not in n and ".." not in n:
        print("%s\t%s\t%s" % (n, p.get("sha256") or "", p.get("bytes") or 0))')

  # GC: drop staged/state files for this slug that the manifest no longer lists
  declare -A keep=()
  for rec in "${pages[@]}"; do keep["${rec%%$'\t'*}"]=1; done
  while IFS= read -r -d '' f; do
    b=$(basename "$f")
    [ -n "${keep[$b]:-}" ] || { rm -f "$f" "$STATE/$slug/$b.sha"; }
  done < <(find "$STAGE/$slug" -maxdepth 1 -type f -print0)
  while IFS= read -r -d '' f; do
    b=$(basename "$f" .sha)
    [ -n "${keep[$b]:-}" ] || rm -f "$f"
  done < <(find "$STATE/$slug" -maxdepth 1 -type f -name '*.sha' -print0)

  for ((i=0; i<${#pages[@]}; i++)); do
    IFS=$'\t' read -r name sha bytes <<< "${pages[$i]}"
    staged="$STAGE/$slug/$name"
    stated="$STATE/$slug/$name.sha"
    # skip when state says this staged file already satisfies the manifest
    # sha256 and the size still matches — stat is free, hashing is not
    if [ -n "$sha" ] && [ -f "$staged" ] && [ -f "$stated" ] \
       && [ "$(cat "$stated")" = "$sha" ] \
       && [ "$(stat -c %s "$staged")" = "$bytes" ]; then
      SKIPPED=$((SKIPPED+1))
      continue
    fi
    # download to .part then mv into place so a torn transfer never leaves a
    # file that looks complete to the next run's skip check
    if "${PAGE_CURL[@]}" -H "X-API-Key: $KEY" \
      -o "$staged.part" "http://$BIND:$PORT/v1/archive/$slug/page/$((i+1))"; then
      # integrity: manifest sha256 is authoritative — a mismatch means the
      # Drive object changed under us or the transfer corrupted
      if [ -n "$sha" ] && [ "$(sha256sum "$staged.part" | cut -d' ' -f1)" != "$sha" ]; then
        echo "doc-mirror: sha256 mismatch for $slug/$name — keeping previous mirror" >&2
        rm -f "$staged.part"
        FAILED=$((FAILED+1))
        continue
      fi
      mv "$staged.part" "$staged"
      [ -n "$sha" ] && printf '%s\n' "$sha" > "$stated"
      FETCHED=$((FETCHED+1))
    else
      rm -f "$staged.part"
      # keep any previously staged copy — it still satisfies the old mirror
      if [ -f "$staged" ] && [ -f "$stated" ]; then
        echo "doc-mirror: page fetch failed for $slug/$name — keeping staged copy" >&2
      else
        echo "doc-mirror: page fetch failed for $slug/$name — no staged copy" >&2
      fi
      FAILED=$((FAILED+1))
    fi
  done
done

# GC slugs that fell out of the MDDB documents collection entirely
while IFS= read -r -d '' d; do
  b=$(basename "$d")
  case " $slugs " in *" $b "*) ;; *) rm -rf "${d:?}" "${STATE:?}/${b:?}";; esac
done < <(find "$STAGE" -mindepth 1 -maxdepth 1 -type d -print0)

# never --delete an empty stage onto the target
if [ -z "$(find "$STAGE" -type f -print -quit)" ]; then
  echo "doc-mirror: stage is empty — refusing to rsync --delete" >&2
  exit 1
fi

if [ "$FAILED" -ne 0 ]; then
  echo "doc-mirror: $FAILED page fetches failed — mirror publishes staged state (previous copies kept)" >&2
fi

# --delete: retracted archives disappear from the mirror too. The dir is
# dedicated to this mirror.
rsync -a --delete --timeout=120 \
  -e 'ssh -o ConnectTimeout=10 -o BatchMode=yes' \
  "$STAGE/" "$TARGET_HOST:$TARGET_DIR/"
echo "doc-mirror: synced $(find "$STAGE" -type f | wc -l) pages across $(echo $slugs | wc -w) archives (fetched=$FETCHED skipped=$SKIPPED failed=$FAILED)"
