# Retrieval bench — mddb-semantic vs weaviate-hybrid incl. CMSPage (2027-01-01T02:35:02+0700)

Card `weaviate-cms-pages-bench-arm-mddb-export` (decision doc `docs/ssot/jobs/mddb/2026-12-30-weaviate-cms-pages-dual-store-decision.yml`) · fixture
`fixtures/bench-retrieval-mddb-weaviate.json` (n=68 queries) · raw results `/home/tony/CascadeProjects/dispatch-wt-20270101-020137-remainder-of-weaviate-ada-cms-/docs/reports/bench-retrieval-cms-pages-2027-01-01.json`.

## Verdict (pre-registered decision rule)

**OPTION (a): weaviate-cms beats mddb-semantic on cms subset — file recurring CMSPage sync job**

- CMS subset (`n=18`):
  - `mddb` (bge-m3 vector-only across 4 `ada-cms-pages*` collections): recall@5=0.6667, MRR=0.5296, p50=733.6ms, p95=1209.2ms
  - `weaviate-cms` (`CMSPage` hybrid alpha=0.5, MiniLM-L6-v2 384d): recall@5=0.9444, MRR=0.8302, p50=595.4ms, p95=1588.6ms

## Arms

| arm | endpoint | corpus | query path |
|---|---|---|---|
| mddb (shared) | `http://100.102.134.91:11027/v1/vector-search` × 7 collections | ada-cms-pages, infrastructure-ssot, kb-*, chaba-docs | server-side bge-m3 embed + int8 quantized search + oversample=10 |
| mddb (cms) | `http://100.102.134.91:11027/v1/vector-search` × 4 CMS collections | ada-cms-pages, -kk, -kk-dev, -mn | server-side bge-m3 embed + doc dedupe `(collection,key,lang)` |
| weaviate (shared) | `http://100.123.163.11:8084/v1/graphql` hybrid alpha=0.5 on `SSOTDocument` | expanded KNB-3664 repo docs | `http://100.123.163.11:5000/embed-single` (all-MiniLM-L6-v2 384d) + BM25+vector |
| weaviate-cms | `http://100.123.163.11:8084/v1/graphql` hybrid alpha=0.5 on `CMSPage` | all 4 `ada-cms-pages*` collections (2,307 docs) | `http://100.123.163.11:5000/embed-single` (all-MiniLM-L6-v2 384d) + BM25+vector + dedupe `(collection,key,lang)` |

## CMS subset (`n=18`: 12 original + 6 kk/mn)

| arm | n | recall@5 | MRR | p50 ms | p95 ms | mean ms |
|---|---|---|---|---|---|---|
| mddb-cms | 18 | 0.6667 | 0.5296 | 733.6 | 1209.2 | 718.5 |
| weaviate-cms | 18 | 0.9444 | 0.8302 | 595.4 | 1588.6 | 716.7 |

### CMS subset by language

| lang | arm | n | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|
| en | mddb-cms | 12 | 0.75 | 0.6417 | 713.6 | 1057.4 |
| en | weaviate-cms | 12 | 0.9167 | 0.8426 | 595.4 | 1516.3 |
| th | mddb-cms | 6 | 0.5 | 0.3056 | 733.6 | 1209.2 |
| th | weaviate-cms | 6 | 1.0 | 0.8056 | 537.1 | 1588.6 |

## Shared corpus (`n=50`)

| arm | n | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|
| mddb | 50 | 0.38 | 0.35 | 1737.3 | 5425.1 |
| weaviate | 50 | 0.98 | 0.9017 | 1098.8 | 4422.3 |

## Overall — all scored queries (`n=68`)

| arm | n | recall@5 | MRR | p50 ms | p95 ms | mean ms |
|---|---|---|---|---|---|---|
| mddb | 68 | 0.4559 | 0.3975 | 1209.2 | 4520.9 | 1798.6 |
| weaviate | 68 | 0.9706 | 0.8828 | 905.3 | 4240.9 | 1505.4 |

## Overall by language

| lang | arm | n | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|
| en | mddb | 56 | 0.4643 | 0.4143 | 1230.2 | 4520.9 |
| en | weaviate | 56 | 0.9643 | 0.8874 | 996.6 | 4422.3 |
| th | mddb | 12 | 0.4167 | 0.3194 | 1114.3 | 5425.1 |
| th | weaviate | 12 | 1.0 | 0.8611 | 802.5 | 3239.5 |

## Per-query CMS detail

| id | lang | query | mddb hit@5 (rank) | weaviate-cms hit@5 (rank) |
|---|---|---|---|---|
| c01 | th | แผนแยก ada dev lab บน idc01 ให้แล็บพึ่งตัวเอง | False (None) | True (1) |
| c02 | th | Ada Chaba Devin Tony ทีมทำงานด้วยกันยังไง | True (1) | True (1) |
| c03 | en | ada decision pipeline affirmation token student advisor | True (1) | True (1) |
| c04 | en | ada-pi deploy pipeline origin main single source produc | False (None) | True (1) |
| c05 | en | ada memory recall weaviate assessment tiered design mea | True (1) | True (1) |
| c06 | en | cms page standard landing page format latest section st | False (None) | True (1) |
| c07 | en | direction digest snapshot 2026-12-20 tony ideas stale p | True (5) | True (2) |
| c08 | en | flood digest 2026-12-21 flood report pages list snapsho | True (1) | False (9) |
| c09 | en | finance digest 2026-12-20 market theory benchmark set b | True (1) | True (1) |
| c10 | th | บอร์ดคัมบัง dev kanban ตอนนี้มีการ์ดอะไรบ้าง | True (3) | True (1) |
| c11 | en | kanban brief what needs tony today ranked do first | True (1) | True (1) |
| c12 | en | docs digest 2026-12-20 where things go capture recall m | True (1) | True (1) |
| c13 | th | รถของคุณกุ้ง Honda CR-V สีขาว เฉี่ยวชน ซ่อมเท่าไหร่ | False (None) | True (1) |
| c14 | th | ตั๋วเครื่องบินไปเคปทาวน์ แอฟริกาใต้ ET 609 ที่นั่งผู้โด | True (2) | True (3) |
| c15 | th | กำแพงกล้องทางพิเศษบูรพาวิถี ช่วงบางนา กี่กล้องออนไลน์ | False (None) | True (2) |
| c16 | en | how kaewta kk-ha page publishes to surf-thailand.com pe | False (None) | True (1) |
| c17 | en | trip-capetown planning QC family coverage expected page | True (1) | True (1) |
| c18 | en | thai voice-over dubbing demos yt-live cast recipe local | True (2) | True (2) |
