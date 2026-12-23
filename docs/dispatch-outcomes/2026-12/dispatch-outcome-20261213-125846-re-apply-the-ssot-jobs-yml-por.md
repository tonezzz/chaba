# Dispatch outcome — ops2274-jobs-dedup-reapply

## What was done

Re-applied the `docs/ssot/infrastructure/ssot.jobs.yml` portion of commit
`96ee4e6a3e5` (OPS-2274 news-pipeline dedup) onto current master. The dedup
had been silently resurrected by merge `28ca8a43d2a` — the very merge that
pulled the OPS-2274 dispatch branch into master kept master's stale hunks
for the deleted regions while correctly landing master's new jobs.

Method: 3-way file merge (`git merge-file`) with
base=`96ee4e6a3e5^:ssot.jobs.yml`, theirs=`96ee4e6a3e5:ssot.jobs.yml`,
ours=current master — NOT a cherry-pick, so master's new entries
(market-news-refresh, portfolio-cash-harvest, kasset-nav-harvest,
ansible-disk-remediate + -dell, portfolio-morning-digest) were preserved.
Exactly one conflict (tail-of-file: master's appended jobs vs the
relocated idc03 mail block) — resolved keep-both.

## Changes (commit e2b63f385dd on dispatch/20261213-125846-...)

- `docs/ssot/infrastructure/ssot.jobs.yml`: removed the 17 resurrected
  host entries — tony_dell {news-flood, wp-news-fetch, wp-news-situation,
  wp-lane-timeline, line-chat-timeline, kraut-rain-watch, chaba-nag,
  chaba-report-watch, chaba-repeat-asks-sync, gmail-mail-watch,
  hotmail-mail-watch, gmail-mail-archive, hotmail-mail-archive,
  mail-finance-digest} and tony_omen {focus-dispatcher-overnight,
  ada-tg-webhook-watch, devin-dispatch-tg-watch}. All 17 ids now exist
  exactly once with `host: idc03` and carry the 'Canonical idc03
  (OPS-2274 dedup)' note lines; wp-lane-timeline idc03 is
  `on_calendar: '*:0/15'` (matches the already-installed timer).
  489 -> 472 jobs; zero duplicate (id,host) pairs.
- `systemd/generated/`: re-rendered via `scripts/render-jobs.py` (all
  hosts); deleted the 4 resurrected tony_omen unit files
  (ada-tg-webhook-watch, devin-dispatch-tg-watch .service/.timer — the
  renderer never deletes). Render also produced previously-missing
  tony_dell/portfolio-cash-harvest.{service,timer} and refreshed stale
  con01/jev-bench.service + tony_omen/ada-pi-orch-bench.service
  (MDDB-URL drift the resurrected manifest had masked).
- `docs/ssot/generated/jobs.{idc03,tony_dell}.yml`: re-rendered via
  `scripts/render-jobs-catalog.py` — picked up the new master jobs the
  stale catalogs lacked.
- `docs/ssot/jobs/ops/2026-12-13-ops2274-news-jobs-dedup-trade-retire.yml`:
  added `reapply:` section documenting the merge-resurrection and the
  3-way re-apply procedure.

## Verification

- `render-jobs.py --check`: OK, 472 jobs / 8 hosts.
- All 17 deduped ids: exactly one entry each, host=idc03 (script-verified).
- `jobs-render-drift.py` full host-probe run, before vs after:
  - baseline (pre-change HEAD): 45 FAIL / 72 WARN / 1 OK
  - after: 6 FAIL / 38 WARN / 1 OK — **zero new fails**; the 6 survivors
    are all pre-existing `dispatch-wt-clean.{service,timer}` description
    drift on idc03/mn01/tony_omen (unrelated to this card; live units
    intentionally untouched per spec).
  - Repo-side drift (manifest vs committed generated artifacts): went
    from 38 FAILs to 0.
- Live units: NO changes made — tony_dell/tony_omen/idc03 installed units
  were already converged; nothing re-installed anywhere.

## How to verify after merge

```
python3 - <<'EOF'
import yaml
d = yaml.safe_load(open('docs/ssot/infrastructure/ssot.jobs.yml'))
ids = ['news-flood','wp-news-fetch','wp-news-situation','wp-lane-timeline',
       'line-chat-timeline','kraut-rain-watch','chaba-nag','chaba-report-watch',
       'chaba-repeat-asks-sync','gmail-mail-watch','hotmail-mail-watch',
       'gmail-mail-archive','hotmail-mail-archive','mail-finance-digest',
       'focus-dispatcher-overnight','ada-tg-webhook-watch','devin-dispatch-tg-watch']
for i in ids:
    hosts = [j['host'] for j in d['jobs'] if j['id']==i]
    assert hosts == ['idc03'], (i, hosts)
print('all 17 ids idc03-only')
EOF
python3 scripts/render-jobs.py --check
python3 scripts/ops/jobs-render-drift.py --repo-only   # expect 0 FAIL
```

lessons:
- ssot.jobs.yml dedups get silently resurrected by the SAME merge that
  lands them — merge 28ca8a43d2a re-added all 17 deleted host entries
  while keeping master's new jobs. After any merge touching the file,
  re-run an id|host uniqueness check; the generated-artifact drift gate
  is the only tripwire.
- `git merge-file` with base=pre-commit, theirs=dedup-commit,
  ours=master is the safe re-apply pattern for manifest edits lost in
  merges — preserves intervening additions; expect tail-of-file
  conflicts where both sides appended (resolve keep-both).
- render-jobs.py never deletes stale units — after manifest removals,
  diff each host's systemd/generated/<host>/ file set vs render_host()
  output and git-rm the orphans by hand (4 resurrected tony_omen files
  this time).
- The resurrected manifest was masking OTHER drift: portfolio-cash-harvest
  units were never rendered and jev-bench/ada-pi-orch-bench had stale
  MDDB URLs — a full re-render fixed them for free.
