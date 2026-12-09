"""CISCaRL demonstration console.

Four screens, built for a viva:
  1. Overview      — the cohort and the real ACTG175 decision
  2. Survival      — KM curves, CI, risk groups
  3. Decision      — why the real data abstains (LCB arithmetic)
  4. Synthetic     — the commit path firing on simulated outcomes
                     (clearly labelled SIMULATION, separate from trial evidence)

Run from the repository root:
    py -3.13 -m streamlit run demo/app.py --server.port 8790
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st
from lifelines import CoxPHFitter, KaplanMeierFitter
from lifelines.statistics import logrank_test

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "ACTG175.csv"
RES = ROOT / "results"
CACHE = ROOT / "dashboard" / "data"
HORIZON = 730.0
RULE = "cd40 ≤ 407.5  &  wtkg > 71.0  &  homo ≤ 0.5"

NAVY, TEAL, AMBER, RED = "#12324B", "#2C7A7B", "#B7791F", "#B23A48"
INK, MUTED, GRID = "#16232F", "#5C6B7A", "#E3E8EE"

st.set_page_config(page_title="CISCaRL · Demo Console", page_icon="◈",
                   layout="wide", initial_sidebar_state="collapsed")

st.markdown(
    """
    <style>
      .stApp { background:#F4F7F9; }
      .block-container { padding-top:1.0rem; padding-bottom:2rem; max-width:1500px; }
      h1,h2,h3,h4 { color:#16232F; }
      .bar { display:grid; grid-template-columns:1fr auto; align-items:center;
        gap:10px; background:#FFFFFF; border:1px solid #DDE4EB;
        border-radius:10px; padding:14px 20px; margin-bottom:16px; }
      .mark { width:38px; height:38px; border-radius:8px; background:#12324B;
        color:#fff; display:flex; align-items:center; justify-content:center;
        font-weight:700; font-size:18px; }
      .brand { display:flex; align-items:center; gap:12px; }
      .t1 { font-size:0.98rem; font-weight:700; color:#12324B; }
      .t2 { font-size:0.60rem; color:#5C6B7A; text-transform:uppercase;
        letter-spacing:0.12em; }
      .status { display:inline-flex; align-items:center; gap:7px;
        padding:7px 12px; border-radius:6px; font-size:0.66rem;
        font-weight:700; letter-spacing:0.06em; text-transform:uppercase; }
      .ok { background:#E6F4EF; color:#0C6B52; border:1px solid #BFE3D6; }
      .no { background:#FBEAEC; color:#8E2633; border:1px solid #F0C9CE; }
      .sim { background:#FDF1DC; color:#8A5A10; border:1px solid #F0DCB4; }
      .dot { width:7px; height:7px; border-radius:50%; background:currentColor; }
      .sec-title { font-size:0.70rem; font-weight:700; color:#12324B;
        text-transform:uppercase; letter-spacing:0.09em;
        border-left:3px solid #2C7A7B; padding-left:8px; margin:2px 0 8px; }
      .sec-sub { font-size:0.68rem; color:#5C6B7A; padding-left:11px;
        margin:-4px 0 10px; }
      div[data-testid="stMetric"] { background:#fff; border:1px solid #DDE4EB;
        border-radius:8px; padding:12px 14px; }
      div[data-testid="stMetricLabel"] p { color:#5C6B7A; font-size:0.64rem;
        font-weight:600; text-transform:uppercase; letter-spacing:0.08em; }
      div[data-testid="stMetricValue"] { font-size:1.25rem; color:#12324B;
        font-weight:700; }
      button[data-baseweb="tab"] { font-weight:600; font-size:0.86rem; }
      code { color:#12324B !important; background:#EEF3F7 !important;
        padding:1px 5px; border-radius:4px; }
      .note { color:#5C6B7A; font-size:0.74rem; }
      [data-testid="stMain"] { overflow-x:hidden; }
    </style>
    """, unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# data
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False)
def cohort() -> pd.DataFrame:
    d = pd.read_csv(DATA)
    d = d[d["arms"].isin([0, 1])].reset_index(drop=True)
    d["in_rule"] = ((d["cd40"] <= 407.5) & (d["wtkg"] > 71.0)
                    & (d["homo"] <= 0.5))
    d["risk"] = pd.qcut(d["cd40"], 3,
                        labels=["High risk", "Medium risk", "Low risk"])
    return d


@st.cache_data(show_spinner=False)
def scan() -> pd.DataFrame:
    p = RES / "demo_synthetic_c200_scan.csv"
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


@st.cache_data(show_spinner=False)
def survival():
    d = cohort()
    out = {}
    for arm in (0, 1):
        s = d[d["arms"] == arm]
        k = KaplanMeierFitter(label=f"Arm {arm}")
        k.fit(s["days"], s["cens"])
        out[arm] = k
    return out


@st.cache_data(show_spinner=False)
def metrics() -> dict:
    d = cohort()
    km = survival()
    cph = CoxPHFitter().fit(d[["days", "cens", "arms"]], "days", "cens")
    lr = logrank_test(d.loc[d.arms == 0, "days"], d.loc[d.arms == 1, "days"],
                      event_observed_A=d.loc[d.arms == 0, "cens"],
                      event_observed_B=d.loc[d.arms == 1, "cens"])
    return {
        "n": len(d),
        "events": int(d["cens"].sum()),
        "s730_0": float(km[0].predict(HORIZON)),
        "s730_1": float(km[1].predict(HORIZON)),
        "hr": float(np.exp(cph.params_["arms"])),
        "hr_lo": float(np.exp(cph.confidence_intervals_.loc["arms"].iloc[0])),
        "hr_hi": float(np.exp(cph.confidence_intervals_.loc["arms"].iloc[1])),
        "p": float(lr.p_value),
    }


def sec(title: str, sub: str = "") -> None:
    st.markdown(f'<div class="sec-title">{title}</div>', unsafe_allow_html=True)
    if sub:
        st.markdown(f'<div class="sec-sub">{sub}</div>', unsafe_allow_html=True)


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#D5DBE4")
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)


def fig_km() -> plt.Figure:
    km = survival()
    fig, ax = plt.subplots(figsize=(4.6, 3.2))
    for arm, col in ((0, AMBER), (1, NAVY)):
        f = km[arm].survival_function_
        ax.step(f.index, f.iloc[:, 0], where="post", lw=2.0, color=col,
                label=f"Arm {arm}")
    ax.axvline(HORIZON, color=MUTED, ls="--", lw=1)
    ax.set_xlim(0, 1050)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("Days", fontsize=8.5, color=MUTED)
    ax.set_ylabel("Survival", fontsize=8.5, color=MUTED)
    ax.legend(frameon=False, fontsize=7.5)
    style(ax)
    fig.tight_layout()
    return fig


def fig_ci(arm: int) -> plt.Figure:
    km = survival()[arm]
    f, ci = km.survival_function_, km.confidence_interval_
    col = NAVY if arm == 1 else AMBER
    fig, ax = plt.subplots(figsize=(4.6, 3.2))
    ax.fill_between(ci.index, ci.iloc[:, 0], ci.iloc[:, 1], step="post",
                    color=col, alpha=0.18, linewidth=0, label="95% CI")
    ax.step(f.index, f.iloc[:, 0], where="post", lw=2.0, color=col,
            label=f"Arm {arm}")
    ax.axvline(HORIZON, color=MUTED, ls="--", lw=1)
    ax.set_xlim(0, 1050)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("Days", fontsize=8.5, color=MUTED)
    ax.legend(frameon=False, fontsize=7.5)
    style(ax)
    fig.tight_layout()
    return fig


def fig_risk() -> plt.Figure:
    d = cohort()
    rows = []
    for g in ["Low risk", "Medium risk", "High risk"]:
        s = d[d["risk"] == g]
        k = KaplanMeierFitter().fit(s["days"], s["cens"])
        rows.append((g, float(k.predict(HORIZON)), len(s)))
    fig, ax = plt.subplots(figsize=(4.6, 3.2))
    bars = ax.bar([r[0] for r in rows], [r[1] for r in rows],
                  color=[TEAL, AMBER, RED], width=0.55)
    for b, (_, v, n) in zip(bars, rows):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.02, f"{v:.3f}",
                ha="center", fontsize=9, color=INK)
        ax.text(b.get_x() + b.get_width() / 2, 0.04, f"n={n}",
                ha="center", fontsize=7.5, color="white")
    ax.set_ylim(0, 1.0)
    ax.set_ylabel("S(730)", fontsize=8.5, color=MUTED)
    ax.set_xlabel("Baseline CD4 tertile", fontsize=8.5, color=MUTED)
    style(ax)
    fig.tight_layout()
    return fig


def fig_interval(row: pd.Series) -> plt.Figure:
    eff, se = float(row["validation_effect"]), float(row["validation_se"])
    lo, hi = eff - 1.645 * se, eff + 1.645 * se
    fig, ax = plt.subplots(figsize=(4.6, 1.6))
    col = TEAL if row["decision"] == "TREAT" else RED
    ax.hlines(0, min(lo, -0.02), max(hi, 0.02), color=GRID, lw=8)
    ax.plot([lo, hi], [0, 0], color=col, lw=3)
    ax.plot([eff], [0], "o", color=col, ms=8)
    ax.text(eff, 0.22, f"τ {eff:+.3f}", ha="center", fontsize=9, color=INK)
    ax.text(lo, -0.28, f"LCB {lo:+.3f}", ha="left", fontsize=7.5, color=MUTED)
    ax.text(hi, -0.28, f"UCB {hi:+.3f}", ha="right", fontsize=7.5, color=MUTED)
    ax.axvline(0, color=INK, lw=1, ls="--")
    ax.set_ylim(-0.45, 0.45)
    ax.set_yticks([])
    ax.set_xlabel("Validation effect on 730-day survival", fontsize=8.5,
                  color=MUTED)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    return fig


d = cohort()
km = metrics()
syn = scan()

# header
st.markdown(
    '<div class="bar">'
    '  <div class="brand"><div class="mark">C</div><div>'
    '    <div class="t1">CISCaRL · Demonstration Console</div>'
    '    <div class="t2">Support-constrained survival subgroup discovery · ACTG 175</div>'
    '  </div></div>'
    '  <div><span class="status no"><span class="dot"></span>'
    '  real cohort: insufficient</span></div>'
    '</div>', unsafe_allow_html=True)

tab1, tab2, tab3, tab4 = st.tabs(
    ["1 · Overview", "2 · Survival", "3 · Decision", "4 · Synthetic demo"])

# --------------------------------------------------------------------------- #
with tab1:
    m = st.columns(4)
    m[0].metric("Patients", f"{km['n']:,}", help="Arms 0 and 1")
    m[1].metric("Events", f"{km['events']}", help="Composite endpoint")
    m[2].metric("Rule patients", f"{int(d['in_rule'].sum())}",
                help="cd40 ≤ 407.5 & wtkg > 71 & homo ≤ 0.5")
    m[3].metric("Real-data decision", "INSUFFICIENT", help="Validation LCB −0.250")

    with st.container(border=True):
        sec("What this console shows",
            "two questions, two answers")
        st.markdown(
            "1. **Does the real trial support a subgroup claim?** No. The "
            "validation lower bound is below zero, so C200-commit abstains.\n"
            "2. **Does the same pipeline commit when a real effect exists?** "
            "Yes — on simulated outcomes built on the ACTG175 covariates, the "
            "commit path fires and the rule it recovers is close to the planted "
            "truth.\n\n"
            "Tab 3 explains the abstention; tab 4 is the **simulation**, "
            "labelled as such and kept separate from trial evidence.")

    with st.container(border=True):
        sec("Cohort flow", "disjoint partitions · split seeds 2024 / 2025")
        st.markdown(
            '<div style="display:flex;gap:8px;align-items:stretch;">'
            + "".join(
                f'<div style="flex:1;background:#F8FAFC;border:1px solid #DDE4EB;'
                f'border-radius:8px;padding:10px 14px;">'
                f'<div style="font-size:1.1rem;font-weight:700;color:#12324B;">{n}</div>'
                f'<div style="font-size:0.64rem;font-weight:700;color:#2B5F7E;'
                f'text-transform:uppercase;letter-spacing:.08em;">{lab}</div>'
                f'<div style="font-size:0.68rem;color:#5C6B7A;">{role}</div></div>'
                for n, lab, role in [("1,054", "Randomised", "arms 0 / 1"),
                                     ("527", "Discovery", "fit + select"),
                                     ("263", "Validation", "commit / abstain"),
                                     ("264", "Assessment", "held-out description")])
            + "</div>", unsafe_allow_html=True)

# --------------------------------------------------------------------------- #
with tab2:
    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            sec("Kaplan–Meier by arm", "censoring = repository convention")
            st.pyplot(fig_km(), width="stretch")
    with c2:
        with st.container(border=True):
            sec("95% CI · arm 1", "Greenwood band")
            st.pyplot(fig_ci(1), width="stretch")
    c3, c4 = st.columns(2)
    with c3:
        with st.container(border=True):
            sec("730-day survival by risk group", "baseline CD4 tertile")
            st.pyplot(fig_risk(), width="stretch")
    with c4:
        with st.container(border=True):
            sec("Key survival metrics", "unadjusted")
            a, b = st.columns(2)
            a.metric("S(730) arm 0", f"{km['s730_0']:.3f}")
            b.metric("S(730) arm 1", f"{km['s730_1']:.3f}")
            a.metric("HR (1 vs 0)", f"{km['hr']:.2f}")
            b.metric("Log-rank p", "< 0.001")
            st.caption(f"HR 95% CI [{km['hr_lo']:.2f}, {km['hr_hi']:.2f}].")

# --------------------------------------------------------------------------- #
with tab3:
    with st.container(border=True):
        st.markdown(
            '<span class="status no"><span class="dot"></span>'
            'Real ACTG175 · decision: insufficient</span>', unsafe_allow_html=True)
        st.markdown(
            f"<div style='margin-top:10px'><b>Selected rule</b><br>"
            f"<code>{RULE}</code> · discovery support <b>61</b> · "
            f"fallback <b>True</b></div>", unsafe_allow_html=True)
        st.caption("The 200-patient support floor cannot be met (largest leaf "
                   "173), so the procedure falls back to a 61-patient subgroup. "
                   "Commitment then requires the validation LCB to exceed zero.")

    k = st.columns(4)
    k[0].metric("Validation effect", "+0.116", help="n = 31")
    k[1].metric("Standard error", "0.222")
    k[2].metric("One-sided 95% LCB", "−0.250", help="Below 0 → abstain")
    k[3].metric("Overall τ(730)", "+0.124", help="95% CI −0.002 to +0.250")

    c1, c2 = st.columns([0.52, 0.48])
    with c1:
        with st.container(border=True):
            sec("Commitment arithmetic")
            st.markdown("```text\n"
                        "effect  = +0.116\n"
                        "SE      =  0.222\n"
                        "LCB     = effect − 1.645 × SE\n"
                        "        = 0.116 − 0.365\n"
                        "        = −0.249   →   < 0\n"
                        "decision = INSUFFICIENT\n```")
    with c2:
        with st.container(border=True):
            sec("Held-out assessment", "descriptive only")
            st.markdown("| quantity | value |\n|---|---|\n"
                        "| Effect | **+0.401** |\n"
                        "| 95% CI | [+0.033, +0.770] |\n"
                        "| n | 38 |\n"
                        "| role | descriptive |")
            st.caption("Not used for selection or commitment; not confirmatory.")

# --------------------------------------------------------------------------- #
with tab4:
    st.markdown(
        '<div style="background:#FDF1DC;border:1px solid #F0DCB4;border-radius:8px;'
        'padding:10px 14px;margin-bottom:12px;color:#8A5A10;font-size:0.82rem;">'
        '<b>SIMULATION.</b> Outcomes are generated on the real ACTG175 '
        'covariates. These are not trial data and not evidence about ZDV+ddI.'
        '</div>', unsafe_allow_html=True)

    if syn.empty:
        st.info("Run `py -3.13 demo_synthetic_c200.py` first.")
    else:
        strengths = syn["strength"].tolist()
        default = 0.6 if 0.6 in strengths else strengths[-1]
        s = st.select_slider("Planted effect strength (log-HR inside the subgroup)",
                             options=strengths, value=default)
        row = syn.loc[syn["strength"] == s].iloc[0]
        treat = row["decision"] == "TREAT"
        badge = "ok" if treat else "no"

        st.markdown(
            f'<div style="display:flex;gap:10px;align-items:center;margin:6px 0 12px;">'
            f'<span class="status {badge}" style="font-size:0.85rem;">'
            f'<span class="dot"></span>{row["decision"]}</span>'
            f'<span class="status sim">HR ≈ {np.exp(-s):.2f}</span></div>',
            unsafe_allow_html=True)

        k = st.columns(4)
        k[0].metric("Validation effect", f"{row['validation_effect']:+.3f}")
        k[1].metric("Standard error", f"{row['validation_se']:.3f}")
        k[2].metric("One-sided LCB", f"{row['lcb']:+.3f}")
        k[3].metric("Rule support", f"{int(row['support'])}")

        c1, c2 = st.columns([0.5, 0.5])
        with c1:
            with st.container(border=True):
                sec("Discovered rule", "raw units")
                st.markdown(f"<code>{row['rule']}</code>", unsafe_allow_html=True)
                st.markdown(
                    f"- purity **{row['purity']:.2f}** · recall "
                    f"**{row['recall']:.2f}**\n"
                    f"- true effect, validation "
                    f"**{row['true_validation_effect']:+.3f}**\n"
                    f"- true effect, assessment "
                    f"**{row['true_assessment_effect']:+.3f}**")
        with c2:
            with st.container(border=True):
                sec("Validation interval", "one-sided 95%")
                st.pyplot(fig_interval(row), width="stretch")

        with st.container(border=True):
            sec("Effect-strength scan", "same pipeline, same seed")
            show = syn[["strength", "validation_effect", "validation_se", "lcb",
                        "decision", "support", "purity", "recall"]].copy()
            st.dataframe(show.round(3), hide_index=True, width="stretch")
            st.caption("Split-first design: the 1,054 real patients are split "
                       "before resampling, so no patient copy crosses partitions.")

        st.markdown(
            '<div class="note">At strength 0 the same pipeline abstains; the '
            'commit path fires only when the simulated benefit is real. '
            'Strength 0.6 corresponds to HR ≈ 0.55.</div>',
            unsafe_allow_html=True)

st.markdown(
    '<div class="note" style="margin-top:18px;text-align:center;">'
    'CISCaRL · C200-commit · sources: results/CANONICAL_RESULTS.md, '
    'results/demo_synthetic_c200_scan.csv</div>', unsafe_allow_html=True)
