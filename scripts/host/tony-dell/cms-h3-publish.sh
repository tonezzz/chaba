#!/usr/bin/env bash
set -uo pipefail
REPO=/home/tony/CascadeProjects/chaba-h3-tony-dell
cd "$REPO" && git pull --ff-only origin chaba.h3 || true
CMS_SITE_ROOT=$REPO/public /usr/bin/python3 /home/tony/CascadeProjects/chaba/scripts/ada/cms-publish-site.py --all
/usr/bin/python3 /home/tony/CascadeProjects/chaba/scripts/host/tony-dell/cms-h3-index.py
git add -A public/
if git diff --cached --quiet; then echo "no change"; exit 0; fi
git commit -m "auto: publish public CMS pages to chaba.h3" -m "Generated with Devin"
# Retry-safe push: another writer (idc03/other host) pushes chaba.h3 on a
# timer; a bare push races it. fetch->rebase->push, 5 tries (2026-10-25).
for i in 1 2 3 4 5; do
  if git push origin chaba.h3 2>/dev/null; then exit 0; fi
  sleep 3
  git fetch -q origin || true
  git rebase origin/chaba.h3 2>/dev/null || git pull --rebase -q origin chaba.h3 2>/dev/null || true
done
echo "cms-h3-publish: push failed after 5 retries" >&2
exit 1
