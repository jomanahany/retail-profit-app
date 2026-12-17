"""
Shared code for the Retail Sales Profitability project.

Used by BOTH the training notebook and the Streamlit app, so the app is
guaranteed to use exactly the same feature schema as the trained pipeline.

Task: binary classification - will an order line be profitable? (Profit > 0)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

# --------------------------------------------------------------------------
# Schema
# --------------------------------------------------------------------------
TARGET = "is_profitable"
DATE_COLS = ["Order Date", "Ship Date"]
CAT_FEATURES = ["Ship Mode", "Segment", "Region", "State", "Category", "Sub-Category"]
NUM_BASE = ["Sales", "Quantity", "Discount"]
# Columns a user (or the app) must provide for one order line:
INPUT_COLUMNS = DATE_COLS + CAT_FEATURES + NUM_BASE
# Engineered features (created inside the pipeline, from INPUT_COLUMNS only):
ENGINEERED = [
    "ship_days",            # shipping lag in days
    "order_month",          # seasonality
    "order_dow",            # day of week
    "list_price_per_unit",  # price per unit BEFORE discount = Sales / (Qty * (1 - Discount))
    "sales_per_unit",       # Sales / Quantity
    "log_sales",            # log1p(Sales) - tames the heavy right skew
    "is_discounted",        # Discount > 0
]


# --------------------------------------------------------------------------
# Feature engineering (stateless -> safe to apply before the train/test split
# logic, and it is part of the saved pipeline anyway)
# --------------------------------------------------------------------------
def add_features(X: pd.DataFrame, use_engineered: bool = True) -> pd.DataFrame:
    X = X.copy()
    if use_engineered:
        od = pd.to_datetime(X["Order Date"])
        sd = pd.to_datetime(X["Ship Date"])
        sales = X["Sales"].astype(float)
        qty = X["Quantity"].astype(float)
        disc = X["Discount"].astype(float)
        X["ship_days"] = (sd - od).dt.days
        X["order_month"] = od.dt.month
        X["order_dow"] = od.dt.dayofweek
        X["list_price_per_unit"] = sales / (qty * (1.0 - disc))
        X["sales_per_unit"] = sales / qty
        X["log_sales"] = np.log1p(sales)
        X["is_discounted"] = (disc > 0).astype(int)
        cols = CAT_FEATURES + NUM_BASE + ENGINEERED
    else:
        cols = CAT_FEATURES + NUM_BASE
    return X[cols]


def make_pipeline(model, use_engineered: bool = True) -> Pipeline:
    """Feature creation -> imputation/encoding/scaling -> model.
    Every learned step is fitted on training data only (inside CV folds too)."""
    num_cols = NUM_BASE + (ENGINEERED if use_engineered else [])
    prep = ColumnTransformer(
        [
            ("num", Pipeline([("imp", SimpleImputer(strategy="median")),
                              ("sc", StandardScaler())]), num_cols),
            ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")),
                              ("oh", OneHotEncoder(handle_unknown="infrequent_if_exist",
                                                   min_frequency=30,
                                                   sparse_output=False))]), CAT_FEATURES),
        ]
    )
    return Pipeline(
        [
            ("features", FunctionTransformer(add_features,
                                             kw_args={"use_engineered": use_engineered})),
            ("prep", prep),
            ("clf", model),
        ]
    )


def group_feature(transformed_name: str) -> str:
    """Map a transformed column name (e.g. 'cat__Region_West') back to the
    original feature ('Region') so explanations are readable."""
    name = transformed_name.split("__", 1)[-1]
    for c in CAT_FEATURES:
        if name == c or name.startswith(c + "_"):
            return c
    return name


# --------------------------------------------------------------------------
# Input validation (used by the Streamlit app, single input and CSV upload)
# --------------------------------------------------------------------------
def validate_records(df: pd.DataFrame, meta: dict):
    """Validate raw user records against what the model was trained on.

    Returns (clean_df, errors) where errors is a list of human-readable
    strings. The caller must NOT predict if errors is non-empty.
    """
    errors: list[str] = []
    missing_cols = [c for c in INPUT_COLUMNS if c not in df.columns]
    if missing_cols:
        return None, [f"Missing required column(s): {', '.join(missing_cols)}"]

    df = df[INPUT_COLUMNS].copy()

    # missing entries
    for c in INPUT_COLUMNS:
        bad = df.index[df[c].isna() | (df[c].astype(str).str.strip() == "")]
        if len(bad):
            errors.append(f"'{c}' is empty in row(s) {_rows(bad)}.")

    # dates
    for c in DATE_COLS:
        parsed = pd.to_datetime(df[c], errors="coerce")
        bad = df.index[parsed.isna() & df[c].notna()]
        if len(bad):
            errors.append(f"'{c}' is not a valid date in row(s) {_rows(bad)}.")
        df[c] = parsed

    # numerics
    for c in NUM_BASE:
        num = pd.to_numeric(df[c], errors="coerce")
        bad = df.index[num.isna() & df[c].notna()]
        if len(bad):
            errors.append(f"'{c}' must be a number (row(s) {_rows(bad)}).")
        df[c] = num

    # ranges (from training data)
    r = meta["ranges"]
    for c in NUM_BASE:
        lo, hi = r[c]
        bad = df.index[(df[c] < lo) | (df[c] > hi)]
        if len(bad):
            errors.append(f"'{c}' must be between {lo:g} and {hi:g} "
                          f"(the range the model was trained on) - row(s) {_rows(bad)}.")
    if (df["Sales"] <= 0).any():
        errors.append("'Sales' must be greater than 0.")
    bad = df.index[(df["Quantity"].notna()) & (df["Quantity"] != df["Quantity"].round())]
    if len(bad):
        errors.append(f"'Quantity' must be a whole number (row(s) {_rows(bad)}).")

    # date logic
    ok = df["Order Date"].notna() & df["Ship Date"].notna()
    bad = df.index[ok & (df["Ship Date"] < df["Order Date"])]
    if len(bad):
        errors.append(f"Ship Date is before Order Date in row(s) {_rows(bad)}.")
    lag = (df["Ship Date"] - df["Order Date"]).dt.days
    lo, hi = meta["ranges"]["ship_days"]
    bad = df.index[ok & (lag > hi)]
    if len(bad):
        errors.append(f"Shipping lag above {hi:g} days is outside the training range "
                      f"(row(s) {_rows(bad)}).")

    # unknown categories
    for c in CAT_FEATURES:
        known = set(meta["categories"][c])
        bad = df.index[df[c].notna() & ~df[c].isin(known)]
        if len(bad):
            vals = sorted(df.loc[bad, c].astype(str).unique())[:5]
            errors.append(f"Unknown {c} value(s) {vals} in row(s) {_rows(bad)}. "
                          f"Allowed: {sorted(known)}")

    # invalid combinations learned from the data
    st_reg = meta["state_to_region"]
    bad = df.index[df["State"].isin(st_reg) & (df["State"].map(st_reg) != df["Region"])]
    if len(bad):
        errors.append(f"State does not belong to the selected Region in row(s) {_rows(bad)}.")
    sub_cat = meta["subcat_to_cat"]
    bad = df.index[df["Sub-Category"].isin(sub_cat)
                   & (df["Sub-Category"].map(sub_cat) != df["Category"])]
    if len(bad):
        errors.append(f"Sub-Category does not belong to the selected Category in row(s) {_rows(bad)}.")

    return (df if not errors else None), errors


def _rows(idx) -> str:
    rows = [str(int(i) + 1) for i in list(idx)[:8]]
    more = "..." if len(idx) > 8 else ""
    return ", ".join(rows) + more
