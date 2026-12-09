# Gate 50 — GATES and reduced complexity

Ranking uses the discovery CART; effects are estimated on validation
with AIPW from discovery-only nuisances (no leakage).

## GATES
```
 quintile  n  mean_score  effect    se     lo    hi
        1 53      -0.177  -0.010 0.126 -0.257 0.236
        2 53       0.058   0.429 0.123  0.189 0.669
        3 53       0.206   0.260 0.133 -0.000 0.521
        4 52       0.225   0.110 0.129 -0.144 0.364
        5 52       0.433   0.175 0.158 -0.135 0.485
```
- top − bottom: **+0.189** [-0.219, +0.583]
- trend slope across quintiles: +0.007
- ranking supported: **False**

## Reduced complexity (depth 2, 5% floor)
- rule: `cd40 <= 407.5 & homo <= 0.5`
- support 132, validation n 56
- effect +0.207 (SE 0.151), LCB -0.040
- decision: **INSUFFICIENT**
