# DevJev — concrete slice (P0b + skeleton; not a trained unit)

Concept: `ncm-code-blocks/devjev-concept.md`. **No DevJev unit is trained.**
This directory is **§17 steps 1 + 2** only: capability spec + schemas +
**deterministic renderer + verifier skeleton** with **injected bad-case tests**.
**No code execution, no network, no secrets, no adoption, no promotion.**

**Accepted by user 2026-12-01 ("very good plan, let's proceed"):**
- **T0** baseline (deterministic render + verified params; not free-form code)
- **DevJev** = JevTeam-fed **sub-nest** under DevNest (JevNest-style)
- **P1 first task family** = `code-block-assemble` on the 71-pack corpus
  (concept §17 step 4 — **not started**; no training run; no gates pre-registered
  into a live run yet)

## Files

- `devjev.spec.yml` — **capability spec v0** (honest; what current DevJev can /
  cannot do; measured substrate vs no DevJev-unit numbers; gates).
- `requirement.schema.json` — designer **requirement** schema (§9).
- `parameter.schema.json` — typed **parameter** schema (§5).
- `block.schema.json` — prepared **block** schema (§4).
- `renderer.py` — **deterministic renderer** `render(block, params) -> pack.yml`
  (§6.3): two-phase structure→content; `{{slot}}` (+ `{slot}` alias); source
  precedence (§5.2); `dest` routing; `timeout`/`needs`; **no authority keys;
  no secrets; non-executing until verified**; same input → byte-identical output.
- `verifier.py` — **ordered verifier** (§6.4): schema → compat → guard →
  static → contract; `verify_sequence` cross-block; **never runs**; contract
  success ≠ executable.
- `selftest.py` — **27 checks**: clean render+verify, **clean replay**,
  determinism, secret-reference, **injected bad cases** (unknown/missing param,
  type, range, enum, secret value, unresolved placeholder, empty produces,
  missing contract key, authority key, secret in output, timeout unset, invalid
  shell, compat requires/cycle, sequence ordering).
- `devjev.py` — tiny CLI (`render` / `verify`; renders + verdict; no execution).
- `preregistration-p0-p1.md` — **pre-registered** P0 reproduce + P1 first-unit
  gates/floors **before any training/promotion**; **no run started; no result**;
  P0 cannot run now (JEV `127.0.0.1:8017` down).

## Run

```bash
python3 selftest.py                 # 27/27
python3 devjev.py render BLOCK.json --params P.json --out OUTDIR
```

## Honest scope / not done

- **P0 reproduce NOT run** (composition lane needs JEV `127.0.0.1:8017` +
  rolecond model + provider; service down; concept §17 step 3 stays pre-registered).
- **P1 NOT run; no DevJev unit trained**; no ECE/floors measured for a unit.
- **T1/T2/T3** not built; T3 separate pre-registered research.
- P1 spec floors in `devjev.spec.yml` are **placeholder floors to pre-register
  before training**, not measured results.
- Wiki-education update **prepared**; publish is card-gated (see LEARNING.md).

No secrets. No authority keys. No adoption. No spend.
