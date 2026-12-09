"""CISCaRL interactive demonstration console.

Interactive version:
  * loads the trained bundle (joblib) and runs live inference
  * Plotly charts with hover, zoom and toggles
  * a what-if explorer: move covariates, see psi and survival change

Run from the repository root:
    py -3.13 -m streamlit run demo/app.py --server.port 8790
"""
from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from lifelines import CoxPHFitter, KaplanMeierFitter
from lifelines.statistics import logrank_test

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "ACTG175.csv"
RES = ROOT / "results"
BUNDLE = ROOT / "models" / "c200_commit_bundle.pkl"

NAVY, TEAL, AMBER, RED, GREY = "#12324B", "#2C7A7B", "#B7791F", "#B23A48", "#5C6B7A"
HORIZON = 730.0
RULE_TEXT = "cd40 ≤ 407.5  &  wtkg > 71.0  &  homo ≤ 0.5"

st.set_page_config(page_title="CISCaRL · Interactive Demo", page_icon="◈",
                   layout="wide", initial_sidebar_state="expanded")

st.markdown(
    """
    <style>
      .stApp { background:#F4F7F9; }
      .block-container { padding-top:1.0rem; padding-bottom:2rem; max-width:1600px; }
      .bar { display:flex; align-items:center; justify-content:space-between;
        background:#fff; border:1px solid #DDE4EB; border-radius:10px;
        padding:14px 20px; margin-bottom:14px; }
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
      div[data-testid="stMetricValue"] { font-size:1.22rem; color:#12324B;
        font-weight:700; }
      button[data-baseweb="tab"] { font-weight:600; font-size:0.85rem; }
      code { color:#12324B !important; background:#EEF3F7 !important;
        padding:1px 5px; border-radius:4px; }
      .note { color:#5C6B7A; font-size:0.74rem; }
      [data-testid="stMain"] { overflow-x:hidden; }
    </style>
    """, unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# data / model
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
def gates() -> pd.DataFrame:
    p = RES / "gate50_gates.csv"
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


@st.cache_data(show_spinner=False)
def power() -> pd.DataFrame:
    p = RES / "gate49_power.csv"
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


@st.cache_resource(show_spinner=False)
def bundle():
    return joblib.load(BUNDLE)


@st.cache_data(show_spinner=False)
def km_curves():
    d = cohort()
    out = {}
    for arm in (0, 1):
        s = d[d["arms"] == arm]
        k = KaplanMeierFitter().fit(s["days"], s["cens"])
        out[arm] = (k.survival_function_, k.confidence_interval_)
    return out


@st.cache_data(show_spinner=False)
def km_stats():
    d = cohort()
    lr = logrank_test(d.loc[d.arms == 0, "days"], d.loc[d.arms == 1, "days"],
                      event_observed_A=d.loc[d.arms == 0, "cens"],
                      event_observed_B=d.loc[d.arms == 1, "cens"])
    cph = CoxPHFitter().fit(d[["days", "cens", "arms"]], "days", "cens")
    km = km_curves()
    s0 = float(km[0][0].asof(HORIZON).iloc[0])
    s1 = float(km[1][0].asof(HORIZON).iloc[0])
    return {"hr": float(np.exp(cph.params_["arms"])),
            "lo": float(np.exp(cph.confidence_intervals_.loc["arms"].iloc[0])),
            "hi": float(np.exp(cph.confidence_intervals_.loc["arms"].iloc[1])),
            "p": float(lr.p_value), "s0": s0, "s1": s1,
            "events": int(d["cens"].sum()), "n": len(d)}


def sec(title: str, sub: str = "") -> None:
    st.markdown(f'<div class="sec-title">{title}</div>', unsafe_allow_html=True)
    if sub:
        st.markdown(f'<div class="sec-sub">{sub}</div>', unsafe_allow_html=True)


def base_layout(fig, height=320):
    fig.update_layout(
        template="plotly_white", height=height,
        margin=dict(l=10, r=10, t=30, b=10),
        font=dict(family="Segoe UI, sans-serif", size=11, color=NAVY),
        hoverlabel=dict(font_size=11),
        legend=dict(orientation="h", y=1.08, x=0, bgcolor="rgba(0,0,0,0)"),
        plot_bgcolor="white",
    )
    fig.update_xaxes(gridcolor="#E6EBF1", zeroline=False)
    fig.update_yaxes(gridcolor="#E6EBF1", zeroline=False)
    return fig


def fig_km(show_ci: bool):
    km = km_curves()
    fig = go.Figure()
    for arm, col, lab, fill in ((0, AMBER, "Arm 0 · ZDV", "rgba(183,121,31,0.15)"),
                                (1, NAVY, "Arm 1 · ZDV+ddI", "rgba(18,50,75,0.15)")):
        f, ci = km[arm]
        if show_ci:
            fig.add_trace(go.Scatter(x=list(ci.index) + list(ci.index)[::-1],
                                     y=list(ci.iloc[:, 1]) + list(ci.iloc[:, 0])[::-1],
                                     fill="toself", fillcolor=fill,
                                     line=dict(width=0), showlegend=False,
                                     hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=f.index, y=f.iloc[:, 0], mode="lines",
                                 name=lab, line=dict(color=col, width=2,
                                                     shape="hv"),
                                 hovertemplate="%{x:.0f} d · S=%{y:.3f}<extra></extra>"))
    fig.add_vline(x=HORIZON, line_dash="dash", line_color=GREY,
                  annotation_text="730 d", annotation_position="top")
    fig.update_xaxes(title="Days since randomisation", range=[0, 1050])
    fig.update_yaxes(title="Survival", range=[0, 1.02])
    return base_layout(fig, 360)


def fig_risk():
    d = cohort()
    rows = []
    for g in ["Low risk", "Medium risk", "High risk"]:
        s = d[d["risk"] == g]
        k = KaplanMeierFitter().fit(s["days"], s["cens"])
        rows.append((g, float(k.predict(HORIZON)), len(s)))
    fig = go.Figure(go.Bar(
        x=[r[0] for r in rows], y=[r[1] for r in rows],
        marker_color=[TEAL, AMBER, RED],
        text=[f"{r[1]:.3f}<br>n={r[2]}" for r in rows],
        textposition="outside",
        hovertemplate="%{x}<br>S(730)=%{y:.3f}<extra></extra>"))
    fig.update_yaxes(title="S(730)", range=[0, 1.05])
    return base_layout(fig, 330)


def fig_lcb():
    eff, se = 0.116, 0.222
    lo, hi = eff - 1.645 * se, eff + 1.645 * se
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[lo, hi], y=[0, 0], mode="lines",
                             line=dict(color=RED, width=6), showlegend=False,
                             hovertemplate="%{x:.3f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=[eff], y=[0], mode="markers",
                             marker=dict(color=RED, size=12),
                             name="validation effect",
                             hovertemplate="τ=%{x:.3f}<extra></extra>"))
    fig.add_vline(x=0, line_dash="dash", line_color=NAVY)
    fig.update_xaxes(title="Validation effect on 730-day survival",
                     range=[-0.5, 0.5])
    fig.update_yaxes(visible=False, range=[-1, 1])
    return base_layout(fig, 190)


def fig_mde():
    t = power()
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=t["discovery_support"],
                             y=t["min_detectable_effect"], mode="lines+markers",
                             line=dict(color=NAVY, width=2),
                             marker=dict(size=7),
                             name="MDE",
                             hovertemplate="support %{x}<br>MDE %{y:.3f}<extra></extra>"))
    fig.add_hline(y=0.116, line_dash="dash", line_color=RED,
                  annotation_text="observed 0.116", annotation_position="right")
    fig.update_xaxes(title="Discovery support of the rule")
    fig.update_yaxes(title="MDE (80% power)", range=[0, 1.0])
    return base_layout(fig, 330)


def fig_gates():
    t = gates()
    fig = go.Figure(go.Bar(
        x=t["quintile"], y=t["effect"],
        error_y=dict(type="data", array=1.96 * t["se"], visible=True),
        marker_color=[RED if i == 5 else NAVY for i in t["quintile"]],
        hovertemplate="Q%{x}<br>effect %{y:.3f}<extra></extra>"))
    fig.add_hline(y=0, line_color=GREY, line_width=1)
    fig.update_xaxes(title="Predicted-benefit quintile (1 = lowest)",
                     tickmode="array", tickvals=t["quintile"])
    fig.update_yaxes(title="Validation effect")
    return base_layout(fig, 340)


def fig_synth():
    t = scan()
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=t["strength"], y=t["lcb"], mode="lines+markers",
        line=dict(color=NAVY, width=2),
        marker=dict(size=10,
                    color=[TEAL if d == "TREAT" else RED for d in t["decision"]]),
        text=[f"{d} · LCB {l:+.3f}" for d, l in zip(t["decision"], t["lcb"])],
        hovertemplate="strength %{x}<br>%{text}<extra></extra>"))
    fig.add_hline(y=0, line_color=RED, line_dash="dash")
    fig.update_xaxes(title="Planted effect strength (log-HR)")
    fig.update_yaxes(title="One-sided 95% LCB")
    return base_layout(fig, 340)


def fig_surv_pair(s0, s1):
    fig = go.Figure(go.Bar(
        x=["Arm 0 · ZDV", "Arm 1 · ZDV+ddI"], y=[s0, s1],
        marker_color=[AMBER, NAVY], text=[f"{s0:.3f}", f"{s1:.3f}"],
        textposition="outside",
        hovertemplate="%{x}<br>S(730)=%{y:.3f}<extra></extra>"))
    fig.update_yaxes(title="Predicted S(730)", range=[0, 1.05])
    return base_layout(fig, 300)


# --------------------------------------------------------------------------- #
# state
# --------------------------------------------------------------------------- #
d = cohort()
kms = km_stats()
syn = scan()
g50 = gates()
b = bundle()
COV = b["features"]
MU, SD = b["standardisation"]["mu"], b["standardisation"]["sd"]
RULE = b["rule"]["conditions"]

DEFAULTS = {"cd40": 350.0, "cd80": 900.0, "age": 35.0, "wtkg": 75.0,
            "karnof": 95.0}
for k, v in DEFAULTS.items():
    st.session_state.setdefault(f"wi_{k}", v)
for k in ("homo", "race", "drugs", "symptom", "hemo", "gender", "str2"):
    st.session_state.setdefault(f"wi_{k}", False)

with st.sidebar:
    st.markdown('<div class="t1">◈ Interactive demo</div>', unsafe_allow_html=True)
    st.markdown('<div class="t2">CISCaRL · C200-commit</div>', unsafe_allow_html=True)
    st.divider()
    pat = st.selectbox("Seed what-if from patient", np.arange(len(d)),
                       format_func=lambda i: f"#{i+1} · arm {int(d.loc[i,'arms'])}")
    if st.button("Load patient into what-if", width="stretch"):
        for c in DEFAULTS:
            st.session_state[f"wi_{c}"] = float(d.loc[pat, c])
        for c in ("homo", "race", "drugs", "symptom", "hemo", "gender", "str2"):
            st.session_state[f"wi_{c}"] = bool(d.loc[pat, c])
        st.rerun()
    st.divider()
    show_ci = st.toggle("Show 95% CI bands", value=True)
    st.divider()
    st.markdown(
        '<div class="status no"><span class="dot"></span>'
        'real cohort: insufficient</div>', unsafe_allow_html=True)
    st.markdown('<div class="note" style="margin-top:6px;">Model bundle loaded from '
                '<code>models/c200_commit_bundle.pkl</code></div>',
                unsafe_allow_html=True)

st.markdown(
    '<div class="bar">'
    '  <div class="brand"><div class="mark">C</div><div>'
    '    <div class="t1">CISCaRL · Interactive Demonstration</div>'
    '    <div class="t2">Support-constrained subgroup discovery · ACTG 175</div>'
    '  </div></div>'
    '  <div><span class="status ok"><span class="dot"></span>model loaded</span></div>'
    '</div>', unsafe_allow_html=True)

t1, t2, t3, t4, t5 = st.tabs(
    ["1 · Overview", "2 · Survival", "3 · Decision", "4 · What-if", "5 · Synthetic"])

# --------------------------------------------------------------------------- #
with t1:
    m = st.columns(4)
    m[0].metric("Patients", f"{kms['n']:,}")
    m[1].metric("Events", f"{kms['events']}")
    m[2].metric("Rule patients", f"{int(d['in_rule'].sum())}",
                help="All 1,054 patients matching the rule; discovery support is 61")
    m[3].metric("Decision", "INSUFFICIENT",
                help="Validation LCB −0.250 < 0, so the model abstains")
    with st.container(border=True):
        sec("Two questions, two answers")
        st.markdown(
            "1. **Does the real trial support a subgroup?** No — validation LCB "
            "−0.250, so the model abstains.\n"
            "2. **Does the same pipeline commit when an effect exists?** Yes — "
            "on simulated outcomes built on the ACTG175 covariates (tab 5).\n\n"
            "Tab 3 explains the abstention, tab 4 runs the model live, tab 5 is "
            "the simulation.")
    with st.container(border=True):
        sec("Cohort flow", "disjoint partitions · seeds 2024 / 2025")
        st.markdown(
            '<div style="display:flex;gap:8px;">'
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
with t2:
    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            sec("Kaplan–Meier by arm", "hover for values · drag to zoom")
            st.plotly_chart(fig_km(show_ci), width="stretch",
                            config={"displaylogo": False})
    with c2:
        with st.container(border=True):
            sec("730-day survival by CD4 tertile")
            st.plotly_chart(fig_risk(), width="stretch",
                            config={"displaylogo": False})
    a, bb, c = st.columns(3)
    a.metric("HR (arm 1 vs 0)", f"{kms['hr']:.2f}",
             help=f"95% CI {kms['lo']:.2f}–{kms['hi']:.2f}")
    bb.metric("S(730) arm 0 / arm 1", f"{kms['s0']:.3f} / {kms['s1']:.3f}")
    c.metric("Log-rank p", "< 0.001")

# --------------------------------------------------------------------------- #
with t3:
    with st.container(border=True):
        st.markdown('<span class="status no"><span class="dot"></span>'
                    'real ACTG175 · decision: insufficient</span>',
                    unsafe_allow_html=True)
        st.markdown(f"<div style='margin-top:10px'><b>Selected rule</b><br>"
                    f"<code>{RULE_TEXT}</code> · support <b>61</b> · "
                    f"fallback <b>True</b></div>", unsafe_allow_html=True)
        st.caption("The 200-patient floor cannot be met (largest leaf 173); the "
                   "fallback is a 61-patient rule. Commitment needs LCB > 0.")
    k = st.columns(4)
    k[0].metric("Effect (validation)", "+0.116", help="Validation effect, n = 31")
    k[1].metric("SE", "0.222", help="Standard error of the validation effect")
    k[2].metric("95% LCB", "−0.250", help="One-sided 95% lower confidence bound")
    k[3].metric("Effect (assessment)", "+0.401", help="Descriptive only")
    with st.container(border=True):
        sec("Validation interval", "one-sided 95%")
        st.plotly_chart(fig_lcb(), width="stretch",
                        config={"displaylogo": False})
    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            sec("Why abstention is correct", "minimum detectable effect")
            st.plotly_chart(fig_mde(), width="stretch",
                            config={"displaylogo": False})
            st.caption("A 61-patient rule needs an effect of 0.64 at 80% power; "
                       "the observed effect is 0.11.")
    with c2:
        with st.container(border=True):
            sec("Benefit separability (GATES)", "does the model rank patients?")
            st.plotly_chart(fig_gates(), width="stretch",
                            config={"displaylogo": False})
            st.caption("Top − bottom +0.189 [−0.219, +0.583]: the quintiles are "
                       "not monotone, so the ranking is not supported.")

# --------------------------------------------------------------------------- #
with t4:
    st.markdown('<div class="note">Live inference from the saved bundle. Move a '
                'covariate and the prediction updates immediately. The subgroup '
                'decision itself remains INSUFFICIENT on the real trial.</div>',
                unsafe_allow_html=True)
    c1, c2, c3 = st.columns([0.34, 0.33, 0.33])
    with c1:
        with st.container(border=True):
            sec("Covariates", "rule uses cd40, wtkg, homo")
            st.slider("cd40", 0.0, 1200.0, key="wi_cd40", step=5.0)
            st.slider("wtkg", 30.0, 165.0, key="wi_wtkg", step=0.5)
            st.slider("cd80", 0.0, 5100.0, key="wi_cd80", step=10.0)
            st.slider("age", 10.0, 70.0, key="wi_age", step=1.0)
            st.slider("karnof", 60.0, 100.0, key="wi_karnof", step=5.0)
            st.toggle("homo", key="wi_homo")
            st.toggle("race", key="wi_race")
            st.toggle("drugs", key="wi_drugs")
            st.toggle("symptom", key="wi_symptom")
    with c2:
        with st.container(border=True):
            sec("Model output", "same standardisation as training")
            vec = np.array([st.session_state[f"wi_{c}"] for c in COV], float)
            z = (vec - MU) / SD
            psi = float(b["cart"].predict(z.reshape(1, -1))[0])
            dfz = pd.DataFrame(z.reshape(1, -1), columns=COV)
            s0 = float(b["cox_arm0"].predict_survival_function(
                dfz, times=[HORIZON]).iloc[0, 0])
            s1 = float(b["cox_arm1"].predict_survival_function(
                dfz, times=[HORIZON]).iloc[0, 0])
            inside = all((z[f] <= t) if op == "<=" else (z[f] > t)
                         for f, op, t in RULE)
            st.metric("Predicted τ(730 | x)", f"{psi:+.3f}")
            st.metric("Rule membership", "inside" if inside else "outside")
            st.metric("Predicted S(730)", f"{s0:.3f} → {s1:.3f}",
                      delta=f"{s1 - s0:+.3f}")
            st.caption("ψ is the CART's prediction; S(730) comes from the saved "
                       "per-arm Cox models.")
    with c3:
        with st.container(border=True):
            sec("Predicted survival at 730")
            st.plotly_chart(fig_surv_pair(s0, s1), width="stretch",
                            config={"displaylogo": False})
    with st.container(border=True):
        sec("Rule path", "all three conditions must pass")
        rows = []
        for f, op, t in RULE:
            val = float(st.session_state[f"wi_{COV[f]}"])
            raw_thr = float(t * SD[f] + MU[f])
            ok = (val <= raw_thr) if op == "<=" else (val > raw_thr)
            rows.append({"condition": f"{COV[f]} {op} {raw_thr:.1f}",
                         "value": f"{val:.1f}",
                         "pass": "✓" if ok else "✗"})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

# --------------------------------------------------------------------------- #
with t5:
    st.markdown(
        '<div style="background:#FDF1DC;border:1px solid #F0DCB4;border-radius:8px;'
        'padding:10px 14px;margin-bottom:12px;color:#8A5A10;font-size:0.82rem;">'
        '<b>SIMULATION.</b> Outcomes are generated on the real ACTG175 '
        'covariates. These are not trial data and not evidence about ZDV+ddI.'
        '</div>', unsafe_allow_html=True)
    if syn.empty:
        st.info("Run `py -3.13 demo_synthetic_c200.py` first.")
    else:
        s = st.select_slider("Planted effect strength (log-HR inside the subgroup)",
                             options=syn["strength"].tolist(),
                             value=0.6 if 0.6 in syn["strength"].tolist()
                             else syn["strength"].max())
        row = syn.loc[syn["strength"] == s].iloc[0]
        treat = row["decision"] == "TREAT"
        st.markdown(
            f'<div style="display:flex;gap:10px;align-items:center;margin:6px 0 12px;">'
            f'<span class="status {"ok" if treat else "no"}" style="font-size:0.85rem;">'
            f'<span class="dot"></span>{row["decision"]}</span>'
            f'<span class="status sim">HR ≈ {np.exp(-s):.2f}</span></div>',
            unsafe_allow_html=True)
        k = st.columns(4)
        k[0].metric("Effect (validation)", f"{row['validation_effect']:+.3f}")
        k[1].metric("SE", f"{row['validation_se']:.3f}")
        k[2].metric("95% LCB", f"{row['lcb']:+.3f}")
        k[3].metric("Support", f"{int(row['support'])}")
        c1, c2 = st.columns([0.52, 0.48])
        with c1:
            with st.container(border=True):
                sec("Decision across planted strengths")
                st.plotly_chart(fig_synth(), width="stretch",
                                config={"displaylogo": False})
        with c2:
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
                st.caption("Split-first design: no patient copy crosses a split.")
        st.dataframe(syn[["strength", "validation_effect", "validation_se", "lcb",
                          "decision", "support", "purity", "recall"]].round(3),
                     hide_index=True, width="stretch")

st.markdown('<div class="note" style="margin-top:18px;text-align:center;">'
            'CISCaRL · C200-commit · live inference from '
            '<code>models/c200_commit_bundle.pkl</code></div>',
            unsafe_allow_html=True)
