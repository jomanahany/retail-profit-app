"""
Retail Order Profitability – Streamlit app
Run:  streamlit run app.py
Uses the SAME pipeline code (retail_features.py) and the saved fitted model
(models/retail_profit_model.joblib) produced by retail_sales_ml.ipynb.
"""
import re
import sys
from pathlib import Path
from datetime import date

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap
import streamlit as st

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
import retail_features as rf  # noqa: E402  (must be importable to unpickle the model)
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier  # noqa: E402

MODEL_PATH = APP_DIR / "retail_profit_model.joblib"

st.set_page_config(page_title="Order Profitability Checker", page_icon="🛒", layout="wide")


# --------------------------------------------------------------------------
# Loading (cached)
# --------------------------------------------------------------------------
@st.cache_resource(show_spinner="Loading model…")
def load_bundle():
    if not MODEL_PATH.exists():
        return None  # model file is in the repo root
    return joblib.load(MODEL_PATH)


@st.cache_resource(show_spinner=False)
def get_explainer(_bundle):
    clf = _bundle["pipeline"][-1]
    if isinstance(clf, (RandomForestClassifier, HistGradientBoostingClassifier)):
        return shap.TreeExplainer(clf)
    return shap.LinearExplainer(clf, _bundle["meta"]["background"])


bundle = load_bundle()
if bundle is None:
    st.error("Model file not found. Run `retail_sales_ml.ipynb` first – it creates `models/retail_profit_model.joblib`.")
    st.stop()

pipe, calibrator, threshold, meta = bundle["pipeline"], bundle["calibrator"], bundle["threshold"], bundle["meta"]
CAL = bool(meta["calibration_used"])
SCORE_NAME = "Probability of being profitable (calibrated)" if CAL else "Model score (NOT a calibrated probability)"


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def predict_scores(valid_df: pd.DataFrame) -> np.ndarray:
    p = pipe.predict_proba(valid_df)[:, 1]
    return calibrator.predict(p) if calibrator is not None else p


def explain_rows(valid_df: pd.DataFrame) -> pd.DataFrame:
    """SHAP values summed back to the ORIGINAL features (one row per input row)."""
    Xt = pipe[:-1].transform(valid_df)
    v = get_explainer(bundle).shap_values(Xt)
    if isinstance(v, list):
        v = v[1]
    v = np.asarray(v)
    if v.ndim == 3:
        v = v[:, :, 1]
    names = list(pipe[1].get_feature_names_out())
    groups = [rf.group_feature(n) for n in names]
    return pd.DataFrame(v, columns=names).T.groupby(groups).sum().T


def clean_single_message(msg: str) -> str:
    msg = re.sub(r"\s*[-–]?\s*\(?(?:in )?row\(s\) 1\)?", "", msg)
    return msg.replace(" .", ".")


def show_errors(errors, single=False):
    st.error("Please fix the following before predicting:")
    for e in errors:
        st.markdown(f"- {clean_single_message(e) if single else e}")


def local_chart(contrib: pd.Series, feat_row: pd.Series, k=8):
    top = contrib.reindex(contrib.abs().sort_values(ascending=False).index).head(k).iloc[::-1]
    labels = []
    for f in top.index:
        v = feat_row.get(f, "")
        labels.append(f"{f} = {v:.2f}" if isinstance(v, (int, float, np.floating, np.integer)) else f"{f} = {v}")
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.barh(labels, top.values, color=["#2e9e4f" if x > 0 else "#d9534f" for x in top.values])
    ax.axvline(0, color="k", lw=0.8)
    ax.set_xlabel("Push on the prediction  (green → profitable, red → loss-making)")
    plt.tight_layout()
    return fig


def plain_language(contrib: pd.Series, feat_row: pd.Series) -> str:
    def fmt(f):
        v = feat_row.get(f, "")
        return f"**{f}** ({v:.2f})" if isinstance(v, (int, float, np.floating, np.integer)) else f"**{f}** ({v})"
    pos = [f for f in contrib.sort_values(ascending=False).index[:2] if contrib[f] > 0]
    neg = [f for f in contrib.sort_values().index[:2] if contrib[f] < 0]
    up = ", ".join(fmt(f) for f in pos) or "no strong factor"
    down = ", ".join(fmt(f) for f in neg) or "no strong factor"
    return f"Factors pushing towards **profitable**: {up}. Factors pushing towards **loss-making**: {down}."


# --------------------------------------------------------------------------
# Sidebar
# --------------------------------------------------------------------------
with st.sidebar:
    st.header("About this tool")
    st.write("Checks whether a planned **order line** is likely to make or lose money, using information known when the order is booked.")
    tm = meta["test_metrics"]
    st.caption(f"Model: **{meta['model_name']}**")
    st.caption(f"Held-out test: ROC-AUC {tm['ROC-AUC']:.3f} · macro-F1 {tm['F1-macro']:.3f} · recall(loss-making) {tm['Recall (loss)']:.3f}")
    st.caption(f"Decision threshold on the score: {threshold:.2f}")
    st.info(("The percentage is a **calibrated probability** (checked on training data), "
             if CAL else "The number below is a **model score**, not a calibrated probability, ") +
            "learned from one retailer's 2014–2017 US orders. Use it to prioritise review, not as a guarantee.")
    st.caption("Trained on: " + meta["dataset_note"])

st.title("🛒 Order Profitability Checker")
tab1, tab2, tab3 = st.tabs(["Single order", "Batch (CSV)", "How the model behaves"])

# --------------------------------------------------------------------------
# Tab 1 – single order
# --------------------------------------------------------------------------
with tab1:
    cats, st2r, sc2c = meta["categories"], meta["state_to_region"], meta["subcat_to_cat"]

    ex_cols = st.columns([1, 1, 3])
    for col, (label, ex) in zip(ex_cols[:2], meta["examples"].items()):
        if col.button(f"Load: {label}"):
            for key, val in {"od": pd.to_datetime(ex["Order Date"]).date(), "sd": pd.to_datetime(ex["Ship Date"]).date(),
                             "mode": ex["Ship Mode"], "seg": ex["Segment"], "reg": ex["Region"], "state": ex["State"],
                             "cat": ex["Category"], "sub": ex["Sub-Category"], "sales": float(ex["Sales"]),
                             "qty": int(ex["Quantity"]), "disc": float(ex["Discount"])}.items():
                st.session_state[key] = val
            st.rerun()

    for _k, _v in {"od": date(2017, 12, 1), "sd": date(2017, 12, 5), "mode": cats["Ship Mode"][0], "seg": cats["Segment"][0],
                   "reg": cats["Region"][0], "cat": cats["Category"][0], "sales": 150.0, "qty": 3, "disc": 0.0}.items():
        st.session_state.setdefault(_k, _v)

    c1, c2, c3 = st.columns(3)
    with c1:
        st.subheader("Order")
        od = st.date_input("Order date", min_value=date(2010, 1, 1), max_value=date(2035, 12, 31), key="od")
        sd = st.date_input("Ship date", min_value=date(2010, 1, 1), max_value=date(2035, 12, 31), key="sd")
        mode = st.selectbox("Ship mode", cats["Ship Mode"], key="mode")
        seg = st.selectbox("Customer segment", cats["Segment"], key="seg")
    with c2:
        st.subheader("Place & product")
        reg = st.selectbox("Region", cats["Region"], key="reg")
        states = sorted(s for s, r in st2r.items() if r == reg)
        if st.session_state.get("state") not in states:
            st.session_state["state"] = states[0]
        state = st.selectbox("State", states, key="state")
        cat = st.selectbox("Category", cats["Category"], key="cat")
        subs = sorted(s for s, c in sc2c.items() if c == cat)
        if st.session_state.get("sub") not in subs:
            st.session_state["sub"] = subs[0]
        sub = st.selectbox("Sub-category", subs, key="sub")
    with c3:
        st.subheader("Amounts")
        sales = st.number_input("Sales amount ($, after discount)", step=10.0, format="%.2f", key="sales")
        qty = st.number_input("Quantity", step=1, key="qty")
        disc = st.number_input("Discount (0 – 0.8, e.g. 0.2 = 20 %)", step=0.05, format="%.2f", key="disc")
        st.caption("Leave a field empty or enter an impossible value to see the validation messages.")

    if st.button("Check this order", type="primary"):
        record = pd.DataFrame([{"Order Date": od, "Ship Date": sd, "Ship Mode": mode, "Segment": seg, "Region": reg,
                                "State": state, "Category": cat, "Sub-Category": sub,
                                "Sales": sales, "Quantity": qty, "Discount": disc}])
        valid, errors = rf.validate_records(record, meta)
        if errors:
            show_errors(errors, single=True)
        else:
            score = float(predict_scores(valid)[0])
            is_profit = score >= threshold
            left, right = st.columns([1, 1.4])
            with left:
                if is_profit:
                    st.success("### ✅ Likely PROFITABLE")
                else:
                    st.error("### ⚠️ Likely LOSS-MAKING")
                st.metric(SCORE_NAME, f"{score:.1%}")
                st.progress(min(max(score, 0.0), 1.0))
                st.caption(f"Predicted *profitable* when the score is ≥ {threshold:.2f}. "
                           + ("Probabilities were calibrated on training data." if CAL else "Treat this as a ranking score."))
                lo, hi = meta["ranges"]["Discount"]
                if 0 < disc < hi and round(disc, 2) not in {0.1, 0.15, 0.2, 0.3, 0.32, 0.4, 0.45, 0.5, 0.6, 0.7, 0.8}:
                    st.warning("This discount level did not occur in the training data (it used discrete levels such as 0, 0.1, 0.2, 0.3 …). "
                               "The prediction is an interpolation – treat with extra caution.")
            with right:
                st.markdown("#### Why? (SHAP explanation for this order)")
                contrib = explain_rows(valid).iloc[0]
                feat_row = rf.add_features(valid).iloc[0]
                st.pyplot(local_chart(contrib, feat_row))
                st.markdown(plain_language(contrib, feat_row))
                st.caption("SHAP shows what the *model* relied on – an association in past data, not a proven cause. "
                           "Related features (e.g. sales-based ones) share credit.")

# --------------------------------------------------------------------------
# Tab 2 – batch
# --------------------------------------------------------------------------
with tab2:
    st.write("Upload a CSV with these columns: " + ", ".join(f"`{c}`" for c in rf.INPUT_COLUMNS) + ". Dates as `YYYY-MM-DD`.")
    tmpl = pd.DataFrame(list(meta["examples"].values()))[rf.INPUT_COLUMNS]
    st.download_button("Download a template CSV", tmpl.to_csv(index=False).encode(), "order_template.csv", "text/csv")
    up = st.file_uploader("CSV file", type=["csv"])
    if up is not None:
        try:
            raw = pd.read_csv(up)
        except Exception as exc:  # unreadable file
            st.error(f"Could not read the file as CSV: {exc}")
            raw = None
        if raw is not None:
            if len(raw) == 0:
                st.error("The file has no rows.")
            elif len(raw) > 5000:
                st.error("Please upload at most 5,000 rows at a time.")
            else:
                valid, errors = rf.validate_records(raw, meta)
                if errors:
                    show_errors(errors)
                else:
                    scores = predict_scores(valid)
                    out = raw.copy()
                    out["score"] = np.round(scores, 4)
                    out["prediction"] = np.where(scores >= threshold, "Profitable", "Loss-making")
                    st.success(f"Scored {len(out)} order lines – {int((scores < threshold).sum())} flagged as likely loss-making.")
                    st.dataframe(out, use_container_width=True)
                    st.download_button("Download results", out.to_csv(index=False).encode(), "scored_orders.csv", "text/csv")

# --------------------------------------------------------------------------
# Tab 3 – global behaviour
# --------------------------------------------------------------------------
with tab3:
    st.subheader("What drives the model overall? (global SHAP importance)")
    imp = pd.Series(meta["global_importance"]).sort_values().tail(10)
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh(imp.index, imp.values, color="#4c72b0")
    ax.set_xlabel("Average impact on the prediction (log-odds)")
    plt.tight_layout()
    st.pyplot(fig)
    st.markdown("""
* **Discount** is by far the strongest factor: no or small discounts → profitable; discounts of 30 % and above → almost always loss-making.
* **Sub-category** adds product-specific risk (e.g. Storage, Supplies, Tables, Bookcases are riskier; Copiers, Paper, Art safer).
* Price-per-unit and order size matter less; segment and shipping mode matter very little.
""")
    st.subheader("Held-out test results")
    st.dataframe(pd.Series(meta["test_metrics"], name="value").to_frame())
    st.subheader("Limitations")
    st.markdown("""
* Learned from **one sample retailer, 2014–2017, US only** – may not transfer to other businesses or markets.
* **No product cost data**: orders with discounts around 15–40 % (where profit flips) are the hardest to judge.
* Shows **association, not causation**; the discount is a business decision.
* Inputs outside the training range (e.g. discount > 0.8) are rejected rather than guessed.
""")
