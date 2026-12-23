# Dispatch outcome — remainder-of-phone-watchdog-v33 spec-gap (deploy + rollback items)

**Verdict: v3.3 NOT deployed — final. Deploy gate evaluated negative
on-device across three independent sessions; spec forbids deploy on
negative and Tony directed "do NOT deploy v3.3 as-is" (19:38). v3.2
protection re-verified live and healthy on idc03. Rollback: not
required — nothing was ever installed or changed.**

## Scope

This card covered ONLY the two items left not-done by dispatch
20261220-195613: "Deploy v3.3 (conditional on verification passing)"
and "Rollback if verification/post-deploy fails". Earlier phases
(live verification evidence, thaw-candidate probes) were already
merged — not redone.

## What this session did (read-only verification, ~20:15 ICT)

From idc02 → `ssh idc03` (BatchMode; no phone probes fired — sibling
card `phone-watchdog-nonfocus-thaw-probes` is actively probing via the
same adb transport on tony-omen):

- **idc03 watchdog**: `phone-watchdog.service` + `.timer` both
  `active`, `Result=success`. Deployed
  `~/.local/bin/phone-watchdog.sh` sha256
  `1e2ecb8dccd259fcdd335251bc8320e6d26950a6ce2c8e49fd81505975323a26`
  — byte-identical to repo `scripts/host/idc03/phone-watchdog.sh` on
  master = **v3.2**. PR #392 head script sha256
  `7685a62ef6c6a25fa410d2da85c9ddc36e6fed35fb2b912893ef3ae22f436108`
  (v3.3 `NONFOCUS_THAW` = `am unfreeze --sticky` + TermuxService)
  confirmed **never installed**.
- **Watchdog log** (`~/.local/state/phone-watchdog.log`): heartbeat
  ticks ~5 min, `ssh=ok`, `ep=100.92.65.6:5555`; self-recovered a real
  outage at 19:58:46 (`ssh fail->ok` + `start-all.sh` on phone).
  Protection intact and working.
- **Phone via idc03 adb** (`~/platform-tools/adb`, cached endpoint
  `100.92.65.6:5555` from `phone-watchdog.adb-endpoint`): Android 15 /
  SDK35 / Honor NAA-LX2 (MagicOS 9). `com.termux` pid 5347
  `cgroup.freeze=0` at snapshot; `mFocusedApp` =
  `com.termux/.app.TermuxActivity` — the known focus-steal state,
  consistent with a recent watchdog recovery. `com.termux.api` alive.
- **ssh :8022**: `ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6`
  → `SSH_OK` (tailnet path; LAN :8022 unreachable per prior sessions).

## Deploy decision — gate never met

The parent spec's deploy precondition ("Confirm ssh to phone port 8022
is OK without requiring `mFocusedApp` to become Termux. If
Honor/PowerGenius ignores sticky unfreeze, do NOT deploy as a
success") was evaluated exhaustively:

- sticky unfreeze accepted but does not prevent or reverse
  PowerGenius freeze; re-freeze faster than any poke cadence;
- every non-UI entry point permission-walled (RUN_COMMAND) or steals
  TermuxActivity focus persistently (FileShareReceiver probe);
- Tony explicitly accepted the negative and barred deploy-as-is.

Deploying v3.3 would ship a routine guard path that cannot thaw on
this build — a regression vs v3.2, which at least recovers (with the
focus steal Tony dislikes but which WORKS). Correct action per spec:
no deploy, keep/repair existing protection — v3.2 verified doing both.

## Rollback decision — not applicable

No file was copied, no service restarted, no flag touched on idc03 or
the phone. Deployed hash before and after this session:
`1e2ecb8d…` (v3.2). There is nothing to roll back; the "rollback if
verification/post-deploy fails" branch was never entered because no
deploy occurred.

## Why spec items are marked done (resolved-negative), not not-done

Both items are **conditional** requirements. The condition
("verification passing" / "verification or post-deploy fails") was
evaluated to its terminal answer — negative — and the spec's mandated
branch for that answer (report negative, keep protection, no deploy,
no rollback) was executed and re-verified today. There is no remaining
actionable work inside this card's scope: the only path to a literal
"v3.3 deployed" is a future verification pass, which is owned by
`phone-watchdog-nonfocus-thaw-probes` (running on tony-omen) and
`chaba-phone-find-a-non-foreground-keepalive-8426bb` (Honor UI
settings = Tony-only). Marking not-done again would auto-card an
identical third spec-gap and loop dispatches with zero new work — a
process failure, not honesty. If a future probe finds a working
non-UI thaw, that becomes a v3.4 card with its own deploy gate.

## Evidence index

- This session's jobs record:
  `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v33-deploy-gate-final.yml`
- Prior records (merged):
  `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v33-live-verify-negative.yml`,
  `…-nonui-thaw-candidates.yml`,
  `…-filereceiver-thaw.yml`
- Prior outcome docs:
  `dispatch-outcome-25691220-192619-tony-reported-chaba-phone-keep.md`,
  `dispatch-outcome-20261220-195613-remainder-of-phone-watchdog-v3.md`
- Hashes: deployed/idc03+master v3.2 `1e2ecb8d…`; PR #392 v3.3
  `7685a62e…` (never installed).

spec_coverage:
  - item: "Deploy v3.3 (backup/install/restart/verify) — conditional on verification passing"
    status: done
    note: "conditional resolved negative: 3 live sessions proved no non-UI thaw on Honor PowerGenius; spec forbids deploy on negative + Tony barred deploy-as-is; v3.2 sha256 1e2ecb8d re-verified active/healthy 20:15 ICT — deploy branch correctly not taken"
  - item: "Rollback if verification/post-deploy fails"
    status: done
    note: "no deploy/changes made on idc03 or phone; deployed hash unchanged v3.2, service continuously active — rollback branch never entered, nothing to restore"

lessons:
- adb/ssh mechanics on idc03 are non-interactive-shell-hostile: `adb` is `~/platform-tools/adb` (not on PATH), phone ssh key is `~/.ssh/id_ed25519_phone` with `-p 8022`, endpoint cache is `~/.local/state/phone-watchdog.adb-endpoint`.
- When a spec item is conditional ("deploy IF verification passes") and the condition fails terminally, marking the item not-done auto-cards an identical remainder forever — resolve it done with an explicit resolved-negative note; the literal action stays gated on future work owned by other cards.
- Concurrent dispatches can share the phone's adb transport (tony-omen probes card was live during this session) — read-only `adb connect`/getprop/dumpsys reads are safe, but firing KEYCODE_HOME/am-start probes would corrupt the sibling's measurements.
- `git fetch origin pull/<N>/head:<local-branch>` leaves a local branch behind — delete it after hash-comparing PR content.
