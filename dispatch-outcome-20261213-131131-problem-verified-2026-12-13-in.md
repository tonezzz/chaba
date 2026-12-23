# Dispatch outcome — news-sentiment-thai-coverage (OPS-2291)

**Card:** news-sentiment-thai-coverage · **Branch:** dispatch/20261213-131131-problem-verified-2026-12-13-in · **Commit:** 2a73e4f116b (rebased onto origin/master incl. pub-ts 970234c0a43)

## What changed

`experiments/gold-thb-usd-causality/news_sentiment.py` (+ README, + jobs trail `docs/ssot/jobs/lab/2026-12-13-news-sentiment-thai-coverage.yml`):

- **Design (a) chosen** — TH:th feeds merged into the SAME thb/set headline pool (not separate assets/CSVs). ASSETS entries now carry a `feeds` list; each feed has its own query/hl/gl/ceid/lang/require_any/require_re/drop_title_re. thb/set each have en (TH:en, unchanged) + th (hl=th&gl=TH&ceid=TH:th, gn-fin-th-th query shape) feeds.
- **Thai scoring in lexicon mode** (chose lexicon over llm-required so the daily chain never stalls): `BULL/BEAR_{THB,SET}_TH` substring-match the raw lowercased title, summed with the English pass, clipped [-1,+1]. Bare ขึ้น/ลง excluded (ขึ้นทะเบียน/ลงทะเบียน traps verified 0). LLM path unchanged — prompt now notes mixed en/th input.
- **`th_rules` context gate**: thb BOT rate phrases (ลดดอกเบี้ย/ขึ้นดอกเบี้ย etc.) only count when the title names the BOT (กนง|ธนาคารแห่งประเทศไทย|แบงก์ชาติ-not-foreign) — unanchored they'd score Fed/HK/BOJ news with inverted direction. set rate phrases unconditional (any-CB tightening is equity-bearish anyway).
- **Per-language filtering**: thb-th require_any = บาท|ค่าเงิน|แบงก์ชาติ|ธนาคารแห่งประเทศไทย|กนง; set-th require_re demands a Thailand anchor (หุ้นไทย/ตลาดหลักทรัพย์/SET50/SET + ดัชนีหุ้น/ตลาดหุ้น with foreign-region lookahead rejecting ตลาดหุ้นยุโรป/โตเกียว/เซี่ยงไฮ้/ฮ่องกง etc.).
- **JSONL**: additive `lang` (en|th) per record; merged with pub-ts card's `pub` ISO field after rebasing onto its landing (970234c0a43) — records now {date,asset,title,source,score,pub,lang}.

## Evidence (--dry-run, tony-macbook, 2026-12-13)

- xau n=17 (unchanged), thb n=27 (**21 th + 6 en**, score -0.111), set n=30 (**29 th + 1 en**, score -0.400)
- Thai headlines score non-zero both directions: `บาทกลับมาแข็ง` +1, `กนง.ลดดอกเบี้ย` -1 (thb); `หุ้นไทยเช้านี้เปิดร่วง 15 จุด` -1, `ต่างชาติเทขาย` -1 (set)
- Traps verified: ขึ้นทะเบียน/ลงทะเบียน → 0; เฟดลดดอกเบี้ย → 0 under thb; แบงก์ชาติฮ่องกงขึ้นดอกเบี้ย → 0; ตลาดหุ้นโตเกียว/ออสเตรเลีย/เซี่ยงไฮ้ → rejected by require_re
- Notable finding (documented inline): adding กนง./ดอกเบี้ยนโยบาย to the set QUERY floods the RSS snapshot with evergreen BOT articles — n collapsed 30→2; reverted, require_re BOT anchors kept for fuzzy matches only.

## Seam (for ~2027-01-04 eval)

Adding th feeds changed the thb/set series construct. **Seam = first CSV row written after this branch merges and tony-dell's chaba-repo-sync picks it up** (expected 2026-12-13/14). Pre-seam rows English-only; post-seam rows mix en+th — JSONL `lang` identifies Thai records; `pub` enables point-in-time splits. Scorer-flip seam (if taken) is independent — record both.

## How to verify

- `cd experiments/gold-thb-usd-causality && python3 news_sentiment.py --dry-run thb set` — Thai headlines with non-zero scores in output
- `python3 news_sentiment.py thb set` on tony-dell after merge → `data/news_sentiment_{thb,set}.csv` new row + `data/news_headlines_2026-12.jsonl` records with `"lang":"th"`
- Unit: `python3 -c "import news_sentiment as ns; print(ns.lexicon_scores(ns.ASSETS['thb'],[{'title':'บาทอ่อนค่า'}]))"` → -1

lessons:
- Google News RSS OR-queries: adding high-volume evergreen terms (กนง./ดอกเบี้ยนโยบาย) can crowd fresh items out of the ~100-item snapshot entirely — check n_headlines collapse before/after query edits.
- Thai news require-filters need Thailand anchors, not just market words — ตลาดหุ้น/ดัชนีหุ้น match foreign wraps (ยุโรป/โตเกียว/เซี่ยงไฮ้) whose direction phrases pollute the score; region-exclusion lookahead fixed it.
- แบงก์ชาติ is ambiguous ('central bank of X') — BOT rate phrases need a context gate (th_rules if_re) or Fed/HK news scores inverted for THB.
- Parallel dispatches on the same file: pub-ts landed mid-run — rebase early and merge additive JSONL fields (pub + lang) rather than picking one.
