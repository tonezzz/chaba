#!/usr/bin/env python3
"""Deflated Sharpe ratio / multiple-testing bar (card
edge-exhaust-registry-multiple-testing, BEN-2540).

Implements the Bailey & Lopez de Prado (2014) deflated Sharpe ratio:
given N scored trials and a strategy's return moments, the Sharpe it
must show to be significant at 5% after correcting for selection bias.

Math (per-period units throughout):

  SR_p  = annualized Sharpe / sqrt(periods_per_year)
  T     = number of return observations (periods)
  V0    = 1 / (T - 1)                      # Var[SR_hat] under SR=0
  E[max] = sqrt(V0) * G(N)                 # expected best-of-N noise Sharpe
  G(N)   = (1 - gamma) * Phi^-1(1 - 1/N) + gamma * Phi^-1(1 - 1/(N*e))
           gamma = 0.5772156649 (Euler-Mascheroni)
  PSR(SR*) = Phi( (SR* - E[max]) * sqrt(T-1)
                  / sqrt(1 - g3*SR* + (g4-1)/4 * SR*^2) )
  DSR    = PSR(observed SR*)  ->  significant at 5% iff DSR >= 0.95

  required_sharpe(): solves PSR(SR_req) = 1 - alpha for SR_req
  (converted back to annualized units).

Also provides bonferroni_sharpe() — the simpler per-trial
p < alpha/N equivalent — and deflated_rho() — the same
expected-max-of-N correction for a correlation statistic
(Fisher-z scale, two-sided handled by caller).

CLI:
    python3 deflated_sharpe.py --n-trials 120 --sharpe 0.63 \
        --periods-per-year 252 --n-obs 2805
"""
import argparse
import json
import math

GAMMA_EULER = 0.5772156649015329
EULER_E = 2.718281828459045
Z95 = 1.6448536269514722          # one-sided 5%


def _norm_ppf(p):
    """Inverse standard normal CDF (Acklam's approximation)."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0,1)")
    a = [-3.969683028665376e+01, 2.209460984245205e+02,
         -2.759285104469687e+02, 1.383577518672690e+02,
         -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02,
         -1.556989798598866e+02, 6.680131188771972e+01,
         -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01,
         -2.400758277161838e+00, -2.549732539343734e+00,
         4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01,
         2.445134137142996e+00, 3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
               ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
                ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / \
           (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


def _norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def expected_max_sharpe(n_trials, n_obs, skew=0.0, kurt=3.0):
    """E[max SR_hat] across n_trials iid trials under the null SR=0,
    in PER-PERIOD Sharpe units. Assumes common n_obs per trial."""
    if n_trials < 1:
        return 0.0
    if n_trials == 1:
        return 0.0
    # Var[SR_hat] under null: moments terms vanish at SR=0 -> 1/(T-1)
    var_sr = 1.0 / (n_obs - 1)
    g = ((1 - GAMMA_EULER) * _norm_ppf(1 - 1.0 / n_trials)
         + GAMMA_EULER * _norm_ppf(1 - 1.0 / (n_trials * EULER_E)))
    return math.sqrt(var_sr) * g


def psr(sr_star, sr_bench, n_obs, skew=0.0, kurt=3.0):
    """Probabilistic Sharpe ratio: P(true SR > sr_bench | observed
    sr_star). All Sharpes in per-period units."""
    denom = math.sqrt(max(1e-12, 1 - skew * sr_star
                          + (kurt - 1) / 4.0 * sr_star * sr_star))
    z = (sr_star - sr_bench) * math.sqrt(n_obs - 1) / denom
    return _norm_cdf(z)


def deflated_sharpe(sr_obs_period, n_obs, n_trials,
                    skew=0.0, kurt=3.0):
    """DSR = PSR with benchmark = E[max SR under the null of N trials].
    sr_obs_period: observed per-period Sharpe. Returns dict."""
    emax = expected_max_sharpe(n_trials, n_obs, skew, kurt)
    d = psr(sr_obs_period, emax, n_obs, skew, kurt)
    return {"sr_obs_period": sr_obs_period, "n_obs": n_obs,
            "n_trials": n_trials, "e_max_sr_period": emax,
            "dsr": d, "clears_5pct": d >= 0.95}


def required_sharpe_period(n_trials, n_obs, alpha=0.05,
                           skew=0.0, kurt=3.0):
    """Minimum per-period Sharpe for DSR >= 1 - alpha, solving
    PSR(SR_req) = 1 - alpha numerically (bisection)."""
    target = 1.0 - alpha
    emax = expected_max_sharpe(n_trials, n_obs, skew, kurt)

    def f(sr):
        return psr(sr, emax, n_obs, skew, kurt) - target

    lo, hi = emax, emax + 20.0 / math.sqrt(n_obs - 1)
    # expand hi until f(hi) > 0
    for _ in range(200):
        if f(hi) > 0:
            break
        hi *= 2
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if f(mid) > 0:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


def bonferroni_sharpe_period(n_trials, n_obs, alpha=0.05,
                             skew=0.0, kurt=3.0):
    """Per-trial significance bar: PSR vs SR=0 at level alpha/N
    (Sidák/Bonferroni). Simpler alternative to DSR."""
    # need P(SR_true>0 | obs) >= 1 - alpha/N  ->  z_obs >= z_{1-alpha/N}
    target_z = _norm_ppf(1 - alpha / n_trials)
    denom_at = math.sqrt(1 + 0.5 * 0.0)  # approx; iterate once below
    sr = target_z / math.sqrt(n_obs - 1)
    for _ in range(50):
        denom = math.sqrt(max(1e-12, 1 - skew * sr
                              + (kurt - 1) / 4.0 * sr * sr))
        sr = target_z * denom / math.sqrt(n_obs - 1)
    return sr


def deflated_rho(rho, n_eff, n_trials, alpha=0.05):
    """Correlation analogue of the DSR: under H0 rho=0 the Fisher
    statistic z = atanh(rho)*sqrt(n_eff-3) is ~N(0,1). The expected
    max |z| across n_trials is G(N); a candidate clears the 5% bar iff
    |z_obs| - E[max] >= z_{1-alpha} (one-sided convention matching the
    Sharpe bar; use abs for two-sided)."""
    if abs(rho) >= 1:
        return {"rho": rho, "z_obs": math.inf, "e_max_z": None,
                "clears_5pct": True}
    z_obs = math.atanh(rho) * math.sqrt(n_eff - 3)
    emax_z = ((1 - GAMMA_EULER) * _norm_ppf(1 - 1.0 / n_trials)
              + GAMMA_EULER * _norm_ppf(1 - 1.0 / (n_trials * EULER_E)))
    # one-sided 5% on |z|: require |z_obs| >= emax_z + z95
    clears = abs(z_obs) - emax_z >= Z95
    return {"rho": rho, "n_eff": n_eff, "n_trials": n_trials,
            "z_obs": z_obs, "e_max_z": emax_z,
            "z_bar": emax_z + Z95, "clears_5pct": clears}


def summarize_candidate(name, sr_ann, periods_per_year, n_obs,
                        n_trials_grid=(50, 120, 400, 1500, 5000)):
    sr_p = sr_ann / math.sqrt(periods_per_year)
    out = {"name": name, "sharpe_ann": sr_ann, "n_obs": n_obs,
           "sr_period": sr_p}
    rows = []
    for n in n_trials_grid:
        emax_p = expected_max_sharpe(n, n_obs)
        req_p = required_sharpe_period(n, n_obs)
        d = psr(sr_p, emax_p, n_obs)
        rows.append({"n_trials": n,
                     "e_max_sharpe_ann": emax_p * math.sqrt(periods_per_year),
                     "required_sharpe_ann": req_p * math.sqrt(periods_per_year),
                     "dsr": d, "clears": d >= 0.95})
    out["by_n_trials"] = rows
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-trials", type=int, required=True)
    ap.add_argument("--sharpe", type=float, required=True,
                    help="annualized Sharpe")
    ap.add_argument("--periods-per-year", type=float, default=252.0)
    ap.add_argument("--n-obs", type=int, required=True)
    ap.add_argument("--skew", type=float, default=0.0)
    ap.add_argument("--kurt", type=float, default=3.0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    sr_p = a.sharpe / math.sqrt(a.periods_per_year)
    res = deflated_sharpe(sr_p, a.n_obs, a.n_trials, a.skew, a.kurt)
    req_p = required_sharpe_period(a.n_trials, a.n_obs, skew=a.skew,
                                   kurt=a.kurt)
    bon_p = bonferroni_sharpe_period(a.n_trials, a.n_obs, skew=a.skew,
                                     kurt=a.kurt)
    out = {
        "sharpe_ann": a.sharpe, "n_obs": a.n_obs,
        "periods_per_year": a.periods_per_year,
        "n_trials": a.n_trials, "skew": a.skew, "kurt": a.kurt,
        "sr_period": sr_p,
        "e_max_sr_ann": res["e_max_sr_period"] * math.sqrt(a.periods_per_year),
        "dsr": res["dsr"], "clears_5pct": res["clears_5pct"],
        "required_sharpe_ann": req_p * math.sqrt(a.periods_per_year),
        "bonferroni_sharpe_ann": bon_p * math.sqrt(a.periods_per_year),
    }
    print(json.dumps(out, indent=1) if a.json else
          "\n".join(f"{k}: {v}" for k, v in out.items()))


if __name__ == "__main__":
    main()
