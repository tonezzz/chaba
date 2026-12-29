#!/usr/bin/env python3
"""Emit evals/nestcode/rust-tasks.jsonl — the Rust slice of the NestCode
corpus (card nestcode-pseudocode-rust-eval, OPS-3522).

Why this file exists: the v1 dispatch corpus (extract_corpus.py) has
ZERO .rs-touching records — the rust/board-scan ports landed as direct
commits, not dispatch merges. These tasks are function-level spec->code
pairs mined from the real ports: the spec is written from the Python
original (scripts/board/*.py, scripts/report-ledger.py) and the gold
implementation lives in rust/board-scan/src/. Verification is `cargo
test` on the model's own lib.rs + #[cfg(test)] tests in the shared
eval crate (serde_yaml/serde_json/regex/chrono deps).

Tiers (ssot.nest-training.yml model):
  golden      well-specified, single-concern functions — frozen
              regression set; a competent model should first-pass most.
  hard        multi-rule specs with exact-string contracts — the
              spec-gap remainder class (port parity edge cases).
  adversarial borrow-checker/lifetime traps seen in the real port —
              owned-vs-borrowed returns, recursive &mut walks, zero-copy
              slices. These are where naive spec->code dies on
              E0502/E0597 and the fix-loop metric earns its keep.

Run: python3 evals/nestcode/make_rust_tasks.py
"""
from __future__ import annotations

import json
import os

REPO = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
OUT = os.path.join(REPO, "evals/nestcode/rust-tasks.jsonl")

PREAMBLE = (
    "Implement the following in Rust as a library crate root "
    "(src/lib.rs). Available dependencies: serde (derive), serde_yaml, "
    "serde_json, regex, chrono.\n\n"
    "Requirements:\n"
    "- Provide EXACTLY the public functions specified, with the given "
    "signatures.\n"
    "- Include `#[cfg(test)] mod tests` with #[test] fns covering every "
    "behavior and edge case in the contract below.\n"
    "- No external files, no network, no I/O beyond what the signature "
    "implies.\n\n"
)

TASKS = [
    # ---------------- golden ----------------
    {
        "task_key": "rust-g-scalar-string",
        "tier": "golden",
        "gold": "rust/board-scan/src/bin/cards-dump.rs:scalar_string+is_iso_t+TS_KEYS",
        "prompt": PREAMBLE + """Port of the PyYAML-consumer scalar normalizer used by
the board cards-dump tool.

```rust
pub const TS_KEYS: [&str; 12] = [
    "at", "updated", "created", "since", "review_by", "requested_at",
    "answered_at", "escalated_at", "closed_at", "generated_at",
    "completed_at", "started_at",
];

pub fn is_iso_t(s: &str) -> bool
pub fn scalar_string(v: &serde_yaml::Value, key: Option<&str>) -> String
```

Contract:
- is_iso_t(s): true iff s has len>10, bytes[4]=='-', bytes[7]=='-',
  bytes[10]=='T', and bytes[0] is an ascii digit.
- scalar_string(v, key):
  - Value::String(s): if key is Some(k) with TS_KEYS.contains(k) AND
    is_iso_t(s), return s with the byte at index 10 replaced by a
    space ('T' -> ' '). Otherwise return s unchanged.
  - Value::Number(n): n.to_string()
  - Value::Bool(b): b.to_string()
  - Value::Null or any other variant: String::new()
- The 'T'->' ' transform is KEY-SCOPED: the same ISO string under a
  non-TS_KEYS key (e.g. "text") must pass through untouched.

Test cases to cover: "2026-12-29T16:00:00" under key "at" ->
"2026-12-29 16:00:00"; same string under key "text" -> unchanged;
Value::from(42) -> "42"; Value::Bool(true) -> "true"; Value::Null -> "";
"2026-12-29 16:00:00" (already spaced) under "at" -> unchanged;
string shorter than 11 chars under "at" -> unchanged.
""",
    },
    {
        "task_key": "rust-g-is-terminal",
        "tier": "golden",
        "gold": "rust/board-scan/src/bin/ref-dup-audit-rs.rs:is_terminal",
        "prompt": PREAMBLE + """Port of the terminal-card classifier from the ref-dup-audit tool.

```rust
pub fn is_terminal(column: &str, rel: &str) -> bool
```

Contract — return true when ANY of:
- column == "done" (exact match, case-sensitive)
- rel contains the substring "/archive/"
- rel starts with "card-archive/"

rel is a repo-relative posix path like "cards/foo.yml",
"card-archive/foo.yml", "cards/archive/foo.yml".

Test cases: ("done","cards/x.yml")->true;
("backlog","cards/archive/x.yml")->true (archive substring wins even
though column is live); ("doing","card-archive/x.yml")->true;
("doing","cards/x.yml")->false; ("Done","cards/x.yml")->false
(case-sensitive); ("","cards/x.yml")->false;
("review","docs/archive-notes/x.yml")->false ("/archive/" needs the
slashes — "archive-notes" must NOT match).
""",
    },
    {
        "task_key": "rust-g-opt-labels-normask",
        "tier": "golden",
        "gold": "rust/board-scan/src/bin/board-invariants-rs.rs:opt_labels+norm_ask",
        "prompt": PREAMBLE + """Two small helpers ported from the board-invariants request checks.

```rust
pub fn opt_labels(options: &serde_yaml::Value) -> Vec<String>
pub fn norm_ask(s: &str) -> String
```

opt_labels contract — `options` is a serde_yaml::Value expected to be a
Sequence:
- String items -> the string itself
- Mapping items -> the value of key "id" if it is a non-empty string,
  else the value of key "label" if non-empty; skip if both empty
- any other item type -> skipped
- final vec contains no empty strings, order preserved

norm_ask contract — lowercase the input, replace every maximal run of
non-word characters (regex \\W+ on the lowercased string) with a single
space, then trim. Equivalent to Python re.sub(r"\\W+"," ",s.lower()).strip().

Test cases: opt_labels over
  ["A", {"id":"B","label":"Bee"}, {"label":"C"}, {"id":""}, 42, {"v":1}]
  -> ["A","B","C"] ;
  opt_labels(Value::Null) -> [] ;
norm_ask("Fix: the BUG!!  Now?") -> "fix the bug now" ;
norm_ask("  spaced   out  ") -> "spaced out" ;
norm_ask("") -> "" ;
norm_ask("already_clean") -> "already_clean".
""",
    },
    {
        "task_key": "rust-g-parse-ts",
        "tier": "golden",
        "gold": "rust/board-scan/src/bin/board-invariants-rs.rs:parse_ts",
        "prompt": PREAMBLE + """Port of the naive-local timestamp parser used for card comms
'updated'/'at' fields. NO chrono needed — pure string normalization.

```rust
/// Parse a timestamp scalar to normalized "YYYY-MM-DD HH:MM:SS".
/// Accepts ' ' or 'T' date/time separator, optional seconds, and
/// ignores anything after the first 19 chars. Returns None when the
/// prefix does not match a known shape.
pub fn parse_ts(v: Option<&serde_yaml::Value>) -> Option<String>
```

Contract (mirrors Python _ts + the Rust port's padding fix):
- Extract the scalar as string: String->clone, Number->to_string,
  Bool->to_string, anything else/None -> return None.
- Truncate to the first 19 chars.
- If the truncated string is exactly 16 chars, has ' ' or 'T' at index
  10 and ':' at index 13, append ":00" (minute-precision padding —
  chrono::parse_from_str would reject it otherwise).
- Accept these shapes (after normalization the separator becomes ' '):
    "YYYY-MM-DD HH:MM:SS"  "YYYY-MM-DD HH:MM"  "YYYY-MM-DD"
    "YYYY-MM-DDTHH:MM:SS"  "YYYY-MM-DDTHH:MM"
  Validate digits/dashes/colons loosely (fixed positions); a date-only
  input normalizes to "YYYY-MM-DD 00:00:00".
- Return the normalized "YYYY-MM-DD HH:MM:SS" string, or None.

Test cases: "2026-12-23 16:00" -> "2026-12-23 16:00:00";
"2026-12-23T16:00:00+07:00" -> "2026-12-23 16:00:00" (trailing tz
dropped by the 19-char cut);
"2026-12-23" -> "2026-12-23 00:00:00";
"not a date" -> None; Value::from(20261223) -> None (no dashes);
None -> None.
""",
    },
    # ---------------- hard ----------------
    {
        "task_key": "rust-h-file-id-ref",
        "tier": "hard",
        "gold": "rust/board-scan/src/bin/board-invariants-rs.rs:file_id_ref",
        "prompt": PREAMBLE + """Port of the card-file identity scanner: given a .yml path,
return every name that resolves to the card — filename stem plus id:/ref:
fields found by a fast text scan, falling back to a YAML parse.

```rust
use std::collections::HashSet;
use std::path::Path;

pub fn file_id_ref(path: &Path) -> HashSet<String>
```

Contract:
- Always insert path.file_stem() (lossy string) first.
- Read the file as text; on OSError return just the stem set.
- Scan the raw text with regex `(?m)^(?:id|ref)[ \\t]*:[ \\t]*['\"]?([^\\s'\"#]+)`
  (captures_iter, group 1). NOTE: only TOP-LEVEL-looking lines match —
  the ^ anchor with (?m) means indented '- id:' entries do NOT match
  unless they start at column 0.
- If the regex found ANY captures, return stem + all captures and STOP
  (no YAML parse).
- Otherwise parse the text as serde_yaml::Value; if it is a Mapping,
  add the string values of keys "id" and "ref" when non-empty.
- Non-mapping YAML or parse failure -> just the stem (+ any captures).

Tests may create tempfiles: use std::env::temp_dir() + fs::write with
unique names, and clean up. Cover: file with top-level 'id: foo' and
'ref: OPS-1' -> {stem, foo, OPS-1}; file where 'id:' only appears
indented under a list -> regex finds nothing -> YAML fallback adds the
id; unreadable/missing path -> {stem}; YAML with neither id nor ref ->
{stem}.
""",
    },
    {
        "task_key": "rust-h-open-req-issues",
        "tier": "hard",
        "gold": "rust/board-scan/src/bin/board-invariants-rs.rs:opt_labels+norm_ask+open-request block",
        "prompt": PREAMBLE + """Port of the open-request lint (classes R1+R2) from
board-invariants. Input is one parsed card as serde_yaml::Value.

```rust
/// Findings for a single card's open requests. A request counts as
/// open when its "status" is missing/empty or == "open", AND its
/// "answer" field is empty/missing.
pub fn open_request_issues(card: &serde_yaml::Value) -> Vec<String>

// helper you must also provide:
pub fn opt_labels(options: &serde_yaml::Value) -> Vec<String>
```

opt_labels: options is a YAML Sequence; String->itself,
Mapping->"id" else "label" (first non-empty), others skipped, empties
dropped, order kept.

open_request_issues contract — for each element r of card["requests"]
(a Sequence; missing/non-sequence -> empty vec):
- skip r unless it is a Mapping
- open iff (status missing or s(status)=="open" or s(status).is_empty())
  and s(r["answer"]).is_empty()   [s() = yaml scalar -> String,
  non-scalar/missing -> ""]
- let rid = s(r["id"]) (may be ""), opts = opt_labels(r["options"])
- if opts.len() < 2 push:
  format!("{}: open request {} has {} option(s)", cid, rid, opts.len())
  where cid = s(card["id"]) or "" — use the literal card id string
  (empty string if missing).
- sug = s(r["suggested"]); if !sug.is_empty() && !opts.contains(&sug)
  push: format!("{}: suggested '{}' not in options of {}",
  cid, sug, rid)
- a request can produce BOTH findings.
- Return findings in request order (no sorting).

Tests: build cards via serde_yaml::from_str. Cover: 1-option open
request -> R1 line; suggested not in options -> R2 line; answered
request skipped; status:"answered" skipped; non-open with 1 option ->
no findings; dict option {"id":"x"} counts as a label.
""",
    },
    {
        "task_key": "rust-h-queue-block-reason",
        "tier": "hard",
        "gold": "rust/board-scan/src/bin/board-invariants-rs.rs:queue_block_reason",
        "prompt": PREAMBLE + """Port of the queue-starvation gate: given a card's "action"
mapping, return WHY a queued card can never be claimed ("" = claimable).

```rust
/// act is the card's "action" value (Mapping expected; non-mapping
/// treated as empty). Return the exact reason string or "".
pub fn queue_block_reason(act: &serde_yaml::Value) -> String
```

Fields are read as scalars->String, missing -> "". Defaults:
- typ = s(act["type"]); if empty -> "dispatch"
- ex  = s(act["executor"]).trim()
- ln  = s(act["lane"]).trim()

Gate order (first match wins, return its EXACT string):
1. ex == "manual"            -> "action.executor=manual — Tony's hands"
2. ex non-empty AND ex not in
   ["opencode","devin","script","manual","kk_mac_local","nlm_batch","claude"]
                             -> format!("action.executor='{}' unknown — fail-closed", ex)
   (note the curly apostrophes ' around the executor name)
3. ln == "manual"            -> "action.lane=manual — Tony's hands"
4. typ == "manual"           -> "action.type=manual — human-owned"
5. typ not in ["dispatch","container","script"]
                             -> format!("action.type='{}' — no unattended executor", typ)
6. otherwise                 -> ""

All reason strings use the em-dash '—' exactly as shown.

Tests: {} -> "" ; {"type":"dispatch","executor":"devin"} -> "" ;
{"executor":"manual"} -> executor reason ;
{"executor":"bogus"} -> 'bogus' unknown ;
{"lane":"manual"} -> lane reason ;
{"type":"manual"} -> type manual ;
{"type":"cron"} -> 'cron' no unattended ;
{"type":"  "} treated as missing -> "" (with executor devin).
""",
    },
    # ---------------- adversarial ----------------
    {
        "task_key": "rust-a-blocked-by-collect",
        "tier": "adversarial",
        "gold": "rust/board-scan/src/bin/board-invariants-rs.rs:pending_bb collect",
        "prompt": PREAMBLE + """Port of the deferred blocked_by collection from the
board-invariants scan. THIS IS THE BORROW-CHECKER CASE: the naive port
tries to return references into per-card YAML docs that are dropped at
end of iteration — you must own the values.

```rust
/// For every card in `cards` (each a parsed YAML Mapping) whose
/// column is "backlog" or "doing" AND which has a non-null "blocked_by"
/// key, return (card_id, blocked_by_value) pairs.
/// card_id = s(card["id"]) — if empty/missing use the literal "?".
/// blocked_by_value = card["blocked_by"].clone() — OWNED Value.
pub fn pending_blocked_by(cards: &[serde_yaml::Value])
    -> Vec<(String, serde_yaml::Value)>
```

s(v) helper: Mapping->String clone, Number->to_string, Bool->to_string,
else "". A card with blocked_by: null counts as ABSENT (skip).
cards that aren't Mappings are skipped. Order = input order.

The signature forces owned data: do NOT try to return &Value or
references into `cards` elements' children beyond what clone gives —
card["blocked_by"] is behind a shared ref; .clone() it.

Tests: two backlog cards with blocked_by -> 2 pairs with cloned
Values; a "done" card with blocked_by -> skipped; a backlog card
without blocked_by -> skipped; blocked_by: ~ (null) -> skipped;
non-mapping element in slice -> skipped; verify the returned Value
equals the input's blocked_by (e.g. a sequence ["a","b"]).
""",
    },
    {
        "task_key": "rust-a-id-ref-slices",
        "tier": "adversarial",
        "gold": "rust/board-scan/src/bin/board-invariants-rs.rs:file_id_ref+IDREF_RE",
        "prompt": PREAMBLE + """Zero-copy variant of the id:/ref: text scanner — the
lifetime puzzle: captures must borrow from the input text.

```rust
/// Return all id:/ref: scalar captures as &str slices borrowed from
/// `text` — zero allocation per capture.
/// Regex (multiline): ^(?:id|ref)[ \\t]*:[ \\t]*['\"]?([^\\s'\"#]+)
/// — same top-level-only semantics as the file_id_ref port.
pub fn id_ref_values<'a>(text: &'a str) -> Vec<&'a str>

/// Owned convenience wrapper.
pub fn id_ref_owned(text: &str) -> Vec<String>
```

Contract:
- id_ref_values returns captures in order of appearance; overlapping
  or empty captures impossible by regex construction.
- The returned slices MUST borrow from `text` (lifetime 'a) — this is
  the point of the exercise; do not return references to temporaries.
- id_ref_owned maps id_ref_values into Strings.

Tests: "id: foo\\nref: OPS-9\\n" -> ["foo","OPS-9"] ;
"  - id: nested\\n" -> [] (indented, ^ anchor fails) ;
"ref: 'quoted-val'\\n" -> ["quoted-val"] (leading quote skipped by
['\"]? but a TRAILING quote is part of [^\\s'\"#]+? — check: the char
class excludes '" so 'quoted-val' captures quoted-val... verify the
regex semantics: ['\"]? consumes ONE optional opening quote; the
capture class [^\\s'\"#]+ stops at the closing quote) ;
"id: a # comment\\nref: b" -> ["a","b"] (# excluded from capture).
""",
    },
    {
        "task_key": "rust-a-inventory-walk",
        "tier": "adversarial",
        "gold": "rust/board-scan/src/bin/board-invariants-rs.rs:inventory_host_names+walk",
        "prompt": PREAMBLE + """Port of the ansible-inventory host-name harvester. The
recursive walk over serde_yaml::Value with a &mut Vec out-param is
the borrow-checker trap (can't hold mapping iterators while mutating).

```rust
static HOSTNAME_OK: (use regex) ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$

/// Recursively walk `doc` (a parsed YAML Value). Whenever a Mapping
/// contains key "hosts" whose value is a Mapping, collect each of ITS
/// keys' string forms as host names. Recurse into ALL other values
/// (including the "hosts" mapping's sibling keys and Sequence items).
/// Return sorted, deduplicated names that match HOSTNAME_OK.
pub fn inventory_host_names(doc: &serde_yaml::Value) -> Vec<String>
```

Contract details (mirror the Rust port):
- key comparison is on the scalar->String form ("hosts" exact).
- host names = keys of the hosts Mapping, scalar->String, empties
  dropped BEFORE the hostname filter.
- recursion continues into every value EXCEPT it does not recurse into
  the hosts-map keys themselves as host candidates twice — walking the
  hosts Mapping's VALUES is fine/expected (they may nest further).
- sort + dedup at the end; filter by the hostname regex.

Suggested shape (not required): fn walk(v:&Value, names:&mut Vec<String>)
recurse; collect-then-sort at top level. If you hit borrow errors,
collect child values first or clone keys — do NOT fight the borrow
checker with unsafe.

Tests via serde_yaml::from_str:
"all:\\n  hosts:\\n    web1:\\n    db-01:\\n  vars: {}" -> ["db-01","web1"];
nested "group:\\n  hosts:\\n    h1: {}\\n  children:\\n    hosts:\\n      h2: {}" -> ["h1","h2"];
"hosts:\\n  bad name!:\\n  ok_host:\\n" -> ["ok_host"] (space/! rejected);
non-mapping doc (a Sequence) -> walk sequences too: "- hosts:\\n    - a" (hosts value is a Sequence not Mapping -> contributes nothing, but 'a' inside isn't a host either) -> [].
""",
    },
    {
        "task_key": "rust-a-last-comm-at",
        "tier": "adversarial",
        "gold": "rust/board-scan/src/bin/board-invariants-rs.rs:last_comm_at+parse_ts",
        "prompt": PREAMBLE + """Port of last_comm_at: the newest comm timestamp on a card,
combining scalar extraction, timestamp parsing, and max-fold — three
small borrow/lifetime edges in one function.

```rust
/// card["comms"] is a Sequence of Mappings each possibly having "at".
/// Parse each "at" with the rules below; return the MAX as a
/// normalized "YYYY-MM-DD HH:MM:SS" String, or None.
pub fn last_comm_at(card: &serde_yaml::Value) -> Option<String>
```

parse rules for a scalar (String/Number/Bool -> string form, else skip):
- truncate to first 19 chars
- if len==16 with ' '/T' at idx10 and ':' at idx13, pad ":00"
- accept "YYYY-MM-DD HH:MM:SS" | "YYYY-MM-DD HH:MM" | "YYYY-MM-DD"
  with ' ' or 'T' separator -> normalize to "YYYY-MM-DD HH:MM:SS"
  (date-only -> "... 00:00:00"); else skip that comm
- unparseable comms are SKIPPED, not fatal
- max is by normalized string comparison (ISO sorts lexically)

Non-Mapping comms are skipped; comms without "at" skipped;
card without "comms" or non-Sequence comms -> None.

Tests: comms at "2026-01-01 10:00", "2026-01-03T09:30:00", "garbage"
-> "2026-01-03 09:30:00"; all garbage -> None; empty comms -> None;
minute-precision "2026-02-02 08:15" beats "2026-02-02 08:14:59"
(padding makes :00 > :59? NO — "08:15" -> "08:15:00" > "08:14:59"
lexically — assert the padded winner).
""",
    },
]


def main() -> None:
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as fh:
        for t in TASKS:
            rec = {
                "task_key": t["task_key"],
                "tier": t["tier"],
                "lang_hint": "rust",
                "prompt": t["prompt"],
                "gold": t["gold"],
            }
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"[+] {len(TASKS)} rust tasks -> {OUT}")
    from collections import Counter
    print("   tiers:", dict(Counter(t["tier"] for t in TASKS)))


if __name__ == "__main__":
    main()
