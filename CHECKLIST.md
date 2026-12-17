# Requirements Checklist — Superstore Big Data Project

Checked against `Project Requirements (1).docx` on 2026-12-12. Status: ✅ met · ⚠️ partially met / action needed by the team · ❌ missing.
"Fixed" means it was missing or wrong before and is now corrected in the files in this folder.

## 1. Team & Project Selection
| Requirement | Status | Evidence / action |
|---|---|---|
| Team of 5–7 students | ✅ | 5 members with IDs listed in `PROJECT_REPORT.md`, `README.md`, notebook cell 1, slide 1 and the presentation outline: Jomana Hany (692400429); Marina Mourad (692400431); Jomana Ahmed (692400502); Kermina Kirollos (692400436); Youssef Samir Ramzy (692400543). |

## 2. Technical Requirements
| Requirement | Status | Evidence |
|---|---|---|
| Data collection: dataset + documented source | ✅ | Sample - Superstore (Tableau sample data, Kaggle link + GitHub copy) documented in notebook cell 1, report §2, README. CSV is in `retail_sales_ml_project/retail_project/data/superstore.csv`. |
| Data preprocessing: inspect, clean, missing values | ✅ Fixed | Notebook §3: null counts per column, duplicate check (1 removed), sanity checks, trimming, `dropna`, date parsing, 7 engineered features. **Added** §3.5 data dictionary and a before/after quality report (9,994 → 9,993 rows, no nulls left, date range, distinct counts). |
| Spark used meaningfully (filter, aggregation, joins, DataFrames, Spark SQL) | ✅ Fixed | DataFrames, Spark SQL (4.1 + **new** 4.4 KPI / discount / region / category queries), window function (4.2), join (4.3), MLlib pipelines, CrossValidator, K-Means. **Added** §8.1: Spark builds the Power BI star schema (join + window surrogate key) and §8.2 reconciles it with the dashboard CSVs, so the dashboard data now comes from Spark. |
| EDA with meaningful patterns | ✅ Fixed | Notebook §5 (trend, sub-category, region × segment, best/worst states, discount, correlation) + "Key observations". Observations rewritten with numbers taken from the re-run Spark output. |
| Analytical / ML method, evaluated | ✅ Fixed | Spark MLlib LR / RF / GBT with class weights, tuned RF (3-fold CV), confusion matrix, feature importance; K-Means with silhouette for k = 2..6. **Added** a `Discount > 20%` rule baseline on the same Spark test set. Companion scikit-learn + SHAP notebook in `retail_sales_ml_project/`. |
| Interactive dashboard (KPIs, charts, filters) | ✅ | Power BI `.pbip`: 6 pages, 63 visuals, 13 slicers, 29 DAX measures (verified by `validate_pbip.py`). Also notebook widget dashboard (§7) and Streamlit app. |

## 4. Interactive Dashboard Requirements
| Requirement | Status | Evidence |
|---|---|---|
| Project title and brief description | ✅ Fixed | Each page had only a banner title. **Added** an *About the Project* page (first page): title, problem description, the 4 questions, dataset source, pipeline, how to use filters. |
| Meaningful KPIs and visualizations | ✅ | KPI cards on every page (sales, profit, margin, orders, loss rate, ship days, customer RFM, model metrics) and 30+ charts/tables. |
| Interaction via filters / selections | ✅ | Year, Region, Category, Segment, Order Status, Ship Mode, RFM Cluster, Primary Region slicers + cross-filtering. |
| Important findings and model results | ✅ Fixed | *Key findings* box on the About page; ML page shows benchmarks, SHAP drivers, error breakdown. Spark model metrics in the dashboard **updated** to the re-run values. |
| Clear, organized, functional | ✅ / ⚠️ | Consistent layout and theme; schema validated. ⚠️ Open it once in Power BI Desktop and click Refresh to confirm (cannot be opened in the cloud). |
| Dashboard tool does not replace Spark | ✅ Fixed | Dashboard data now produced by the Spark notebook (§8.1) and the K-Means labels/silhouette in Power BI are Spark's. |

## 5. Final Deliverables
| Deliverable | Status | Evidence / action |
|---|---|---|
| Source code / Jupyter notebook | ✅ Fixed | `Superstore_PySpark_Project.ipynb` **re-executed end-to-end** (see "Important fix" below), plus `prepare_powerbi_data.py`, `build_pbip.py`, `validate_pbip.py`, `retail_sales_ml_project/`. |
| Dataset or link with attribution | ✅ | CSV included + Kaggle/GitHub links. ⚠️ The GitHub copy has no explicit license (noted in the retail project README). |
| Working interactive dashboard | ✅ / ⚠️ | `Superstore_BigData_PowerBI/Superstore_BigData.pbip` — regenerate with `build_pbip.py` and Refresh in Power BI Desktop. |
| Concise report (problem, dataset, methodology, Spark usage, results, dashboard, conclusion) | ✅ Fixed | `PROJECT_REPORT.md` has all 7 sections. **Updated** Spark ML table and RFM table to re-run numbers, added baseline, interpretation, answers to the 4 questions, 6-page dashboard description. |
| Presentation/demo | ✅ Added | `PRESENTATION_OUTLINE.md` (script, updated numbers) + **new** `Superstore_Presentation.pptx` (slides). |
| README with setup & run instructions | ✅ Fixed | `README.md`: added local notebook run (Java 17+), correct run order, expected validation output; fixed file names and counts. |

## Important fix: notebook outputs did not match the report
The saved notebook outputs came from a run **without** the CSV `quote`/`escape` options, so Spark mis-parsed 300 rows (300 null `Sales`/`Quantity`, 267 invalid discounts) and kept only **9,693** rows, while the report, dashboard and conclusion said **9,993**. All Spark ML numbers in the report (AUC 0.9882 etc., test n = 1,908) came from that broken run.
The notebook has now been re-run on the actual CSV with Spark 4.0.5: 0 nulls, 1 duplicate, **9,993 clean rows**, and the Spark SQL totals match the Power BI data exactly (\$2,296,919.49 sales, \$286,409.08 profit). New Spark test set n = 1,963. All documents use the new numbers.

## Other fixes
- `validate_pbip.py`: hard-coded `C:\Users\joman\...` path replaced with the script's own folder; now also prints table/measure counts.
- `README_POWERBI.md`: typo `-\-$35,805.41` fixed; 5 → 6 pages; 28 → 29 DAX measures (the model actually has 29).
- Report/README claimed 28 DAX measures; validator counts 29. Report visual count 59 was correct for 5 pages; now 63 with the About page.
- `prepare_powerbi_data.py`: uses Spark's K-Means labels and silhouette scores from `powerbi_data_spark/` when present (NumPy fallback otherwise); Spark model metrics updated.
- Notebook: runs both in Colab and locally (dataset auto-detected, Colab-only cells guarded), Spark log noise hidden.
- Silhouette chart title corrected ("k = 4 scores highest").

## Still for the team to do
1. `ref_theme/CY23SU04.json` is required by `build_pbip.py` — keep your existing `ref_theme/` folder.
2. Run, in order: the notebook → `python prepare_powerbi_data.py` → `python build_pbip.py` → `python validate_pbip.py`, then open the `.pbip` and click **Refresh**.
3. Delete the old `Superstore_PySpark_Project_(2).ipynb` so only the re-run notebook is submitted.
