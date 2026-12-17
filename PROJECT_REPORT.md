# Big Data Analytics Project Report: Superstore Retail Profitability & Customer Segmentation

**Course:** Big Data Analytics with Apache Spark  
**Team Members (5 students):**

| # | Name | Student ID |
|---|---|---|
| 1 | Jomana Hany | 692400429 |
| 2 | Marina Mourad | 692400431 |
| 3 | Jomana Ahmed | 692400502 |
| 4 | Kermina Kirollos | 692400436 |
| 5 | Youssef Samir Ramzy | 692400543 |


---

## 1. Problem Statement

Superstore is a US retail business selling **Furniture**, **Office Supplies**, and **Technology** across four regions (`West`, `East`, `Central`, `South`). While overall sales are strong (\$2.30M across 5,009 orders), nearly one in five order lines loses money. This project addresses four business questions:

1. **Profitability Drivers:** Which categories, sub-categories, regions, and customer segments generate or destroy profit?
2. **Discount Impact:** How does discounting affect profit margins and the probability of a loss-making order line?
3. **Loss Prediction (Classification):** Can we predict whether an order line will lose money (`Profit < 0`) at booking time before fulfillment?
4. **Customer Segmentation (Clustering):** Can customers be grouped via RFM (Recency, Frequency, Monetary) clustering for targeted marketing?

---

## 2. Dataset & Attribution

- **Dataset Name:** Sample - Superstore (`superstore.csv`)
- **Size & Scope:** `9,994` raw order lines (`9,993` after removing 1 duplicate without `Row_ID`), `21` columns, covering US retail orders from **2014 to 2017**.
- **Encoding:** `ISO-8859-1` (Latin-1), requiring explicit encoding and CSV quote/escape options during ingestion.
- **Source & Attribution:**
  - Originally published as Tableau's public *Sample - Superstore* dataset and hosted on Kaggle: <https://www.kaggle.com/datasets/vivek468/superstore-dataset-final>
  - Local project dataset copy (`Superstore_1.0.csv`): <https://github.com/bhupinderjhajj13-alt/Superstore_Sales_Analysis>

---

## 3. Methodology & Data Preprocessing

1. **Schema & String Cleaning:** Trimmed whitespace across all string columns, cast numeric fields safely (`try_cast` in Spark 4), and dropped the artificial `Row_ID` column.
2. **Deduplication & Integrity Checks:** Identified and removed 1 exact duplicate row (`9,994 → 9,993` clean rows), verified zero non-positive `Sales` or `Quantity`, and parsed `Order_Date` / `Ship_Date` cleanly.
3. **Feature Engineering:** Created `Order_Year`, `Order_Month`, `Order_YearMonth`, `Ship_Days` (shipping lag), `Profit_Margin` (`Profit / Sales`), `Is_Loss` (`1` if `Profit < 0`), `Order_Status`, `Discount_Bucket` (`0%`, `1-20%`, `21-40%`, `>40%`), `Sales_Per_Unit`, and `List_Price_Per_Unit`.
4. **Star Schema Modeling:** Structured cleaned records into `Fact_Orders` (9,993 rows), `Dim_Date` (1,461 daily rows), `Dim_Product` (1,894 unique product records), and `Dim_Customer_RFM` (793 unique customers) for Power BI analytics.

---

## 4. Apache Spark / PySpark Usage

Implemented in `Superstore_PySpark_Project.ipynb` (Apache Spark `4.0.5`, re-executed end-to-end on the 9,994-row CSV; all numbers below come from its outputs):

- **Spark DataFrames:** Loaded ISO-8859-1 CSV, renamed columns, applied `F.trim`, `dropDuplicates`, `F.to_date`, `F.datediff`, and `F.when` bucketing.
- **Spark SQL:** Registered the `superstore` temporary view and queried the 10 least profitable sub-categories, the headline KPIs, the discount-bucket "cliff", and region / category summaries (`GROUP BY`, `CASE`, `COUNT(DISTINCT ...)`).
- **Window Functions:** Ranked sub-categories inside each category using `Window.partitionBy("Category").orderBy(F.desc("Profit"))` and `F.rank().over(w)`.
- **DataFrame Joins:** Computed customer-level `Recency`, `Frequency`, `Monetary`, and `Total_Profit` aggregations and joined (`inner` join on `Customer_ID`) with customer attributes (`Customer_Name`, `Segment`).
- **Spark MLlib Pipelines:**
  - `StringIndexer` → `OneHotEncoder` → `VectorAssembler` with inverse class weights (`w_pos = 4.37`) for imbalanced loss classification; 80/20 split (8,030 train / 1,963 test); Random Forest tuned with `CrossValidator` (3 folds, `ParamGridBuilder`).
  - `StandardScaler` + `KMeans` (`k = 2..6`) evaluated with `ClusteringEvaluator`; silhouette peaks at `k = 4` (`0.526`).
- **Spark export for the dashboard:** the notebook writes the Power BI star schema (`fact_orders`, `dim_product` with a window-function surrogate key, `dim_customer_rfm` with the Spark K-Means labels) to `powerbi_data_spark/`, and reconciles its totals with the Power BI CSVs (9,993 rows, \$2,296,919.49 sales, \$286,409.08 profit in both).

---

## 5. Key Results (EDA, Machine Learning & RFM)

### A. Business & EDA Findings
- **Overall Totals:** **\$2,296,919.49** Sales, **\$286,409.08** Profit (**12.47%** margin), **5,009** orders, **1,870** loss-making lines (**18.71%** loss rate, destroying **-\$156,119.23**).
- **The Discount Cliff:**
  - `0%` discount (4,798 lines): **+\$320,987.60** profit (**0.0%** loss rate)
  - `1–20%` discount (3,803 lines): **+\$100,785.47** profit (**13.75%** loss rate)
  - `21–40%` discount (459 lines): **-\$35,805.41** loss (**90.20%** loss rate)
  - `>40%` discount (933 lines): **-\$99,558.59** loss (**100.0%** loss rate)
- **Category & Sub-Category Performance:** **Technology** (+\$145,455) and **Office Supplies** (+\$122,491) generate 93.6% of total profit, while **Furniture** yields only +\$18,463 (33.6% loss rate). Three sub-categories are net loss-makers: **Tables** (-\$17,725, 64% loss rate), **Bookcases** (-\$3,473, 48% loss rate), and **Supplies** (-\$1,189, 17% loss rate).
- **Regional Performance:** **West** (+\$108,418, 10% loss rate) and **East** (+\$91,535, 19% loss rate) lead; **Central** suffers a 32% loss rate (+\$39,706).

### B. Loss-Prediction Model Evaluation
| Pipeline | Model | AUC-ROC | PR-AUC | Recall (Loss) | Accuracy |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **PySpark MLlib** (test `n=1,963`) | Logistic Regression (weighted) | 0.9856 | 0.9498 | 96.0% | 92.3% |
| **PySpark MLlib** (test `n=1,963`) | Gradient-Boosted Trees | 0.9847 | 0.9530 | 95.0% | 92.9% |
| **PySpark MLlib** (test `n=1,963`) | Random Forest (default: 100 trees, depth 8) | 0.9840 | 0.9447 | 88.0% | 94.3% |
| **PySpark MLlib** (test `n=1,963`) | Random Forest (Tuned 3-fold CV: 100 trees, depth 10) | 0.9849 | 0.9473 | 89.6% | 93.8% |
| **PySpark baseline** (test `n=1,963`) | Simple Rule (`Discount > 20%`) | — | — | 73.4% | 94.6% |
| **Scikit-Learn + SHAP** | Hist. Gradient Boosting (Held-out Test, `n=2,035`) | **0.9887** | **0.9971** | **88.9%** | **95.6%** |
| **Scikit-Learn baseline** | Simple Rule (`Discount > 20%`, `n=2,035`) | — | — | 72.2% | 94.5% |

*Note:* the PR-AUC of the scikit-learn model is computed with "profitable" as the positive class, so it is not directly comparable to the Spark PR-AUC (positive class = loss). The tuned Random Forest's confusion matrix on the Spark test set: 337 of 376 loss lines caught, 82 false alarms out of 1,587 profitable lines.

**Interpretation:** every model clearly beats the discount rule on recall (catching 88-96% of loss-making lines versus 72-73%), at the cost of more false alarms. For a "flag before shipping" use case, high recall matters most, so the weighted Logistic Regression or GBT are good Spark choices; the scikit-learn HGB adds calibrated probabilities and per-order SHAP explanations.

Global TreeSHAP importance confirms **Discount** (`3.531` mean |SHAP|) and **Sub-Category** (`1.294`) dominate predictions, followed by engineered price features (`list_price_per_unit` `0.622`, `sales_per_unit` `0.386`).

### C. Customer RFM Segmentation (Spark MLlib K-Means, `k = 4`, silhouette `0.526`)
Silhouette by k: 2 → 0.467, 3 → 0.519, **4 → 0.526**, 5 → 0.488, 6 → 0.434.

| Cluster | Customers | Avg Recency (Days) | Avg Orders | Avg Monetary | Avg Profit | Recommended Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **VIP Champions** | 55 | 122.6 | 8.3 | \$9,945 | \$1,742 | Protect margins via tiered loyalty perks rather than >20% discounts. |
| **Loyal Core** | 296 | 71.6 | 8.6 | \$3,457 | \$378 | Cross-sell Technology & Office Supplies bundles. |
| **Recent / Growth** | 341 | 96.9 | 4.8 | \$1,672 | \$182 | Nurture repeat purchases with targeted low-discount (<15%) offers. |
| **At-Risk / Dormant** | 101 | 548.9 | 3.8 | \$1,552 | \$163 | Run win-back campaigns focused on high-margin categories (Copiers, Paper, Accessories). |

---

## 6. Interactive Dashboard (Power BI + Streamlit)

The Power BI Project (`Superstore_BigData_PowerBI/Superstore_BigData.pbip`) delivers 6 interactive pages with 63 visuals, 13 slicers, cross-filtering, and 29 DAX measures on a star schema (3 relationships: `Fact_Orders` → `Dim_Date`, `Dim_Product`, `Dim_Customer_RFM`). `validate_pbip.py` checks every visual field against the semantic model.
0. **About the Project:** project title, short description of the problem and the four questions, dataset source and pipeline, how to use the filters, and the key findings with the recommendation.
1. **Executive Overview:** Top KPIs, monthly sales vs. profit trend, regional/segment breakdown, and category/sub-category drilldowns.
2. **Discount & Loss Root Cause:** Visualizes the >20% discount cliff and ranks loss-making sub-categories.
3. **Geo & Shipping Insights:** State profitability ranking, regional margin comparison, and ship mode analysis.
4. **Customer RFM Segments:** RFM cluster bubble plot, K-Means Silhouette curve (`k = 2..6`), and cluster action table (cluster labels come from the Spark notebook).
5. **ML Loss Prediction & SHAP:** PySpark & Scikit-Learn benchmark comparison, global SHAP drivers, and held-out test error donut chart.

A lighter interactive dashboard is also included inside the notebook (section 7: ipywidgets filters on Spark DataFrames) and as a Streamlit app (`retail_sales_ml_project/retail_project/app.py`) for single-order predictions with SHAP explanations.

---

## 7. Conclusion & Limitations

**Answers to the four questions:**
1. *Profit drivers:* Technology and Office Supplies earn 93.6% of profit; Furniture (Tables, Bookcases) and Office Supplies' Supplies lose money; Central is the weakest region (31.9% loss rate); Texas, Ohio and Pennsylvania are the least profitable states.
2. *Discount impact:* the loss rate jumps from 13.8% (1-20% discount) to 90.2% (21-40%) and 100% (>40%); lines discounted above 20% lose \$135.4K in total.
3. *Loss prediction:* yes. Spark MLlib models reach ~0.985 AUC-ROC and catch 88-96% of loss-making lines, versus 73% for a discount rule; SHAP confirms Discount and Sub-Category as the main drivers.
4. *Segmentation:* four RFM segments (VIP Champions, Loyal Core, Recent / Growth, At-Risk / Dormant) each with a concrete action.


Capping ad-hoc discounts at **20%** on low-margin Furniture lines (Tables, Bookcases) and flagging high-risk orders at booking time with the trained ML classifier can prevent the majority of the **\$156K** in annual/multi-year order-line losses. **Limitations:** The dataset reflects a single US retailer (2014–2017) without unit product cost (COGS) or return-reason tables; integrating unit cost data is the recommended next step.
