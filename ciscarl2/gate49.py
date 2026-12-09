"""Gate 49 - small-sample redesign and response to the end-semester review.

Pre-registration: `results/gate49_PREREGISTRATION.md`.

This gate does five things, in the order of the review's priorities:

  P0  censoring-model audit (G(X) vs G(X,A) vs oracle) under arm-dependent
      censoring;
  P1  proportional support floor enforced inside tree construction;
  P2  honest split-half rule selection with a stability requirement;
  P3  simulation matched to ACTG175 (n = 1054, 527/263/264, 9.7% censoring);
  P4  comparison with the constant-ATE / treat-all baselines.

The frozen canonical release is not modified: Gate 49 writes only
`results/gate49_*`.

Usage
-----
    python -m ciscarl2.gate49 --mode real
    python -m ciscarl2.gate49 --mode sim --reps 2 --jobs 2      # smoke
    python -m ciscarl2.gate49 --mode sim --reps 40 --jobs 8
    python -m ciscarl2.gate49 --mode math --reps 20 --jobs 4
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
           "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeRegressor

from . import dgp
from .estimators import (aipw, crossfit_nuisances, ipcw_outcome,
                         phi_on_holdout, truncate_weights, _cox_fit)
from .gate2 import pseudo_outcome
from .gate4d import TSTAR, _delta_for
from .gate19 import _assign_effs, _leaf_table
from .gate22 import _stats
from .rules import eval_rule, extract_leaf_rules, jaccard
from .paths import data_path

DATA = data_path()
ROOT = Path(__file__).resolve().parents[1]
START = 490100
N_SIM = 1054
SUP_FRAC = 0.05
SUP_MIN = 20
B_HALVES = 100
MATCH_J = 0.40
STAB_MIN = 0.20
Z95 = float(norm.ppf(0.95))
E1, E2 = 0.20, 0.15
GAMMA_A_STRESS = 0.60


# ---------------------------------------------------------------------------
# data and split
# ---------------------------------------------------------------------------
def load_real():
    raw = pd.read_csv(DATA)
    d = raw[raw.arms.isin([0, 1])].reset_index(drop=True)
    X = d[dgp.COVARIATES].to_numpy(float)
    A = (d.arms == 1).to_numpy(int)
    T = d.days.to_numpy(float)
    E = d.cens.to_numpy(int)
    idx = np.arange(len(d))
    strat = A * 2 + E
    disc, hold = train_test_split(idx, test_size=0.5, random_state=2024,
                                  stratify=strat)
    val, asm = train_test_split(hold, test_size=0.5, random_state=2025,
                                stratify=strat[hold])
    mu_disc, sd_disc = X[disc].mean(0), X[disc].std(0)
    X = (X - mu_disc) / sd_disc
    return dict(d=d, X=X, A=A, T=T, E=E, disc=disc, val=val, asm=asm,
                mu_disc=mu_disc, sd_disc=sd_disc)


def split_idx(n, A, E, seed):
    idx = np.arange(n)
    strat = A * 2 + E
    disc, hold = train_test_split(idx, test_size=0.5, random_state=seed,
                                  stratify=strat)
    val, asm = train_test_split(hold, test_size=0.5, random_state=seed + 1,
                                stratify=strat[hold])
    return disc, val, asm


# ---------------------------------------------------------------------------
# nuisances and tree
# ---------------------------------------------------------------------------
def fit_nuisances(XD, AD, TD, ED, seed, censor_with_treatment=True):
    mu, G, _, fid, caps, _ = crossfit_nuisances(
        XD, AD, TD, ED, TSTAR, seed=seed, return_folds=True,
        censor_with_treatment=censor_with_treatment)
    G, _ = truncate_weights(G, fid, caps)
    psi = pseudo_outcome(AD, TD, TSTAR, mu, G)
    const = float(aipw(XD, AD, TD, TSTAR, mu, G)[0])
    return dict(mu=mu, G=G, psi=psi, const=const, fold=fid, caps=caps)


def fit_leaves(psi, X, min_leaf, depth=3, seed=0):
    t = DecisionTreeRegressor(max_depth=depth, min_samples_leaf=min_leaf,
                              random_state=seed).fit(X, psi)
    return [dict(cond=c, mask=m) for c, m in
            extract_leaf_rules(t, X, min_leaf)]


def support_floor(n_disc):
    return int(max(SUP_MIN, np.ceil(SUP_FRAC * n_disc)))


# ---------------------------------------------------------------------------
# P2: honest split-half selection on discovery
# ---------------------------------------------------------------------------
def honest_scores(psi, X, A, leaves, B=B_HALVES, seed=0):
    """Score each full-data leaf on held-out discovery halves.

    The rule-defining half never contributes to the score. The pseudo-outcome
    itself was fitted on the whole discovery partition, so this measures
    rule-selection honesty, not nuisance-refit honesty; that limitation is
    stated in the report.
    """
    L = len(leaves)
    scores = np.full((B, L), np.nan)
    match_j = np.full((B, L), np.nan)
    half_floor = max(5, int(np.ceil(0.5 * SUP_FRAC * len(X))))
    for b in range(B):
        tr, te = train_test_split(np.arange(len(X)), test_size=0.5,
                                  random_state=seed + b, stratify=A)
        lb = fit_leaves(psi[tr], X[tr], half_floor, seed=b)
        for j, r in enumerate(leaves):
            best = max(((jaccard(r["mask"], eval_rule(q["cond"], X)), q)
                        for q in lb), key=lambda t: t[0])
            jac, q = best
            if jac < MATCH_J:
                continue
            m = eval_rule(q["cond"], X[te])
            if m.sum() >= 5:
                scores[b, j] = float(psi[te][m].mean())
                match_j[b, j] = jac
    return scores, match_j


def select_honest(scores, match_j, support, means, floor):
    count = np.isfinite(scores).sum(0)
    mj_count = np.isfinite(match_j).sum(0)
    mean_j = np.divide(np.nansum(match_j, axis=0), mj_count,
                       out=np.zeros_like(support, dtype=float),
                       where=mj_count > 0)
    cv_mean = np.divide(np.nansum(scores, axis=0), count,
                        out=np.zeros_like(support, dtype=float),
                        where=count > 0)
    elig = ((count >= STAB_MIN * len(scores)) & (mean_j >= MATCH_J)
            & (support >= floor))
    info = dict(n_match=count, mean_jaccard=mean_j, cv_mean=cv_mean,
                eligible=elig)
    if elig.any():
        cand = np.where(elig)[0]
        # highest held-out mean; ties to more matches, then larger support
        j = max(cand, key=lambda k: (info["cv_mean"][k], count[k], support[k]))
        return int(j), info, "stable"
    ok = support >= floor
    if ok.any():
        j = int(np.nanargmax(np.where(ok, means, -np.inf)))
    else:
        j = int(np.nanargmax(means))
    return j, info, "fallback"


# ---------------------------------------------------------------------------
# evaluation helpers
# ---------------------------------------------------------------------------
def validation_decision(cond, XV, dphi_v):
    m = eval_rule(cond, XV)
    k = int(m.sum())
    if k < 2:
        return dict(n=k, effect=np.nan, se=np.nan, lcb=np.nan,
                    committed=False, mask=m)
    e = float(dphi_v[m].mean())
    se = float(np.sqrt(((dphi_v[m] - e) ** 2).sum()) / k)
    lcb = e - Z95 * se
    return dict(n=k, effect=e, se=se, lcb=lcb, committed=bool(lcb > 0), mask=m)


def delta_inside_outside(cond, XH, dphi):
    m = eval_rule(cond, XH)
    a, b = dphi[m], dphi[~m]
    if len(a) < 5 or len(b) < 5:
        return np.nan, np.nan, np.nan
    d = float(a.mean() - b.mean())
    se = float(np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b)))
    return d, d - 1.96 * se, d + 1.96 * se


def metrics(pred, treated, truth, region, committed):
    k = int(np.asarray(treated).sum())
    n = len(truth)
    per = float(truth[treated].mean()) if (committed and k) else np.nan
    purity = float((treated & region).sum() / k) if k else np.nan
    capture = (float(truth[treated].sum() / truth.sum())
               if (committed and k and truth.sum() > 0) else 0.0)
    delta = (float(truth[treated].mean() - truth[~treated].mean())
             if (committed and 0 < k < n) else np.nan)
    policy = (float(truth[treated].mean() * k / n)
              if (committed and k) else 0.0)
    oracle = float(np.sort(truth)[::-1][:k].mean()) if k else np.nan
    return dict(
        coverage=float(k / n), purity=purity, capture=capture,
        per_treated=per, delta=delta, policy=policy,
        efficiency=(per / oracle if (committed and k and oracle) else np.nan),
        mae=float(np.abs(pred - truth).mean()),
        null=bool(committed and k and np.isfinite(per) and per <= 0.01),
        beneficial=bool(committed and k and np.isfinite(per) and per > 0),
        oracle=oracle,
    )


def eval_method(name, leaves, j, means, sup, XV, dphi_v, XA, dphi_a, truth,
                region, const, committed_override=None):
    v = validation_decision(leaves[j]["cond"], XV, dphi_v)
    committed = v["committed"] if committed_override is None \
        else bool(committed_override)
    tbl_v = _leaf_table(leaves, XV, dphi_v)
    effs = np.array([t["eff"] for t in tbl_v], float)
    ses = np.array([t["se"] for t in tbl_v], float)
    effs = np.where(np.isfinite(effs), effs, const)
    use = effs.copy()
    if not committed:
        use[j] = const
    masks_a = [eval_rule(r["cond"], XA) for r in leaves]
    tbl_a = [dict(cond=leaves[t]["cond"], mask=masks_a[t], eff=use[t],
                  se=ses[t]) for t in range(len(leaves))]
    pred = _assign_effs(tbl_a, XA, use, const)
    treated = masks_a[j] if committed else np.zeros(len(XA), bool)
    mc = metrics(pred, treated, truth, region, committed)
    d, dlo, dhi = delta_inside_outside(leaves[j]["cond"], XA, dphi_a)
    vd, vdlo, vdhi = delta_inside_outside(leaves[j]["cond"], XV, dphi_v)
    return dict(method=name, support=int(sup[j]), conditions=len(leaves[j]["cond"]),
                val_n=v["n"], val_effect=v["effect"], val_se=v["se"],
                val_lcb=v["lcb"], committed=committed,
                val_delta=vd, val_delta_lo=vdlo, val_delta_hi=vdhi,
                assessment_delta=d, assessment_delta_lo=dlo,
                assessment_delta_hi=dhi, **mc)


# ---------------------------------------------------------------------------
# P0: censoring-model audit
# ---------------------------------------------------------------------------
def _sim_cfg():
    pool = dgp.load_covariate_pool(DATA)
    raw = pd.read_csv(DATA)
    raw = raw[raw.arms.isin([0, 1])]
    Xr = raw[dgp.COVARIATES].to_numpy(float)
    mu, sd = Xr.mean(0), Xr.std(0)
    names = ("cd40", "age", "karnof", "wtkg")
    cuts = {n: float(raw[n].median()) for n in names}
    idx = {n: dgp.COVARIATES.index(n) for n in names}
    lam0 = dgp.lambda0_for_target_survival(pool, target=0.735)
    return dict(pool=pool, mu=mu, sd=sd, cuts=cuts, idx=idx, lam0=lam0)


def sim_regions(X, cfg):
    mu, sd, cuts, idx = cfg["mu"], cfg["sd"], cfg["cuts"], cfg["idx"]
    R1 = ((X[:, idx["cd40"]] < (cuts["cd40"] - mu[idx["cd40"]]) / sd[idx["cd40"]])
          & (X[:, idx["age"]] > (cuts["age"] - mu[idx["age"]]) / sd[idx["age"]]))
    R2 = ((X[:, idx["karnof"]] < (cuts["karnof"] - mu[idx["karnof"]]) / sd[idx["karnof"]])
          & (X[:, idx["wtkg"]] < (cuts["wtkg"] - mu[idx["wtkg"]]) / sd[idx["wtkg"]]))
    return R1, R2


def sim_arm_censoring(X, A, lam_c0, lam0, gamma_A, rng, e1, e2):
    lp0 = X @ dgp.BETA
    lp1 = lp0 - np.maximum(e1, e2)
    lamT = lam0 * np.exp(np.where(A == 1, lp1, lp0))
    T = rng.exponential(1.0 / np.maximum(lamT, 1e-12))
    lamC = lam_c0 * np.exp(X @ dgp.GAMMA + gamma_A * (A == 0))
    C = rng.exponential(1.0 / np.maximum(lamC, 1e-12))
    Tobs = np.minimum(T, C)
    E = (T <= C).astype(int)
    S0 = np.exp(-lam0 * np.exp(lp0) * TSTAR)
    S1 = np.exp(-lam0 * np.exp(lp1) * TSTAR)
    return dict(Tobs=Tobs, E=E, S0=S0, S1=S1)


def calibrate_censoring(cfg, gamma_A, target=0.097, seed=99):
    pool, lam0 = cfg["pool"], cfg["lam0"]
    rng0 = np.random.RandomState(seed)
    Xp = pool[rng0.choice(len(pool), 6000, replace=True)]
    R1, R2 = sim_regions(Xp, cfg)
    s0 = np.exp(-lam0 * TSTAR * np.exp(Xp @ dgp.BETA))
    e1 = np.where(R1, _delta_for(E1, s0), 0.0)
    e2 = np.where(R2, _delta_for(E2, s0), 0.0)

    def frac(lc):
        rng = np.random.RandomState(seed)
        A = rng.binomial(1, 0.5, len(Xp))
        d = sim_arm_censoring(Xp, A, lc, lam0, gamma_A, rng, e1, e2)
        return float(np.mean((d["Tobs"] <= TSTAR) & (d["E"] == 0)))

    lo, hi = 1e-7, 5e-2
    for _ in range(50):
        mid = float(np.sqrt(lo * hi))
        if frac(mid) < target:
            lo = mid
        else:
            hi = mid
    return float(np.sqrt(lo * hi))


def censoring_arm_coef():
    d = load_real()
    Z = np.column_stack([d["X"][d["disc"]], d["A"][d["disc"]]])
    _, beta, _ = _cox_fit(Z, d["T"][d["disc"]], (d["E"][d["disc"]] == 0).astype(int),
                          TSTAR)
    return float(beta[-1])


def censor_audit_rep(rep, cfg, lam_c0, gamma_A):
    rng = np.random.RandomState(START + rep)
    pool, lam0 = cfg["pool"], cfg["lam0"]
    X = pool[rng.choice(len(pool), N_SIM, replace=True)]
    R1, R2 = sim_regions(X, cfg)
    s0 = np.exp(-lam0 * TSTAR * np.exp(X @ dgp.BETA))
    e1 = np.where(R1, _delta_for(E1, s0), 0.0)
    e2 = np.where(R2, _delta_for(E2, s0), 0.0)
    A = rng.binomial(1, 0.5, N_SIM)
    sim = sim_arm_censoring(X, A, lam_c0, lam0, gamma_A, rng, e1, e2)
    T, E, truth = sim["Tobs"], sim["E"], sim["S1"] - sim["S0"]
    true_ate = float(truth.mean())

    rows = []
    for model in ("none", "X", "XA", "oracle"):
        if model == "none":
            mu, G, _, fid, caps, _ = crossfit_nuisances(
                X, A, T, E, TSTAR, seed=START + rep, return_folds=True,
                censor_with_treatment=False)
            G = np.ones(len(X))
        elif model == "X":
            mu, G, _, fid, caps, _ = crossfit_nuisances(
                X, A, T, E, TSTAR, seed=START + rep, return_folds=True,
                censor_with_treatment=False)
            G, _ = truncate_weights(G, fid, caps)
        elif model == "XA":
            mu, G, _, fid, caps, _ = crossfit_nuisances(
                X, A, T, E, TSTAR, seed=START + rep, return_folds=True,
                censor_with_treatment=True)
            G, _ = truncate_weights(G, fid, caps)
        else:
            mu, *_ = crossfit_nuisances(
                X, A, T, E, TSTAR, seed=START + rep, return_folds=True,
                censor_with_treatment=False)
            lam_c = lam_c0 * np.exp(X @ dgp.GAMMA + gamma_A * (A == 0))
            G = np.clip(np.exp(-lam_c * TSTAR), 1e-3, 1.0)

        tau, se, phi1, phi0 = aipw(X, A, T, TSTAR, mu, G)
        w = ipcw_outcome(T, TSTAR, G)
        nz = w[w > 0]
        rows.append(dict(
            rep=rep, model=model, true_ate=true_ate, tau=tau, se=se,
            bias=tau - true_ate, cover=bool(abs(tau - true_ate) <= 1.96 * se),
            w_max=float(nz.max()) if nz.size else np.nan,
            w_p99=float(np.percentile(nz, 99)) if nz.size else np.nan,
            ess=float((w.sum() ** 2) / (w ** 2).sum()) if (w ** 2).sum() else np.nan,
        ))
    return rows


def run_math(args):
    cfg = _sim_cfg()
    coef = censoring_arm_coef()
    gamma_A = GAMMA_A_STRESS
    lam_c0 = calibrate_censoring(cfg, gamma_A)
    print(f"  ACTG175 censoring coef for A (given X): {coef:+.4f} "
          f"(HR {np.exp(coef):.3f})")
    print(f"  stress gamma_A={gamma_A:.2f}, lam_c0={lam_c0:.3e}")
    from joblib import Parallel, delayed
    out = Parallel(n_jobs=args.jobs)(
        delayed(censor_audit_rep)(r, cfg, lam_c0, gamma_A)
        for r in range(args.reps))
    raw = pd.DataFrame([x for ch in out for x in ch])
    raw.to_csv(ROOT / "results" / "gate49_math_raw.csv", index=False)
    summ = (raw.groupby("model")
            .agg(reps=("rep", "size"), true_ate=("true_ate", "mean"),
                 mean_tau=("tau", "mean"), bias=("bias", "mean"),
                 rmse=("bias", lambda s: float(np.sqrt(np.mean(s ** 2)))),
                 sd_tau=("tau", "std"), mean_se=("se", "mean"),
                 coverage=("cover", "mean"), w_max=("w_max", "mean"),
                 w_p99=("w_p99", "mean"), ess=("ess", "mean"))
            .reset_index())
    summ.to_csv(ROOT / "results" / "gate49_math_summary.csv", index=False)
    print(summ.round(4).to_string(index=False))
    return raw, summ


# ---------------------------------------------------------------------------
# P1-P4: real-data comparison
# ---------------------------------------------------------------------------
def real_methods(d):
    X, A, T, E = d["X"], d["A"], d["T"], d["E"]
    disc, val, asm = d["disc"], d["val"], d["asm"]
    mu_disc, sd_disc = d["mu_disc"], d["sd_disc"]
    XD, AD, TD, ED = X[disc], A[disc], T[disc], E[disc]
    XV, AV, TV, EV = X[val], A[val], T[val], E[val]
    XA, AA, TA, EA = X[asm], A[asm], T[asm], E[asm]
    nus = fit_nuisances(XD, AD, TD, ED, 2024, censor_with_treatment=True)
    psi, const = nus["psi"], nus["const"]
    p1v, p0v = phi_on_holdout(XD, AD, TD, ED, XV, AV, TV, TSTAR,
                              seed=2024, censor_with_treatment=True)
    dphi_v = p1v - p0v
    p1a, p0a = phi_on_holdout(XD, AD, TD, ED, XA, AA, TA, TSTAR,
                              seed=2024, censor_with_treatment=True)
    dphi_a = p1a - p0a
    floor = support_floor(len(XD))

    rows = []
    cands = {}
    for name, min_leaf, fl, mode in (
            ("frozen", 60, 200, "mean"),
            ("adaptive", floor, floor, "mean"),
            ("stable", floor, floor, "stable")):
        leaves = fit_leaves(psi, XD, min_leaf)
        means, ses, sup = _stats(psi, leaves)
        if mode == "stable":
            scores, mj = honest_scores(psi, XD, AD, leaves, seed=2024)
            j, info, how = select_honest(scores, mj, sup, means, fl)
            cands[name] = dict(leaves=leaves, scores=scores, match=mj,
                               info=info, how=how, j=j)
        else:
            ok = sup >= fl
            j = int(np.nanargmax(np.where(ok, means, -np.inf))) if ok.any() \
                else int(np.nanargmax(means))
            cands[name] = dict(leaves=leaves, j=j)
        v = validation_decision(leaves[j]["cond"], XV, dphi_v)
        a_eff = float(dphi_a[eval_rule(leaves[j]["cond"], XA)].mean())
        a_n = int(eval_rule(leaves[j]["cond"], XA).sum())
        delta, dlo, dhi = delta_inside_outside(leaves[j]["cond"], XA, dphi_a)
        vdelta, vdlo, vdhi = delta_inside_outside(leaves[j]["cond"], XV, dphi_v)
        txt = " & ".join(
            f"{dgp.COVARIATES[f]} {op} {thr * sd_disc[f] + mu_disc[f]:.1f}"
            for f, op, thr in leaves[j]["cond"])
        rows.append(dict(
            method=name, rule=txt or "(constant)", support=int(sup[j]),
            conditions=len(leaves[j]["cond"]), floor=fl,
            val_n=v["n"], val_effect=v["effect"], val_se=v["se"],
            val_lcb=v["lcb"], committed=v["committed"],
            asm_n=a_n, asm_effect=a_eff,
            asm_delta=delta, asm_delta_lo=dlo, asm_delta_hi=dhi,
            val_delta=vdelta, val_delta_lo=vdlo, val_delta_hi=vdhi,
            stable=bool(name == "stable" and cands[name]["how"] == "stable"),
        ))

    # baselines: constant ATE, treat-all, treat-none
    rows.append(dict(
        method="constant", rule="(marginal ATE)", support=len(XD),
        conditions=0, floor=0, val_n=len(XV), val_effect=float(dphi_v.mean()),
        val_se=float(dphi_v.std(ddof=1) / np.sqrt(len(XV))),
        val_lcb=float(dphi_v.mean() - Z95 * dphi_v.std(ddof=1) / np.sqrt(len(XV))),
        committed=True, asm_n=len(XA), asm_effect=float(dphi_a.mean()),
        asm_delta=np.nan, asm_delta_lo=np.nan, asm_delta_hi=np.nan,
        val_delta=np.nan, val_delta_lo=np.nan, val_delta_hi=np.nan,
        stable=np.nan))
    rows.append(dict(
        method="treat_none", rule="(no treatment)", support=0, conditions=0,
        floor=0, val_n=0, val_effect=0.0, val_se=0.0, val_lcb=0.0,
        committed=True, asm_n=0, asm_effect=0.0, asm_delta=np.nan,
        asm_delta_lo=np.nan, asm_delta_hi=np.nan,
        val_delta=np.nan, val_delta_lo=np.nan, val_delta_hi=np.nan,
        stable=np.nan))

    out = pd.DataFrame(rows)
    out.to_csv(ROOT / "results" / "gate49_real.csv", index=False)
    print("\n=== Gate 49 real data (canonical 527/263/264 split) ===")
    with pd.option_context("display.width", 220):
        print(out.round(3).to_string(index=False))
    # stability diagnostics for the stable selector
    st = cands["stable"]
    diag = pd.DataFrame(dict(
        leaf=np.arange(1, len(st["leaves"]) + 1),
        support=[int(s) for s in _stats(psi, st["leaves"])[2]],
        discovery_mean=_stats(psi, st["leaves"])[0],
        n_match=st["info"]["n_match"],
        mean_jaccard=st["info"]["mean_jaccard"],
        cv_mean=st["info"]["cv_mean"],
        eligible=st["info"]["eligible"],
        rule=[" & ".join(f"{dgp.COVARIATES[f]} {op} {thr * sd_disc[f] + mu_disc[f]:.1f}"
                         for f, op, thr in r["cond"])
              for r in st["leaves"]],
    ))
    diag.to_csv(ROOT / "results" / "gate49_stability.csv", index=False)
    print("\nstable-selection diagnostics")
    print(diag.round(3).to_string(index=False))
    return out, cands


# ---------------------------------------------------------------------------
# simulation
# ---------------------------------------------------------------------------
def sim_rep(rep, cfg, lam_c0, gamma_A):
    rng = np.random.RandomState(START + rep)
    pool, lam0 = cfg["pool"], cfg["lam0"]
    X = pool[rng.choice(len(pool), N_SIM, replace=True)]
    R1, R2 = sim_regions(X, cfg)
    union = R1 | R2
    s0 = np.exp(-lam0 * TSTAR * np.exp(X @ dgp.BETA))
    e1 = np.where(R1, _delta_for(E1, s0), 0.0)
    e2 = np.where(R2, _delta_for(E2, s0), 0.0)
    A = rng.binomial(1, 0.5, N_SIM)
    sim = sim_arm_censoring(X, A, lam_c0, lam0, gamma_A, rng, e1, e2)
    T, E = sim["Tobs"], sim["E"]
    tau_i = sim["S1"] - sim["S0"]

    disc, val, asm = split_idx(N_SIM, A, E, START + rep)
    XD, AD, TD, ED = X[disc], A[disc], T[disc], E[disc]
    XV, AV, TV, EV = X[val], A[val], T[val], E[val]
    XA, AA, TA, EA = X[asm], A[asm], T[asm], E[asm]
    truth, region = tau_i[asm], union[asm]

    nus = fit_nuisances(XD, AD, TD, ED, START + rep, censor_with_treatment=True)
    psi, const = nus["psi"], nus["const"]
    p1v, p0v = phi_on_holdout(XD, AD, TD, ED, XV, AV, TV, TSTAR,
                              seed=START + rep, censor_with_treatment=True)
    dphi_v = p1v - p0v
    p1a, p0a = phi_on_holdout(XD, AD, TD, ED, XA, AA, TA, TSTAR,
                              seed=START + rep, censor_with_treatment=True)
    dphi_a = p1a - p0a
    floor = support_floor(len(XD))

    rows = []
    for name, min_leaf, fl, mode in (
            ("frozen", 60, 200, "mean"),
            ("adaptive", floor, floor, "mean"),
            ("stable", floor, floor, "stable")):
        leaves = fit_leaves(psi, XD, min_leaf)
        means, ses, sup = _stats(psi, leaves)
        if mode == "stable":
            scores, mj = honest_scores(psi, XD, AD, leaves, seed=START + rep)
            j, info, how = select_honest(scores, mj, sup, means, fl)
        else:
            ok = sup >= fl
            j = int(np.nanargmax(np.where(ok, means, -np.inf))) if ok.any() \
                else int(np.nanargmax(means))
            how = "fallback" if not ok.any() else "mean"
        row = eval_method(name, leaves, j, means, sup, XV, dphi_v, XA,
                          dphi_a, truth, region, const)
        row.update(rep=rep, selector=how, floor=fl,
                   fallback=bool(how == "fallback"))
        rows.append(row)

    # constant ATE / treat-all / treat-none
    pred = np.full(len(XA), const)
    allm = np.ones(len(XA), bool)
    nonem = np.zeros(len(XA), bool)
    rows.append(dict(method="constant", rep=rep, support=len(XD),
                     conditions=0, val_n=len(XV), val_effect=const,
                     val_se=np.nan, val_lcb=np.nan, committed=True,
                     selector="baseline", floor=0, fallback=False,
                     val_delta=np.nan, val_delta_lo=np.nan, val_delta_hi=np.nan,
                     assessment_delta=np.nan, assessment_delta_lo=np.nan,
                     assessment_delta_hi=np.nan,
                     **metrics(pred, allm, truth, region, True)))
    rows.append(dict(method="treat_none", rep=rep, support=0, conditions=0,
                     val_n=0, val_effect=0.0, val_se=np.nan, val_lcb=np.nan,
                     committed=True, selector="baseline", floor=0,
                     fallback=False, val_delta=np.nan, val_delta_lo=np.nan,
                     val_delta_hi=np.nan, assessment_delta=np.nan,
                     assessment_delta_lo=np.nan, assessment_delta_hi=np.nan,
                     **metrics(np.zeros(len(XA)), nonem, truth, region, True)))
    return rows


def summarise_sim(raw):
    out = []
    for m, g in raw.groupby("method"):
        com = g[g.committed]
        out.append(dict(
            method=m, reps=len(g), commit=100 * g.committed.mean(),
            support=g.support.mean(), coverage=g.coverage.mean(),
            purity=g.purity.mean(),
            capture=g.capture.mean(),
            per_treated=com.per_treated.mean() if len(com) else np.nan,
            val_delta=com.val_delta.mean() if len(com) else np.nan,
            delta=com.delta.mean() if len(com) else np.nan,
            policy=g.policy.mean(),
            mae=g.mae.mean(),
            null=100 * com.null.mean() if len(com) else np.nan,
            beneficial=100 * com.beneficial.mean() if len(com) else np.nan,
        ))
    return pd.DataFrame(out).sort_values("method")


def boot_diff(a, b, seed=0, B=5000):
    d = np.asarray(a, float) - np.asarray(b, float)
    d = d[np.isfinite(d)]
    if d.size == 0:
        return np.nan, np.nan, np.nan, np.nan
    rng = np.random.RandomState(seed)
    bs = np.array([rng.choice(d, len(d), replace=True).mean() for _ in range(B)])
    lo, hi = np.percentile(bs, [2.5, 97.5])
    p = 2 * min((bs <= 0).mean(), (bs >= 0).mean())
    return float(d.mean()), float(lo), float(hi), min(float(p), 1.0)


def run_sim(args):
    cfg = _sim_cfg()
    coef = censoring_arm_coef()
    gamma_A = GAMMA_A_STRESS
    lam_c0 = calibrate_censoring(cfg, gamma_A)
    print(f"  stress gamma_A={gamma_A:.2f}, lam_c0={lam_c0:.3e}, "
          f"ACTG censoring coef(A|X)={coef:+.4f}")
    from joblib import Parallel, delayed
    t0 = time.time()
    out = Parallel(n_jobs=args.jobs)(
        delayed(sim_rep)(r, cfg, lam_c0, gamma_A) for r in range(args.reps))
    raw = pd.DataFrame([x for ch in out for x in ch])
    raw.to_csv(ROOT / "results" / "gate49_sim_raw.csv", index=False)
    summ = summarise_sim(raw)
    summ.to_csv(ROOT / "results" / "gate49_sim_summary.csv", index=False)
    print(f"\n=== Gate 49 simulation, n={N_SIM}, {args.reps} reps, "
          f"{time.time() - t0:.1f}s ===")
    with pd.option_context("display.width", 220):
        print(summ.round(3).to_string(index=False))

    # paired contrasts
    print("\nPaired contrasts (per replication):")
    contrasts = []
    for base in ("frozen", "constant"):
        b = raw[raw.method == base].set_index("rep")
        for other in ("adaptive", "stable"):
            o = raw[raw.method == other].set_index("rep")
            common = sorted(set(b.index) & set(o.index))
            for metric in ("commit", "purity", "capture", "policy", "mae",
                           "per_treated", "delta"):
                if metric == "commit":
                    av = o.loc[common, "committed"].astype(float)
                    bv = b.loc[common, "committed"].astype(float)
                else:
                    av = o.loc[common, metric]
                    bv = b.loc[common, metric]
                d, lo, hi, p = boot_diff(av, bv)
                contrasts.append(dict(base=base, method=other, metric=metric,
                                      diff=d, lo=lo, hi=hi, p=p))
                print(f"  {other}-{base:>8} {metric:>12}: {d:+.3f} "
                      f"[{lo:+.3f},{hi:+.3f}] p={p:.3f}")
    pd.DataFrame(contrasts).to_csv(
        ROOT / "results" / "gate49_sim_contrasts.csv", index=False)

    # net benefit with a per-treated cost: U(lambda) = V - lambda * coverage
    lam = np.round(np.arange(0.0, 0.151, 0.01), 2)
    nb = []
    for m, g in raw.groupby("method"):
        for L in lam:
            nb.append(dict(method=m, lam=float(L),
                           net_benefit=float((g.policy - L * g.coverage).mean()),
                           coverage=float(g.coverage.mean()),
                           policy=float(g.policy.mean())))
    nb = pd.DataFrame(nb)
    nb.to_csv(ROOT / "results" / "gate49_net_benefit.csv", index=False)
    print("\nNet benefit U(lambda) = policy - lambda * treat_rate")
    pivot = nb.pivot(index="lam", columns="method", values="net_benefit")
    print(pivot.round(4).to_string())
    if {"stable", "constant"}.issubset(pivot.columns):
        win = pivot.index[pivot["stable"] > pivot["constant"]]
        print("  stable beats treat-all from lambda =",
              float(win.min()) if len(win) else "never (grid)")

    # pre-registered decision for C200-A
    s = summ.set_index("method")
    tol = 1e-9
    checks = {
        "commit >= frozen + 10pp": bool(
            s.loc["stable", "commit"] >= s.loc["frozen", "commit"] + 10 - tol),
        "purity >= frozen - 0.05": bool(
            s.loc["stable", "purity"] >= s.loc["frozen", "purity"] - 0.05 - tol),
        "delta > 0": bool(s.loc["stable", "delta"] > 0),
        "MAE <= constant": bool(
            s.loc["stable", "mae"] <= s.loc["constant", "mae"] + tol),
        "null <= 5%": bool(s.loc["stable", "null"] <= 5 + tol),
    }
    print("\nPre-registered adoption checks for C200-A:")
    for k, v in checks.items():
        print(f"  [{'PASS' if v else 'FAIL'}] {k}")
    print(f"-> {'ADOPT C200-A' if all(checks.values()) else 'DO NOT ADOPT C200-A'}")
    pd.DataFrame([checks]).to_csv(
        ROOT / "results" / "gate49_decision.csv", index=False)

    # power table: minimum detectable effect on validation for a rule of size s
    psi_sd = 0.9967
    za, zb = 1.645, 0.8416
    rows = []
    for s_disc in (30, 61, 95, 173, 278):
        s_val = s_disc * 263.0 / 527.0
        mde = (za + zb) * np.sqrt(2.0 * psi_sd ** 2 / s_val)
        rows.append(dict(discovery_support=s_disc,
                         expected_validation_n=s_val,
                         min_detectable_effect=mde))
    pd.DataFrame(rows).to_csv(
        ROOT / "results" / "gate49_power.csv", index=False)
    print("\nMinimum detectable validation effect (80% power, one-sided 5%):")
    print(pd.DataFrame(rows).round(3).to_string(index=False))
    return raw, summ


# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="real",
                    choices=("real", "sim", "math", "all"))
    ap.add_argument("--reps", type=int, default=40)
    ap.add_argument("--jobs", type=int, default=8)
    args = ap.parse_args(argv)

    if args.mode in ("real", "all"):
        real_methods(load_real())
    if args.mode in ("math", "all"):
        run_math(args)
    if args.mode in ("sim", "all"):
        run_sim(args)


if __name__ == "__main__":
    main()
