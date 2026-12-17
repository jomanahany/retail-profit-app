"""
Big Data & ML Pipeline -> Power BI Star Schema Data Preparation
Replicates the cleaning, feature engineering, and RFM K-Means clustering from
Superstore_PySpark_Project_(2).ipynb and incorporates the verified ML evaluation
and SHAP feature importance outputs from retail_sales_ml.ipynb / joblib.
"""
from __future__ import annotations

import pathlib
import numpy as np
import pandas as pd

BASE_DIR = pathlib.Path(__file__).resolve().parent
RAW_CSV = BASE_DIR / "retail_sales_ml_project" / "retail_project" / "data" / "superstore.csv"
OUT_DIR = BASE_DIR / "powerbi_data"
# Optional outputs written by the PySpark notebook (section 8.1). When present, the dashboard uses
# Spark's K-Means labels, Spark's silhouette scores and Spark's MLlib test metrics.
SPARK_DIR = BASE_DIR / "powerbi_data_spark"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def standardize(X: np.ndarray) -> np.ndarray:
    mean = X.mean(axis=0)
    std = X.std(axis=0, ddof=1)
    std = np.where(std == 0, 1.0, std)
    return (X - mean) / std


def kmeans_numpy(X: np.ndarray, k: int, seed: int = 42, n_init: int = 10, max_iter: int = 200):
    rng = np.random.default_rng(seed)
    best_inertia = np.inf
    best_labels = None
    best_centers = None
    n = len(X)
    for _ in range(n_init):
        # k-means++ initialization
        centers = [X[rng.integers(n)]]
        for _ in range(1, k):
            d2 = np.min([np.sum((X - c) ** 2, axis=1) for c in centers], axis=0)
            probs = d2 / d2.sum()
            centers.append(X[rng.choice(n, p=probs)])
        centers = np.array(centers)
        for _ in range(max_iter):
            dists = np.linalg.norm(X[:, None, :] - centers[None, :, :], axis=2)
            labels = np.argmin(dists, axis=1)
            new_centers = np.array([
                X[labels == j].mean(axis=0) if np.any(labels == j) else centers[j]
                for j in range(k)
            ])
            if np.allclose(new_centers, centers, atol=1e-6):
                centers = new_centers
                break
            centers = new_centers
        inertia = float(np.sum((X - centers[labels]) ** 2))
        if inertia < best_inertia:
            best_inertia = inertia
            best_labels = labels
            best_centers = centers
    return best_labels, best_centers


def silhouette_score_numpy(X: np.ndarray, labels: np.ndarray) -> float:
    n = len(X)
    dists = np.linalg.norm(X[:, None, :] - X[None, :, :], axis=2)
    unique_labels = np.unique(labels)
    s = np.zeros(n)
    for i in range(n):
        c_i = labels[i]
        in_mask = labels == c_i
        if np.sum(in_mask) > 1:
            a_i = dists[i, in_mask].sum() / (np.sum(in_mask) - 1)
        else:
            a_i = 0.0
        b_i = np.inf
        for c_other in unique_labels:
            if c_other == c_i:
                continue
            out_mask = labels == c_other
            b_i = min(b_i, float(dists[i, out_mask].mean()))
        denom = max(a_i, b_i)
        s[i] = (b_i - a_i) / denom if denom > 0 else 0.0
    return float(s.mean())


def main():
    raw = pd.read_csv(RAW_CSV, encoding="ISO-8859-1")
    # Rename columns cleanly (matching Spark notebook)
    raw.columns = [c.replace(" ", "_").replace("-", "_") for c in raw.columns]

    # Trim string columns
    for col in raw.select_dtypes(include=["object", "string"]).columns:
        raw[col] = raw[col].astype(str).str.strip()

    # Drop artificial Row_ID and deduplicate (9994 -> 9993)
    clean = raw.drop(columns=["Row_ID"]).drop_duplicates().dropna(
        subset=["Sales", "Profit", "Quantity", "Discount"]
    ).copy()

    clean["Order_Date"] = pd.to_datetime(clean["Order_Date"], format="%m/%d/%Y")
    clean["Ship_Date"] = pd.to_datetime(clean["Ship_Date"], format="%m/%d/%Y")

    # Feature engineering matching Spark Cell 10 & retail_features.py
    clean["Order_Year"] = clean["Order_Date"].dt.year
    clean["Order_Month"] = clean["Order_Date"].dt.month
    clean["Order_YearMonth"] = clean["Order_Date"].dt.strftime("%Y-%m")
    clean["Ship_Days"] = (clean["Ship_Date"] - clean["Order_Date"]).dt.days
    clean["Profit_Margin"] = np.where(
        clean["Sales"] != 0, np.round(clean["Profit"] / clean["Sales"], 4), 0.0
    )
    clean["Is_Loss"] = (clean["Profit"] < 0).astype(int)
    clean["Order_Status"] = np.where(clean["Profit"] < 0, "Loss-Making", "Profitable")

    conds = [
        clean["Discount"] == 0,
        clean["Discount"] <= 0.2,
        clean["Discount"] <= 0.4,
    ]
    choices = ["0%", "1-20%", "21-40%"]
    clean["Discount_Bucket"] = np.select(conds, choices, default=">40%")
    clean["Discount_Bucket_Order"] = np.select(conds, [1, 2, 3], default=4)
    clean["Sales_Per_Unit"] = np.round(clean["Sales"] / clean["Quantity"], 4)
    clean["List_Price_Per_Unit"] = np.round(
        clean["Sales"] / (clean["Quantity"] * (1.0 - clean["Discount"])), 4
    )

    # Build Dim_Product with unique surrogate Product_Key
    dim_product = (
        clean[["Product_ID", "Category", "Sub_Category", "Product_Name"]]
        .drop_duplicates()
        .sort_values(["Category", "Sub_Category", "Product_ID", "Product_Name"])
        .reset_index(drop=True)
    )
    dim_product.insert(0, "Product_Key", np.arange(1, len(dim_product) + 1))

    clean = clean.merge(
        dim_product,
        on=["Product_ID", "Category", "Sub_Category", "Product_Name"],
        how="left",
    )

    # Build Fact_Orders
    fact_cols = [
        "Order_ID",
        "Order_Date",
        "Ship_Date",
        "Ship_Mode",
        "Customer_ID",
        "Product_Key",
        "Product_ID",
        "Country",
        "City",
        "State",
        "Postal_Code",
        "Region",
        "Sales",
        "Quantity",
        "Discount",
        "Profit",
        "Order_Year",
        "Order_Month",
        "Order_YearMonth",
        "Ship_Days",
        "Profit_Margin",
        "Is_Loss",
        "Order_Status",
        "Discount_Bucket",
        "Discount_Bucket_Order",
        "Sales_Per_Unit",
        "List_Price_Per_Unit",
    ]
    fact_orders = clean[fact_cols].copy()
    fact_orders["Order_Date"] = fact_orders["Order_Date"].dt.strftime("%Y-%m-%d")
    fact_orders["Ship_Date"] = fact_orders["Ship_Date"].dt.strftime("%Y-%m-%d")

    # Build Dim_Date (full calendar years 2014-01-01 to 2017-12-31 for Time Intelligence)
    min_year = clean["Order_Date"].dt.year.min()
    max_year = clean["Order_Date"].dt.year.max()
    dates = pd.date_range(f"{min_year}-01-01", f"{max_year}-12-31", freq="D")
    dim_date = pd.DataFrame({
        "Date": dates.strftime("%Y-%m-%d"),
        "Year": dates.year,
        "Quarter": dates.quarter,
        "Quarter_Label": "Q" + dates.quarter.astype(str) + " " + dates.year.astype(str),
        "Month_No": dates.month,
        "Month_Name": dates.strftime("%B"),
        "Month_Short": dates.strftime("%b"),
        "Year_Month": dates.strftime("%Y-%m"),
        "Day_Of_Week": dates.strftime("%A"),
    })

    # Build Dim_Customer_RFM (matching Spark Cell 14 + Cell 30)
    ref_date = clean["Order_Date"].max()
    cust = (
        clean.groupby("Customer_ID", as_index=False)
        .agg(
            Customer_Name=("Customer_Name", "first"),
            Segment=("Segment", "first"),
            Primary_Region=("Region", lambda s: s.mode().iloc[0]),
            Last_Order_Date=("Order_Date", "max"),
            Frequency=("Order_ID", "nunique"),
            Monetary=("Sales", "sum"),
            Total_Profit=("Profit", "sum"),
            Avg_Discount=("Discount", "mean"),
            Loss_Lines=("Is_Loss", "sum"),
            Total_Lines=("Order_ID", "count"),
        )
    )
    cust["Recency"] = (ref_date - cust["Last_Order_Date"]).dt.days
    cust["Monetary"] = cust["Monetary"].round(2)
    cust["Total_Profit"] = cust["Total_Profit"].round(2)
    cust["Avg_Discount"] = cust["Avg_Discount"].round(4)
    cust["Customer_Margin_Pct"] = np.where(
        cust["Monetary"] != 0, np.round(cust["Total_Profit"] / cust["Monetary"], 4), 0.0
    )
    cust["Last_Order_Date"] = cust["Last_Order_Date"].dt.strftime("%Y-%m-%d")

    spark_rfm = SPARK_DIR / "dim_customer_rfm.csv"
    spark_sil = SPARK_DIR / "rfm_silhouette_spark.csv"
    if spark_rfm.exists() and spark_sil.exists():
        # Use the Spark MLlib K-Means (k=4) labels and silhouette scores from the notebook
        print("Using Spark K-Means labels from", spark_rfm)
        labels_df = pd.read_csv(spark_rfm, usecols=["Customer_ID", "Cluster_ID"])
        cust = cust.merge(labels_df, on="Customer_ID", how="left")
        assert cust["Cluster_ID"].notna().all(), "Spark cluster labels missing for some customers"
        cust["Cluster_ID"] = cust["Cluster_ID"].astype(int)
        sil_df = pd.read_csv(spark_sil).rename(columns={"Silhouette": "Silhouette_Score"})
        sil_df["Silhouette_Score"] = sil_df["Silhouette_Score"].round(4)
    else:
        # Fallback without Spark: NumPy re-implementation (labels/scores can differ slightly from Spark)
        print("powerbi_data_spark/ not found: using the NumPy K-Means fallback")
        rfm_scaled = standardize(cust[["Recency", "Frequency", "Monetary"]].to_numpy(dtype=float))
        sil_rows = []
        for k in range(2, 7):
            lbl, _ = kmeans_numpy(rfm_scaled, k=k, seed=42)
            sil_rows.append({"k": k, "Silhouette_Score": round(silhouette_score_numpy(rfm_scaled, lbl), 4)})
        sil_df = pd.DataFrame(sil_rows)
        labels, _ = kmeans_numpy(rfm_scaled, k=4, seed=42)
        cust["Cluster_ID"] = labels

    # Assign descriptive business segment names based on cluster centroids
    summary = cust.groupby("Cluster_ID")[["Recency", "Frequency", "Monetary", "Total_Profit"]].mean()
    # Rank clusters cleanly:
    # Highest Monetary -> VIP Champions
    # Highest Recency -> At-Risk / Dormant
    # Remaining two: higher Frequency -> Loyal Core; lower Frequency -> Emerging / Occasional
    remaining = set(summary.index.tolist())
    vip_id = int(summary["Monetary"].idxmax())
    remaining.remove(vip_id)
    dormant_id = int(summary.loc[list(remaining), "Recency"].idxmax())
    remaining.remove(dormant_id)
    rem_list = sorted(list(remaining), key=lambda cid: summary.loc[cid, "Frequency"], reverse=True)
    loyal_id = int(rem_list[0])
    occasional_id = int(rem_list[1])

    cluster_meta = {
        vip_id: (
            "VIP Champions",
            "Protect margins via tiered loyalty perks instead of deep (>20%) ad-hoc discounts.",
        ),
        loyal_id: (
            "Loyal Core",
            "Cross-sell Technology & Office Supplies bundles; reward repeat order frequency.",
        ),
        occasional_id: (
            "Recent / Growth",
            "Nurture second/third repeat purchase with targeted low-discount (<15%) offers.",
        ),
        dormant_id: (
            "At-Risk / Dormant",
            "Run win-back campaigns focused on high-margin categories (Paper, Copiers, Appliances).",
        ),
    }
    cust["Cluster_Name"] = cust["Cluster_ID"].map(lambda c: cluster_meta[int(c)][0])
    cust["Recommended_Action"] = cust["Cluster_ID"].map(lambda c: cluster_meta[int(c)][1])

    # ML Model Comparison: PySpark MLlib rows = Superstore_PySpark_Project.ipynb section 6 (re-run on the
    # 9,993 clean lines, test n=1,963); scikit-learn rows = retail_sales_ml.ipynb cells 56/60.
    ml_comparison = pd.DataFrame([
        {
            "Model": "Hist. Gradient Boosting (Sklearn Test)",
            "Stage": "Held-out Test (n=2,035)",
            "ROC_AUC": 0.9887,
            "PR_AUC": 0.9971,
            "F1_Macro": 0.9281,
            "Recall_Loss": 0.8889,
            "Precision_Loss": 0.8773,
            "Accuracy": 0.9563,
        },
        {
            "Model": "PySpark Gradient-Boosted Trees",
            "Stage": "Spark Test Split (n=1,963)",
            "ROC_AUC": 0.9847,
            "PR_AUC": 0.9530,
            "F1_Macro": np.nan,
            "Recall_Loss": 0.9495,
            "Precision_Loss": 0.7469,
            "Accuracy": 0.9287,
        },
        {
            "Model": "PySpark Random Forest (Tuned)",
            "Stage": "Spark 3-Fold CV, Test Split (n=1,963)",
            "ROC_AUC": 0.9849,
            "PR_AUC": 0.9473,
            "F1_Macro": np.nan,
            "Recall_Loss": 0.8963,
            "Precision_Loss": 0.8043,
            "Accuracy": 0.9384,
        },
        {
            "Model": "PySpark Logistic Regression",
            "Stage": "Spark Test Split (n=1,963)",
            "ROC_AUC": 0.9856,
            "PR_AUC": 0.9498,
            "F1_Macro": np.nan,
            "Recall_Loss": 0.9601,
            "Precision_Loss": 0.7264,
            "Accuracy": 0.9231,
        },
        {
            "Model": "Hist. Gradient Boosting (Sklearn CV)",
            "Stage": "5-Fold Stratified Group CV",
            "ROC_AUC": 0.9876,
            "PR_AUC": 0.9967,
            "F1_Macro": 0.9182,
            "Recall_Loss": 0.9068,
            "Precision_Loss": np.nan,
            "Accuracy": 0.9468,
        },
        {
            "Model": "Random Forest (Sklearn Tuned CV)",
            "Stage": "5-Fold Stratified Group CV",
            "ROC_AUC": 0.9864,
            "PR_AUC": 0.9963,
            "F1_Macro": 0.9142,
            "Recall_Loss": 0.7861,
            "Precision_Loss": np.nan,
            "Accuracy": 0.9496,
        },
        {
            "Model": "Rule Baseline (Discount > 20%)",
            "Stage": "Held-out Test (n=2,035)",
            "ROC_AUC": np.nan,
            "PR_AUC": np.nan,
            "F1_Macro": 0.8985,
            "Recall_Loss": 0.7222,
            "Precision_Loss": 0.9750,
            "Accuracy": 0.9450,
        },
    ])

    # Global SHAP Feature Importance (extracted directly from retail_profit_model.joblib)
    ml_fi = pd.DataFrame([
        {"Feature": "Discount", "Mean_Abs_SHAP": 3.53057, "Feature_Group": "Pricing / Discount"},
        {"Feature": "Sub-Category", "Mean_Abs_SHAP": 1.29420, "Feature_Group": "Product"},
        {"Feature": "list_price_per_unit", "Mean_Abs_SHAP": 0.62231, "Feature_Group": "Engineered Price"},
        {"Feature": "sales_per_unit", "Mean_Abs_SHAP": 0.38567, "Feature_Group": "Engineered Price"},
        {"Feature": "ship_days", "Mean_Abs_SHAP": 0.23866, "Feature_Group": "Operations"},
        {"Feature": "Sales", "Mean_Abs_SHAP": 0.23782, "Feature_Group": "Order Volume"},
        {"Feature": "Category", "Mean_Abs_SHAP": 0.19798, "Feature_Group": "Product"},
        {"Feature": "Ship Mode", "Mean_Abs_SHAP": 0.17943, "Feature_Group": "Operations"},
        {"Feature": "order_month", "Mean_Abs_SHAP": 0.15213, "Feature_Group": "Seasonality"},
        {"Feature": "Quantity", "Mean_Abs_SHAP": 0.13590, "Feature_Group": "Order Volume"},
        {"Feature": "State", "Mean_Abs_SHAP": 0.12438, "Feature_Group": "Geography"},
        {"Feature": "order_dow", "Mean_Abs_SHAP": 0.10388, "Feature_Group": "Seasonality"},
        {"Feature": "Segment", "Mean_Abs_SHAP": 0.09371, "Feature_Group": "Customer"},
        {"Feature": "Region", "Mean_Abs_SHAP": 0.07958, "Feature_Group": "Geography"},
    ])

    # Held-out Test Error Breakdown (retail_sales_ml.ipynb Cell 62)
    ml_errors = pd.DataFrame([
        {"Outcome": "Correct Prediction", "Order_Lines": 1946, "Share_Pct": round(1946 / 2035, 4)},
        {"Outcome": "False Alarm (Predicted Loss, Actually Profitable)", "Order_Lines": 47, "Share_Pct": round(47 / 2035, 4)},
        {"Outcome": "Missed Loss (Predicted Profitable, Actually Loss)", "Order_Lines": 42, "Share_Pct": round(42 / 2035, 4)},
    ])

    fact_orders.to_csv(OUT_DIR / "fact_orders.csv", index=False)
    dim_product.to_csv(OUT_DIR / "dim_product.csv", index=False)
    dim_date.to_csv(OUT_DIR / "dim_date.csv", index=False)
    cust.to_csv(OUT_DIR / "dim_customer_rfm.csv", index=False)
    sil_df.to_csv(OUT_DIR / "rfm_silhouette.csv", index=False)
    ml_comparison.to_csv(OUT_DIR / "ml_model_comparison.csv", index=False)
    ml_fi.to_csv(OUT_DIR / "ml_feature_importance.csv", index=False)
    ml_errors.to_csv(OUT_DIR / "ml_error_summary.csv", index=False)

    print("Fact_Orders rows:", len(fact_orders))
    print("Dim_Product rows:", len(dim_product))
    print("Dim_Date rows:", len(dim_date))
    print("Dim_Customer_RFM rows:", len(cust))
    print("\nCluster Summary:")
    print(cust.groupby(["Cluster_ID", "Cluster_Name"])[["Recency", "Frequency", "Monetary", "Total_Profit"]].agg(["count", "mean"]).round(1))
    print("\nSilhouette Scores:")
    print(sil_df.to_string(index=False))


if __name__ == "__main__":
    main()
