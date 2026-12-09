# Response to the end-semester review

This document answers the review point by point against the current repository
(frozen release `964b6e8`, plus Gate 49). It is written for the evaluator, not as
a rebuttal: where the review is right, Gate 49 says so with numbers.

**Bottom line.** The review is substantially correct. The frozen model abstains
on ACTG175, and at n = 1054 this is the statistically correct decision, not a
software failure: a 61-patient rule has a minimum detectable validation effect of
0.64, while the observed effect is 0.11. A redesigned model with adaptive support
and honest rule selection (C200-A) commits on the canonical split and fixes the
mechanical support failure, but it does **not** beat the constant/treat-all
baseline in a matched 40-replication simulation and is therefore **not adopted**.
The project's defensible contribution is the method plus the honest evaluation,
not a validated clinical subgroup.

Evidence: `results/gate49_verdict.md`, `results/gate49_PREREGISTRATION.md`,
`results/gate49_*.csv`, `ciscarl2/gate49.py`.

---

## Point-by-point

### 1. Final model almost always abstains — confirmed

- Canonical split: support floor 200 cannot be met (largest leaf 173); fallback
  leaf 61, validation +0.109 (SE 0.222, LCB −0.256) → **INSUFFICIENT**.
- Gate 44: 5% commitment at 730 days across 20 splits. (The split-ratio study's
  25% at 50/25/25 is a different seed block; the report should label the two
  separately.)
- Why: with 263 validation patients, a 61-patient rule has an 80%-power minimum
  detectable effect of **0.635**; the observed effect is 0.109. Abstention is
  correct.
- What changed: C200-A (adaptive support + honest selection) commits on the
  canonical split with a 278-patient rule (validation +0.164, LCB +0.020;
  assessment +0.234, Δ +0.246 [−0.003, +0.495]). But it commits in only 12.5% of
  matched simulations, so this is not a general fix.
- **Do not remove the abstention mechanism.** The report should present the MDE
  table (`results/gate49_power.csv`) next to the decision.

### 2. Fixed support constraint of 200 — confirmed and fixed

- Gate 30 already showed that a proportional floor is better below ~4000
  discovery patients; it was not applied to the canonical run.
- Gate 49 uses `floor = max(20, ceil(0.05 × 527)) = 27`, enforced inside tree
  construction (`min_samples_leaf = 27`). The mechanical fallback disappears.
- This alone does not solve the problem: the adaptive max-mean tree still picks a
  28-patient leaf with validation n = 7 and LCB −0.140. Support is necessary, not
  sufficient.

### 3. No reliable real-world subgroup — confirmed

- Simulation at n = 1054: purity 0.58 (frozen), 0.59 (stable), 0.65 (adaptive)
  against a 0.40 true-region prevalence. That is better than chance but not a
  reliable patient-level discovery.
- Exact-rule stability remains low: the canonical report's Jaccard ≈ 0.34 and
  20 distinct rules from 20 splits are correct. Gate 49's stable selector
  requires a leaf to match in 20% of 100 split-halves; only the broad
  278-patient leaf passes.
- The real-data commit is one split. It is an illustration, not confirmation.

### 4. Model worse than the constant baseline at small n — confirmed

Matched simulation, 40 reps, n = 1054:

| metric | stable C200-A | constant / treat-all |
|---|---:|---:|
| patient MAE | 0.1207 | **0.0869** |
| policy value (free treatment) | 0.0032 | **0.0684** |
| per-treated true effect | **0.111** | 0.068 |
| purity | **0.592** | 0.401 |
| capture | 0.046 | **1.000** |

The subgroup model is a precision instrument: it has a higher effect per treated
patient and better purity, but it treats too few patients to improve population
accuracy or free-treatment policy value. It only wins on net benefit once a
treated patient costs more than ≈ 0.07 survival-probability units (n = 8000:
≈ 0.05). The report must state this trade-off, not claim overall superiority.

### 5. No ground-truth treatment-effect labels — acknowledged, evaluation split

The report already separates the two evaluations; Gate 49 formalises it:

| simulation | real data |
|---|---|
| MAE vs true τ | held-out AIPW effect |
| purity / capture | inside-vs-outside Δ |
| Δ inside−outside | subgroup stability |
| policy value / net benefit | confidence intervals |
| known-effect recovery | KM descriptive check |

No classification conversion is needed. The real data cannot identify individual
effects; the paper should say so once and rely on simulation for accuracy.

### 6. Simulation and real dataset size mismatch — fixed in Gate 49

The old n = 8000 simulation is retained as the operating-range experiment, but
Gate 49 adds a simulation matched to ACTG175:

- n = 1054, discovery 527 / validation 263 / assessment 264;
- ACTG175 covariates;
- two-region DGP with +0.20 / +0.15 effects in S(730);
- covariate- and arm-dependent censoring calibrated to 9.7% before 730;
- 40 replications, seeds 490100–490139.

The conclusion changes: at the real sample size, no subgroup method beats the
constant baseline on MAE or free-treatment policy value.

### 7. Unstable learned rules — confirmed

- Canonical: 20 distinct rules from 20 splits, Jaccard ≈ 0.34.
- Gate 49: the high-mean small leaves match in only 6–12 of 100 split-halves;
  the support-278 leaf matches in 40/100.
- Honest split-half selection removes the specific winner's-curse leaf
  (`cd40 ≤ 407.5 & wtkg > 71 & homo ≤ 0.5`) but does not make exact rules stable.
- No claim of a stable rule in the report.

### 8. Subgroup not consistently better than the rest — confirmed; Δ now reported

Gate 49 reports `Δ = τ_inside − τ_outside` for every rule:

| rule | validation Δ | assessment Δ |
|---|---:|---:|
| frozen | **−0.085** [−0.543, +0.373] | +0.325 [−0.059, +0.709] |
| stable C200-A | **−0.037** [−0.275, +0.201] | +0.246 [−0.003, +0.495] |
| simulation (stable) | — | +0.053 |

On **validation** — the partition that decides — both rules have a negative
inside-minus-outside difference: the subgroup effect is positive, but it is not
higher than the effect in the remaining patients. Only the assessment partition
shows a positive Δ, and its interval includes zero for the stable rule. The
review's point is correct. The report must not claim "the subgroup benefits
more"; it can only claim "this subgroup has a positive estimated effect". A
positive Δ lower bound should be required before the stronger claim.

### 9. Potential mathematical issues — checked

| item | result |
|---|---|
| AIPW pseudo-outcome | matches the definition; Gate 1 audit bias +0.0031 |
| censoring model includes treatment? | it did **not**; now optional `G(X,A)` |
| stress test (`gamma_A = 0.6`) | `G(X)` bias +0.062, coverage 45%; `G(X,A)` bias +0.024, coverage 100% |
| ACTG175 treatment coefficient in censoring | −0.084 (HR 0.919), so the real-data impact is small |
| IF standard error | correct conditional on the rule; coverage 45% under stress with `G(X)` (bias), 100% with `G(X,A)` |
| extreme IPCW weights | no: max 1.34, p99 1.31, ESS 372/527 |
| cross-fitting leakage | discovery-only nuisances; held-out contrasts; cap from training side; no leakage between partitions |
| isotonic calibration | fitted inside validation with out-of-fold predictions; assessment untouched |

The one substantive fix is `G(X,A)`. It is implemented as a backward-compatible
option; the frozen numbers are retained as a sensitivity. On ACTG175 the
conclusion (abstain) is unchanged.

### 10. Too much experimentation — agreed

The repository has 48 gates and many learners. Gate 49 is not another learner; it
is the consolidation the review asks for: verify the target, replace the fixed
support, make selection honest, match the simulation to the data, and compare
against the constant baseline. The result is a negative one for the final model,
and that is the honest finding.

---

## What to change in the report (minimum set)

1. **Add the MDE table** and state that abstention at n = 1054 is correct.
2. **Replace the "final model useful" claim** with "method + operating-range
   evidence; the ACTG175-scale model abstains."
3. **Add the constant/treat-all comparison** at n = 1054 (MAE, policy, net
   benefit).
4. **Add Δ inside−outside** for every reported rule, with intervals.
5. **Add `G(X,A)` as a sensitivity** (or default) and report the frozen `G(X)`
   numbers alongside.
6. **State that the canonical-split C200-A commit is illustrative**, not a
   confirmatory result.
7. **Stop adding models.** The remaining work is writing and defending the
   negative result.

## Viva answers (short)

- *Why does the model abstain?* Because the validation set cannot certify a
  61-patient rule at this sample size: MDE 0.64 vs observed 0.11. Abstaining is
  the correct statistical decision.
- *Why not force a subgroup?* At 61 patients the estimate would be too noisy to
  defend; forcing a commit would be p-hacking.
- *Why not use the 278-patient rule?* On one split it commits (LCB +0.020), but
  in 40 matched simulations the stable selector commits only 12.5% of the time
  and does not beat treat-all on MAE or free-treatment policy value.
- *What is the contribution?* An interpretable, support-constrained causal
  subgroup pipeline with honest abstention, a verified AIPW/IPCW implementation,
  a matched small-sample evaluation, and a documented negative result.
- *What would you do with more data?* At n ≈ 4000 discovery the same pipeline
  reaches 55–70% commitment and the support floor can be 200; the simulation
  quantifies the operating range. That is the sample-size answer, not another
  algorithm.
