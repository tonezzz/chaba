# Bank credit channel — fundamental vs price lead-lag

Generated: 2026-12-15 12:40:32.027326

## Quarterly tests (credit YoY z -> sector return, k = 0/1/2 quarters ~= 0/3/6 months)

| credit | follower | k | n | raw r | partial r | dR2 | NW-t | p |
|---|---|---|---|---|---|---|---|---|
| real_estate | property_dev | q+0 | 56 | 0.017 | -0.003 | 0.0000 | -0.02 | 0.9818 |
| real_estate | property_dev | q+1 | 55 | 0.075 | -0.119 | 0.0033 | -0.86 | 0.3887 |
| real_estate | property_dev | q+2 | 54 | 0.133 | -0.019 | 0.0001 | -0.18 | 0.8589 |
| real_estate | construction | q+0 | 52 | 0.110 | -0.016 | 0.0001 | -0.13 | 0.8970 |
| real_estate | construction | q+1 | 52 | 0.160 | 0.083 | 0.0034 | 0.60 | 0.5477 |
| real_estate | construction | q+2 | 52 | 0.188 | 0.118 | 0.0069 | 0.66 | 0.5074 |
| housing_credit | property_dev | q+0 | 56 | 0.159 | -0.101 | 0.0023 | -0.71 | 0.4786 |
| housing_credit | property_dev | q+1 | 55 | 0.114 | -0.087 | 0.0017 | -0.72 | 0.4688 |
| housing_credit | property_dev | q+2 | 54 | 0.083 | -0.119 | 0.0030 | -0.91 | 0.3616 |
| housing_credit | construction | q+0 | 52 | 0.185 | -0.069 | 0.0016 | -0.63 | 0.5265 |
| housing_credit | construction | q+1 | 52 | 0.133 | 0.062 | 0.0018 | 0.57 | 0.5671 |
| housing_credit | construction | q+2 | 52 | 0.029 | -0.048 | 0.0012 | -0.46 | 0.6450 |
| land_credit | property_dev | q+0 | 56 | 0.011 | -0.023 | 0.0001 | -0.23 | 0.8175 |
| land_credit | property_dev | q+1 | 55 | 0.056 | -0.047 | 0.0005 | -0.40 | 0.6927 |
| land_credit | property_dev | q+2 | 54 | 0.139 | 0.071 | 0.0011 | 0.76 | 0.4501 |
| hire_purchase | retail | q+0 | 56 | 0.234 | 0.040 | 0.0006 | 0.27 | 0.7861 |
| hire_purchase | retail | q+1 | 55 | 0.188 | 0.018 | 0.0001 | 0.16 | 0.8699 |
| hire_purchase | retail | q+2 | 54 | 0.137 | 0.009 | 0.0000 | 0.07 | 0.9461 |
| hire_purchase | tourism | q+0 | 56 | 0.306 | 0.066 | 0.0014 | 0.47 | 0.6392 |
| hire_purchase | tourism | q+1 | 55 | 0.298 | 0.160 | 0.0100 | 1.20 | 0.2298 |
| hire_purchase | tourism | q+2 | 54 | 0.234 | 0.169 | 0.0113 | 1.49 | 0.1361 |
| personal_cons_total | retail | q+0 | 56 | 0.259 | 0.023 | 0.0002 | 0.16 | 0.8765 |
| personal_cons_total | retail | q+1 | 55 | 0.212 | 0.035 | 0.0004 | 0.32 | 0.7466 |
| personal_cons_total | retail | q+2 | 54 | 0.164 | 0.035 | 0.0004 | 0.26 | 0.7961 |
| personal_cons_total | food_bev | q+0 | 56 | 0.105 | -0.082 | 0.0032 | -0.51 | 0.6091 |
| personal_cons_total | food_bev | q+1 | 55 | 0.155 | -0.008 | 0.0000 | -0.04 | 0.9655 |
| personal_cons_total | food_bev | q+2 | 54 | 0.099 | -0.043 | 0.0010 | -0.24 | 0.8078 |
| personal_cons_total | tourism | q+0 | 56 | 0.335 | 0.055 | 0.0010 | 0.40 | 0.6909 |
| personal_cons_total | tourism | q+1 | 55 | 0.333 | 0.204 | 0.0161 | 1.35 | 0.1771 |
| personal_cons_total | tourism | q+2 | 54 | 0.263 | 0.202 | 0.0161 | 1.68 | 0.0936 |
| construction | construction | q+0 | 52 | 0.386 | 0.189 | 0.0120 | 1.28 | 0.2008 |
| construction | construction | q+1 | 52 | 0.533 | 0.456 | 0.0999 | 3.14 | 0.0017 |
| construction | construction | q+2 | 52 | 0.419 | 0.320 | 0.0510 | 1.80 | 0.0725 |
| construction | conmat | q+0 | 56 | 0.234 | -0.045 | 0.0008 | -0.31 | 0.7566 |
| construction | conmat | q+1 | 55 | 0.393 | 0.243 | 0.0258 | 1.72 | 0.0862 |
| construction | conmat | q+2 | 54 | 0.344 | 0.111 | 0.0058 | 0.72 | 0.4693 |
| construction | property_dev | q+0 | 56 | 0.370 | 0.162 | 0.0059 | 1.68 | 0.0920 |
| construction | property_dev | q+1 | 55 | 0.352 | 0.097 | 0.0022 | 0.71 | 0.4802 |
| construction | property_dev | q+2 | 54 | 0.327 | -0.030 | 0.0002 | -0.22 | 0.8255 |
| total_loans | banks | q+0 | 56 | 0.012 | -0.323 | 0.0288 | -3.82 | 0.0001 |
| total_loans | banks | q+1 | 55 | 0.051 | -0.220 | 0.0169 | -2.91 | 0.0037 |
| total_loans | banks | q+2 | 54 | 0.112 | -0.056 | 0.0010 | -0.50 | 0.6145 |
| total_loans | property_dev | q+0 | 56 | 0.189 | -0.118 | 0.0031 | -0.55 | 0.5802 |
| total_loans | property_dev | q+1 | 55 | 0.149 | -0.054 | 0.0007 | -0.33 | 0.7408 |
| total_loans | property_dev | q+2 | 54 | 0.161 | -0.053 | 0.0006 | -0.33 | 0.7400 |
| total_loans | construction | q+0 | 52 | 0.247 | -0.054 | 0.0010 | -0.34 | 0.7363 |
| total_loans | construction | q+1 | 52 | 0.243 | 0.163 | 0.0128 | 1.16 | 0.2459 |
| total_loans | construction | q+2 | 52 | 0.123 | 0.019 | 0.0002 | 0.14 | 0.8870 |
| total_loans | retail | q+0 | 56 | 0.284 | 0.050 | 0.0009 | 0.30 | 0.7667 |
| total_loans | retail | q+1 | 55 | 0.191 | 0.041 | 0.0006 | 0.37 | 0.7139 |
| total_loans | retail | q+2 | 54 | 0.100 | -0.115 | 0.0043 | -1.03 | 0.3046 |
| hh_real_estate | property_dev | q+0 | 50 | 0.112 | -0.107 | 0.0024 | -0.74 | 0.4604 |
| hh_real_estate | property_dev | q+1 | 49 | -0.010 | -0.116 | 0.0025 | -0.88 | 0.3811 |
| hh_real_estate | property_dev | q+2 | 48 | 0.041 | -0.072 | 0.0010 | -0.62 | 0.5336 |
| hh_real_estate | construction | q+0 | 46 | 0.108 | -0.125 | 0.0055 | -0.98 | 0.3287 |
| hh_real_estate | construction | q+1 | 46 | -0.062 | 0.030 | 0.0004 | 0.23 | 0.8197 |
| hh_real_estate | construction | q+2 | 46 | -0.033 | -0.006 | 0.0000 | -0.05 | 0.9572 |
| hh_vehicle_hp | retail | q+0 | 50 | 0.028 | -0.075 | 0.0020 | -0.58 | 0.5618 |
| hh_vehicle_hp | retail | q+1 | 49 | -0.099 | -0.114 | 0.0050 | -1.02 | 0.3055 |
| hh_vehicle_hp | retail | q+2 | 48 | 0.023 | -0.011 | 0.0001 | -0.12 | 0.9033 |
| hh_vehicle_hp | tourism | q+0 | 50 | 0.183 | -0.005 | 0.0000 | -0.04 | 0.9704 |
| hh_vehicle_hp | tourism | q+1 | 49 | 0.010 | 0.055 | 0.0013 | 0.43 | 0.6670 |
| hh_vehicle_hp | tourism | q+2 | 48 | 0.042 | 0.090 | 0.0035 | 0.85 | 0.3951 |
| hh_personal | retail | q+0 | 50 | 0.033 | -0.105 | 0.0039 | -0.74 | 0.4577 |
| hh_personal | retail | q+1 | 49 | -0.125 | -0.132 | 0.0068 | -1.23 | 0.2196 |
| hh_personal | retail | q+2 | 48 | 0.010 | -0.003 | 0.0000 | -0.03 | 0.9740 |
| hh_personal | food_bev | q+0 | 50 | -0.027 | -0.116 | 0.0068 | -0.54 | 0.5908 |
| hh_personal | food_bev | q+1 | 49 | -0.095 | -0.094 | 0.0048 | -0.43 | 0.6661 |
| hh_personal | food_bev | q+2 | 48 | 0.158 | 0.219 | 0.0240 | 2.36 | 0.0183 |
| hh_personal | tourism | q+0 | 50 | 0.201 | -0.035 | 0.0004 | -0.24 | 0.8072 |
| hh_personal | tourism | q+1 | 49 | 0.012 | 0.083 | 0.0030 | 0.62 | 0.5347 |
| hh_personal | tourism | q+2 | 48 | 0.028 | 0.103 | 0.0046 | 0.99 | 0.3200 |
| hh_creditcard | retail | q+0 | 50 | -0.178 | -0.118 | 0.0050 | -1.07 | 0.2867 |
| hh_creditcard | retail | q+1 | 49 | -0.269 | -0.141 | 0.0077 | -1.06 | 0.2880 |
| hh_creditcard | retail | q+2 | 48 | -0.043 | 0.118 | 0.0052 | 0.66 | 0.5111 |
| hh_creditcard | banks | q+0 | 50 | -0.216 | -0.218 | 0.0144 | -1.87 | 0.0609 |
| hh_creditcard | banks | q+1 | 49 | -0.391 | -0.298 | 0.0339 | -2.33 | 0.0200 |
| hh_creditcard | banks | q+2 | 48 | -0.342 | -0.341 | 0.0447 | -2.23 | 0.0258 |
| hh_total | retail | q+0 | 50 | 0.032 | -0.101 | 0.0036 | -0.75 | 0.4560 |
| hh_total | retail | q+1 | 49 | -0.095 | -0.114 | 0.0050 | -1.04 | 0.3002 |
| hh_total | retail | q+2 | 48 | 0.036 | -0.012 | 0.0001 | -0.13 | 0.8969 |
| hh_total | banks | q+0 | 50 | -0.060 | -0.242 | 0.0176 | -2.45 | 0.0143 |
| hh_total | banks | q+1 | 49 | -0.162 | -0.220 | 0.0185 | -1.95 | 0.0507 |
| hh_total | banks | q+2 | 48 | -0.072 | -0.148 | 0.0084 | -1.48 | 0.1382 |

## Monthly tests (rid-160 Individuals credits -> sector, lags 1-6m)

| follower | best lag | pc | t | p |
|---|---|---|---|---|
| retail | m+4 | 0.087 | 0.94 | 0.3489 |
| food_bev | m+1 | -0.044 | -0.44 | 0.6572 |
| tourism | m+4 | 0.147 | 2.03 | 0.0420 |
| banks | m+6 | -0.117 | -2.10 | 0.0355 |
| property_dev | m+6 | -0.022 | -0.24 | 0.8089 |
| construction | m+4 | 0.214 | 1.87 | 0.0618 |

## Verdict

construction-sector credit growth (BOT EC_MB_033, ISIC Rev.3+Rev.4 merged 2004Q1-2025Q2) leads the SET construction/econ-group index at +1 quarter (partial r=+0.46, NW-t=3.1, FDR-significant): credit expansion precedes construction-sector equity returns by ~1 quarter. Real-estate / housing / land credit show NO lead over property_dev at any lag — the OPS-2446 price-channel lead (banks->property_dev) is NOT confirmed by the aggregate credit fundamental at quarterly frequency. total_loans growth is NEGATIVELY associated with contemporaneous bank-sector returns (pc=-0.32) — aggregate credit booms coincide with bank underperformance (risk/NIM concerns), not the opposite. Household-purpose credits (EC_MB_040_S2) show weak negative links to banks; no consumer-sector confirmation either. CALIBRATION PROPOSAL: wire BOT construction-credit YoY (EC_MB_033_S3/S2 merged series, quarterly, ~1-2m publication lag) into the OPS-2390 verdict-trigger checks as a watch metric for construction-sector cards: credit-growth z > +1 sustained 2 quarters precedes construction-index strength at ~1q lead. Harvest is already scripted (live/bot_credit_harvest.py); refresh monthly via the same range-POST path. Do NOT wire real-estate/housing/land credit as a property_dev trigger — the fundamental channel is absent there despite the OPS-2446 price lead.

| pair | lag | partial r | NW-t | p | n |
|---|---|---|---|---|---|
| total_loans->banks | q+0 | -0.323 | -3.82 | 0.0001 | 56 |
| construction->construction | q+1 | 0.456 | 3.14 | 0.0017 | 52 |
| total_loans->banks | q+1 | -0.220 | -2.91 | 0.0037 | 55 |

## Caveats

- ISIC sector-detail is quarterly 2004-2025 (Rev.3+Rev.4 merged); monthly exists only 2024-07+ for ISIC, but debtor-type monthly credits (rid-160) span 2004-01..2025-06 — used for the monthly Individuals test
- BOT publication lag ~1-2 months after quarter end; lag-0 test is contemporaneous association not tradable
- sector membership PIT for index membership; sector labels are a current snapshot (industry_linkage caveat)
