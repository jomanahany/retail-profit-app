# Retail Order Profitability — End-to-End ML Project

Predict whether a retail order line will be **profitable** (`Profit > 0`) from information known when the order is booked,
explain every prediction with **SHAP**, and serve it in a **Streamlit** app.

* **Task:** binary classification · **Dataset:** Superstore Sales (9,994 order lines, US, 2014–2017)
* **Selected model:** Histogram Gradient Boosting (tuned), isotonic-calibrated probabilities, threshold chosen on training data
* Test ROC-AUC ≈ 0.99, recall of loss-making orders ≈ 0.89 (see notebook section 6 for all metrics, error analysis and reliability)

## Project structure
```
retail_project/
├── retail_sales_ml.ipynb      # full workflow (sections 1–8), already executed with outputs
├── retail_features.py         # shared feature engineering, pipeline builder, input validation
├── app.py                     # Streamlit application
├── models/retail_profit_model.joblib   # saved fitted pipeline + calibrator + threshold + metadata
├── data/superstore.csv        # dataset (see provenance below)
├── reports/retail_sales_ml.html        # notebook exported as HTML (readable without Jupyter)
└── requirements.txt
```

## Run locally
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py                                   # opens http://localhost:8501
```
To retrain from scratch (≈3–4 min on one CPU): open and run `retail_sales_ml.ipynb`
(or `jupyter nbconvert --to notebook --execute --inplace retail_sales_ml.ipynb`). It rewrites `models/retail_profit_model.joblib`.

## Deploy online (Streamlit Community Cloud)
1. Push this folder to a GitHub repository (keep `models/`, `data/`, `retail_features.py`, `requirements.txt`).
2. On share.streamlit.io choose the repo, branch and `app.py` as the main file → *Deploy*.
3. Paste the resulting URL here: `DEPLOYMENT LINK: <add after deploying>`

## What the app does
* **Single order:** validated form (dates, types, ranges, missing values, State↔Region and Sub-Category↔Category consistency) → prediction, calibrated probability, and a SHAP explanation chart with a plain-language sentence.
* **Batch (CSV):** same validation per row, downloadable scored file.
* **How the model behaves:** global SHAP importance, test metrics, limitations.
* Invalid input produces readable messages, never a crash. The app imports `retail_features.py`, so it uses exactly the feature schema of the trained pipeline.

## Dataset provenance
Superstore Sales sample data (originally a Tableau sample data set, widely re-distributed). The copy in `data/superstore.csv` is
`Superstore_1.0.csv` from GitHub repository `bhupinderjhajj13-alt/Superstore_Sales_Analysis`.
No explicit license accompanies this copy — **verify the original source's terms before commercial use.**

## Limitations
One sample retailer, 4 years, US only; no product-cost data, so mid-range discounts (≈15–40 %) are the hardest to judge;
explanations show association, not causation.
