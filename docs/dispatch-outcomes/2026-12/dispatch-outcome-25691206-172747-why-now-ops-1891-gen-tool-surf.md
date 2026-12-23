# Dispatch outcome — nesttools-lane-identity-contract (2026-12-06)

## What changed

- **`docs/kb/lane-identity-contract.md`** (new) — the deliverable: one
  page, decision-ready. §1 identity classes for every `agent_lanes`
  vocab entry (ada-voice, ada-voice-guest, ada-dev, ada-ocb, devin,
  antigravity, devnest, future) plus devnest executor sub-lanes
  (kk_mac_local, nlm_batch, paid_frontier/free_lane, deterministic,
  local-gpu-packs, manual). §2 the ACTUAL door mechanism today, verified
  in `scripts/board/board-api.py`: `caller_identity()` =
  Tailscale-User-Login / `edge:<cf-email>` / `local` only; `from` and
  claim/finish `host` are self-asserted body fields; no actor
  header/envelope/signed token exists anywhere. §3 contract proposal:
  `actor:{lane,principal,tier,session,auth,asserted_at}` envelope with
  `auth ∈ transport|asserted|signed`, per-lane tier ceilings
  (antigravity can never assert owner — consumer Google account), and
  the unrecognized-voice fail-open caveat flagged as a decision, not
  assumed. §4 seven open questions listed, not guessed.
- **`docs/kb/agent-tool-federation.md`** — added pointer paragraph in
  "Policy enforcement stays at the service layer" so OPS-1891
  generators see the contract requirement.
- **`docs/ssot/jobs/mcp-tools/2026-12-06-lane-identity-contract.yml`**
  — job trail (findings + proposal summary + card links).

Commit `19d64dc3c67` on `dispatch/25691206-172747-why-now-ops-1891-gen-tool-surf`
(not pushed, per dispatch rules).

## Key findings (for reviewers)

- Started from SEC-1901 (`docs/reports/nesttools-write-door-audit-2026-12-06.md`
  §Identity contract, merged 9d560545) and verified every claim against
  live code — the audit's "two enforcement layers" framing held up.
- Voice lane nuance worth Tony's eye: **unrecognized voice keeps owner
  rights by design** (fail-open, confirmed in
  `jobs-ada-2026-10-10-speaker-id-owner-rebind` SSOT). If doors ever
  enforce tiers, `tier=unrecognized` must map to secondary — the doc
  marks this as open question #7 rather than deciding silently.
- `JOB_FROM_RE` (`^[a-z0-9][a-z0-9._-]{0,40}$`) makes the REMOTE_WRITE_PATHS
  `from` check nearly unrestricted — documented as actual mechanism.
- ada-dev lane is dead since 2026-11-27 (parity-bench finding) — recorded
  as same-code-surface-when-alive, not a separate identity.

## How to verify

```
cat docs/kb/lane-identity-contract.md
# cross-check door claims:
grep -n "def caller_identity\|ACTORS =\|JOB_FROM_RE" scripts/board/board-api.py
# card comms: nesttools-phase3-generators (OPS-1891) has the pointer
```

Board state: progress + final comms posted to
`nesttools-lane-identity-contract`; pointer comment posted to
`nesttools-phase3-generators` (OPS-1891).

lessons:
- board-api has NO actor-header mechanism — `from`/claim `host` are self-asserted body fields; any doc claiming per-lane door auth must be checked against `caller_identity()` + `actor()`/`job_actor()` first.
- ada-voice's real tier model is fail-open: unrecognized voice = owner rights (SPEAKER_STALE_S posture) — identity contracts must decide unrecognized→secondary explicitly or they launder the fail-open into signed claims.
- `backups/ada-memory/infrastructure-ssot.json` is the reachable copy of ada-pi SSOT (voice gates, speaker-id jobs) when the ada-voice checkout isn't in the worktree.
- devnest "lanes" (ssot.devnest-lanes.yml) are executor/model routing, not agent_lanes vocab — kk_mac_local/nlm_batch are artifact-only and need no signing key.
