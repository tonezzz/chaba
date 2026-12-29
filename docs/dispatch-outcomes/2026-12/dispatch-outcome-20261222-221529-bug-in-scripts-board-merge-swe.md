# dispatch outcome — merge-sweep spec-gap 60-char self-collision 400 loop

Card: merge-sweep-spec-gap-60char-selfcollision-400-loop (attempt 2;
attempt 1 produced no commits — this run lands the fix + tests).

## What was wrong

Two compounding bugs in `scripts/board/merge-sweep.py`:

1. `_maybe_card_spec_gap` built the auto-card id as
   `f"{cid}-spec-gap"[:60]`. For `len(cid) >= 60` the slice returns
   `cid` itself, so `POST /card` used the parent's own id → board-api
   400 `card <id> already exists` every sweep. For `len(cid)` 52–59
   the suffix was silently truncated (`-spec`, `-spec-g`, `-spe` …) —
   several live cards carry those mangled ids.
2. `api_post` caught `HTTPError` via `except Exception` and returned
   `"HTTPError: HTTP Error 400: Bad Request"` — the response body
   (`{"error": "card <id> already exists"}`) was never read, so the
   `"already exists" not in err` dedupe check could never fire →
   `spec_cov_carded` never stamped → POST + card_note spam every pass
   (observed 15:28→21:14 on `opencode-lane-enable-opencode-lanes-1-on-
   16be2f-spec-gap-spe`).

## What changed

`scripts/board/merge-sweep.py`:

- `api_post` now has an `HTTPError` branch that parses the JSON error
  body and returns `"HTTP <code>: <message>"` — the `already exists`
  dedupe (and every other error-text check) sees the real reason.
  Non-JSON bodies fall back to the old `HTTPError: ...` string.
- New `_spec_gap_child_id(cid)`: `cid + "-spec-gap"` when it fits in
  60 chars, else `cid[:44] + "-spec-gap-" + sha1(cid)[:6]` —
  deterministic (dedupe-safe), always ≤60, never equal to the parent,
  still self-describing.
- New live-vehicle dedupe: `_spec_gap_sig` / `_embedded_gap_sig` /
  `_live_gap_dup` compute a sorted, whitespace-normalized signature of
  the `UNCOVERED SPEC ITEMS:` block each auto-carded spec-gap child
  embeds in its spec, and `_maybe_card_spec_gap` stamps
  `spec_cov_carded = <existing card id>` + posts one note per side
  instead of POSTing a duplicate remainder card. Terminal cards don't
  count as vehicles.
- Defensive `child == cid` guard → `flag_once(..., "spec_cov_uncardable")`
  so even a hypothetical id-scheme regression stamps once instead of
  looping (belt; unreachable with the hashed scheme).
- `drain_verified(card, dry, by_id=None)` and
  `_maybe_card_spec_gap(..., by_id=None)` — `by_id` (already built in
  `main()`/`sweep_stranded_branches`) is now threaded through all five
  call sites so the signature dedupe sees the whole board; `None`
  callers degrade to id-only dedupe as before.

`tests/board/test_merge_sweep.py`: new `SpecGapAutoCardTest` — 8 tests
covering child-id generation (plain vs hashed, determinism, ≠cid),
api_post HTTPError body surfacing (+ non-JSON fallback), the 60-char
self-collision replay (one POST, `spec_cov_carded` stamped, second
pass silent), identical-items live dedupe (no `/card` POST, stamps the
existing card), terminal-card non-dedupe, and genuine-API-error retry.

## Verification

- `pytest tests/board/test_merge_sweep.py` — **102 passed** (94
  existing + 8 new), no regressions.
- Live-data replay against this worktree's real board (1156 cards):
  the `-spe` card's embedded uncovered-items signature
  (`02c5b677005105dc`) is **identical** to the live
  `opencode-lane-enable-opencode-lanes-1-on-16be2f-spec-gap` card's →
  `_live_gap_dup` returns that card. On the next merge-sweep pass the
  -spe card will stamp `spec_cov_carded` to it and stop POSTing — no
  new card, loop broken. (Old code confirmed `child == cid` → True.)
- Note: merge-sweep itself runs on idc03's served checkout — this fix
  takes effect on the next repo-sync/merge, not from this worktree.

spec_coverage:
  - item: "Fix the 60-char self-collision + HTTPError dedupe miss (pick one fix option, keep deterministic ids)"
    status: done
    note: "implemented (a) hashed child ids AND (b) surfaced 400 body + child==cid guard — merge-sweep.py:2329-2343, 753-767, 2431-2440"
  - item: "Dedupe against live spec-gap cards by uncovered-item signature"
    status: done
    note: "_live_gap_dup + _spec_gap_sig/_embedded_gap_sig; verified identical sig on the real -spe/-spec-gap pair"
  - item: "Verify: replay _maybe_card_spec_gap against the -spe card (or unit test) -> no repeated POST, spec_cov_carded stamped or explicit skip logged once"
    status: done
    note: "SpecGapAutoCardTest.test_60char_parent_never_self_collides_and_stamps + live-data replay above"
  - item: "merge-sweep tests still pass"
    status: done
    note: "102/102 in tests/board/test_merge_sweep.py"

lessons:
  - "api_post's catch-all Exception handler stringified HTTPError without reading e.read() — board-api's {\"error\": ...} body was invisible to every error-text dedupe check; always surface the response body for HTTPError."
  - "f'{cid}-suffix'[:60] self-collides at len(cid)>=60 and silently truncates the suffix at 52-59 — generate overflow ids as prefix+stable-hash, never bare truncation."
  - "merge-sweep spec-gap auto-cards embed 'UNCOVERED SPEC ITEMS:' in the child spec — that block doubles as a dedupe signature source; parse it, don't add a new field."
