# Dispatch outcome — wiki-kb-namespace-registration

## Result: DONE (code committed on dispatch branch; live namespace registered; merge pending close-out)

### Spec deviation (important)
The card spec said `NS_KB=3008 + NS_KB_TALK=3009`, but those ids are already
`NS_HOME`/`NS_HOME_TALK` — added by the SEC-1035 block on 2026-12-05 and
verified live in `siteinfo` before editing (3008=Home, 3009=Home talk,
3010–3013=Ops/Draft). MediaWiki namespace ids are permanent once content
exists, so I used the first free pair **3014/3015** and documented the
deviation in the template comment, docs-map, job trail, and card comms.

### What changed (2 commits on `dispatch/20261219-100320-three-parts-1-ansible-playbook`)
1. `ansible/playbooks/templates/LocalSettings.h3-hardening.php.j2` — KB
   namespace block after the Education/Reports lockdowns: `define()`s,
   `$wgExtraNamespaces`, `$wgNamespacesWithSubpages`,
   `$wgNonincludableNamespaces`, and `$wgNamespacePermissionLockdown`
   read+edit = `[inhouse, sysop]` (exact Infrastructure arrays).
2. `scripts/board/board-api.py` — `WIKI_PAGE_PREFIXES += "KB:"`.
3. `docs/ssot/infrastructure/ssot.docs-map.yml` — KB: (3014) entry; stale
   "namespace changes not agent-automatable" note replaced with the
   wiki-webroot converge recipe.
4. `docs/ssot/jobs/infrastructure/2026-12-19-wiki-kb-namespace.yml` —
   job trail (decision, verification, rollback).

### Governed apply (ran on tony-dell via ssh, controller-local play)
- Staged a scratch copy of the playbook tree at `~/wiki-webroot-dispatch`
  (mn01 lacks `~/.config/secrets/wiki-h3-gizmo.env`; tony-dell has it).
- `--check --diff -e wiki_action=converge`: drift limited to the KB block;
  `.htaccess` in sync.
- `-e wiki_action=converge -e wiki_apply=true -e card_id=wiki-kb-namespace-registration`:
  pushed, post-push byte-verify rc=0, api.php consumer check 200.
- Scratch dir removed afterwards; remote backup of the previous
  LocalSettings.h3-hardening.php auto-fetched to
  `~/.local/state/chaba/wiki-webroot/backups/` on tony-dell.

### Live verification
- `api.php?action=query&meta=siteinfo&siprop=namespaces` → `3014=KB`,
  `3015=KB talk`. ✔
- `/wiki/page` write+readback: the live board-api on idc03 still runs the
  pre-merge code, so I exercised the merged `do_wiki_page` directly on
  tony-dell (same env creds, same code path incl. the siteinfo namespace
  gate): `KB:Index` written, revid 2174, readback size 237 — kept as the
  namespace stub per done-when. After merge-sweep lands the branch,
  idc03's kanban-commit pull detects the board-api.py change and
  `try-restart`s `chaba-board-api.service` automatically, so the HTTP
  door accepts `KB:` without further action.

### How to verify
- `curl 'https://wiki.h3.gizmo-thailand.com/api.php?action=query&meta=siteinfo&siprop=namespaces&format=json' | grep -o '"canonical":"KB[^"]*"'`
- After merge + idc03 sync: `POST /wiki/page {"title":"KB:Index","wikitext":"...","from":"devin"}` on board-api.
- Rollback: push newest backup from `~/.local/state/chaba/wiki-webroot/backups/` via `wiki_action=push`, remove `"KB:"` from `WIKI_PAGE_PREFIXES`.

lessons:
- Card specs can carry stale namespace ids — always `siprop=namespaces` siteinfo BEFORE picking ids; 3008/3009 were taken by Home since 2026-12-05.
- wiki-webroot converge is controller-local (hosts: localhost): run it on tony-dell/idc02 where `~/.config/secrets/wiki-h3-gizmo.env` exists; a scratch rsync of ansible/ + scripts/{wiki,ops,board,lib} is enough — no need to touch the exec checkout.
- `do_wiki_page` can be exercised standalone on a controller (`importlib` load of board-api.py + scripts/board + scripts/lib on sys.path) to verify door logic before the service redeploys — needs only the wiki env file.
- board-api service picks up merged code automatically: kanban-commit.sh try-restarts chaba-board-api when board-api.py changes in its pull.
