# Dispatch outcome — phone-watchdog-v39-bootstrap-stamp-path-patch

## Result: no-op — fix already landed upstream

The task asked to apply the stamp-path sed to PR #392 branch
`devin/1797766704-phone-watchdog-nonfocus-unfreeze` before merge. Verification
showed the fix is already committed on that branch:

- PR head moved from `744c5133` (card creation) to `fb3a3e6f0b728109c57103b9e3c2b5d12816f8b7`
  (`refs/pull/392/head`), commit `fb3a3e6f0b7` "phone-watchdog: fix widget thaw
  stamp path" authored 2026-12-21 10:42 UTC by Devin AI.
- `git show fb3a3e6:scripts/host/idc03/phone-watchdog-widget-token-bootstrap.sh`
  confirms all 3 occurrences repointed:
  - line 23: outer `STAMP=/sdcard/Android/media/com.termux/watchdog-thaw.stamp`
  - lines 79–80 (task heredoc): `STAMP=/sdcard/Android/media/...` +
    `mkdir -p /sdcard/Android/media/com.termux`
  - line 134 (helper heredoc): `STAMP=/sdcard/Android/media/...`
- Zero remaining `Android/data` references in the file; the commit also adds an
  explanatory comment about Honor/Android 15 `Android/data` being unwritable to
  the Termux uid, plus doc/job-evidence updates
  (`docs/kb/android-honor-freezer-recovery.md`,
  `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-v39-widget-thaw.yml`).
- This matches the proven-live fix described in the card (deployed staging copy
  on idc03 used `Android/media`; `bootstrap --test` RC=0 there).

Zero commits produced in this worktree — the branch already contains the
deliverable, so there was nothing to apply. Posted `no-op:` comms to the card.

## How to verify

```
git fetch origin devin/1797766704-phone-watchdog-nonfocus-unfreeze
git show fb3a3e6f0b728109c57103b9e3c2b5d12816f8b7:scripts/host/idc03/phone-watchdog-widget-token-bootstrap.sh | grep -n 'Android/'
```

Expect 3 `Android/media/com.termux` stamp lines and no `Android/data` hits.

spec_coverage:
  - item: "Apply the same sed to the PR #392 branch (3 stamp-path occurrences -> Android/media) before merge"
    status: done
    note: "Already satisfied upstream — commit fb3a3e6f0b7 on the PR branch contains exactly this change; verified by git show. No new commit needed."

lessons:
  - "Card specs citing a PR head sha go stale fast — always re-fetch the branch and check for a newer head commit before re-applying; here fb3a3e6 had already landed the exact fix."
  - "A 'before merge' patch card can be a no-op if the PR author/another dispatch already pushed the fix; verify branch head, not the sha quoted in the card."
