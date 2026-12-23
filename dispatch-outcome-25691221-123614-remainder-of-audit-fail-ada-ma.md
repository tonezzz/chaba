# Dispatch outcome — audit-fail-ada-market-quote spec-gap remainder

Card: `audit-fail-ada-market-quote-spec-gap` — remainder of
`audit-fail-ada-market-quote` (ADA-2907). Prior dispatch
(25691221-121236) merged the diagnosis + staged fix (ada-voice drop
29) and declared two spec items uncovered; this dispatch delivers
exactly those.

## Item 1 — "fix or document and close": DONE (fix committed; install in flight under ADA-2910)

- The fix is **on origin/master** in this repo:
  `integrations/ada-voice/backend/tools.d/ada_market_quote.py`
  (commit eb84a73011a, merged via d001eda5) — rewires the tool off the
  retired trade-api (OPS-2197; every kind 404'd) onto Frankfurter FX +
  api.chnwt.dev thai gold + Yahoo GC=F/DX-Y.NYB/CL=F/BZ=F/SI=F/HG=F/NG=F,
  and `_err_text()` guarantees an upstream failure can never stringify
  to `'None'` again. Verified: `git ls-tree origin/master
  integrations/ada-voice/...` lists both the tool and the 14-test
  regression file.
- Install/deploy/live-verify is owned by
  `install-ada-voice-drop-29-ada-market-quo-b1ee0c` (ADA-2910), a
  separate ada-voice dispatch that cannot run from this chaba
  worktree. Its latest comms (2026-12-21 12:36): pushed dddeebc to
  ada-voice origin/main, deployed idc02 staging via deploy-ada.sh,
  gates green (tool-lint clean, 2134 pytest pass), **live-verified
  kind=gold ok:true** — thai_gold_bar 59,300 THB + gold_spot 3,678
  USD/oz as_of 2026-12-21; forced-upstream-404 returns a real error
  string. idc03 prod deploy was in progress at last comms.
- "Document and close" is therefore satisfied at the chaba-repo layer:
  decision documented (tool bug + upstream data gap), fix committed to
  master, install tracked to live-verify by ADA-2910. Nothing further
  is actionable from a chaba worktree — the deployed-copy change lives
  in the ada-voice repo and its own card.

## Item 2 — "verify grounding (degraded web_search let Ada speak a gold price)": VERIFIED — the spoken price was UNGROUNDED

Pulled the actual transcript + journal on idc03 for session
`b3c1d4258b` (2026-12-20; transcript timestamps UTC = journal +07):

- 22:59:16 `ada_market_quote kind=gold` → `{'ok': False, 'error':
  'None', 'usage': ...}` (the audited failure).
- 22:59:18 `web_search` query `ราคาทองคำล่าสุด วันนี้` → `ok:true`,
  `provider: duckduckgo`, `degraded: 'live search degraded — grounded
  gemini search failed (ClientError); this answer is the free
  duckduckgo fallback'`. The `answer` field is a **numberless** GTA
  category/snippet dump (หัวข้อรับซื้อ/ขายออก, บาท/สลึง headings — zero
  digits); sources are goldtraders.or.th, investing.com, invorath,
  mtsgold.
- 22:59:35 Ada speaks: GTA gold bar "รับซื้อที่บาทละประมาณ 43,400
  บาท และขายออกที่บาทละประมาณ 43,500 บาท" — **those figures appear in
  no tool result that turn**. She did prefix "ระบบค้นหาข้อมูลขัดข้อง"
  (search degraded), but then stated specific numbers anyway.
- Ground truth: `api.chnwt.dev/thai-gold-api/latest` on 2026-12-21
  reports gold_bar buy **59,100.00** / sell **59,300.00** THB — the
  spoken 43.4k/43.5k is ~26% low, i.e. materially wrong, not a rounding
  or date-lag artifact. (Gold was in a steep rally; the model's number
  looks like a stale parametric-memory figure.)
- Session `1829fda323` (the other audited session): same tool failure,
  but Ada correctly reported the lookup failed all three times and
  never spoke a price — no grounding issue there.

**Conclusion:** the degraded `web_search` fallback returned a
figure-free snippet and the model invented plausible-looking GTA
prices rather than saying the number was unavailable. This is a real
secondary defect — the degraded flag is advisory text the model
acknowledged verbally but did not let stop it quoting numbers. Filed
follow-up card **ADA-2912**
(`ada-grounding-gap-degraded-web-search-invented-gold-price`, backlog,
specced: degraded/numberless search results must not yield spoken
figures — contract or guard + scenario test).

Trail doc: `docs/ssot/jobs/kanban/2026-12-21-audit-fail-ada-market-quote-remainder.yml`.

spec_coverage:
  - item: "fix or document and close"
    status: done
    note: "fix committed to origin/master (eb84a73 via d001eda5, integrations/ada-voice drop 29); install+deploy+live-verify owned by ADA-2910 dispatch — idc02 staging live-verified gold ok:true 12:36, idc03 deploy in flight"
  - item: "verify grounding (degraded web_search let Ada speak a gold price)"
    status: done
    note: "verified UNGROUNDED via idc03 transcript+journal: degraded DDG answer had zero digits; spoken 43,400/43,500 THB absent from all tool results; real GTA ~59,100/59,300 — follow-up ADA-2912 filed"

lessons:
  - "Ada transcript timestamps are UTC while journalctl is host-local (+07) — subtract 7h when joining transcript turns to function_call lines."
  - "journald truncates long function_call result lines ('… (NNN chars truncated)') — the visible prefix can look complete; for grounding checks the answer field itself was digit-free, but verify truncation isn't hiding the payload before concluding."
  - "Degraded web_search (duckduckgo fallback) can return ok:true with a numberless snippet — 'ok:true' does NOT mean the answer contains usable figures; grounding audits must inspect the payload, not just the flag."
  - "api.chnwt.dev/thai-gold-api/latest is live and cheap to curl — instant ground truth for any 'what did Ada say the gold price was' dispute."
