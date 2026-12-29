# Dispatch outcome — remainder of ada-grounding-gap-degraded-web-search-invented-gold-price

Dispatch: 20261222-211004-remainder-of-ada-grounding-gap (idc02)
Card: `ada-grounding-gap-degraded-web-search-invented-gold-price-sp`
Parent: `ada-grounding-gap-degraded-web-search-invented-gold-price` (ADA-2912)

## What was delivered

The single uncovered spec item: **"consider making degraded web_search
return ok:false-style unavailable"** — implemented as the chosen design,
inside the already-staged ada-voice Drop 31 (which earlier dispatches
built under `integrations/ada-voice/`). The drop is now **six patches +
two full-file test drops**, all verified against ada-voice
`origin/main` @ `01c543a`.

### Contract change (backend/tool_runner/web.py)

- Auto provider (gemini primary → duckduckgo fallback) with the primary
  failed/quota-exhausted: returns **`ok:false`** envelope
  (`error: "live search unavailable — grounded search failed; live
  numbers could not be retrieved. Tell the user the live figure could
  not be retrieved and offer to retry."`) carrying
  `degraded:true`, `fallback_error`, `provider_used:"duckduckgo"`,
  `quota_exhausted`, and the ddg payload **quarantined** under
  `degraded_result` (its own grounding/speech_rule preserved inside).
- Degraded results return early — **never written to the search cache**.
- Explicit `provider="duckduckgo"` keeps the old shape: `ok:true` +
  `grounding:"unverified_fallback"` + `speech_rule` (the model asked for
  the unverified lane on purpose).

### Supporting changes

- `backend/tool_runner/common.py` — `_storm_error_class` returns None
  for dicts carrying `degraded_result` (exempts the by-design ok:false
  envelope from storm-breaker accounting; keyed on `degraded_result`,
  NOT the generic `degraded` flag, because `ada_memory_search` timeout
  results carry `degraded:true` and must keep counting as errors).
- `backend/tool_guide.yml` — documents both lanes and the
  no-invented-figures rule.
- `backend/realtime_provider.py` — `_run_deep_research` treats an
  ok:false web_search round as a failed round; tool schema description
  + figure-guard comments updated.
- `tests/test_web_search.py` (patch) — quota-fallback tests updated to
  the ok:false contract.
- `tests/test_ungrounded_figures.py` (full-file drop, 31 tests) +
  `tests/scenarios/web_search_degraded.yaml` (full-file drop) —
  fixtures updated; new `test_withheld_degraded_payload_cannot_ground`,
  `StormExemptionTests` (3 tests), web contract tests for both lanes.
- `tests/ada/test_figure_grounding_drop.py` (chaba guard) — PATCHES list
  extended to six; index references fixed; docstring covers the storm
  exemption.
- `integrations/ada-voice/README.md` Drop 31 section + job doc
  `docs/ssot/jobs/voice/2026-12-22-ada-grounding-figure-guard.yml`
  updated for six patches, new install step, revised verify notes.

## Verification

- All six patches `git apply` clean vs pristine ada-voice `origin/main`
  @ `01c543a` (re-verified by full materialization in
  `.dispatch-scratch/ada-voice-verify` + pytest run there).
- Patched tree: `pytest tests/test_ungrounded_figures.py
  tests/test_web_search.py` **45/45**; `pytest tests/test_scenarios.py`
  **34/34**; `pytest tests/test_provider_events.py` **64/64**; `pytest
  tests/test_tool_runner.py tests/test_ops_events.py
  tests/test_tool_runner_channel_context.py tests/test_tool_budget.py`
  **329/329**; `scripts/tool-lint.py` clean (68 pre-existing warnings).
- Chaba side: `pytest tests/ada/test_figure_grounding_drop.py` **13/13**
  (includes live apply-checks vs origin/main and the idc02 ada-voice
  checkout).
- Scenario `web_search_degraded.yaml` passes: degraded fixture →
  ok:false unavailable envelope; explicit-ddg step → ok:true contract.

## spec_coverage

- item: "consider making degraded web_search return ok:false-style unavailable"
  status: done
  note: implemented + tested — auto-fallback degraded path returns
    ok:false with the ddg payload quarantined under degraded_result;
    explicit provider=duckduckgo keeps ok:true unverified lane; storm
    breaker exempted for the by-design envelope. Six patches + two test
    drops staged under integrations/ada-voice/ (upstream apply pending
    per drop convention).
- item: "parent spec: degraded/failed-data turns cannot produce spoken
  numeric claims (speech_rule + figure guard + re-voice + scenario)"
  status: done
  note: carried by the same revised Drop 31 — speech_rule payload
    contract, _figure_grounding_problems, _send_figure_correction,
    scenario coverage all present in the staged artifacts (delivered by
    earlier dispatches, not redone here).

## How to verify

1. `cd integrations/ada-voice && ls backend/tool_runner.common.figure-grounding.patch backend/tool_runner.web.figure-grounding.patch`
2. `python3 -m pytest tests/ada/test_figure_grounding_drop.py -x -q` (13 tests, includes apply-checks).
3. Apply the six patches + copy the two test files into an ada-voice checkout (install steps in `integrations/ada-voice/README.md` §Drop 31), then `pytest tests/test_ungrounded_figures.py tests/test_web_search.py` → 45 passed.

## Lessons

- Inserting a patch into the chaba guard's PATCHES list shifts every index below it — update the index-based reads in the same edit or the suite silently checks the wrong patch.
- `degraded:true` is not unique to web_search — `ada_memory_search` timeout results carry it too; key storm-breaker exemptions on a field unique to the envelope (`degraded_result`), not the generic flag.
- An ok:false envelope that carries a usable payload must quarantine it (`degraded_result`) or downstream figure-grounding will treat quarantined text as evidence.

Generated with [Devin](https://devin.ai)
