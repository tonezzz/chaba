# Dispatch outcome — lesson-audit-bodylen-tagstrip-noise

## What changed

`scripts/lessons-audit.py` — `audit_one` body_len no longer uses the naive
`<[^>]+>` strip. New module-level `TAG_STRIP` regex:

```
<!--.*?-->|</?[a-zA-Z][a-zA-Z0-9]*(\s[^<>]*)?/?>   (re.S)
```

- Matches real HTML tags (`<h3>`, `</p>`, `<a href="..">`, multi-line tags)
  and HTML comments — the comment branch preserves parity with the old strip
  (one live lesson carries a 355-char `<!-- Tail restored ... -->` note).
- `[^<>]` in the attribute span stops a match from running across a nested `<`.
- Tag names deliberately exclude `.`/`-`/`_`: JSX component names
  (`<Alert.Title>`, `<AreaChart.Grid />`) are lesson *content* in the
  panelui-*/media lessons, not markup — they now count toward body_chars.
- Math/comparison brackets (`EBITDA<3`, `<200w SMA`, `<= 14`, `<3, ...>`)
  no longer match and are preserved as text.

`tests/test_lessons_audit.py` (new) — 6 regression tests covering tag strip,
attributes/multiline tags, comments, math preservation, JSX-as-content, and
the R2:thin boundary.

## Verification

- `python3 -m unittest tests.test_lessons_audit` — 6/6 pass.
- `python3 -m unittest tests.test_education_report` — 13/13 pass (the only
  existing suite touching `audit_one`, via fixtures — unaffected).
- Live re-check: ran patched `audit_one` over all 308 lessons via
  `POST /lesson {"op":"list","content":1}` (read-only). 50 lessons measure
  longer (max +14,530ch on lesson-e1eabf680d4b kanban-shipped-digest;
  lesson-2113593b0847 5029→7667ch, matching the card's ~2.5KB claim).
- **R2:thin re-check: zero boundary crossings.** The same 5 lessons stay
  flagged (26/257/366/29/78ch — junk probes and smoke lessons, genuinely
  thin). Threshold of 500ch stands; no currently-thin lesson measures longer.
- `python3 -m py_compile` clean; committed as 656edfc4a3c on the dispatch
  branch (unpushed, per rails).

## Notes

- Other `<[^>]+>` strips in scripts/ operate on real-HTML inputs (mail,
  VTT subtitles, news bodies) where the naive pattern is appropriate — left
  untouched; card scope was audit_one only.
- body_chars in next audit JSONs will be higher for ~50 lessons — that is the
  fix working, not drift.

lessons:
- Lesson corpus mixes HTML formatting AND JSX code examples AND math text —
  a "strip tags" regex needs a tag-shaped pattern; `<[^>]+>` is only safe on
  known-HTML inputs.
- JSX dotted names (<Alert.Title>) fail [a-zA-Z][a-zA-Z0-9]* tag matching —
  desirable here since panelui lessons teach via JSX; kept as content.
- lessons-audit.py import-time makedirs(OUT) makes it importable in tests via
  importlib without side effects beyond the report dir.
