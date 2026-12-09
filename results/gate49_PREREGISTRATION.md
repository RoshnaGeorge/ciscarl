# Gate 49 — pre-registration: small-sample redesign and review response

Written before Gate 49 was executed (2026-12-09). The frozen canonical release
(`results/CANONICAL_RESULTS.md`) is **not** modified. Gate 49 is a separate
redesign whose result may be positive or negative.

## Questions

1. **P0 — mathematics.** Does the censoring model need treatment assignment?
   Does AIPW recover the true ATE when censoring depends on arm? Are the
   influence-function intervals calibrated? Are any weights extreme?
2. **P1 — support.** Does replacing the fixed discovery floor of 200 with a
   proportional floor (`max(20, 5% of discovery)`) and enforcing it inside tree
   construction remove the fallback on ACTG175?
3. **P2 — stability.** Does selecting a rule by honest split-half
   cross-validation on discovery, with a stability requirement, avoid the
   winner's-curse leaf (`cd40 <= 407.5 & wtkg > 71 & homo <= 0.5`) and produce a
   rule that commits on validation?
4. **P3 — sample size.** How do the frozen model, the adaptive model and the
   stable model behave in a simulation matched to ACTG175
   (n = 1054, discovery 527, validation 263, assessment 264, 9.7% censoring)?
5. **P4 — baselines.** Does any subgroup model beat the constant-ATE / treat-all
   baseline at that sample size on MAE, purity, captured benefit and policy
   value?

## Design

### Data and split

ACTG175 arms 0/1, n = 1054; split 527 / 263 / 264, stratified by treatment ×
event, seeds 2024 and 2025 (exactly the canonical split). Standardisation is
fitted on discovery only.

### P0 audit

Simulation with n = 1054 and **arm-dependent censoring** (stress value
`gamma_A = 0.6` on the log censoring hazard of arm 0). Compare four AIPW
estimators on the same 20 replications:

| estimator | censoring model |
|---|---|
| `G=1` | no censoring adjustment |
| `G(X)` | pooled Cox on X (the frozen specification) |
| `G(X,A)` | pooled Cox on X and A (the proposed specification) |
| `G_oracle` | analytic P(C > 730 | X, A) |

Report bias, RMSE, empirical SD, mean IF SE and 95% coverage of the true ATE.
Also report the ACTG175 censoring coefficient for A when X is in the model.

Decision rule: if `G(X)` under-covers and `G(X,A)` restores coverage, the
arm-adjusted model is the primary specification for the redesign. If the
treatment coefficient is negligible on ACTG175, P0 is a robustness check, not a
reason to change the frozen release.

### P1 / P2 redesign (C200-A)

- Tree: depth 3, `min_samples_leaf = max(20, ceil(0.05 * n_discovery))` = 27 on
  the canonical split. This enforces support during construction.
- Candidate rules: terminal leaves of the full-discovery tree.
- Honest split-half selection (`B = 100`):
  - split discovery 50/50, stratified by treatment;
  - fit the same tree on the rule-fitting half;
  - match every full-data leaf to the most similar half-tree leaf by Jaccard;
  - keep matches with Jaccard >= 0.40 and held-out support >= 5;
  - score the full-data leaf by its mean AIPW psi on the held-out half.
- Eligibility: matched in at least 20% of the 100 splits, mean matched Jaccard
  >= 0.40, discovery support >= 27.
- Selection: highest mean held-out psi; ties to the more frequently matched and
  then simpler rule.
- Commitment: one-sided 95% validation LCB > 0 (unchanged).
- Prediction: validation leaf effects; marginal ATE fallback.

The adaptive max-mean variant (`C200-P`) uses the same support floor and tree
but keeps the frozen max-discovery-mean selection. This isolates the effect of
the selection rule from the effect of the support floor.

### P3 simulation

Two-region DGP from Gate 23: `cd40 < median & age > median` gives +0.20 in
S(730); `karnof < median & wtkg < median` gives +0.15; otherwise 0. Covariates
are resampled from the ACTG175 matrix. Censoring is covariate-dependent with the
ACTG175 `GAMMA` vector and a treatment term `gamma_A = 0.6` (stress). Baseline
hazard is calibrated to mean `S0(730) = 0.735`; censoring is calibrated to 9.7%
before day 730. 40 replications, seeds 490100–490139.

Methods compared on the same split and truth:

- `frozen` — C200: depth 3 / leaf 60, floor 200, max mean;
- `adaptive` — C200-P: depth 3 / leaf 27, floor 27, max mean;
- `stable` — C200-A: depth 3 / leaf 27, floor 27, honest split-half selection;
- `constant` — discovery ATE assigned to everyone, treat all;
- `treat_all` — treat everyone;
- `treat_none` — treat no one.

Metrics on the assessment partition: commit rate, purity, captured benefit,
per-treated true effect, inside-minus-outside effect
(`Delta = tau_inside - tau_outside`), policy value (mean true effect over
treated), patient-level MAE against the true individual effect, and null rate
(per-treated effect <= 0.01 among committed).

### P4 success criteria for adopting C200-A

C200-A is adopted only if all five hold:

1. commit rate at n = 1054 is at least 10 percentage points above frozen;
2. mean purity is at least frozen − 0.05;
3. mean `Delta` inside-minus-outside is positive;
4. mean MAE is no worse than the constant baseline;
5. null rate among committed is at most 5%.

Otherwise the redesign is reported as a negative result and the frozen release
is left unchanged.

## Multiple comparisons and honesty

- The canonical ACTG175 split is evaluated once. The simulation provides the
  operating characteristics; the real-data table is illustrative.
- No threshold is tuned on validation or assessment. The stability threshold,
  support fraction and match threshold are fixed here, before execution.
- P0, P1, P2, P3 and P4 are all reported whether or not they pass.
