# Dispatch Outcome: oc-canary-litellm-spend-v3-20270101

## Summary
Read-only analysis of the last 24 hours of LiteLLM gateway usage was completed by querying `LiteLLM_SpendLogs` on `idc02`. Across 44 requested model aliases, there were 3,596 calls (3,562 successes, 34 failures) totaling $7.526794 USD. The top 5 aliases by spend were `gemini-3.5-flash-lite` ($6.495596, 2,014 calls, 2,010/4), `tool-call` ($0.499407, 475 calls, 475/0), `or-gemini-3.5-flash-lite` ($0.428356, 88 calls, 88/0), `chat` ($0.061483, 21 calls, 21/0), and `or-deepseek-v4-flash` ($0.029243, 48 calls, 48/0). Zero aliases showed spend with zero successes.

## Deliverable
- `reports/oc-canary-litellm-spend-v3-20270101.json`

## Verification
Re-run the read-only `psql "$DATABASE_URL"` aggregation query against `LiteLLM_SpendLogs` on `idc02` for `"startTime" >= NOW() - INTERVAL '24 hours'`.

spec_coverage:
  - item: "Report last 24 hours of LiteLLM gateway usage per requested model alias (call counts, success vs failure counts, total USD spend)"
    status: done
    note: "Queried LiteLLM_SpendLogs on idc02; all 44 aliases recorded in reports/oc-canary-litellm-spend-v3-20270101.json"
  - item: "List top 5 aliases by spend"
    status: done
    note: "Included in findings.top_5_by_spend"
  - item: "Flag any alias showing spend with zero successes"
    status: done
    note: "Checked all aliases; 0 aliases had spend > 0 with 0 successes"
  - item: "Deliverable JSON artifact with fields card, host, findings, evidence, recommendation"
    status: done
    note: "Written to reports/oc-canary-litellm-spend-v3-20270101.json"

lessons: []
