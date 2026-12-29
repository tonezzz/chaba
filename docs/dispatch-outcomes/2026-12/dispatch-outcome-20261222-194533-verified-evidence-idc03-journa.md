# Dispatch outcome — ada-grounding-gap-degraded-web-search-invented-gold-price (ADA-2912)

Branch: `dispatch/20261222-194533-verified-evidence-idc03-journa`
Commit: `981f5d13b74` — "ada-voice Drop 31: live-figure grounding guard
for degraded web_search (ADA-2912)"

## What was found

2026-12-20 incident (idc03 journal + transcript 2026-12-20-b3c1d4258b):
`ada_market_quote kind=gold` failed `ok:false` (trade-api retired,
OPS-2197 — separately fixed by drop 29/ADA-2910); the fallback
`web_search` returned `ok:true provider=duckduckgo degraded='live
search degraded — grounded gemini search failed (ClientError)'` with a
NUMBERLESS snippet dump; Ada then spoke buy 43,400 / sell 43,500 THB —
figures in no tool result that turn, ~26% off the real GTA fixing
(59,100/59,300 on 2026-12-21). The `degraded` flag was advisory text;
nothing in the pipeline stopped figure-bearing speech.

## What changed (staged as ada-voice Drop 31)

The ada-voice repo is not directly editable from a chaba dispatch — the
established pattern is staging drops under `integrations/ada-voice/`.
All work was done in a scratch git worktree of ada-voice `origin/main`
@ `41e2e1a`, then exported as patches + full-file test drops:

- `integrations/ada-voice/backend/tool_runner.web.figure-grounding.patch`
  — degraded (auto gemini→duckduckgo) or duckduckgo-provider
  `web_search` results now carry `grounding:"unverified_fallback"` +
  `speech_rule` inside the payload: no specific numbers/prices/amounts
  as fact; only figures literally present in the result, hedged;
  live-figure asks get "could not be retrieved or verified, retry?".
  Travels with the result so every lane (voice, text, opencode) sees it.
- `integrations/ada-voice/backend/tool_guide.figure-grounding.patch` —
  `web_search` tool_guide entry carries the same rule.
- `integrations/ada-voice/backend/realtime_provider.figure-grounding.patch`
  — (a) `DEFAULT_ADA_INSTRUCTIONS` gains a `LIVE-FIGURE CLAIMS` line;
  (b) `_figure_grounding_problems`, a turn-close guard armed ONLY when a
  live-data tool (`web_search`, `ada_market_quote`, `weather_station`,
  `get_rk600_weather`) returned degraded/ok:false/duckduckgo that turn —
  every figure token in narration (>=10, decimals, %-suffixed; times/
  dates/years masked incl. Thai `โมง/ทุ่ม` and `am/pm`; Thai digits
  normalized; `24K`-style suffixes skipped) must appear in the turn's
  scrubbed tool evidence or the user's own words; violations emit an
  `ungrounded_figures` ops event; (c) `_send_figure_correction` forces
  an out-loud re-voice correction via the phantom-claim-gate channel,
  one per boundary, standing down on the correction's own turn.
- `integrations/ada-voice/tests/scenario_engine.figure-grounding.patch`
  — `web_search:` fixture stubs `_web_search_gemini`/`_web_search_ddg`
  per provider so the real wrapper (degraded annotation + contract
  payload) runs deterministically offline.
- Full-file drops: `integrations/ada-voice/tests/test_ungrounded_figures.py`
  (26 tests incl. the incident claim verbatim "43,400/43,500" and the
  provider re-voice path) and `integrations/ada-voice/tests/scenarios/
  web_search_degraded.yaml` (degraded fixture → annotated result).
- `integrations/ada-voice/README.md` — Drop 31 section (install steps +
  verification notes; count corrected to thirty-one).
- `tests/ada/test_figure_grounding_drop.py` — chaba-side guard: staged
  artifacts, patch markers, and `git apply --check` vs ada-voice
  origin/main + checkout (11 tests).
- `docs/ssot/jobs/voice/2026-12-22-ada-grounding-figure-guard.yml` —
  job record.

## Result / verification

- All 4 patches `git apply --check` clean vs ada-voice `origin/main`
  @ `41e2e1a` (and vs live checkout via `drop_guard_ok` tri-state).
- Patched scratch tree: `pytest tests/test_ungrounded_figures.py`
  26/26; `pytest tests/test_scenarios.py tests/test_provider_events.py`
  + figure tests = 124/124; `python3 scripts/tool-lint.py` clean
  (68 pre-existing warnings).
- Chaba side: `pytest tests/ada/test_figure_grounding_drop.py` 11/11.
- NOT yet applied to ada-voice or deployed — drops are staged per the
  established flow; install steps are in the README Drop 31 section.

## How to verify

```
cd <ada-voice>
git apply <chaba>/integrations/ada-voice/backend/tool_runner.web.figure-grounding.patch
git apply <chaba>/integrations/ada-voice/backend/tool_guide.figure-grounding.patch
git apply <chaba>/integrations/ada-voice/backend/realtime_provider.figure-grounding.patch
git apply <chaba>/integrations/ada-voice/tests/scenario_engine.figure-grounding.patch
cp <chaba>/integrations/ada-voice/tests/test_ungrounded_figures.py tests/
cp <chaba>/integrations/ada-voice/tests/scenarios/web_search_degraded.yaml tests/scenarios/
python3 scripts/tool-lint.py && .venv/bin/python -m pytest tests/ -x -q
python3 -m pytest tests/ada/test_figure_grounding_drop.py   # in chaba
```

Done-when assessment: "a degraded web_search result cannot produce
spoken numeric claims" — satisfied BOTH ways the spec allowed: the
contract forbids it (speech_rule in the result payload + tool_guide +
DEFAULT_ADA_INSTRUCTIONS) verified by the offline scenario, AND a guard
rejects figure-bearing replies when no tool result contained figures
(`_figure_grounding_problems` → `ungrounded_figures` event + forced
re-voice correction), verified by 26 unit tests including the incident
claim verbatim.

spec_coverage:
  - item: "strengthen the grounding contract for degraded/failed-data
    turns (web_search result or tool_guide: degraded=true or answer
    contains no figures -> do NOT state specific numbers; say live
    figure could not be retrieved and offer retry)"
    status: done
    note: "web.py speech_rule+grounding=unverified_fallback on degraded/
    duckduckgo results; tool_guide.yml + DEFAULT_ADA_INSTRUCTIONS
    LIVE-FIGURE CLAIMS line carry the same rule"
  - item: "post-hoc check or 'no figures in result -> no figures in
    speech' rule in DEFAULT_ADA_INSTRUCTIONS"
    status: done
    note: "both: instructions rule AND provider-side guard
    _figure_grounding_problems + _send_figure_correction re-voice"
  - item: "consider making degraded web_search return ok:false-style
    unavailable"
    status: not-done
    note: "evaluated and rejected: ok:true+degraded keeps snippet
    utility for text lanes; the speech_rule payload + guard achieve the
    same protection without losing degraded-but-partially-useful
    results — alternative noted in job doc"
  - item: "done-when: degraded web_search cannot produce spoken numeric
    claims — contract verified via scenario test simulating degraded
    result + gold-price ask, OR guard rejects figure-bearing replies"
    status: done
    note: "both legs delivered: offline scenario
    tests/scenarios/web_search_degraded.yaml + 26 unit tests incl.
    incident claim; guard emits ungrounded_figures + forced re-voice"

lessons:
  - "degraded flag is advisory payload text — grounding audits must
    inspect the payload figures, not just ok/degraded flags"
  - "ada-voice changes from chaba dispatches go through
    integrations/ada-voice/ drop patches + full-file test drops; new
    test files are committed directly, modified files as .patch"
  - "Thai speech figure-extraction needs digit normalization (Thai
    digits), time masks (HH:MM, am/pm, โมง/ทุ่ม), and K-suffix skips
    (24K) to avoid re-voice false positives"
  - "scratch worktree + venv under .dispatch-scratch/ inside the chaba
    worktree works well for cross-repo patch authoring — keep it
    untracked, never commit it"
