# Dispatch outcome — news-sentiment-xau-thai (OPS-2323)

**Card:** news-sentiment-xau-thai · **Branch:** dispatch/20261213-164132-follow-up-to-ops-2291-news-sen · **Commit:** 2bf5493acc5 (on merge 6dd37c10149 of OPS-2291's unmerged branch)

## Sequencing note (important)

Card spec said SEQUENCE AFTER OPS-2291 merges. It had **not** merged —
its auto-merge was rejected non-fast-forward and merge-sweep found no
session (card `news-sentiment-thai-coverage` sits in review with a
"MERGE-READY but unmerged" comms note). Rather than wait, I merged
`origin/dispatch/20261213-131131-problem-verified-2026-12-13-in` into
this worktree and built xau on top of the feeds-list structure.
Consequence: **this branch carries OPS-2291's two commits** — if it
merges first, OPS-2291's own branch merge becomes a no-op; if
OPS-2291 merges first, this is a clean merge. Either way no conflicts.
OPS-2291's card can still close once either branch lands.

## What changed

`experiments/gold-thb-usd-causality/news_sentiment.py` (+ README, + jobs
trail `docs/ssot/jobs/lab/2026-12-13-news-sentiment-xau-thai.yml`):

- **xau gains a TH:th feed** mirroring the OPS-2291 pattern:
  `hl=th&gl=TH&ceid=TH:th`, query `ราคาทอง OR ทองคำ OR สมาคมทองคำ`,
  merged into the same headline pool (design (a) — no separate asset).
  `require_any=["ทอง","gold","xau"]` (ทอง substring-covers ทองคำ/
  ราคาทอง/ทองแท่ง/ทองรูปพรรณ/สมาคมทองคำ); `drop_title_re` removes
  direction-neutral stats roundups (`ขึ้น-ลง`/`ลง-ขึ้น` patterns —
  thansettakij publishes one daily) and listing traps
  (`ทองคำขึ้นทะเบียน` would false-bull via anchored `ทองคำขึ้น`).
- **`BULL/BEAR_XAU_TH` lexicons** — same substring-on-raw-title
  mechanism; direction words over topic mentions (คงที่/ไม่ขยับ/
  ทรงตัว/ผันผวน score 0 by absence). Choices verified on a 7-day
  live sample (~89 items, dist 0:34/+1:24/-1:31):
  - **Bare ขึ้น/ลง excluded** — tested both ways: bare ขึ้น fires in
    every up-compound AND systematically cancelled Fed-hike items
    (`ขึ้นดอกเบี้ย` -1 vs `ขึ้น` +1 → 0 instead of -1, seen on 4 live
    headlines); bare `ลง` has the `ลงทุน` ("investment") false-friend.
    Compound/anchored forms carry signal instead (เพิ่มขึ้น, ทองร่วง,
    ลดลง, ปรับลด, session wraps เปิดตลาดบวก/ปิดตลาดร่วง…).
  - **บาทอ่อน/บาทแข็ง excluded** — THB-asset terms, ambiguous vs
    USD-XAU (they usually explain the local baht-price move, not
    oppose it). `ดอลลาร์อ่อน/แข็ง` kept — dollar-vs-gold is
    unambiguous. Rate phrases **ungated** (any-CB easing bull /
    tightening bear — no BOT-vs-Fed inversion for gold, unlike thb).
- **Lookback kept at 30h** (documented choice): the Thai gold feed is
  *dense* (~26 items/30h — multiple shop-price updates daily), unlike
  thin thb/set. Merged pool saturates MAX_HEADLINES → post-seam xau is
  Thai-retail-dominated (~20/30 observed). Caveat recorded: Thai
  reports are baht RETAIL prices co-moving with USD spot but embedding
  USD/THB — the series is Thai gold sentiment, not pure spot direction.
- **llm_factors** extended so the LLM scorer knows Thai retail reports
  quote the local baht price co-moving with spot.
- **Seam documented** in docstring + jobs trail: xau construct changes
  at this merge; eval splits pre/post at first post-merge CSV row;
  JSONL `lang`/`pub` fields identify Thai records. Lands one
  dispatch-cycle after the thb/set seam.

## Evidence (--dry-run, idc02, 2026-12-13)

- `xau n=30 score=+0.133 scorer=lexicon` — pool = **20 th + 10 en**
- Thai titles score non-zero both directions: `ทองคำทะยาน 2.1%…` +1,
  `เฟดส่งสัญญาณขึ้นดอกเบี้ย` -1, `ปิดตลาดปรับขึ้น 250 บาท` +1,
  `ทองคำร่วง 800 บาท` -1; topic-only/คงที่/ผันผวน → 0
- Unit checks: retail down/up → -1/+1; `บาทอ่อน+ดอลลาร์แข็ง+ทองคำร่วง`
  → -1 (บาท ignored); drop_title_re verified dropping stats-roundup
  and `ทองคำขึ้นทะเบียน` titles
- thb/set dry-run unchanged (n=27/-0.111, n=30/-0.400) — no regression

## How to verify

- `cd experiments/gold-thb-usd-causality && python3 news_sentiment.py --dry-run xau` — Thai headlines with non-zero scores
- After merge, first tony-dell run writes the seam row to `data/news_sentiment_xau.csv` (+ legacy mirror) and `data/news_headlines_2026-12.jsonl` records with `"lang":"th"`
- `python3 -c "import news_sentiment as ns; print(ns.lexicon_scores(ns.ASSETS['xau'],[{'title':'ทองคำร่วง 800 บาท'}]))"` → -1

lessons:
- Dispatch cards that say "sequence after X merges" may find X still unmerged — merging the prior dispatch branch into your worktree is the clean carry-forward (its commits become ancestors; whichever merges last wins).
- Thai substring lexicons: bare direction words are traps — ขึ้น cancels rate-hike items (it appears inside up-compounds AND ขึ้นดอกเบี้ย), ลง collides with ลงทุน; compound + asset-anchored forms give better precision.
- Google News Thai retail-price reports follow a template (ราคาทองวันนี้ <date> เปิดตลาด/ปิดตลาด <dir> <amt> บาท) — anchored phrases miss because dates sit between asset and direction; unanchored compounds are required, gated by feed require_any=ทอง.
- Both-directions-in-one-title stats roundups (เช็คสถิติการปรับขึ้น-ลง) need drop_title_re — the +/-1 lexicon can't net them when only one side has a listed phrase.
- Pre-existing en-lexicon substring artifacts observed: 'once again' contains 'gain' → false +1; 'fell' isn't covered by 'fall'. Not fixed (would move the en scoring seam) — candidate lexicon-hygiene card.
