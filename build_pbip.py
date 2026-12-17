"""
Generates a complete, standards-compliant Power BI Project (.pbip) using TMDL
Semantic Model + Power BI Report (report.json) pointing to powerbi_data/*.csv.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import uuid

BASE_DIR = pathlib.Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "powerbi_data"
REF_THEME = BASE_DIR / "ref_theme" / "CY23SU04.json"

PROJ_DIR = BASE_DIR / "Superstore_BigData_PowerBI"
SM_DIR = PROJ_DIR / "Superstore_BigData.SemanticModel"
SM_DEF_DIR = SM_DIR / "definition"
SM_TABLES_DIR = SM_DEF_DIR / "tables"
RPT_DIR = PROJ_DIR / "Superstore_BigData.Report"
BASE_THEMES_DIR = RPT_DIR / "StaticResources" / "SharedResources" / "BaseThemes"
REG_RES_DIR = RPT_DIR / "StaticResources" / "RegisteredResources"


def new_guid() -> str:
    return str(uuid.uuid4())


def new_vis_id() -> str:
    return uuid.uuid4().hex[:20]


def ensure_dirs():
    if PROJ_DIR.exists():
        shutil.rmtree(PROJ_DIR)
    for d in [SM_TABLES_DIR, BASE_THEMES_DIR, REG_RES_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def write_text(path: pathlib.Path, content: str):
    path.write_text(content, encoding="utf-8", newline="\n")


def write_json(path: pathlib.Path, obj: dict):
    path.write_text(json.dumps(obj, indent=2), encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------------
# 1. Root .pbip + definition files
# ---------------------------------------------------------------------------
def build_metadata_files():
    write_json(
        PROJ_DIR / "Superstore_BigData.pbip",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
            "version": "1.0",
            "artifacts": [{"report": {"path": "Superstore_BigData.Report"}}],
            "settings": {"enableAutoRecovery": True},
        },
    )
    write_json(
        RPT_DIR / "definition.pbir",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
            "version": "4.0",
            "datasetReference": {"byPath": {"path": "../Superstore_BigData.SemanticModel"}},
        },
    )
    write_json(
        SM_DIR / "definition.pbism",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
            "version": "4.2",
            "settings": {"qnaEnabled": True},
        },
    )


# ---------------------------------------------------------------------------
# 2. TMDL Semantic Model
# ---------------------------------------------------------------------------
def m_csv_source(filename: str, type_pairs: list[tuple[str, str]]) -> str:
    cols_m = ", ".join(f'{{"{col}", {mtype}}}' for col, mtype in type_pairs)
    return (
        "\t\t\t\tlet\n"
        f'\t\t\t\t    Source = Csv.Document(File.Contents(DataFolder & "\\{filename}"),[Delimiter=",", Columns={len(type_pairs)}, Encoding=65001, QuoteStyle=QuoteStyle.Csv]),\n'
        '\t\t\t\t    #"Promoted Headers" = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),\n'
        f'\t\t\t\t    #"Changed Type" = Table.TransformColumnTypes(#"Promoted Headers",{{{cols_m}}}, "en-US")\n'
        "\t\t\t\tin\n"
        '\t\t\t\t    #"Changed Type"'
    )


def tmdl_column(
    name: str,
    dtype: str,
    summarize: str = "none",
    fmt: str | None = None,
    is_key: bool = False,
    sort_by: str | None = None,
    is_date: bool = False,
) -> str:
    lines = [f"\tcolumn {name}", f"\t\tdataType: {dtype}"]
    if is_key:
        lines.append("\t\tisKey")
    if fmt:
        lines.append(f"\t\tformatString: {fmt}")
    lines.append(f"\t\tlineageTag: {new_guid()}")
    lines.append(f"\t\tsummarizeBy: {summarize}")
    lines.append(f"\t\tsourceColumn: {name}")
    if sort_by:
        lines.append(f"\t\tsortByColumn: {sort_by}")
    lines.append("")
    lines.append("\t\tannotation SummarizationSetBy = Automatic")
    if is_date:
        lines.append("")
        lines.append("\t\tannotation UnderlyingDateTimeDataType = Date")
    return "\n".join(lines) + "\n"


def tmdl_measure(name: str, expr: str, fmt: str) -> str:
    qname = f"'{name}'" if (" " in name or "%" in name or "(" in name or "-" in name) else name
    return (
        f"\tmeasure {qname} = {expr}\n"
        f"\t\tformatString: {fmt}\n"
        f"\t\tlineageTag: {new_guid()}\n"
    )


def build_semantic_model():
    write_text(SM_DEF_DIR / "database.tmdl", "database\n\tcompatibilityLevel: 1601\n")

    tables_list = [
        "Fact_Orders",
        "Dim_Date",
        "Dim_Product",
        "Dim_Customer_RFM",
        "RFM_Silhouette",
        "ML_Model_Comparison",
        "ML_Feature_Importance",
        "ML_Error_Summary",
    ]
    model_tmdl = (
        "model Model\n"
        "\tculture: en-US\n"
        "\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"
        "\tsourceQueryCulture: en-US\n"
        "\tdataAccessOptions\n"
        "\t\tlegacyRedirects\n"
        "\t\treturnErrorValuesAsNull\n\n"
        "annotation __PBI_TimeIntelligenceEnabled = 1\n\n"
        + "\n".join(f"ref table {t}" for t in tables_list)
        + "\n"
    )
    write_text(SM_DEF_DIR / "model.tmdl", model_tmdl)

    # Parameter expression for portable DataFolder path
    data_dir_win = str(DATA_DIR).replace('"', '""')
    expr_tmdl = (
        f'expression DataFolder = "{data_dir_win}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
        f"\tlineageTag: {new_guid()}\n\n"
        "\tannotation PBI_ResultType = Text\n"
    )
    write_text(SM_DEF_DIR / "expressions.tmdl", expr_tmdl)

    # Relationships (Star Schema)
    rels = (
        f"relationship {new_guid()}\n"
        "\tfromColumn: Fact_Orders.Order_Date\n"
        "\ttoColumn: Dim_Date.Date\n\n"
        f"relationship {new_guid()}\n"
        "\tfromColumn: Fact_Orders.Customer_ID\n"
        "\ttoColumn: Dim_Customer_RFM.Customer_ID\n\n"
        f"relationship {new_guid()}\n"
        "\tfromColumn: Fact_Orders.Product_Key\n"
        "\ttoColumn: Dim_Product.Product_Key\n"
    )
    write_text(SM_DEF_DIR / "relationships.tmdl", rels)

    # --- Fact_Orders ---
    fact_measures = [
        tmdl_measure("Total Sales", "SUM(Fact_Orders[Sales])", "$#,##0"),
        tmdl_measure("Total Profit", "SUM(Fact_Orders[Profit])", "$#,##0"),
        tmdl_measure("Profit Margin %", "DIVIDE([Total Profit], [Total Sales], 0)", "0.0%"),
        tmdl_measure("Total Orders", "DISTINCTCOUNT(Fact_Orders[Order_ID])", "#,##0"),
        tmdl_measure("Order Lines", "COUNTROWS(Fact_Orders)", "#,##0"),
        tmdl_measure("Total Quantity", "SUM(Fact_Orders[Quantity])", "#,##0"),
        tmdl_measure("Avg Discount %", "AVERAGE(Fact_Orders[Discount])", "0.0%"),
        tmdl_measure("Loss-Making Lines", "SUM(Fact_Orders[Is_Loss])", "#,##0"),
        tmdl_measure("Loss Rate %", "DIVIDE([Loss-Making Lines], [Order Lines], 0)", "0.0%"),
        tmdl_measure("Loss Amount", "CALCULATE(SUM(Fact_Orders[Profit]), Fact_Orders[Is_Loss] = 1)", "$#,##0"),
        tmdl_measure("Avg Ship Days", "AVERAGE(Fact_Orders[Ship_Days])", "0.0"),
        tmdl_measure(
            "Sales YoY %",
            "VAR Cur = [Total Sales] VAR Prev = CALCULATE([Total Sales], SAMEPERIODLASTYEAR(Dim_Date[Date])) RETURN DIVIDE(Cur - Prev, Prev)",
            "+0.0%;-0.0%;0.0%",
        ),
        tmdl_measure(
            "Profit YoY %",
            "VAR Cur = [Total Profit] VAR Prev = CALCULATE([Total Profit], SAMEPERIODLASTYEAR(Dim_Date[Date])) RETURN DIVIDE(Cur - Prev, Prev)",
            "+0.0%;-0.0%;0.0%",
        ),
    ]
    fact_cols = [
        ("Order_ID", "string", "none", None, False, False, "type text"),
        ("Order_Date", "dateTime", "none", "yyyy-mm-dd", False, True, "type date"),
        ("Ship_Date", "dateTime", "none", "yyyy-mm-dd", False, True, "type date"),
        ("Ship_Mode", "string", "none", None, False, False, "type text"),
        ("Customer_ID", "string", "none", None, False, False, "type text"),
        ("Product_Key", "int64", "none", "0", False, False, "Int64.Type"),
        ("Product_ID", "string", "none", None, False, False, "type text"),
        ("Country", "string", "none", None, False, False, "type text"),
        ("City", "string", "none", None, False, False, "type text"),
        ("State", "string", "none", None, False, False, "type text"),
        ("Postal_Code", "int64", "none", "0", False, False, "Int64.Type"),
        ("Region", "string", "none", None, False, False, "type text"),
        ("Sales", "double", "sum", "$#,##0.00", False, False, "type number"),
        ("Quantity", "int64", "sum", "#,##0", False, False, "Int64.Type"),
        ("Discount", "double", "average", "0.0%", False, False, "type number"),
        ("Profit", "double", "sum", "$#,##0.00", False, False, "type number"),
        ("Order_Year", "int64", "none", "0", False, False, "Int64.Type"),
        ("Order_Month", "int64", "none", "0", False, False, "Int64.Type"),
        ("Order_YearMonth", "string", "none", None, False, False, "type text"),
        ("Ship_Days", "int64", "average", "0.0", False, False, "Int64.Type"),
        ("Profit_Margin", "double", "average", "0.0%", False, False, "type number"),
        ("Is_Loss", "int64", "sum", "0", False, False, "Int64.Type"),
        ("Order_Status", "string", "none", None, False, False, "type text"),
        ("Discount_Bucket", "string", "none", None, False, False, "type text"),
        ("Discount_Bucket_Order", "int64", "none", "0", False, False, "Int64.Type"),
        ("Sales_Per_Unit", "double", "average", "$#,##0.00", False, False, "type number"),
        ("List_Price_Per_Unit", "double", "average", "$#,##0.00", False, False, "type number"),
    ]
    fact_sort_by = {"Discount_Bucket": "Discount_Bucket_Order"}
    fact_tmdl = (
        f"table Fact_Orders\n\tlineageTag: {new_guid()}\n\n"
        + "\n".join(fact_measures)
        + "\n"
        + "\n".join(tmdl_column(c[0], c[1], c[2], c[3], c[4], sort_by=fact_sort_by.get(c[0]), is_date=c[5]) for c in fact_cols)
        + f"\n\tpartition Fact_Orders = m\n\t\tmode: import\n\t\tsource =\n"
        + m_csv_source("fact_orders.csv", [(c[0], c[6]) for c in fact_cols])
        + "\n\n\tannotation PBI_ResultType = Table\n"
    )
    write_text(SM_TABLES_DIR / "Fact_Orders.tmdl", fact_tmdl)

    # --- Dim_Date ---
    date_cols = [
        ("Date", "dateTime", "none", "yyyy-mm-dd", True, None, True, "type date"),
        ("Year", "int64", "none", "0", False, None, False, "Int64.Type"),
        ("Quarter", "int64", "none", "0", False, None, False, "Int64.Type"),
        ("Quarter_Label", "string", "none", None, False, None, False, "type text"),
        ("Month_No", "int64", "none", "0", False, None, False, "Int64.Type"),
        ("Month_Name", "string", "none", None, False, "Month_No", False, "type text"),
        ("Month_Short", "string", "none", None, False, "Month_No", False, "type text"),
        ("Year_Month", "string", "none", None, False, None, False, "type text"),
        ("Day_Of_Week", "string", "none", None, False, None, False, "type text"),
    ]
    date_tmdl = (
        f"table Dim_Date\n\tlineageTag: {new_guid()}\n\tdataCategory: Time\n\n"
        + "\n".join(tmdl_column(c[0], c[1], c[2], c[3], c[4], sort_by=c[5], is_date=c[6]) for c in date_cols)
        + "\n\tpartition Dim_Date = m\n\t\tmode: import\n\t\tsource =\n"
        + m_csv_source("dim_date.csv", [(c[0], c[7]) for c in date_cols])
        + "\n\n\tannotation PBI_ResultType = Table\n"
    )
    write_text(SM_TABLES_DIR / "Dim_Date.tmdl", date_tmdl)

    # --- Dim_Product ---
    prod_cols = [
        ("Product_Key", "int64", "none", "0", True, "Int64.Type"),
        ("Product_ID", "string", "none", None, False, "type text"),
        ("Category", "string", "none", None, False, "type text"),
        ("Sub_Category", "string", "none", None, False, "type text"),
        ("Product_Name", "string", "none", None, False, "type text"),
    ]
    prod_tmdl = (
        f"table Dim_Product\n\tlineageTag: {new_guid()}\n\n"
        + "\n".join(tmdl_column(c[0], c[1], c[2], c[3], c[4]) for c in prod_cols)
        + f"\n\thierarchy 'Product Hierarchy'\n\t\tlineageTag: {new_guid()}\n\n"
        + f"\t\tlevel Category\n\t\t\tlineageTag: {new_guid()}\n\t\t\tcolumn: Category\n\n"
        + f"\t\tlevel Sub_Category\n\t\t\tlineageTag: {new_guid()}\n\t\t\tcolumn: Sub_Category\n\n"
        + f"\t\tlevel Product_Name\n\t\t\tlineageTag: {new_guid()}\n\t\t\tcolumn: Product_Name\n\n"
        + "\tpartition Dim_Product = m\n\t\tmode: import\n\t\tsource =\n"
        + m_csv_source("dim_product.csv", [(c[0], c[5]) for c in prod_cols])
        + "\n\n\tannotation PBI_ResultType = Table\n"
    )
    write_text(SM_TABLES_DIR / "Dim_Product.tmdl", prod_tmdl)

    # --- Dim_Customer_RFM ---
    cust_measures = [
        tmdl_measure("Customer Count", "COUNTROWS(Dim_Customer_RFM)", "#,##0"),
        tmdl_measure("Avg Recency (Days)", "AVERAGE(Dim_Customer_RFM[Recency])", "0.0"),
        tmdl_measure("Avg Frequency (Orders)", "AVERAGE(Dim_Customer_RFM[Frequency])", "0.0"),
        tmdl_measure("Avg Monetary ($)", "AVERAGE(Dim_Customer_RFM[Monetary])", "$#,##0"),
        tmdl_measure("Avg Customer Profit ($)", "AVERAGE(Dim_Customer_RFM[Total_Profit])", "$#,##0"),
    ]
    cust_cols = [
        ("Customer_ID", "string", "none", None, True, False, "type text"),
        ("Customer_Name", "string", "none", None, False, False, "type text"),
        ("Segment", "string", "none", None, False, False, "type text"),
        ("Primary_Region", "string", "none", None, False, False, "type text"),
        ("Last_Order_Date", "dateTime", "none", "yyyy-mm-dd", False, True, "type date"),
        ("Frequency", "int64", "average", "0.0", False, False, "Int64.Type"),
        ("Monetary", "double", "sum", "$#,##0.00", False, False, "type number"),
        ("Total_Profit", "double", "sum", "$#,##0.00", False, False, "type number"),
        ("Avg_Discount", "double", "average", "0.0%", False, False, "type number"),
        ("Loss_Lines", "int64", "sum", "#,##0", False, False, "Int64.Type"),
        ("Total_Lines", "int64", "sum", "#,##0", False, False, "Int64.Type"),
        ("Recency", "int64", "average", "0.0", False, False, "Int64.Type"),
        ("Customer_Margin_Pct", "double", "average", "0.0%", False, False, "type number"),
        ("Cluster_ID", "int64", "none", "0", False, False, "Int64.Type"),
        ("Cluster_Name", "string", "none", None, False, False, "type text"),
        ("Recommended_Action", "string", "none", None, False, False, "type text"),
    ]
    cust_tmdl = (
        f"table Dim_Customer_RFM\n\tlineageTag: {new_guid()}\n\n"
        + "\n".join(cust_measures)
        + "\n"
        + "\n".join(tmdl_column(c[0], c[1], c[2], c[3], c[4], is_date=c[5]) for c in cust_cols)
        + "\n\tpartition Dim_Customer_RFM = m\n\t\tmode: import\n\t\tsource =\n"
        + m_csv_source("dim_customer_rfm.csv", [(c[0], c[6]) for c in cust_cols])
        + "\n\n\tannotation PBI_ResultType = Table\n"
    )
    write_text(SM_TABLES_DIR / "Dim_Customer_RFM.tmdl", cust_tmdl)

    # --- RFM_Silhouette ---
    sil_cols = [
        ("k", "int64", "none", "0", "Int64.Type"),
        ("Silhouette_Score", "double", "average", "0.0000", "type number"),
    ]
    sil_tmdl = (
        f"table RFM_Silhouette\n\tlineageTag: {new_guid()}\n\n"
        + tmdl_measure("Silhouette Score", "AVERAGE(RFM_Silhouette[Silhouette_Score])", "0.000")
        + "\n"
        + "\n".join(tmdl_column(c[0], c[1], c[2], c[3]) for c in sil_cols)
        + "\n\tpartition RFM_Silhouette = m\n\t\tmode: import\n\t\tsource =\n"
        + m_csv_source("rfm_silhouette.csv", [(c[0], c[4]) for c in sil_cols])
        + "\n\n\tannotation PBI_ResultType = Table\n"
    )
    write_text(SM_TABLES_DIR / "RFM_Silhouette.tmdl", sil_tmdl)

    # --- ML_Model_Comparison ---
    ml_cols = [
        ("Model", "string", "none", None, "type text"),
        ("Stage", "string", "none", None, "type text"),
        ("ROC_AUC", "double", "average", "0.0000", "type number"),
        ("PR_AUC", "double", "average", "0.0000", "type number"),
        ("F1_Macro", "double", "average", "0.0000", "type number"),
        ("Recall_Loss", "double", "average", "0.0%", "type number"),
        ("Precision_Loss", "double", "average", "0.0%", "type number"),
        ("Accuracy", "double", "average", "0.0%", "type number"),
    ]
    ml_measures = [
        tmdl_measure("Best ROC-AUC", "MAX(ML_Model_Comparison[ROC_AUC])", "0.0000"),
        tmdl_measure("Best PR-AUC", "MAX(ML_Model_Comparison[PR_AUC])", "0.0000"),
        tmdl_measure("Best Accuracy", "MAX(ML_Model_Comparison[Accuracy])", "0.0%"),
        tmdl_measure("Best Loss Recall", "CALCULATE(MAX(ML_Model_Comparison[Recall_Loss]), ML_Model_Comparison[Model] = \"Hist. Gradient Boosting (Sklearn Test)\")", "0.0%"),
        tmdl_measure("Model ROC-AUC", "AVERAGE(ML_Model_Comparison[ROC_AUC])", "0.0000"),
        tmdl_measure("Model F1-Macro", "AVERAGE(ML_Model_Comparison[F1_Macro])", "0.0000"),
        tmdl_measure("Model Recall (Loss)", "AVERAGE(ML_Model_Comparison[Recall_Loss])", "0.0%"),
        tmdl_measure("Model Accuracy", "AVERAGE(ML_Model_Comparison[Accuracy])", "0.0%"),
    ]
    ml_tmdl = (
        f"table ML_Model_Comparison\n\tlineageTag: {new_guid()}\n\n"
        + "\n".join(ml_measures)
        + "\n"
        + "\n".join(tmdl_column(c[0], c[1], c[2], c[3]) for c in ml_cols)
        + "\n\tpartition ML_Model_Comparison = m\n\t\tmode: import\n\t\tsource =\n"
        + m_csv_source("ml_model_comparison.csv", [(c[0], c[4]) for c in ml_cols])
        + "\n\n\tannotation PBI_ResultType = Table\n"
    )
    write_text(SM_TABLES_DIR / "ML_Model_Comparison.tmdl", ml_tmdl)

    # --- ML_Feature_Importance ---
    fi_cols = [
        ("Feature", "string", "none", None, "type text"),
        ("Mean_Abs_SHAP", "double", "sum", "0.000", "type number"),
        ("Feature_Group", "string", "none", None, "type text"),
    ]
    fi_tmdl = (
        f"table ML_Feature_Importance\n\tlineageTag: {new_guid()}\n\n"
        + tmdl_measure("SHAP Impact", "SUM(ML_Feature_Importance[Mean_Abs_SHAP])", "0.000")
        + "\n"
        + "\n".join(tmdl_column(c[0], c[1], c[2], c[3]) for c in fi_cols)
        + "\n\tpartition ML_Feature_Importance = m\n\t\tmode: import\n\t\tsource =\n"
        + m_csv_source("ml_feature_importance.csv", [(c[0], c[4]) for c in fi_cols])
        + "\n\n\tannotation PBI_ResultType = Table\n"
    )
    write_text(SM_TABLES_DIR / "ML_Feature_Importance.tmdl", fi_tmdl)

    # --- ML_Error_Summary ---
    err_cols = [
        ("Outcome", "string", "none", None, "type text"),
        ("Order_Lines", "int64", "sum", "#,##0", "Int64.Type"),
        ("Share_Pct", "double", "sum", "0.0%", "type number"),
    ]
    err_tmdl = (
        f"table ML_Error_Summary\n\tlineageTag: {new_guid()}\n\n"
        + tmdl_measure("Test Lines", "SUM(ML_Error_Summary[Order_Lines])", "#,##0")
        + "\n"
        + "\n".join(tmdl_column(c[0], c[1], c[2], c[3]) for c in err_cols)
        + "\n\tpartition ML_Error_Summary = m\n\t\tmode: import\n\t\tsource =\n"
        + m_csv_source("ml_error_summary.csv", [(c[0], c[4]) for c in err_cols])
        + "\n\n\tannotation PBI_ResultType = Table\n"
    )
    write_text(SM_TABLES_DIR / "ML_Error_Summary.tmdl", err_tmdl)


# ---------------------------------------------------------------------------
# 3. Power BI Report (Themes + Visual Builders + 5 Pages)
# ---------------------------------------------------------------------------
def expr_col(alias: str, prop: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Source": alias}}, "Property": prop}}


def expr_meas(alias: str, prop: str) -> dict:
    return {"Measure": {"Expression": {"SourceRef": {"Source": alias}}, "Property": prop}}


def lit(val: str) -> dict:
    return {"expr": {"Literal": {"Value": val}}}


def solid_hex(hex_color: str) -> dict:
    return {"solid": {"color": {"expr": {"Literal": {"Value": f"'{hex_color}'"}}}}}


def make_vc_objects(title: str | None = None, bg: str = "#FFFFFF", border: bool = True) -> dict:
    vc = {
        "background": [{"properties": {"show": lit("true"), "color": solid_hex(bg), "transparency": lit("0D")}}],
        "border": [{"properties": {"show": lit("true" if border else "false"), "color": solid_hex("#E2E8F0"), "radius": lit("8D")}}],
        "dropShadow": [{"properties": {"show": lit("false")}}],
    }
    if title is not None:
        safe_title = title.replace("'", "''")
        vc["title"] = [{
            "properties": {
                "show": lit("true"),
                "text": lit(f"'{safe_title}'"),
                "fontColor": solid_hex("#0F172A"),
                "fontSize": lit("11D"),
                "bold": lit("true"),
            }
        }]
    return vc


def make_container(x: float, y: float, w: float, h: float, z: int, single_visual: dict) -> dict:
    vid = new_vis_id()
    cfg = {
        "name": vid,
        "layouts": [{"id": 0, "position": {"x": x, "y": y, "z": z, "width": w, "height": h, "tabOrder": z}}],
        "singleVisual": single_visual,
    }
    return {
        "x": x,
        "y": y,
        "z": z,
        "width": w,
        "height": h,
        "config": json.dumps(cfg),
        "filters": "[]",
    }


def make_banner(title: str, subtitle: str, z: int = 0) -> dict:
    sv = {
        "visualType": "textbox",
        "drillFilterOtherVisuals": True,
        "objects": {
            "general": [{
                "properties": {
                    "paragraphs": [
                        {"textRuns": [{"value": title, "textStyle": {"fontWeight": "bold", "fontFamily": "Segoe UI Semibold", "fontSize": "18pt", "color": "#FFFFFF"}}]},
                        {"textRuns": [{"value": subtitle, "textStyle": {"fontFamily": "Segoe UI", "fontSize": "10pt", "color": "#CBD5E1"}}]},
                    ]
                }
            }]
        },
        "vcObjects": {
            "background": [{"properties": {"show": lit("true"), "color": solid_hex("#0F172A"), "transparency": lit("0D")}}],
            "border": [{"properties": {"show": lit("false"), "radius": lit("8D")}}],
        },
    }
    return make_container(16, 12, 1248, 64, z, sv)


def make_textbox(x: float, y: float, w: float, h: float, z: int, paragraphs: list[tuple[str, str, str, bool]],
                 bg: str = "#FFFFFF") -> dict:
    """Static text box. paragraphs = [(text, font_size, color, bold), ...]"""
    paras = []
    for text, size, color, bold in paragraphs:
        style = {"fontFamily": "Segoe UI Semibold" if bold else "Segoe UI", "fontSize": size, "color": color}
        if bold:
            style["fontWeight"] = "bold"
        paras.append({"textRuns": [{"value": text, "textStyle": style}]})
    sv = {
        "visualType": "textbox",
        "drillFilterOtherVisuals": True,
        "objects": {"general": [{"properties": {"paragraphs": paras}}]},
        "vcObjects": make_vc_objects(title=None, bg=bg, border=True),
    }
    return make_container(x, y, w, h, z, sv)


def make_card(x: float, y: float, w: float, h: float, z: int, entity: str, measure_name: str, accent: str = "#1E293B") -> dict:
    qref = f"{entity}.{measure_name}"
    sv = {
        "visualType": "card",
        "projections": {"Values": [{"queryRef": qref}]},
        "prototypeQuery": {
            "Version": 2,
            "From": [{"Name": "t", "Entity": entity, "Type": 0}],
            "Select": [{"Measure": expr_meas("t", measure_name)["Measure"], "Name": qref}],
        },
        "drillFilterOtherVisuals": True,
        "objects": {
            "labels": [{"properties": {"color": solid_hex(accent), "fontSize": lit("22D")}}],
            "categoryLabels": [{"properties": {"color": solid_hex("#64748B"), "fontSize": lit("10D")}}],
        },
        "vcObjects": make_vc_objects(title=None, bg="#FFFFFF", border=True),
    }
    return make_container(x, y, w, h, z, sv)


def make_slicer(x: float, y: float, w: float, h: float, z: int, entity: str, col: str, title: str, mode: str = "Dropdown") -> dict:
    qref = f"{entity}.{col}"
    sv = {
        "visualType": "slicer",
        "projections": {"Values": [{"queryRef": qref, "active": True}]},
        "prototypeQuery": {
            "Version": 2,
            "From": [{"Name": "s", "Entity": entity, "Type": 0}],
            "Select": [{"Column": expr_col("s", col)["Column"], "Name": qref}],
            "OrderBy": [{"Direction": 1, "Expression": expr_col("s", col)}],
        },
        "drillFilterOtherVisuals": True,
        "hasDefaultSort": True,
        "objects": {
            "data": [{"properties": {"mode": lit(f"'{mode}'")}}],
            "header": [{"properties": {"show": lit("true"), "fontColor": solid_hex("#0F172A"), "textSize": lit("10D")}}],
        },
        "vcObjects": make_vc_objects(title=None, bg="#F8FAFC", border=True),
    }
    return make_container(x, y, w, h, z, sv)


def make_chart(
    visual_type: str,
    x: float,
    y: float,
    w: float,
    h: float,
    z: int,
    title: str,
    entities: list[tuple[str, str]],
    cat: tuple[str, str] | None = None,
    series: tuple[str, str] | None = None,
    y_measures: list[tuple[str, str]] | None = None,
    y2_measures: list[tuple[str, str]] | None = None,
    order_by_expr: tuple[int, dict] | None = None,
) -> dict:
    from_list = [{"Name": alias, "Entity": ent, "Type": 0} for alias, ent in entities]
    select_list = []
    projections = {}

    if cat:
        a, p = cat
        ent = dict(entities)[a]
        qref = f"{ent}.{p}"
        projections["Category"] = [{"queryRef": qref, "active": True}]
        select_list.append({"Column": expr_col(a, p)["Column"], "Name": qref})

    if series:
        a, p = series
        ent = dict(entities)[a]
        qref = f"{ent}.{p}"
        projections["Series"] = [{"queryRef": qref}]
        select_list.append({"Column": expr_col(a, p)["Column"], "Name": qref})

    if y_measures:
        projections["Y"] = []
        for a, m in y_measures:
            ent = dict(entities)[a]
            qref = f"{ent}.{m}"
            projections["Y"].append({"queryRef": qref})
            select_list.append({"Measure": expr_meas(a, m)["Measure"], "Name": qref})

    if y2_measures:
        projections["Y2"] = []
        for a, m in y2_measures:
            ent = dict(entities)[a]
            qref = f"{ent}.{m}"
            projections["Y2"].append({"queryRef": qref})
            select_list.append({"Measure": expr_meas(a, m)["Measure"], "Name": qref})

    pq = {"Version": 2, "From": from_list, "Select": select_list}
    if order_by_expr:
        pq["OrderBy"] = [{"Direction": order_by_expr[0], "Expression": order_by_expr[1]}]

    sv = {
        "visualType": visual_type,
        "projections": projections,
        "prototypeQuery": pq,
        "queryOptions": {"keepProjectionOrder": True},
        "drillFilterOtherVisuals": True,
        "objects": {},
        "vcObjects": make_vc_objects(title=title, bg="#FFFFFF", border=True),
    }
    return make_container(x, y, w, h, z, sv)


def make_scatter(
    x: float,
    y: float,
    w: float,
    h: float,
    z: int,
    title: str,
    entity: str,
    series_col: str,
    x_measure: str,
    y_measure: str,
    size_measure: str,
) -> dict:
    a = "c"
    projections = {
        "Series": [{"queryRef": f"{entity}.{series_col}"}],
        "X": [{"queryRef": f"{entity}.{x_measure}"}],
        "Y": [{"queryRef": f"{entity}.{y_measure}"}],
        "Size": [{"queryRef": f"{entity}.{size_measure}"}],
    }
    select_list = [
        {"Column": expr_col(a, series_col)["Column"], "Name": f"{entity}.{series_col}"},
        {"Measure": expr_meas(a, x_measure)["Measure"], "Name": f"{entity}.{x_measure}"},
        {"Measure": expr_meas(a, y_measure)["Measure"], "Name": f"{entity}.{y_measure}"},
        {"Measure": expr_meas(a, size_measure)["Measure"], "Name": f"{entity}.{size_measure}"},
    ]
    sv = {
        "visualType": "scatterChart",
        "projections": projections,
        "prototypeQuery": {
            "Version": 2,
            "From": [{"Name": a, "Entity": entity, "Type": 0}],
            "Select": select_list,
        },
        "queryOptions": {"keepProjectionOrder": True},
        "drillFilterOtherVisuals": True,
        "objects": {},
        "vcObjects": make_vc_objects(title=title, bg="#FFFFFF", border=True),
    }
    return make_container(x, y, w, h, z, sv)


def make_table(
    x: float,
    y: float,
    w: float,
    h: float,
    z: int,
    title: str,
    entities: list[tuple[str, str]],
    fields: list[tuple[str, str, str]],  # (kind: 'col'|'meas', alias, prop)
    order_by_expr: tuple[int, dict] | None = None,
) -> dict:
    ent_map = dict(entities)
    from_list = [{"Name": alias, "Entity": ent, "Type": 0} for alias, ent in entities]
    select_list = []
    values_proj = []
    for kind, a, prop in fields:
        ent = ent_map[a]
        qref = f"{ent}.{prop}"
        values_proj.append({"queryRef": qref})
        if kind == "col":
            select_list.append({"Column": expr_col(a, prop)["Column"], "Name": qref})
        else:
            select_list.append({"Measure": expr_meas(a, prop)["Measure"], "Name": qref})
    pq = {"Version": 2, "From": from_list, "Select": select_list}
    if order_by_expr:
        pq["OrderBy"] = [{"Direction": order_by_expr[0], "Expression": order_by_expr[1]}]
    sv = {
        "visualType": "tableEx",
        "projections": {"Values": values_proj},
        "prototypeQuery": pq,
        "drillFilterOtherVisuals": True,
        "objects": {},
        "vcObjects": make_vc_objects(title=title, bg="#FFFFFF", border=True),
    }
    return make_container(x, y, w, h, z, sv)


def build_report():
    # Copy base theme and write custom theme
    shutil.copy2(REF_THEME, BASE_THEMES_DIR / "CY23SU04.json")
    custom_theme = {
        "name": "SuperstoreExecutive",
        "dataColors": [
            "#2563EB",
            "#0D9488",
            "#F59E0B",
            "#DC2626",
            "#7C3AED",
            "#0284C7",
            "#16A34A",
            "#EA580C",
        ],
        "background": "#F1F5F9",
        "foreground": "#0F172A",
        "tableAccent": "#2563EB",
        "visualStyles": {
            "page": {"*": {"background": [{"color": {"solid": {"color": "#F1F5F9"}}, "transparency": 0}]}}
        },
    }
    write_json(REG_RES_DIR / "SuperstoreExecutive.json", custom_theme)

    # ---- Page 0: About the Project (title, description, data source, key findings) ----
    H, B, M = "#0F172A", "#334155", "#64748B"
    p0_visuals = [
        make_banner(
            "Superstore Retail Profitability & Customer Segmentation",
            "Big Data Analytics with Apache Spark | Interactive Power BI dashboard built on the PySpark pipeline",
            z=0,
        ),
        make_textbox(16, 88, 616, 300, 100, [
            ("About this project", "14pt", H, True),
            ("Superstore sells Furniture, Office Supplies and Technology across four US regions. Sales are high, "
             "but almost one order line in five loses money. This dashboard answers four questions:", "10pt", B, False),
            ("1. Which categories, regions and customer segments create or destroy profit?", "10pt", B, False),
            ("2. How does discounting affect margins and the chance of a loss?", "10pt", B, False),
            ("3. Can a model predict a loss-making order line at booking time?", "10pt", B, False),
            ("4. Can customers be grouped with RFM + K-Means for targeted marketing?", "10pt", B, False),
        ]),
        make_textbox(648, 88, 616, 300, 200, [
            ("Data & method", "14pt", H, True),
            ("Dataset: Sample - Superstore (Tableau sample data, distributed on Kaggle: "
             "kaggle.com/datasets/vivek468/superstore-dataset-final). 9,994 order lines, 21 columns, 2014-2017.", "10pt", B, False),
            ("Pipeline: Spark DataFrames for loading and cleaning (1 duplicate removed, 9,993 lines kept), "
             "Spark SQL, window functions and joins, Spark MLlib classifiers and K-Means, "
             "plus a scikit-learn + SHAP model for explanations.", "10pt", B, False),
            ("How to use: every page has slicers (Year, Region, Category, Segment, Ship Mode, Cluster). "
             "Click any bar or point to cross-filter the other visuals on the page.", "10pt", B, False),
        ]),
        make_textbox(16, 400, 1248, 306, 300, [
            ("Key findings", "14pt", H, True),
            ("- $2.30M sales and $286.4K profit (12.5% margin) across 5,009 orders; 1,870 order lines (18.7%) lose money, "
             "together -$156.1K.", "10pt", B, False),
            ("- Discount cliff: 0% discount lines never lose money, 1-20% lose 13.8% of the time, 21-40% lose 90.2% "
             "and above 40% lose 100%. Lines discounted above 20% lose $135.4K in total.", "10pt", B, False),
            ("- Furniture sells $741.7K but earns only $18.5K; Tables (-$17.7K), Bookcases (-$3.5K) and Supplies (-$1.2K) "
             "are net loss-makers. Texas, Ohio and Pennsylvania are the least profitable states.", "10pt", B, False),
            ("- Loss prediction: models reach about 0.99 ROC-AUC; the scikit-learn HGB model catches 88.9% of loss-making "
             "lines on a held-out test set (n = 2,035) and SHAP shows Discount and Sub-Category drive the prediction.", "10pt", B, False),
            ("- RFM + K-Means (k = 4) finds VIP Champions, Loyal Core, Recent / Growth and At-Risk / Dormant customers, "
             "each with a recommended action on the Customer RFM page.", "10pt", B, False),
            ("Recommendation: cap ad-hoc discounts at 20% (especially Furniture) and flag high-risk orders at booking time.",
             "10pt", H, True),
        ], bg="#F8FAFC"),
    ]

    # ---- Page 1: Executive Overview ----
    p1_visuals = [
        make_banner(
            "Superstore Big Data Analytics — Executive Overview",
            "PySpark Pipeline (9,993 Order Lines, 2014-2017) | Sales, Profitability & Operational KPIs",
            z=0,
        ),
        make_slicer(16, 86, 295, 58, 100, "Dim_Date", "Year", "Year"),
        make_slicer(323, 86, 305, 58, 200, "Fact_Orders", "Region", "Region"),
        make_slicer(640, 86, 305, 58, 300, "Dim_Product", "Category", "Category"),
        make_slicer(957, 86, 307, 58, 400, "Dim_Customer_RFM", "Segment", "Customer Segment"),
        make_card(16, 154, 198, 92, 500, "Fact_Orders", "Total Sales", "#2563EB"),
        make_card(226, 154, 198, 92, 600, "Fact_Orders", "Total Profit", "#0D9488"),
        make_card(436, 154, 198, 92, 700, "Fact_Orders", "Profit Margin %", "#0F172A"),
        make_card(646, 154, 198, 92, 800, "Fact_Orders", "Total Orders", "#7C3AED"),
        make_card(856, 154, 198, 92, 900, "Fact_Orders", "Avg Discount %", "#D97706"),
        make_card(1066, 154, 198, 92, 1000, "Fact_Orders", "Loss Rate %", "#DC2626"),
        make_chart(
            "lineClusteredColumnComboChart",
            16, 258, 760, 224, 1100,
            "Monthly Sales & Profit Trend",
            [("f", "Fact_Orders"), ("d", "Dim_Date")],
            cat=("d", "Year_Month"),
            y_measures=[("f", "Total Sales")],
            y2_measures=[("f", "Total Profit")],
            order_by_expr=(1, expr_col("d", "Year_Month")),
        ),
        make_chart(
            "clusteredColumnChart",
            788, 258, 476, 224, 1200,
            "Profit by Region & Customer Segment",
            [("f", "Fact_Orders"), ("c", "Dim_Customer_RFM")],
            cat=("f", "Region"),
            series=("c", "Segment"),
            y_measures=[("f", "Total Profit")],
            order_by_expr=(2, expr_meas("f", "Total Profit")),
        ),
        make_chart(
            "clusteredBarChart",
            16, 492, 618, 214, 1300,
            "Profit by Sub-Category (Click to Drill / Filter)",
            [("f", "Fact_Orders"), ("p", "Dim_Product")],
            cat=("p", "Sub_Category"),
            y_measures=[("f", "Total Profit"), ("f", "Total Sales")],
            order_by_expr=(2, expr_meas("f", "Total Profit")),
        ),
        make_chart(
            "clusteredColumnChart",
            646, 492, 618, 214, 1400,
            "Sales & Profit by Product Category",
            [("f", "Fact_Orders"), ("p", "Dim_Product")],
            cat=("p", "Category"),
            y_measures=[("f", "Total Sales"), ("f", "Total Profit")],
            order_by_expr=(2, expr_meas("f", "Total Sales")),
        ),
    ]

    # ---- Page 2: Discount & Loss Root Cause ----
    p2_visuals = [
        make_banner(
            "Discount Impact & Loss-Making Order Root Cause",
            "Business Question 1 & 2: Where discounts erode margins and which sub-categories destroy profit",
            z=0,
        ),
        make_slicer(16, 86, 395, 58, 100, "Dim_Date", "Year", "Year"),
        make_slicer(425, 86, 415, 58, 200, "Dim_Product", "Category", "Category"),
        make_slicer(854, 86, 410, 58, 300, "Fact_Orders", "Region", "Region"),
        make_card(16, 154, 298, 90, 400, "Fact_Orders", "Loss-Making Lines", "#DC2626"),
        make_card(328, 154, 298, 90, 500, "Fact_Orders", "Loss Rate %", "#DC2626"),
        make_card(640, 154, 298, 90, 600, "Fact_Orders", "Loss Amount", "#B91C1C"),
        make_card(952, 154, 312, 90, 700, "Fact_Orders", "Avg Discount %", "#D97706"),
        make_chart(
            "clusteredColumnChart",
            16, 256, 618, 222, 800,
            "Loss Rate % by Discount Bucket (Threshold Effect at >20%)",
            [("f", "Fact_Orders")],
            cat=("f", "Discount_Bucket"),
            y_measures=[("f", "Loss Rate %")],
            order_by_expr=(2, expr_meas("f", "Loss Rate %")),
        ),
        make_chart(
            "clusteredColumnChart",
            646, 256, 618, 222, 900,
            "Total Profit by Discount Bucket",
            [("f", "Fact_Orders")],
            cat=("f", "Discount_Bucket"),
            y_measures=[("f", "Total Profit"), ("f", "Loss Amount")],
            order_by_expr=(1, expr_col("f", "Discount_Bucket")),
        ),
        make_chart(
            "clusteredBarChart",
            16, 488, 618, 218, 1000,
            "Sub-Category Profitability Ranking (Tables, Bookcases & Supplies Lose Money)",
            [("f", "Fact_Orders"), ("p", "Dim_Product")],
            cat=("p", "Sub_Category"),
            y_measures=[("f", "Total Profit")],
            order_by_expr=(1, expr_meas("f", "Total Profit")),
        ),
        make_table(
            646, 488, 618, 218, 1100,
            "Sub-Category & Discount Risk Breakdown",
            [("f", "Fact_Orders"), ("p", "Dim_Product")],
            [
                ("col", "p", "Category"),
                ("col", "p", "Sub_Category"),
                ("meas", "f", "Total Sales"),
                ("meas", "f", "Total Profit"),
                ("meas", "f", "Profit Margin %"),
                ("meas", "f", "Avg Discount %"),
                ("meas", "f", "Loss Rate %"),
            ],
            order_by_expr=(1, expr_meas("f", "Total Profit")),
        ),
    ]

    # ---- Page 3: Geographic & Shipping Performance ----
    p3_visuals = [
        make_banner(
            "Geographic & Logistics Performance",
            "Regional profitability across US States and shipping mode efficiency",
            z=0,
        ),
        make_slicer(16, 86, 395, 58, 100, "Dim_Date", "Year", "Year"),
        make_slicer(425, 86, 415, 58, 200, "Fact_Orders", "Order_Status", "Order Status"),
        make_slicer(854, 86, 410, 58, 300, "Fact_Orders", "Ship_Mode", "Ship Mode"),
        make_card(16, 154, 298, 90, 400, "Fact_Orders", "Total Sales", "#2563EB"),
        make_card(328, 154, 298, 90, 500, "Fact_Orders", "Total Profit", "#0D9488"),
        make_card(640, 154, 298, 90, 600, "Fact_Orders", "Avg Ship Days", "#0284C7"),
        make_card(952, 154, 312, 90, 700, "Fact_Orders", "Order Lines", "#7C3AED"),
        make_chart(
            "clusteredBarChart",
            16, 256, 618, 450, 800,
            "Profit by State (Best vs Worst Performing States)",
            [("f", "Fact_Orders")],
            cat=("f", "State"),
            y_measures=[("f", "Total Profit"), ("f", "Total Sales")],
            order_by_expr=(2, expr_meas("f", "Total Profit")),
        ),
        make_chart(
            "clusteredColumnChart",
            646, 256, 618, 218, 900,
            "Sales & Profit by Region",
            [("f", "Fact_Orders")],
            cat=("f", "Region"),
            y_measures=[("f", "Total Sales"), ("f", "Total Profit")],
            order_by_expr=(2, expr_meas("f", "Total Profit")),
        ),
        make_table(
            646, 484, 618, 222, 1000,
            "Ship Mode & State Performance Summary",
            [("f", "Fact_Orders")],
            [
                ("col", "f", "Region"),
                ("col", "f", "State"),
                ("col", "f", "Ship_Mode"),
                ("meas", "f", "Order Lines"),
                ("meas", "f", "Avg Ship Days"),
                ("meas", "f", "Total Profit"),
                ("meas", "f", "Loss Rate %"),
            ],
            order_by_expr=(1, expr_meas("f", "Total Profit")),
        ),
    ]

    # ---- Page 4: Customer Segmentation (RFM + K-Means) ----
    p4_visuals = [
        make_banner(
            "Customer Segmentation — Spark MLlib RFM + K-Means (k = 4)",
            "Business Question 4: Standardized Recency, Frequency & Monetary clustering across 793 customers",
            z=0,
        ),
        make_slicer(16, 86, 400, 58, 100, "Dim_Customer_RFM", "Cluster_Name", "RFM Cluster"),
        make_slicer(430, 86, 405, 58, 200, "Dim_Customer_RFM", "Segment", "Customer Segment"),
        make_slicer(849, 86, 415, 58, 300, "Dim_Customer_RFM", "Primary_Region", "Primary Region"),
        make_card(16, 154, 240, 88, 400, "Dim_Customer_RFM", "Customer Count", "#2563EB"),
        make_card(268, 154, 240, 88, 500, "Dim_Customer_RFM", "Avg Recency (Days)", "#D97706"),
        make_card(520, 154, 240, 88, 600, "Dim_Customer_RFM", "Avg Frequency (Orders)", "#7C3AED"),
        make_card(772, 154, 240, 88, 700, "Dim_Customer_RFM", "Avg Monetary ($)", "#0284C7"),
        make_card(1024, 154, 240, 88, 800, "Dim_Customer_RFM", "Avg Customer Profit ($)", "#0D9488"),
        make_scatter(
            16, 254, 650, 232, 900,
            "RFM Cluster Map (Avg Recency vs Avg Monetary, Bubble = Avg Frequency)",
            "Dim_Customer_RFM",
            series_col="Cluster_Name",
            x_measure="Avg Recency (Days)",
            y_measure="Avg Monetary ($)",
            size_measure="Avg Frequency (Orders)",
        ),
        make_chart(
            "lineChart",
            678, 254, 586, 232, 1000,
            "K-Means Silhouette Score by k (k = 4 scores highest)",
            [("r", "RFM_Silhouette")],
            cat=("r", "k"),
            y_measures=[("r", "Silhouette Score")],
            order_by_expr=(1, expr_col("r", "k")),
        ),
        make_table(
            16, 496, 1248, 210, 1100,
            "RFM Cluster Profiles & Recommended Marketing Actions",
            [("c", "Dim_Customer_RFM")],
            [
                ("col", "c", "Cluster_Name"),
                ("meas", "c", "Customer Count"),
                ("meas", "c", "Avg Recency (Days)"),
                ("meas", "c", "Avg Frequency (Orders)"),
                ("meas", "c", "Avg Monetary ($)"),
                ("meas", "c", "Avg Customer Profit ($)"),
                ("col", "c", "Recommended_Action"),
            ],
            order_by_expr=(2, expr_meas("c", "Avg Monetary ($)")),
        ),
    ]

    # ---- Page 5: ML Loss Prediction & SHAP Drivers ----
    p5_visuals = [
        make_banner(
            "Loss-Making Order Prediction — ML Benchmarks & SHAP Explainability",
            "Business Question 3: Histogram Gradient Boosting vs Logistic Regression, Random Forest & Business Rule",
            z=0,
        ),
        make_card(16, 88, 298, 92, 100, "ML_Model_Comparison", "Best ROC-AUC", "#2563EB"),
        make_card(328, 88, 298, 92, 200, "ML_Model_Comparison", "Best PR-AUC", "#0D9488"),
        make_card(640, 88, 298, 92, 300, "ML_Model_Comparison", "Best Loss Recall", "#7C3AED"),
        make_card(952, 88, 312, 92, 400, "ML_Model_Comparison", "Best Accuracy", "#0F172A"),
        make_chart(
            "clusteredBarChart",
            16, 192, 618, 260, 500,
            "Global SHAP Feature Importance (Mean |SHAP| Impact on Log-Odds)",
            [("fi", "ML_Feature_Importance")],
            cat=("fi", "Feature"),
            y_measures=[("fi", "SHAP Impact")],
            order_by_expr=(2, expr_meas("fi", "SHAP Impact")),
        ),
        make_chart(
            "clusteredColumnChart",
            646, 192, 618, 260, 600,
            "Model Benchmark Comparison (Accuracy, F1-Macro, Loss Recall, ROC-AUC)",
            [("m", "ML_Model_Comparison")],
            cat=("m", "Model"),
            y_measures=[
                ("m", "Model ROC-AUC"),
                ("m", "Model F1-Macro"),
                ("m", "Model Recall (Loss)"),
                ("m", "Model Accuracy"),
            ],
            order_by_expr=(2, expr_meas("m", "Model F1-Macro")),
        ),
        make_chart(
            "donutChart",
            16, 464, 410, 242, 700,
            "Held-Out Test Error Breakdown (n = 2,035 Order Lines)",
            [("e", "ML_Error_Summary")],
            cat=("e", "Outcome"),
            y_measures=[("e", "Test Lines")],
            order_by_expr=(2, expr_meas("e", "Test Lines")),
        ),
        make_table(
            438, 464, 826, 242, 800,
            "Full ML Evaluation Table (5-Fold CV & Held-Out Test Set)",
            [("m", "ML_Model_Comparison")],
            [
                ("col", "m", "Model"),
                ("col", "m", "Stage"),
                ("meas", "m", "Model ROC-AUC"),
                ("meas", "m", "Model F1-Macro"),
                ("meas", "m", "Model Recall (Loss)"),
                ("meas", "m", "Model Accuracy"),
            ],
            order_by_expr=(2, expr_meas("m", "Model F1-Macro")),
        ),
    ]

    pages = [
        ("About the Project", p0_visuals),
        ("Executive Overview", p1_visuals),
        ("Discount & Loss Root Cause", p2_visuals),
        ("Geo & Shipping Insights", p3_visuals),
        ("Customer RFM Segments", p4_visuals),
        ("ML Loss Prediction & SHAP", p5_visuals),
    ]

    sections = []
    for idx, (display_name, visuals) in enumerate(pages):
        sections.append({
            "config": "{}",
            "displayName": display_name,
            "displayOption": 1,
            "filters": "[]",
            "height": 720,
            "name": f"ReportSection{new_vis_id()[:16]}",
            "ordinal": idx,
            "visualContainers": visuals,
            "width": 1280,
        })

    report_config = {
        "version": "5.66",
        "themeCollection": {
            "baseTheme": {
                "name": "CY23SU04",
                "type": 2,
                "version": {"visual": "1.8.79", "report": "2.0.79", "page": "1.3.79"},
            },
            "customTheme": {
                "name": "SuperstoreExecutive.json",
                "type": 1,
                "version": {"visual": "1.8.84", "report": "2.0.84", "page": "1.3.84"},
            },
        },
        "activeSectionIndex": 0,
        "defaultDrillFilterOtherVisuals": True,
        "linguisticSchemaSyncVersion": 2,
        "settings": {
            "useStylableVisualContainerHeader": True,
            "exportDataMode": 0,
            "useNewFilterPaneExperience": True,
            "defaultFilterActionIsDataFilter": True,
            "allowInlineExploration": True,
            "useEnhancedTooltips": True,
        },
        "objects": {
            "outspacePane": [
                {"properties": {"expanded": lit("false"), "visible": lit("true")}}
            ]
        },
    }

    report_json = {
        "config": json.dumps(report_config),
        "layoutOptimization": 0,
        "pods": [],
        "resourcePackages": [
            {
                "resourcePackage": {
                    "disabled": False,
                    "items": [{"name": "CY23SU04", "path": "BaseThemes/CY23SU04.json", "type": 202}],
                    "name": "SharedResources",
                    "type": 2,
                }
            },
            {
                "resourcePackage": {
                    "disabled": False,
                    "items": [{"name": "SuperstoreExecutive.json", "path": "SuperstoreExecutive.json", "type": 201}],
                    "name": "RegisteredResources",
                    "type": 1,
                }
            },
        ],
        "sections": sections,
        "theme": "SuperstoreExecutive.json",
    }

    write_json(RPT_DIR / "report.json", report_json)


def main():
    ensure_dirs()
    build_metadata_files()
    build_semantic_model()
    build_report()
    print(f"Power BI Project created successfully at: {PROJ_DIR}")
    print("Files generated:")
    for p in sorted(PROJ_DIR.rglob("*")):
        if p.is_file():
            print(" ", p.relative_to(PROJ_DIR))


if __name__ == "__main__":
    main()
