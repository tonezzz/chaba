# Gmail old-mail census + tier-C approval report

- **Date:** 2026-12-20
- **Card:** `gmail-old-mail-triage-plan` (OPS-2680, Phase C — SAMPLE-FIRST)
- **Mailbox:** tonezzzz@gmail.com — `in:anywhere older_than:365d`
- **Status:** awaiting Tony's approval — **no mail has been trashed**

## Headline: the card's noise estimate was ~8x too high

| | card estimate | census (extrapolated) |
|---|---:|---:|
| total >1yr (in:anywhere) | 68,798 | 68,799 ids |
| tier-C noise | ~55–60k | **~6,100 live (~880 already trashed)** |
| tier-A records | — | ~3,200 received + ~45k sent |
| tier-B reference | — | ~13,400 received |

**Why the miss:** ~65% of all >1yr mail carries the `SENT` label — it is
Tony's own sent archive (tonezzzz@gmail.com, incl. self-forwards like
Sucuri alerts). The earlier 2,000-msg "2yr-boundary" sample was
inbox-scoped, so it saw only unfiled newsletter noise and never the
sent/personal bulk. Census method: all 68,799 message ids listed
(id-only pages), every-12th systematic sample → 5,734 metadata fetches
(From/Subject/Date/labels), tiered by
`docs/ssot/apps/ssot.apps.mail-triage.yml` via
`scripts/ops/gmail-mail-triage.py`. est = n × 12.

## Received-mail tier totals (>1yr, est)

| tier | sampled n | est msgs | share of received |
|---|---:|---:|---:|
| A Records | 270 | ~3,240 | 13% |
| B Reference | 1,150 | ~13,800 | 57% |
| C Noise (live, not yet trashed) | 510 | **~6,120** | 25% |
| C Noise (already in Trash) | 73 | ~880 | — |

(SENT-labeled rows excluded from the trash decision — 3,726 sampled ≈
44,700 est msgs of self/sent mail, classified tier A
Personal/Sent-Mail. Zero tier-C rows carry the INBOX label.)

## Tier-C approval list — 65 senders, ~6,100 live est msgs

All marketing/social/notification mail. **Zero tier-C rows carry the
INBOX label** — none of it sits in the inbox; it is All-Mail archive
fossil (~880 est already sits in Trash). Top of the list:

| est msgs | sender | span | sample subjects |
|---:|---|---|---|
| 2,100 | `noreply@youtube.com` | 2017-10-11 → 2025-05-26 | • Lectures by Walter Lewin. They will make you ♥ Physics. just uploaded a vid<br>• Chris Ramsay just uploaded a video |
| 792 | `noreply@redditmail.com` | 2021-01-23 → 2025-12-19 | • "My minimal setup"<br>• "should i be worried?" |
| 528 | `microsoft@e-mail.microsoft.com` | 2011-09-13 → 2024-04-15 | • Safeguarding your multi-cloud apps and resources<br>• IT Pro tips to manage Teams effectively - Join our weekly Teams Hour online |
| 480 | `english-personalized-digest@quora.com` | 2022-07-08 → 2024-11-21 | • Why does my husband sit down to urinate?<br>• Can an ex-PR in Singapore get back into PR again? |
| 372 | `newsletter@digitaltrends.com` | 2024-09-03 → 2025-07-10 | • 🤖 OpenAI’s Operator hiccups<br>• Roborock’s new smart vacuums will pick up your socks for you |
| 372 | `noreply@medium.com` | 2020-08-20 → 2025-09-27 | • YOLO Models? Start here. Top 5 Tips for Training YOLO! \| Zain Shariff<br>• The Long Tail Problem in Object Detection: Why Your Model Misses Rare Objec |
| 204 | `email@e-mails.microsoft.com` | 2024-06-28 → 2025-11-05 | • [Webinar] Building a secure foundation for AI use within your organization<br>• You're Invited! Service Reimagined with AI |
| 156 | `hello@mailing.aiprm.com` | 2023-11-04 → 2025-03-08 | • Tony Shape the Future of AI in Your Industry with 1 click 💡<br>• AIPRM |
| 156 | `english-quora-digest@quora.com` | 2024-12-30 → 2025-06-26 | • Does anyone use an Airbus 380 as a private aircraft?<br>• Can I buy a 747? |
| 144 | `hello@mail.grammarly.com` | 2024-08-21 → 2025-08-15 | • Score 50% off any Premium plan<br>• Uh-oh—you might be logged out |
| 132 | `marketing.emails@cloudhq.net` | 2023-01-20 → 2025-06-06 | • How to Send a Father's Day Campaign 🏈💁‍♂️<br>• How to preview Gmail without opening it 🔎 |
| 132 | `noreply@kaggle.com` | 2023-08-11 → 2025-03-13 | • Introducing Meta Kaggle for Code: A New Open Dataset for ML<br>• [Last Call] Register for Google I/O Now |
| 108 | `support@exactmetrics.com` | 2021-01-04 → 2025-02-18 | • GA4 giving you a headache? I'll help 🤕<br>• A big keyword tip for you! |
| 84 | `hello@promo.tops.co.th` | 2023-02-07 → 2023-11-01 | • 💥 โปรฯ ช็อก น็อคทุกดีล!<br>• 7 Fun Days โปรฯ HOT ช็อปเพลิน 🥳 ช็อปเท่าไหร่ รับคะแนนคืนเท่านั้น* |
| 72 | `updates@taskade.com` | 2023-12-05 → 2024-12-23 | • 🤖 New Multi-Chat Threads, Agent Web Search Tool, Text Fields & More!<br>• 🤖 Chat with AI Teams, Instant Projects, New Tables, Microsoft Teams & Disco |
| 72 | `clickupdates@mail.clickup.com` | 2024-11-01 → 2025-08-01 | • What's new in ClickUp: AI Images, Outlook Calendar Integration, List Agents<br>• What's new in ClickUp: member roles, AI updates, guest Chat access, and mor |
| 48 | `feedback@e-mail.microsoft.com` | 2013-03-08 → 2018-02-13 | • There’s still time to tell Microsoft what you think<br>• Help Microsoft focus on customers and partners |
| 48 | `naomi.assaraf@cloudhq.net` | 2015-07-10 → 2016-04-13 | • How to, and Why, Integrate Google Apps with Dropbox for Business<br>• New Feature: Archive Your Microsoft Office 365 Mail |
| 48 | `team@mail.clickup.com` | 2024-10-17 → 2025-09-22 | • Create Dashboards in just a few clicks<br>• Last chance to join the Feature Fest webinar! |
| 48 | `notifications@app.impact.com` | 2019-08-03 → 2023-12-01 | • Network Solutions Affiliate Program Contract Terms Changed |
| 48 | `tamanna.yadav@newsletters.analyticsvidhya.com` | 2024-12-03 → 2025-04-07 | • AI Agents: The future of technology is here<br>• The Agentic AI Roadmap Everyone’s Talking About |
| 36 | `curiosity-noreply@quora.com` | 2022-09-29 → 2023-10-29 | • More related to "How bad did people smell in Ancient Greece?"<br>• More related to "Is there a single word for attention seeker?" |
| 36 | `info@glassdoor.com` | 2023-09-25 → 2023-10-18 | • 17 Companies Actively Hiring in October<br>• Is your company monitoring you? |
| 36 | `ae-market.ae0@deals.aliexpress.com` | 2025-08-19 → 2025-09-01 | • มันกำลังขายดีมาก ๆ : Bimawen จอมอนิเตอร์แบบพกพา OLED 13.3นิ้วพร้อมหน้าจอ FH<br>• ประหยัดสุดคุ้มกับ Choice เท่านั้น |
| 36 | `transaction@notice.aliexpress.com` | 2024-11-23 → 2024-11-30 | • คำสั่งซื้อ 1109183929934475 : อยู่ในประเทศ/เขตปกครองของคุณ<br>• คำสั่งซื้อ 1109183929934475 : นำส่งแล้ว |
| 36 | `notifications@sitechecker.pro` | 2024-10-22 → 2024-11-17 | • Full-scale project or one-time site audit: how to choose?<br>• Reduce the risk of losing Google search traffic 👀 |
| 36 | `promotion@aliexpress.com` | 2024-11-19 → 2025-06-04 | • Get US $7.20 off your order<br>• Get US $1.00 off your order |
| 36 | `mail@messages.impact.com` | 2018-08-16 → 2022-09-19 | • Important Update: Moving to Everflow!<br>• Quick tips on your Affiliate Disclosure Requirements |
| 36 | `ae-sales.promotion07@mail.aliexpress.com` | 2025-03-01 → 2025-03-12 | • มันกำลังขายดีมาก ๆ : 7-in-1 USB C Docking Station สําหรับ Steam Deck Ninten<br>• เพิ่งออกใหม่ : USB ฮับ, , จอภาพ และอุปกรณ์เสริม |
| 36 | `hello@woo.com` | 2023-12-07 → 2024-05-15 | • What you need to reach your goals (plus pizza) 🍕<br>• The little things that bring your customers joy |
| 24 | `best-info04.a6@deals.aliexpress.com` | 2025-04-01 → 2025-04-08 | • ทุกคนกำลังช้อปเทคโนโลยีนี้<br>• สินค้าอิเล็กทรอนิกส์ที่ล้ำไปอีกขั้น |
| 24 | `email@e-mail.microsoft.com` | 2012-02-09 → 2012-05-07 | • You’ll ♥ these apps, games, and phones<br>• Meet the TITAN II, get must-have games, free music & ringtones |
| 24 | `recommendations@discover.pinterest.com` | 2023-06-25 → 2023-12-09 | • Backyard for Tony<br>• We’re updating some of our policies |
| 24 | `sakshi.raheja@newsletters.analyticsvidhya.com` | 2025-06-20 → 2025-10-08 | • Tony, here's your roadmap to mastering GenAI and Agentic AI<br>• Tony, 100% Scholarship Offer Just For You! |
| 24 | `pinbot@explore.pinterest.com` | 2018-09-04 → 2018-10-09 | • What's getting the most love on Pinterest right now?<br>• You've got 18 new ideas waiting for you! |
| 24 | `list@list.aiprm.com` | 2023-08-31 → 2023-09-21 | • AIPRM Prompt Spotlight: Elevate Your Review Responses<br>• AIPRM Prompt Spotlight: AIPRM Prompt Spotlight: Midjourney Prompt Generator |
| 24 | `notifications@outreach.impact.com` | 2025-09-08 → 2025-11-20 | • Getting Started with the Network Solutions Affiliate Program<br>• Network Solutions Rebrand – Updated Look, Logo & Assets |
| 24 | `ae-market.notice07@mail.aliexpress.com` | 2024-11-26 → 2024-12-04 | • เพื่อจับคู่กับสิ่งที่คุณซื้อ |
| 24 | `ae-market.sale07@mail.aliexpress.com` | 2024-11-24 → 2024-12-02 | • ช้อปตอนนี้เพื่อการประหยัดครั้งใหญ่<br>• อุปกรณ์ตกปลา |
| 12 | `survey@e-mail.microsoft.com` | 2019-08-28 → 2019-08-28 | • คุณมีเวลาสัก 3 นาทีเพื่อร่วมแบ่งปันความคิดเห็นของคุณกับ Microsoft หรือไม่ |
| 12 | `ae-newsletter05.a3@deals.aliexpress.com` | 2025-06-22 → 2025-06-22 | • เพิ่งมาถึง : สินค้าใหม่ที่มีคะแนนสูง |
| 12 | `googlecommunityteam-noreply@google.com` | 2025-02-26 → 2025-02-26 | • Tony, try Google AI to simplify your day to day |
| 12 | `sketchup@email.trimble.com` | 2024-11-13 → 2024-11-13 | • Ready for major deals on SketchUp? |
| 12 | `best-info04.a1@deals.aliexpress.com` | 2025-05-07 → 2025-05-07 | • เพื่อจับคู่กับสิ่งที่คุณซื้อ |
| 12 | `ae-market.promotion01@mail.aliexpress.com` | 2025-01-19 → 2025-01-19 | • การขับขี่ของคุณกำลังคอยอยู่ |

…plus ~20 tail senders <300 est each (pinterest pinbots, impact.com
affiliate mail, trimble/sketchup, glassdoor, tops.co.th, woo.com,
me-qr, nightcafe, sitechecker, driveuploader, buildship, speechify,
choosemuse, elevenlabs-marketing, etc. — full machine-readable list:
`/tmp/gmail-triage/tier-c-senders.json` on idc02; regenerate with
`scripts/ops/gmail-mail-triage.py census --in <census.jsonl>`).

## Tier-A spot-check — what must survive (verify post-trash)

| topic | est | examples seen in census |
|---|---:|---|
| Finance/Bank-Statements | ~1,128 | Citigroup eStatements, KBank, TTB, KTC |
| Finance/Receipts-Invoices | ~756 | MEA e-receipts/tax invoices, TNS trade confirms, AWS/GoDaddy receipts |
| Finance/Investments | ~84+ | KAsset trade confirmations (ซื้อ/ขาย units) |
| Accounts/Security | ~204 | Google "Security alert", account-recovery notices |
| Work/Clients | ~1,056 | star-board.com client mail (WindSuf/warranty threads) |
| Work/Infrastructure | ~12 | Cloudflare login tokens, readyidc |
| Personal/Sent-Mail | ~44,700 | own sent archive — never in scope |

## Borderline — Tony's call (NOT in the trash list; stays tier B)

- **`unknown.email` ~2,520 est** — 2009–2012 SMS-gateway notifications
  ("SMS with INN-BIZ" ×119, KBank, Citibank, Settrade, AIS, MEA,
  Homepro). Stale one-line texts; bank-named ones are technically
  account notices. Recommend tier-C-leaning but kept B pending call.
- **Personal correspondents ~1,300 est** — individual
  @gmail/@hotmail/@yahoo addresses (aorandtuk, l.tukatuka, mynamepom,
  pravith1144, mamablue_poo…) — 2011-era trading/family mail. Kept B;
  promote to A/Personal if they are your own alt addresses.
- **host01.tklapp.com ~960 est** — own server's daily disk summaries
  (2016–2018). Log noise but first-party; kept B.
- **Work-history domains** (star-board already A; scis.co.th research,
  arvixe/codero/networksolutions hosting, enabled.com-era) — kept B/A.

## Proposed execution (post-approval)

1. Apply marker label `Triage/Trash-2026-12` to approved senders' mail
   (reversible undo path), then send digest-summary email+TG of what
   was trashed per sender.
2. Trash in overnight paced batches (batchModify 500/chunk, sleeps;
   same quota discipline as gmail-mail-archive.py). ~7k msgs ≈ 1–2h.
3. Gmail Trash = 30-day recovery window — the real safety net.
4. Spot-check tier-A above survives (search `from:citibank OR
   from:mea.or.th OR from:kasikornbank` post-run).
5. Phase B (`gmail-mail-digest.py` generalization) + Phase D steady
   state proceed under `digest-engine-multi-source` — this backfill
   does not depend on it.

## Artifacts

- Rules: `docs/ssot/apps/ssot.apps.mail-triage.yml` (this branch)
- Census tool: `scripts/ops/gmail-mail-census.py` (id census + stride
  sample + sender/domain report; resumable, `--shuffle-seed` keeps
  partial runs date-uniform)
- Triage engine: `scripts/ops/gmail-mail-triage.py` (`check` fixtures
  21/21, `census` tier histogram, `classify` stdin)
- Raw sample: `/tmp/gmail-census-365d.jsonl` on tony-dell (5,734 rows)
