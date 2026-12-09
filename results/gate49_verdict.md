# Gate 49 — small-sample redesign: verdict

Status: **executed 2026-12-09; C200-A not adopted.** The frozen canonical release
is unchanged. This gate answers the end-semester review directly: it verifies the
mathematics (P0), applies adaptive support (P1) and honest rule selection (P2),
runs a simulation matched to ACTG175 (P3), and compares against constant /
treat-all baselines (P4).

Pre-registration: `results/gate49_PREREGISTRATION.md`.
Code: `ciscarl2/gate49.py`. Raw evidence: `results/gate49_*.csv`.

---

## 1. P0 — mathematics and censoring model

### What was checked

- AIPW form: `phi_a = mu_a + 1{A=a}/e_a * (Y - mu_a)`, `Y = 1{T > 730}/G`;
  `tau = mean(phi_1 - phi_0)`. The implementation matches the definition.
- Influence-function SE: `sd(phi_1 - phi_0)/sqrt(n)`, and the subgroup version
  restricted to the rule mask. Correct conditional on the selected rule; it does
  not account for rule selection (already documented).
- Cross-fitting: nuisances are fitted on the discovery partition only; the
  validation/assessment contrasts use `phi_on_holdout`, so no held-out patient
  contributes to its own nuisance model. The weight cap is derived from an inner
  cross-fit of the fitting rows.
- Isotonic calibration (Gate 33) is fitted inside validation with out-of-fold
  predictions; assessment is never used.
- Weights at 730 days are not extreme on ACTG175: max 1.34, p99 1.31, effective
  sample size 372/527.

### Censoring model: the one real finding

The frozen model uses `G(t|X)`, pooled over treatment arms. The correct
conditional model for arm-specific IPCW is `G(t|X,A)`. The reviewer's concern is
valid. Two pieces of evidence:

| check | result |
|---|---|
| ACTG175 censoring coefficient for A given X | **−0.084** (HR 0.919) |
| crude censoring before 730, arm 0 / arm 1 | 10.9% / 8.6% |
| stress simulation, arm-dependent censoring (`gamma_A = 0.6`) | see below |

P0 stress test, 20 replications, n = 1054, true ATE 0.0682:

| censoring model | bias | RMSE | mean IF SE | 95% coverage |
|---|---:|---:|---:|---:|
| none (`G = 1`) | +0.0458 | 0.0492 | 0.0263 | 45% |
| `G(X)` (frozen) | **+0.0618** | 0.0652 | 0.0296 | **45%** |
| `G(X,A)` | **+0.0239** | 0.0305 | 0.0288 | **100%** |
| oracle `G(t|X,A)` | +0.0098 | 0.0228 | 0.0300 | 100% |

So `G(X)` is biased and under-covers when censoring depends on treatment;
`G(X,A)` removes most of the bias. On ACTG175 the treatment coefficient is small
(−0.084), so the frozen conclusions do not change: the discovery ATE moves from
+0.180 to +0.170, and the frozen rule's validation effect from +0.116 to +0.109
(LCB −0.256, still abstain). **Recommendation:** use `G(X,A)` in any future run;
keep the frozen numbers as a documented sensitivity.

Implementation: `crossfit_nuisances`, `_fit_predict_nuisances` and
`phi_on_holdout` now accept `censor_with_treatment=False` (default preserves all
existing gates); Gate 49 uses `True`.

---

## 2. P1/P2 — adaptive support and honest selection on ACTG175

Support floor: `max(20, ceil(0.05 * 527)) = 27`, enforced inside tree
construction (`min_samples_leaf = 27`). Candidate rules are the terminal leaves.
Selection uses 100 stratified split-half refits of the discovery set: a leaf is
scored only on the half that did **not** define it; a leaf is eligible if it is
matched (Jaccard ≥ 0.40) in at least 20% of the splits.

Canonical split (527 / 263 / 264), `G(X,A)`:

| method | rule | discovery support | validation n | validation effect (SE) | LCB | decision | assessment effect | Δ assessment (95% CI) |
|---|---|---:|---:|---:|---:|---|---:|---|
| frozen C200 | cd40 ≤ 407.5 & wtkg > 71.0 & homo ≤ 0.5 | 61 | 31 | +0.109 (0.222) | −0.256 | abstain | +0.394 | +0.325 [−0.059, +0.709] |
| adaptive max-mean | cd40 ≤ 407.5 & wtkg ≤ 62.7 & karnof ≤ 95.0 | 28 | 7 | +0.532 (0.409) | −0.140 | abstain | +0.173 | +0.059 [−0.514, +0.633] |
| **stable (C200-A)** | cd40 ≤ 407.5 & wtkg > 62.7 & drugs ≤ 0.5 | **278** | **126** | **+0.164 (0.088)** | **+0.020** | **commit** | **+0.234** | **+0.246 [−0.003, +0.495]** |
| constant ATE | marginal | 527 | 263 | +0.184 (0.061) | +0.084 | treat all | +0.116 | — |

Inside-minus-outside on the **validation** partition tells a different story:
frozen Δ = **−0.085** [−0.543, +0.373], stable Δ = **−0.037** [−0.275, +0.201].
Only the assessment Δ is positive. The stable rule therefore certifies a
subgroup with a **positive effect**, not a subgroup with a **higher effect than
the rest of the population**. The review's point 8 is correct for validation.

The stable selector avoids the winner's-curse leaf (support 61, discovery mean
+0.556, validation +0.109) and picks the one leaf that replicates across
split-halves (40/100 matches, mean Jaccard 0.53). On this split the model
commits, and the subgroup's assessment effect (+0.234) is larger than the
marginal (+0.116). The Δ interval just includes zero.

**Caveat, important:** the canonical split had already been inspected in the
exploratory probe before the pre-registered run. The real-data commit is
therefore an illustration of the mechanism, not a clean confirmatory result. The
40-replication simulation is the confirmatory test.

Stability diagnostics (`results/gate49_stability.csv`): the tree has 7 leaves;
only the support-278 leaf clears the 20% match requirement. The small, high-mean
leaves (support 28–35, discovery mean 0.59–0.80) match in only 6–12 of 100
split-halves. That is the instability the review identified, made explicit.

---

## 3. P3/P4 — matched small-sample simulation

n = 1054, discovery 527 / validation 263 / assessment 264, two-region DGP
(+0.20 and +0.15 in S(730)), ACTG175 covariates, covariate + arm-dependent
censoring calibrated to 9.7% before 730. 40 replications, seeds 490100–490139.
`G(X,A)` is used for all methods.

| method | commit | support | coverage | purity | capture | per-treated | Δ inside−outside | policy value | MAE | null |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| frozen C200 | 27.5% | 121.8 | 0.059 | 0.580 | 0.089 | 0.109 | 0.049 | 0.0062 | 0.1158 | 0% |
| adaptive max-mean | 22.5% | 57.8 | 0.039 | 0.654 | 0.065 | 0.126 | 0.068 | 0.0045 | 0.1197 | 0% |
| stable C200-A | 12.5% | 106.6 | 0.032 | 0.592 | 0.046 | 0.111 | 0.053 | 0.0032 | 0.1207 | 0% |
| constant / treat-all | 100% | 527 | 1.000 | 0.401 | 1.000 | 0.068 | — | **0.0684** | **0.0869** | 0% |
| treat-none | 100% | 0 | 0 | — | 0 | — | — | 0 | 0.0684 | 0% |

Conditional on commitment, the mean **validation** Δ is +0.228 (frozen), +0.277
(adaptive) and +0.198 (stable): in the simulated two-region DGP the committed
rules do identify a higher-effect region. The canonical ACTG175 split is a
negative realization (validation Δ −0.085 frozen, −0.037 stable), which is why
the real-data claim cannot be stronger than "positive subgroup effect".

Paired contrasts (40 reps, bootstrap 95% CI):

- stable − frozen: commit **−15.0 pp** [−30.0, 0.0], purity +0.007 [0.000, +0.016],
  capture −0.042 [−0.095, +0.007], MAE +0.005 [−0.003, +0.013] (worse),
  policy −0.003 [−0.007, +0.001].
- adaptive − frozen: commit −5.0 pp, purity +0.048 [−0.003, +0.147], MAE +0.004.
- stable − constant: commit −87.5 pp, purity +0.184, capture −0.954,
  MAE **+0.034** [+0.025, +0.043] (significantly worse),
  policy **−0.065** [−0.068, −0.062] (significantly worse).

All subgroup models beat the constant baseline on **per-treated effect** and
**purity**; all lose on **population MAE** and **policy value** because they
treat too few patients. This is the precision/coverage trade-off, not a bug.

Net benefit `U(λ) = policy − λ · treat_rate` (`results/gate49_net_benefit.csv`):

| λ | constant | frozen | adaptive | stable |
|---:|---:|---:|---:|---:|
| 0.00 | **0.0684** | 0.0062 | 0.0045 | 0.0032 |
| 0.05 | **0.0184** | 0.0032 | 0.0025 | 0.0016 |
| 0.06 | **0.0084** | 0.0026 | 0.0021 | 0.0013 |
| 0.07 | −0.0016 | **0.0020** | 0.0017 | 0.0009 |
| 0.08 | −0.0116 | **0.0014** | 0.0013 | 0.0006 |

At n = 1054 the subgroup model only overtakes treat-all when a treated patient
costs more than ≈ 0.07 survival-probability units. At n = 8000 the crossover was
≈ 0.05. The small-sample model is a precision instrument for a costly treatment,
not a better population policy.

### Why: minimum detectable effect

With `sigma ≈ 1` for the pseudo-outcome and a validation partition of 263, a
rule of discovery support `s` has about `s × 263/527` validation patients:

| discovery support | expected validation n | minimum detectable effect (80% power, one-sided 5%) |
|---:|---:|---:|
| 30 | 15 | 0.906 |
| 61 | 30 | 0.635 |
| 95 | 47 | 0.509 |
| 173 | 86 | 0.377 |
| 278 | 139 | 0.298 |

The canonical rule's observed validation effect is +0.109 against an MDE of
0.635. **Abstention is the statistically correct decision.** The 278-patient
stable rule has an MDE of 0.298 and an observed +0.164 — it commits only because
its validation effect is unusually large on this split (LCB +0.020), which the
simulation shows happens in 12.5% of splits.

---

## 4. Decision

Pre-registered checks for adopting C200-A:

| check | result |
|---|---|
| commit rate ≥ frozen + 10 pp | **FAIL** (12.5% vs 27.5%) |
| purity ≥ frozen − 0.05 | PASS (0.592 vs 0.580) |
| Δ inside−outside > 0 | PASS (0.053) |
| MAE ≤ constant | **FAIL** (0.1207 vs 0.0869) |
| null rate ≤ 5% | PASS (0%) |

**Do not adopt C200-A.** The adaptive support and honest selection are real
methodological improvements (they remove the mechanical support failure and the
winner's-curse leaf), but they do not make the final model reliable at n = 1054,
and they do not beat the constant baseline on population accuracy or free-treatment
policy value.

## 5. What this means for the project

The weak part is not the implementation; it is the sample size relative to the
question. The project should:

1. Keep the abstention mechanism. Removing it would only produce a 61-patient
   recommendation with an MDE of 0.64.
2. Report the power/MDE table. It explains every abstention in the paper.
3. Reframe the contribution as **method + honest evaluation**, not a validated
   clinical subgroup. The simulation at n = 8000 documents the operating range;
   Gate 49 documents the ACTG175-scale boundary.
4. Add `G(X,A)` as the default censoring specification in future runs, with the
   frozen `G(X)` results reported as a sensitivity.
5. Report `Δ = τ_inside − τ_outside` and net benefit `U(λ)` alongside purity and
   capture. Do not claim the subgroup is better than the rest of the population
   unless Δ has a positive lower bound.
6. Stop adding learners. The remaining work is writing, not another model.

## 6. Limitations

- The canonical-split commit is exploratory; the pre-registered test is the
  simulation.
- The split-half score reuses the discovery pseudo-outcome, so it measures
  rule-selection honesty, not nuisance-refit honesty.
- The simulation truth is a two-region rectangular DGP; purity and capture are
  easier there than in a real heterogeneous population.
- The net-benefit crossover depends on the DGP effect sizes and the 40%
  true-region prevalence.
