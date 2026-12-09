# C200-commit on ACTG175 covariates with synthetic outcomes

Split-first design: the 1,054 real patients are split into discovery /
validation / assessment, then rows are resampled within each split with
fresh outcomes. No patient copy crosses a split.

**Scale note.** This is a large-sample UI demonstration (10,000 / 5,000
/ 5,000 rows), not the ACTG175 operating point. At the real split
(527 / 263 / 264) the same pipeline usually abstains; see Gate 49
(`results/gate49_verdict.md`).

Benefit exists only where `cd40 <= 340.0` (cohort median).

```
 strength  validation_effect  validation_se    lcb     decision  support  purity  recall
      0.0              0.017          0.113 -0.169 INSUFFICIENT      235   0.776   0.045
      0.2              0.056          0.115 -0.133 INSUFFICIENT      235   0.776   0.045
      0.4              0.088          0.027  0.043        TREAT     2838   0.885   0.506
      0.6              0.138          0.029  0.091        TREAT     2515   1.000   0.482
      0.8              0.165          0.029  0.118        TREAT     2515   1.000   0.482
```

## Committed run
- strength 0.6 · rule `cd40 <= 333.3 & cd80 > 775.6 & karnof > 80.1`
- support 2515 · validation n 1287
- effect +0.138 (SE 0.029) · LCB **+0.091**
- **decision TREAT** · purity 1.00 · recall 0.48
- true effect on validation +0.121
