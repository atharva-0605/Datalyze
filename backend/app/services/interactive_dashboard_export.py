import json
import math
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from app.services.analytics_engine import analytics_engine_service
from app.services.doctor import doctor_service
from app.services.insights import build_deterministic_summary, build_structured_insight_data

MAX_EXPORT_ROWS = 100_000
_ID_COL_RE = re.compile(r"(^id$|_id$|^record_?id$|^row_?id$|^uuid$|^guid$|^index$|^key$)", re.IGNORECASE)
_CURRENCY_COL_RE = re.compile(r"(revenue|sales|income|profit|price|cost|tax|vat|charge|salary|amount|budget|fee|payment)", re.IGNORECASE)


def _is_id_column(name: str) -> bool:
    return bool(_ID_COL_RE.search(str(name).strip()))


def _humanize(name: str) -> str:
    return re.sub(r"\s+", " ", str(name).replace("_", " ")).strip()


def _safe_json_for_script(obj: Any) -> str:
    """Serializes JSON safely for embedding inside an inline <script> tag with zero XSS/breakout risk."""
    raw = json.dumps(obj, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _sanitize_cell(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, (bool, np.bool_)):
        return bool(val)
    if isinstance(val, (int, np.integer)):
        return int(val)
    if isinstance(val, (float, np.floating)):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else round(f, 6)
    if isinstance(val, (pd.Timestamp, datetime)):
        return val.isoformat()
    if isinstance(val, date):
        return val.isoformat()
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    return str(val)


def _normalize_chart_type(raw: str) -> str:
    t = str(raw or "bar").strip().lower()
    mapping = {
        "bar": "bar",
        "clustered bar": "bar",
        "line": "line",
        "linestepped": "linestepped",
        "stepped line": "linestepped",
        "kagitrend": "kagitrend",
        "kagi trend": "kagitrend",
        "area": "area",
        "smooth area": "areaspline",
        "areaspline": "areaspline",
        "spline area": "areaspline",
        "pie": "pie",
        "donut": "donut",
        "donut ring chart": "donut",
        "scatter": "scatter",
        "scatter-heatmap grid": "scatter",
        "composed": "composed",
        "composed combo": "composed",
        "radar": "radar",
        "radar cluster web": "radar",
        "radialbar": "radialbar",
        "radial speedometer gauge": "radialbar",
        "treemap": "treemap",
        "funnel": "funnel",
        "card": "card",
    }
    return mapping.get(t, "unsupported")


def _build_default_charts(
    columns: List[str],
    types: Dict[str, str],
) -> List[Dict[str, Any]]:
    non_id = [c for c in columns if not _is_id_column(c)]
    num_cols = [c for c in non_id if types.get(c) == "numeric"]
    dt_cols = [c for c in columns if types.get(c) == "datetime"]
    cat_cols = [c for c in non_id if types.get(c) in ("categorical", "boolean")]

    charts: List[Dict[str, Any]] = []
    num1 = num_cols[0] if len(num_cols) >= 1 else None
    num2 = num_cols[1] if len(num_cols) >= 2 else None
    num3 = num_cols[2] if len(num_cols) >= 3 else None
    dt1 = dt_cols[0] if len(dt_cols) >= 1 else None
    cat1 = cat_cols[0] if len(cat_cols) >= 1 else None
    cat2 = cat_cols[1] if len(cat_cols) >= 2 else cat1
    cat_dist = cat_cols[-1] if cat_cols else None

    if dt1 and num1:
        charts.append({
            "id": "auto-trend",
            "title": f"{_humanize(num1)} Over Time",
            "type": "line",
            "x": dt1,
            "y": num1,
            "agg": "sum",
            "palette": "emerald",
            "showLabels": False,
            "showGrid": True,
            "smooth": True,
            "source": "default",
        })
    if cat1 and num1:
        charts.append({
            "id": "auto-cat-sum",
            "title": f"Total {_humanize(num1)} by {_humanize(cat1)}",
            "type": "bar",
            "x": cat1,
            "y": num1,
            "agg": "sum",
            "palette": "emerald",
            "showLabels": True,
            "showGrid": True,
            "smooth": False,
            "source": "default",
        })
    if cat2 and (num2 or num1) and not (cat2 == cat1 and (num2 or num1) == num1):
        target_y = num2 or num1
        charts.append({
            "id": "auto-cat-avg",
            "title": f"Average {_humanize(target_y)} by {_humanize(cat2)}",
            "type": "bar",
            "x": cat2,
            "y": target_y,
            "agg": "mean",
            "palette": "teal",
            "showLabels": True,
            "showGrid": True,
            "smooth": False,
            "source": "default",
        })
    if dt1 and num2:
        charts.append({
            "id": "auto-area-trend",
            "title": f"Average {_humanize(num2)} Over Time",
            "type": "area",
            "x": dt1,
            "y": num2,
            "agg": "mean",
            "palette": "teal",
            "showLabels": False,
            "showGrid": True,
            "smooth": True,
            "source": "default",
        })
    if num1 and num2:
        charts.append({
            "id": "auto-scatter",
            "title": f"{_humanize(num1)} vs {_humanize(num2)}",
            "type": "scatter",
            "x": num1,
            "y": num2,
            "agg": "none",
            "palette": "teal",
            "showLabels": False,
            "showGrid": True,
            "smooth": False,
            "source": "default",
        })
    if cat_dist:
        charts.append({
            "id": "auto-dist",
            "title": f"Records by {_humanize(cat_dist)}",
            "type": "donut",
            "x": cat_dist,
            "y": cat_dist,
            "agg": "count",
            "palette": "distinct",
            "showLabels": True,
            "showGrid": False,
            "smooth": False,
            "source": "default",
        })
    if len(charts) < 6 and cat1 and num3:
        charts.append({
            "id": "auto-cat-tertiary",
            "title": f"Average {_humanize(num3)} by {_humanize(cat1)}",
            "type": "bar",
            "x": cat1,
            "y": num3,
            "agg": "mean",
            "palette": "emerald",
            "showLabels": True,
            "showGrid": True,
            "smooth": False,
            "source": "default",
        })
    return charts


def _parse_widget_agg(filters_json: Optional[str], chart_type: str, y_type: str) -> str:
    if chart_type == "scatter":
        return "none"
    if filters_json:
        try:
            parsed = json.loads(filters_json)
            if isinstance(parsed, dict) and parsed.get("aggregation") in ("sum", "mean", "count"):
                return parsed["aggregation"]
        except (TypeError, ValueError):
            pass
    if y_type != "numeric":
        return "count"
    if chart_type in ("bar", "pie", "donut", "funnel", "treemap"):
        return "sum"
    return "mean"


def build_interactive_dashboard_payload(
    *,
    dataset_name: str,
    version_label: str,
    df: pd.DataFrame,
    profile_report: Optional[Dict[str, Any]] = None,
    saved_widgets: Optional[List[Dict[str, Any]]] = None,
    ai_insight_text: Optional[str] = None,
    ai_insight_source: Optional[str] = None,
    forecast_snapshot: Optional[Dict[str, Any]] = None,
    clustering_snapshot: Optional[Dict[str, Any]] = None,
    chart_overrides: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    if len(df) > MAX_EXPORT_ROWS:
        raise ValueError(
            f"Dataset has {len(df):,} rows, exceeding the portable HTML export ceiling of {MAX_EXPORT_ROWS:,} rows. "
            "Export CSV or Excel instead to avoid silent truncation."
        )

    columns = [str(c) for c in df.columns]
    profile = profile_report if isinstance(profile_report, dict) and profile_report else doctor_service.profile_dataframe(df)
    stats = analytics_engine_service.compute_stats(df) if not df.empty else {
        "total_rows": 0,
        "filtered_rows": 0,
        "numeric_columns": [],
        "categorical_columns": [],
        "datetime_columns": [],
        "column_types": {},
        "kpis": {},
        "correlations": {"columns": [], "matrix": [], "note": "Dataset is empty."},
        "filter_metadata": {},
    }

    col_types: Dict[str, str] = {}
    for col in columns:
        t = str((stats.get("column_types") or {}).get(col) or "")
        if not t:
            prof_col = (profile.get("columns") or {}).get(col) or {}
            t = str(prof_col.get("inferred_type") or "text")
        if t in ("mixed_numeric",):
            t = "numeric"
        elif t in ("boolean",):
            t = "categorical"
        elif t not in ("numeric", "categorical", "datetime", "text"):
            t = "text"
        col_types[col] = t

    id_cols = [c for c in columns if _is_id_column(c)]
    numeric_cols = [c for c in columns if col_types[c] == "numeric" and c not in id_cols]
    all_numeric_cols = [c for c in columns if col_types[c] == "numeric"]
    categorical_cols = [c for c in columns if col_types[c] == "categorical" and c not in id_cols]
    datetime_cols = [c for c in columns if col_types[c] == "datetime"]
    currency_cols = [c for c in numeric_cols if _CURRENCY_COL_RE.search(c)]

    # Build filter metadata (safe bounds/values strictly from full dataset)
    filter_meta: Dict[str, Any] = {}
    for col in columns:
        if col in id_cols:
            continue
        t = col_types[col]
        if t == "categorical":
            uniq = sorted({str(v) for v in df[col].dropna().tolist() if str(v).strip() != ""}) if col in df.columns and not df.empty else []
            if 1 <= len(uniq) <= 50:
                filter_meta[col] = {"type": "categorical", "values": uniq}
        elif t == "numeric":
            num_s = pd.to_numeric(df[col], errors="coerce").dropna() if col in df.columns and not df.empty else pd.Series(dtype=float)
            if not num_s.empty:
                filter_meta[col] = {
                    "type": "numeric",
                    "min": round(float(num_s.min()), 4),
                    "max": round(float(num_s.max()), 4),
                }
        elif t == "datetime":
            dt_s = pd.to_datetime(df[col], errors="coerce").dropna() if col in df.columns and not df.empty else pd.Series(dtype="datetime64[ns]")
            if not dt_s.empty:
                filter_meta[col] = {
                    "type": "datetime",
                    "min": dt_s.min().strftime("%Y-%m-%d"),
                    "max": dt_s.max().strftime("%Y-%m-%d"),
                }

    # Build charts: saved widgets + validated overrides + schema-driven defaults
    charts: List[Dict[str, Any]] = []
    seen_keys = set()

    for w in saved_widgets or []:
        x_col = str(w.get("xAxisColumn") or w.get("xAxisKey") or "")
        y_col = str(w.get("yAxisColumn") or w.get("yAxisKey") or "")
        raw_type = str(w.get("type") or "bar")
        norm_type = _normalize_chart_type(raw_type)
        if not x_col or not y_col or x_col not in columns or y_col not in columns:
            charts.append({
                "id": str(w.get("uuid") or f"w-{len(charts)}"),
                "title": str(w.get("title") or "Unavailable Chart"),
                "type": "unsupported",
                "x": x_col,
                "y": y_col,
                "agg": "sum",
                "reason": f"Saved columns ('{x_col}', '{y_col}') are not present in this dataset.",
                "source": "custom",
            })
            continue
        if norm_type == "unsupported":
            charts.append({
                "id": str(w.get("uuid") or f"w-{len(charts)}"),
                "title": str(w.get("title") or "Unsupported Chart"),
                "type": "unsupported",
                "x": x_col,
                "y": y_col,
                "agg": "sum",
                "reason": f"Chart type '{raw_type}' is not supported in portable exports.",
                "source": "custom",
            })
            continue
        agg = _parse_widget_agg(w.get("filters_json"), norm_type, col_types.get(y_col, "text"))
        charts.append({
            "id": str(w.get("uuid") or f"w-{len(charts)}"),
            "title": str(w.get("title") or f"{_humanize(y_col)} by {_humanize(x_col)}"),
            "type": norm_type,
            "x": x_col,
            "y": y_col,
            "agg": agg,
            "palette": str(w.get("colorPalette") or "emerald"),
            "showLabels": bool(w.get("showLabels", True)),
            "showGrid": bool(w.get("showGrid", True)),
            "smooth": bool(w.get("smooth", False)),
            "source": "custom",
        })
        seen_keys.add((norm_type, x_col, y_col, agg))

    # Optional active chart configs from dashboard canvas
    if not charts and chart_overrides:
        for idx, c in enumerate(chart_overrides):
            x_col = str(c.get("xAxisColumn") or "")
            y_col = str(c.get("yAxisColumn") or "")
            if x_col not in columns or y_col not in columns:
                continue
            norm_type = _normalize_chart_type(str(c.get("chartType") or "bar"))
            if norm_type == "unsupported":
                continue
            if norm_type != "donut" and _is_id_column(y_col):
                continue
            agg = c.get("aggregation") or _parse_widget_agg(None, norm_type, col_types.get(y_col, "text"))
            if agg not in ("sum", "mean", "count", "none"):
                agg = _parse_widget_agg(None, norm_type, col_types.get(y_col, "text"))
            key = (norm_type, x_col, y_col, agg)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            charts.append({
                "id": str(c.get("chartId") or f"cfg-{idx}"),
                "title": str(c.get("title") or f"{_humanize(y_col)} by {_humanize(x_col)}"),
                "type": norm_type,
                "x": x_col,
                "y": y_col,
                "agg": agg,
                "palette": "emerald" if idx % 2 == 0 else "teal",
                "showLabels": norm_type in ("bar", "donut", "pie"),
                "showGrid": True,
                "smooth": norm_type in ("line", "areaspline"),
                "source": "configured",
            })

    # Add schema-driven defaults whenever no custom/configured charts were provided
    if not charts and not df.empty:
        charts = _build_default_charts(columns, col_types)

    # Compact array rows for fast offline loading & smaller HTML file
    rows: List[List[Any]] = []
    if not df.empty:
        for tup in df.itertuples(index=False, name=None):
            rows.append([_sanitize_cell(v) for v in tup])

    structured_insights = build_structured_insight_data(profile, stats=stats) if not df.empty else None
    insight_summary = ai_insight_text or (build_deterministic_summary(profile, stats=stats) if not df.empty else "Dataset contains zero rows.")
    insight_source = ai_insight_source if ai_insight_text else "deterministic"

    # Strip any potentially sensitive fields from forecast/clustering snapshots
    clean_forecast = None
    if isinstance(forecast_snapshot, dict) and forecast_snapshot.get("forecast"):
        clean_forecast = {
            "model_name": forecast_snapshot.get("model_name"),
            "baseline_name": forecast_snapshot.get("baseline_name"),
            "target_column": forecast_snapshot.get("target_column"),
            "date_column": forecast_snapshot.get("date_column"),
            "historical": forecast_snapshot.get("historical", []),
            "forecast": forecast_snapshot.get("forecast", []),
            "interval_valid": bool(forecast_snapshot.get("interval_valid", False)),
            "evaluation": forecast_snapshot.get("evaluation"),
            "warnings": forecast_snapshot.get("warnings", []),
        }

    clean_clustering = None
    if isinstance(clustering_snapshot, dict) and clustering_snapshot.get("cluster_summaries"):
        clean_clustering = {
            "algorithm": clustering_snapshot.get("algorithm"),
            "samples_used": clustering_snapshot.get("samples_used"),
            "dropped_missing_rows": clustering_snapshot.get("dropped_missing_rows"),
            "silhouette_score": clustering_snapshot.get("silhouette_score"),
            "inertia": clustering_snapshot.get("inertia"),
            "feature_columns": clustering_snapshot.get("feature_columns", []),
            "pca_used": bool(clustering_snapshot.get("pca_used", False)),
            "pca_explained_variance_ratio": clustering_snapshot.get("pca_explained_variance_ratio", []),
            "assignments": clustering_snapshot.get("assignments", []),
            "cluster_summaries": clustering_snapshot.get("cluster_summaries", []),
            "evaluation_note": clustering_snapshot.get("evaluation_note"),
        }

    return {
        "meta": {
            "dataset_name": dataset_name,
            "version": version_label,
            "exported_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "total_rows": int(len(df)),
            "total_columns": int(len(columns)),
            "quality_score": profile.get("health_score"),
            "scope_notice": "Portable offline snapshot containing embedded dataset rows. Share only with authorized recipients.",
        },
        "schema": {
            "columns": columns,
            "types": col_types,
            "numeric_columns": numeric_cols,
            "all_numeric_columns": all_numeric_cols,
            "categorical_columns": categorical_cols,
            "datetime_columns": datetime_cols,
            "id_columns": id_cols,
            "currency_columns": currency_cols,
            "filter_meta": filter_meta,
        },
        "rows": rows,
        "charts": charts,
        "quality": {
            "score": profile.get("health_score"),
            "summary": profile.get("summary") or {},
            "breakdown": profile.get("score_breakdown") or {},
            "anomalies": (profile.get("anomalies") or [])[:30],
        },
        "correlations": stats.get("correlations") or {"columns": [], "matrix": []},
        "insights": {
            "summary": insight_summary,
            "source": insight_source,
            "structured": structured_insights,
        },
        "forecast": clean_forecast,
        "clustering": clean_clustering,
    }


def render_portable_html(payload: Dict[str, Any]) -> str:
    """Renders a zero-dependency, offline-first, Power BI-style interactive HTML dashboard."""
    title_raw = str(payload.get("meta", {}).get("dataset_name") or "Datalyze Dataset")
    title_escaped = (
        title_raw.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    payload_json = _safe_json_for_script(payload)

    return _HTML_TEMPLATE.replace("__TITLE__", title_escaped).replace("__PAYLOAD_JSON__", payload_json)


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; base-uri 'none'; form-action 'none';">
<title>__TITLE__ — Datalyze AI Interactive Dashboard</title>
<style>
  :root {
    --primary: #059669;
    --primary-hover: #047857;
    --secondary: #0D9488;
    --accent: #10B981;
    --bg: #F8FAFC;
    --surface: #FFFFFF;
    --ink: #0F172A;
    --muted: #64748B;
    --border: #E2E8F0;
    --soft: #ECFDF5;
    --warn-bg: #FFFBEB;
    --warn-bd: #FDE68A;
    --warn-ink: #92400E;
    --err-ink: #B91C1C;
    --radius: 12px;
    --shadow: 0 1px 2px rgba(15,23,42,.04), 0 1px 3px rgba(15,23,42,.05);
  }
  *, *::before, *::after { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: var(--bg); color: var(--ink); font-family: system-ui, -apple-system, 'Segoe UI', Roboto, Arial, sans-serif; font-size: 13px; line-height: 1.45; }
  button, input, select { font-family: inherit; font-size: inherit; }
  :focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
  .shell { max-width: 1440px; margin: 0 auto; padding: 14px 18px 28px; display: flex; flex-direction: column; gap: 14px; }

  /* Header */
  .topbar { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 18px; box-shadow: var(--shadow); display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
  .brand-row { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .logo-box { width: 34px; height: 34px; border-radius: 9px; background: linear-gradient(135deg, var(--primary), var(--secondary)); display: flex; align-items: center; justify-content: center; flex-shrink: 0; color: #fff; font-weight: 800; font-size: 14px; }
  .title-wrap { min-width: 0; }
  .brand-title { font-size: 15px; font-weight: 800; letter-spacing: -0.01em; margin: 0; color: var(--ink); }
  .brand-title span { color: var(--primary); }
  .dataset-sub { font-size: 12px; color: var(--muted); margin: 2px 0 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .meta-badges { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .badge { display: inline-flex; align-items: center; padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 600; border: 1px solid var(--border); background: #F1F5F9; color: #334155; white-space: nowrap; }
  .badge-emerald { background: var(--soft); color: #047857; border-color: #A7F3D0; }
  .badge-amber { background: var(--warn-bg); color: var(--warn-ink); border-color: var(--warn-bd); }
  .badge-teal { background: #F0FDFA; color: #0F766E; border-color: #99F6E4; }

  /* Tabs / Notice */
  .notice { background: var(--warn-bg); border: 1px solid var(--warn-bd); color: var(--warn-ink); border-radius: 10px; padding: 8px 12px; font-size: 11px; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; }

  /* Slicer Bar */
  .slicers { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 12px 14px; box-shadow: var(--shadow); display: flex; flex-direction: column; gap: 10px; }
  .slicer-row { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px; }
  .slicer-group { display: flex; flex-direction: column; gap: 3px; min-width: 140px; position: relative; }
  .slicer-label { font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }
  .ctrl { border: 1px solid #CBD5E1; border-radius: 8px; background: #fff; color: var(--ink); padding: 6px 8px; font-size: 12px; min-height: 31px; }
  .ctrl:hover { border-color: var(--primary); }
  .range-pair { display: flex; align-items: center; gap: 4px; }
  .range-pair input { width: 88px; }
  .range-pair input[type="date"] { width: 126px; }
  .multi-btn { text-align: left; cursor: pointer; display: flex; align-items: center; justify-content: space-between; gap: 6px; min-width: 150px; max-width: 210px; }
  .multi-btn span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .multi-pop { position: absolute; top: 100%; left: 0; margin-top: 4px; z-index: 50; background: #fff; border: 1px solid var(--border); border-radius: 10px; box-shadow: 0 10px 25px rgba(15,23,42,.12); width: 220px; max-height: 260px; display: none; flex-direction: column; padding: 8px; gap: 6px; }
  .multi-pop.open { display: flex; }
  .multi-list { overflow-y: auto; max-height: 160px; display: flex; flex-direction: column; gap: 3px; }
  .multi-item { display: flex; align-items: center; gap: 6px; font-size: 12px; padding: 2px 4px; border-radius: 5px; cursor: pointer; }
  .multi-item:hover { background: #F1F5F9; }
  .multi-actions { display: flex; justify-content: space-between; gap: 6px; border-top: 1px solid var(--border); padding-top: 6px; }
  .btn { display: inline-flex; align-items: center; justify-content: center; gap: 5px; padding: 6px 12px; border-radius: 8px; border: 1px solid var(--border); background: #fff; color: var(--ink); font-size: 12px; font-weight: 600; cursor: pointer; transition: background .15s, border-color .15s; white-space: nowrap; }
  .btn:hover { background: #F1F5F9; }
  .btn-primary { background: var(--primary); border-color: var(--primary); color: #fff; }
  .btn-primary:hover { background: var(--primary-hover); }
  .btn-sm { padding: 4px 9px; font-size: 11px; }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }
  .chip-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; border-top: 1px solid var(--border); padding-top: 8px; }
  .chips { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .chip { display: inline-flex; align-items: center; gap: 5px; background: var(--soft); border: 1px solid #A7F3D0; color: #065F46; border-radius: 999px; padding: 2px 9px; font-size: 11px; font-weight: 600; }
  .chip button { border: none; background: transparent; color: #065F46; font-weight: 800; cursor: pointer; padding: 0 2px; line-height: 1; }
  .row-stat { font-size: 11px; color: var(--muted); font-weight: 600; white-space: nowrap; }

  /* KPI Grid */
  .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; }
  .kpi { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 16px; box-shadow: var(--shadow); display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  .kpi-label { font-size: 11px; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: 0.03em; overflow-wrap: anywhere; }
  .kpi-val { font-size: 23px; font-weight: 800; color: var(--ink); letter-spacing: -0.02em; font-variant-numeric: tabular-nums; }
  .kpi-sub { font-size: 11px; color: var(--muted); font-variant-numeric: tabular-nums; }

  /* Chart Grid */
  .chart-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
  .chart-grid > .card.span-full { grid-column: 1 / -1; }
  .card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 15px 18px; box-shadow: var(--shadow); display: flex; flex-direction: column; gap: 10px; min-width: 0; }
  .card-head { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 8px; border-bottom: 1px solid #F1F5F9; padding-bottom: 8px; }
  .card-title { font-size: 13.5px; font-weight: 700; color: var(--ink); margin: 0; letter-spacing: -0.01em; }
  .card-meta { font-size: 11px; color: var(--muted); margin-top: 2px; }
  .card-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .drill-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; font-size: 11px; color: var(--muted); }
  .crumb { background: #F1F5F9; border: 1px solid var(--border); border-radius: 6px; padding: 1px 7px; cursor: pointer; font-weight: 600; color: var(--ink); }
  .crumb:hover { border-color: var(--primary); color: var(--primary); }
  .chart-box { position: relative; width: 100%; min-height: 255px; display: flex; align-items: center; justify-content: center; }
  .chart-box svg { width: 100%; height: 262px; display: block; overflow: visible; }
  .card.span-full .chart-box.radial-box svg { max-width: 440px; margin: 0 auto; }
  .card.span-full .chart-box svg { max-height: 290px; }
  .legend { display: flex; flex-wrap: wrap; gap: 6px; font-size: 11px; }
  .leg-item { display: inline-flex; align-items: center; gap: 5px; padding: 2px 7px; border-radius: 999px; border: 1px solid var(--border); background: #F8FAFC; cursor: pointer; user-select: none; color: #334155; }
  .leg-item.off { opacity: 0.4; text-decoration: line-through; }
  .leg-dot { width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; }
  .empty { background: #F8FAFC; border: 1px dashed #CBD5E1; border-radius: 10px; padding: 24px 16px; text-align: center; color: var(--muted); font-size: 12px; width: 100%; }

  /* Treemap / Funnel */
  .treemap { display: flex; flex-wrap: wrap; gap: 4px; width: 100%; min-height: 230px; align-content: stretch; }
  .tm-cell { border-radius: 8px; padding: 8px; color: #fff; font-size: 11px; font-weight: 700; display: flex; flex-direction: column; justify-content: space-between; cursor: pointer; min-width: 72px; min-height: 54px; overflow: hidden; transition: opacity .15s; }
  .funnel-wrap { width: 100%; display: flex; flex-direction: column; gap: 6px; align-items: center; padding: 6px 0; }
  .funnel-row { width: 100%; display: flex; flex-direction: column; align-items: center; gap: 2px; }
  .funnel-bar { height: 28px; border-radius: 6px; display: flex; align-items: center; justify-content: center; color: #fff; font-size: 11px; font-weight: 700; cursor: pointer; min-width: 68px; padding: 0 10px; transition: opacity .15s; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }

  /* Correlation Matrix */
  .table-wrap { width: 100%; overflow-x: auto; border: 1px solid var(--border); border-radius: 10px; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th, td { padding: 8px 10px; border-bottom: 1px solid #F1F5F9; text-align: left; }
  thead th { background: #F8FAFC; color: #475569; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.03em; position: sticky; top: 0; white-space: nowrap; }
  thead th.sortable { cursor: pointer; user-select: none; }
  thead th.sortable:hover { color: var(--primary); background: #ECFDF5; }
  tbody tr:hover { background: #F8FAFC; }
  td.num { text-align: right; font-variant-numeric: tabular-nums; }
  td.cat-cell { cursor: pointer; color: #065F46; font-weight: 600; }
  td.cat-cell:hover { text-decoration: underline; }
  .corr-cell { text-align: center; font-variant-numeric: tabular-nums; font-weight: 600; }

  /* Section Grids */
  .two-col { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
  .kv-list { display: flex; flex-wrap: wrap; gap: 8px; }
  .kv { background: #F8FAFC; border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px; font-size: 11px; }
  .kv strong { color: var(--ink); }
  .bullet-list { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #334155; }
  .prose { background: #F8FAFC; border: 1px solid var(--border); border-radius: 10px; padding: 11px 13px; font-size: 12px; color: #1E293B; line-height: 1.55; }

  /* Table toolbar */
  .tbl-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
  .tbl-pager { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; font-size: 11px; color: var(--muted); padding-top: 4px; }
  .pager-btns { display: flex; align-items: center; gap: 6px; }

  /* Tooltip */
  #tooltip { position: fixed; pointer-events: none; z-index: 9999; background: #0F172A; color: #fff; padding: 7px 10px; border-radius: 8px; font-size: 11px; line-height: 1.4; box-shadow: 0 8px 20px rgba(15,23,42,.25); max-width: 260px; display: none; white-space: pre-line; }

  /* Footer */
  .footer { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 12px 16px; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; font-size: 11px; color: var(--muted); }

  @media (max-width: 1024px) {
    .chart-grid, .two-col { grid-template-columns: 1fr; }
  }
  @media (max-width: 640px) {
    .shell { padding: 10px 10px 20px; gap: 10px; }
    .topbar { padding: 12px; }
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .kpi-val { font-size: 18px; }
    .range-pair input { width: 78px; }
    .range-pair input[type="date"] { width: 114px; }
  }
</style>
</head>
<body>
<div class="shell" id="app"></div>
<div id="tooltip" role="tooltip"></div>
<script id="datalyze-payload" type="application/json">__PAYLOAD_JSON__</script>
<script>
(function () {
  "use strict";

  var PAYLOAD = JSON.parse(document.getElementById("datalyze-payload").textContent);
  var COLS = PAYLOAD.schema.columns || [];
  var TYPES = PAYLOAD.schema.types || {};
  var NUM_COLS = PAYLOAD.schema.numeric_columns || [];
  var CAT_COLS = PAYLOAD.schema.categorical_columns || [];
  var DT_COLS = PAYLOAD.schema.datetime_columns || [];
  var CURR_COLS = PAYLOAD.schema.currency_columns || [];
  var FILTER_META = PAYLOAD.schema.filter_meta || {};
  var ALL_ROWS = PAYLOAD.rows || [];
  var COL_IDX = {};
  COLS.forEach(function (c, i) { COL_IDX[c] = i; });

  var PALETTES = {
    emerald: ["#059669", "#0D9488", "#10B981", "#34D399", "#047857", "#6EE7B7", "#2563EB", "#D97706"],
    teal: ["#0D9488", "#2563EB", "#059669", "#D97706", "#7C3AED", "#0891B2", "#DC2626", "#64748B"],
    distinct: ["#059669", "#2563EB", "#D97706", "#7C3AED", "#0D9488", "#DC2626", "#0891B2", "#64748B"],
    blue: ["#059669", "#0D9488", "#2563EB", "#0891B2", "#34D399", "#64748B"],
    amber: ["#D97706", "#B45309", "#F59E0B", "#059669", "#2563EB", "#64748B"],
    rose: ["#E11D48", "#BE123C", "#F43F5E", "#0D9488", "#2563EB", "#64748B"],
    violet: ["#7C3AED", "#0D9488", "#059669", "#2563EB", "#D97706", "#64748B"],
    cyan: ["#0891B2", "#0E7490", "#06B6D4", "#059669", "#D97706", "#64748B"]
  };

  var state = {
    catFilters: {},       // col -> Set<string>
    numFilters: {},       // col -> { min: string, max: string }
    dateFilters: {},      // col -> { min: string, max: string }
    crossFilter: null,    // { col, value, chartId }
    drill: {},            // chartId -> [{ col, value }]
    drillTarget: {},      // chartId -> childCol
    hiddenSeries: {},     // chartId -> Set<string>
    search: "",
    sortCol: -1,
    sortDir: 1,
    page: 1,
    pageSize: 25
  };

  var tooltip = document.getElementById("tooltip");
  function showTip(evt, text) {
    tooltip.textContent = text;
    tooltip.style.display = "block";
    var x = Math.min(evt.clientX + 12, window.innerWidth - 270);
    var y = Math.min(evt.clientY + 12, window.innerHeight - 100);
    tooltip.style.left = Math.max(8, x) + "px";
    tooltip.style.top = Math.max(8, y) + "px";
  }
  function hideTip() { tooltip.style.display = "none"; }

  function el(tag, attrs, text) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === "class") node.className = attrs[k];
        else if (k === "style") node.setAttribute("style", attrs[k]);
        else if (k.indexOf("on") === 0 && typeof attrs[k] === "function") node.addEventListener(k.slice(2), attrs[k]);
        else if (attrs[k] !== null && attrs[k] !== undefined) node.setAttribute(k, String(attrs[k]));
      });
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function svgEl(tag, attrs) {
    var node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (attrs[k] !== null && attrs[k] !== undefined) node.setAttribute(k, String(attrs[k]));
      });
    }
    return node;
  }
  function humanize(s) { return String(s || "").replace(/_/g, " ").replace(/\s+/g, " ").trim(); }
  function fmtNum(v, maxDec) {
    if (v === null || v === undefined || isNaN(v)) return "N/A";
    var d = maxDec === undefined ? 2 : maxDec;
    return Number(v).toLocaleString(undefined, { maximumFractionDigits: d });
  }
  function fmtMetric(v, col) {
    if (v === null || v === undefined || isNaN(v)) return "N/A";
    var s = fmtNum(v, 2);
    return CURR_COLS.indexOf(col) >= 0 ? "$" + s : s;
  }
  function fmtAxis(v) {
    if (v === null || v === undefined || isNaN(v)) return "";
    var a = Math.abs(v);
    if (a >= 1e6) return (v / 1e6).toFixed(1).replace(/\.0$/, "") + "M";
    if (a >= 1e4) return (v / 1e3).toFixed(1).replace(/\.0$/, "") + "K";
    return fmtNum(v, a >= 100 ? 0 : 1);
  }
  function getDynamicChartTitle(chart, activeX, isDrilled) {
    if (!isDrilled) return chart.title;
    if (chart.agg === "count" || chart.y === activeX) {
      return "Records by " + humanize(activeX);
    }
    var prefix = chart.agg === "mean" ? "Average " : "Total ";
    return prefix + humanize(chart.y) + " by " + humanize(activeX);
  }
  function parseDateStr(v) {
    if (v === null || v === undefined || v === "") return null;
    var s = String(v).slice(0, 10);
    return /^\d{4}-\d{2}-\d{2}$/.test(s) ? s : null;
  }

  function hasActiveFilters() {
    if (state.crossFilter) return true;
    var any = false;
    Object.keys(state.catFilters).forEach(function (k) { if (state.catFilters[k].size > 0) any = true; });
    Object.keys(state.numFilters).forEach(function (k) { var r = state.numFilters[k]; if (r.min !== "" || r.max !== "") any = true; });
    Object.keys(state.dateFilters).forEach(function (k) { var r = state.dateFilters[k]; if (r.min !== "" || r.max !== "") any = true; });
    Object.keys(state.drill).forEach(function (cid) { if (state.drill[cid].length > 0) any = true; });
    return any;
  }

  function getFilteredRows(ignoreCrossCol) {
    return ALL_ROWS.filter(function (row) {
      // Categorical multi-select filters
      for (var c in state.catFilters) {
        var set = state.catFilters[c];
        if (set && set.size > 0) {
          var v = row[COL_IDX[c]];
          if (!set.has(v === null || v === undefined ? "" : String(v))) return false;
        }
      }
      // Numeric range filters
      for (var nc in state.numFilters) {
        var nr = state.numFilters[nc];
        if (nr.min !== "" || nr.max !== "") {
          var nv = Number(row[COL_IDX[nc]]);
          if (row[COL_IDX[nc]] === null || row[COL_IDX[nc]] === "" || isNaN(nv)) return false;
          if (nr.min !== "" && nv < Number(nr.min)) return false;
          if (nr.max !== "" && nv > Number(nr.max)) return false;
        }
      }
      // Date range filters
      for (var dc in state.dateFilters) {
        var dr = state.dateFilters[dc];
        if (dr.min !== "" || dr.max !== "") {
          var ds = parseDateStr(row[COL_IDX[dc]]);
          if (!ds) return false;
          if (dr.min !== "" && ds < dr.min) return false;
          if (dr.max !== "" && ds > dr.max) return false;
        }
      }
      // Drill-down path constraints
      for (var cid in state.drill) {
        var stack = state.drill[cid];
        for (var i = 0; i < stack.length; i++) {
          var step = stack[i];
          var dv = row[COL_IDX[step.col]];
          var dstr = TYPES[step.col] === "datetime" ? (parseDateStr(dv) || String(dv || "")) : String(dv === null || dv === undefined ? "(Missing)" : dv);
          if (dstr !== step.value) return false;
        }
      }
      // Cross-filter
      if (state.crossFilter && state.crossFilter.col !== ignoreCrossCol) {
        var cv = row[COL_IDX[state.crossFilter.col]];
        var cstr = TYPES[state.crossFilter.col] === "datetime" ? (parseDateStr(cv) || String(cv || "")) : String(cv === null || cv === undefined ? "(Missing)" : cv);
        if (cstr !== state.crossFilter.value) return false;
      }
      return true;
    });
  }

  function toggleCrossFilter(col, value, chartId) {
    if (state.crossFilter && state.crossFilter.col === col && state.crossFilter.value === value) {
      state.crossFilter = null;
    } else {
      state.crossFilter = { col: col, value: value, chartId: chartId };
    }
    state.page = 1;
    renderAll();
  }

  function resetAllFilters() {
    state.catFilters = {};
    state.numFilters = {};
    state.dateFilters = {};
    state.crossFilter = null;
    state.drill = {};
    state.hiddenSeries = {};
    state.search = "";
    state.page = 1;
    renderAll();
  }

  function aggregateSeries(rows, xCol, yCol, agg, isDateX) {
    var xi = COL_IDX[xCol];
    var yi = COL_IDX[yCol];
    var map = {};
    rows.forEach(function (row) {
      var rk = row[xi];
      var key = rk === null || rk === undefined || rk === "" ? "(Missing)" : (isDateX ? (parseDateStr(rk) || String(rk).slice(0, 10)) : String(rk));
      if (!map[key]) map[key] = { sum: 0, count: 0, rows: 0 };
      map[key].rows += 1;
      var rv = row[yi];
      if (rv !== null && rv !== undefined && rv !== "") {
        var n = Number(rv);
        if (!isNaN(n)) {
          map[key].sum += n;
          map[key].count += 1;
        }
      }
    });
    var list = Object.keys(map).map(function (k) {
      var b = map[k];
      var val = agg === "count" ? b.rows : (agg === "mean" ? (b.count > 0 ? b.sum / b.count : null) : b.sum);
      return { name: k, value: val === null ? null : Math.round(val * 100) / 100, count: b.rows };
    }).filter(function (d) { return d.value !== null; });
    if (isDateX) {
      list.sort(function (a, b) { return a.name.localeCompare(b.name); });
    } else {
      list.sort(function (a, b) { return b.value - a.value; });
    }
    return list;
  }

  function pearson(xs, ys) {
    var n = xs.length;
    if (n < 3) return null;
    var mx = 0, my = 0;
    for (var i = 0; i < n; i++) { mx += xs[i]; my += ys[i]; }
    mx /= n; my /= n;
    var num = 0, dx = 0, dy = 0;
    for (var j = 0; j < n; j++) {
      var a = xs[j] - mx, b = ys[j] - my;
      num += a * b; dx += a * a; dy += b * b;
    }
    var den = Math.sqrt(dx * dy);
    return den === 0 ? null : Math.round((num / den) * 1000) / 1000;
  }

  function computeCorrMatrix(rows, cols) {
    var useCols = cols.slice(0, 8);
    var mat = [];
    for (var i = 0; i < useCols.length; i++) {
      var row = [];
      for (var j = 0; j < useCols.length; j++) {
        if (i === j) { row.push(1); continue; }
        var xi = COL_IDX[useCols[i]], yi = COL_IDX[useCols[j]];
        var xs = [], ys = [];
        for (var r = 0; r < rows.length; r++) {
          var a = rows[r][xi], b = rows[r][yi];
          if (a === null || b === null || a === "" || b === "") continue;
          var na = Number(a), nb = Number(b);
          if (!isNaN(na) && !isNaN(nb)) { xs.push(na); ys.push(nb); }
        }
        row.push(pearson(xs, ys));
      }
      mat.push(row);
    }
    return { columns: useCols, matrix: mat };
  }

  function exportFilteredCsv() {
    var rows = getTableRows();
    function esc(v) {
      var s = v === null || v === undefined ? "" : String(v);
      if (typeof v !== "number" && /^[=+\-@\t\r]/.test(s)) s = "'" + s;
      if (/[",\n\r]/.test(s)) s = '"' + s.replace(/"/g, '""') + '"';
      return s;
    }
    var lines = [COLS.map(esc).join(",")];
    rows.forEach(function (r) { lines.push(r.map(esc).join(",")); });
    var blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = "filtered_export.csv";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function getTableRows() {
    var rows = getFilteredRows(null);
    var q = state.search.trim().toLowerCase();
    if (q) {
      rows = rows.filter(function (r) {
        for (var i = 0; i < r.length; i++) {
          if (r[i] !== null && r[i] !== undefined && String(r[i]).toLowerCase().indexOf(q) >= 0) return true;
        }
        return false;
      });
    }
    if (state.sortCol >= 0) {
      var idx = state.sortCol;
      var dir = state.sortDir;
      var isNum = TYPES[COLS[idx]] === "numeric";
      rows = rows.slice().sort(function (a, b) {
        var av = a[idx], bv = b[idx];
        var aEmpty = av === null || av === undefined || av === "";
        var bEmpty = bv === null || bv === undefined || bv === "";
        if (aEmpty && bEmpty) return 0;
        if (aEmpty) return 1;
        if (bEmpty) return -1;
        if (isNum) return (Number(av) - Number(bv)) * dir;
        return String(av).localeCompare(String(bv)) * dir;
      });
    }
    return rows;
  }

  function renderChartSVG(chart, box, legendBox) {
    var activeX = chart.x;
    var stack = state.drill[chart.id] || [];
    if (stack.length > 0 && state.drillTarget[chart.id]) {
      activeX = state.drillTarget[chart.id];
    }
    var isDateX = TYPES[activeX] === "datetime";
    var pal = PALETTES[chart.palette] || PALETTES.emerald;
    var rows = getFilteredRows(chart.type === "scatter" ? null : activeX);
    var fullyFilteredRows = getFilteredRows(null);
    if (fullyFilteredRows.length === 0 && chart.type !== "unsupported") {
      box.appendChild(el("div", { class: "empty" }, "0 rows match the active filters. Clear or adjust a filter to restore this chart."));
      return;
    }
    var hidden = state.hiddenSeries[chart.id] || new Set();
    if (chart.type === "unsupported") {
      box.appendChild(el("div", { class: "empty" }, chart.reason || "Visualization unavailable for this dataset."));
      return;
    }

    if (chart.type === "card") {
      var ci = COL_IDX[chart.y];
      var vals = rows.map(function (r) { return r[ci]; }).filter(function (v) { return v !== null && v !== "" && !isNaN(Number(v)); }).map(Number);
      var total = vals.reduce(function (a, b) { return a + b; }, 0);
      var avg = vals.length > 0 ? total / vals.length : null;
      var wrap = el("div", { class: "kpi", style: "width:100%;max-width:340px;text-align:center;" });
      wrap.appendChild(el("div", { class: "kpi-label" }, (chart.agg === "mean" ? "Average " : chart.agg === "count" ? "Count " : "Total ") + humanize(chart.y)));
      wrap.appendChild(el("div", { class: "kpi-val", style: "color:#059669;font-size:32px;" }, chart.agg === "mean" ? fmtMetric(avg, chart.y) : chart.agg === "count" ? fmtNum(rows.length, 0) : fmtMetric(total, chart.y)));
      wrap.appendChild(el("div", { class: "kpi-sub" }, "Records analyzed: " + fmtNum(rows.length, 0)));
      box.appendChild(wrap);
      return;
    }

    if (chart.type === "scatter") {
      var xi = COL_IDX[chart.x], yi = COL_IDX[chart.y];
      var pts = [];
      for (var r = 0; r < rows.length && pts.length < 800; r++) {
        var xv = rows[r][xi], yv = rows[r][yi];
        if (xv === null || yv === null || xv === "" || yv === "") continue;
        var nx = Number(xv), ny = Number(yv);
        if (!isNaN(nx) && !isNaN(ny)) pts.push({ x: nx, y: ny, row: rows[r] });
      }
      if (pts.length === 0) {
        box.appendChild(el("div", { class: "empty" }, "No numeric pairs available for scatter plot."));
        return;
      }
      var W = 560, H = 250, PL = 54, PR = 18, PT = 16, PB = 34;
      var minX = Math.min.apply(null, pts.map(function (p) { return p.x; }));
      var maxX = Math.max.apply(null, pts.map(function (p) { return p.x; }));
      var minY = Math.min.apply(null, pts.map(function (p) { return p.y; }));
      var maxY = Math.max.apply(null, pts.map(function (p) { return p.y; }));
      if (minX === maxX) { minX -= 1; maxX += 1; }
      if (minY === maxY) { minY -= 1; maxY += 1; }
      var sx = function (v) { return PL + ((v - minX) / (maxX - minX)) * (W - PL - PR); };
      var sy = function (v) { return PT + (1 - (v - minY) / (maxY - minY)) * (H - PT - PB); };
      var svg = svgEl("svg", { viewBox: "0 0 " + W + " " + H });
      for (var g = 0; g <= 4; g++) {
        var gy = PT + (g / 4) * (H - PT - PB);
        var gv = maxY - (g / 4) * (maxY - minY);
        if (chart.showGrid) svg.appendChild(svgEl("line", { x1: PL, y1: gy, x2: W - PR, y2: gy, stroke: "#E2E8F0", "stroke-dasharray": "3 3" }));
        var yl = svgEl("text", { x: PL - 6, y: gy + 4, "text-anchor": "end", fill: "#64748B", "font-size": 10 });
        yl.textContent = fmtNum(gv, 1);
        svg.appendChild(yl);
      }
      for (var gx = 0; gx <= 4; gx++) {
        var gxx = PL + (gx / 4) * (W - PL - PR);
        var gxv = minX + (gx / 4) * (maxX - minX);
        var xl = svgEl("text", { x: gxx, y: H - 12, "text-anchor": "middle", fill: "#64748B", "font-size": 10 });
        xl.textContent = fmtNum(gxv, 1);
        svg.appendChild(xl);
      }
      pts.forEach(function (p) {
        var dot = svgEl("circle", { cx: sx(p.x), cy: sy(p.y), r: 4, fill: pal[0], "fill-opacity": 0.72, stroke: "#fff", "stroke-width": 0.8 });
        dot.style.cursor = "pointer";
        dot.addEventListener("mousemove", function (e) {
          showTip(e, humanize(chart.x) + ": " + fmtNum(p.x) + "\n" + humanize(chart.y) + ": " + fmtNum(p.y));
        });
        dot.addEventListener("mouseleave", hideTip);
        svg.appendChild(dot);
      });
      box.appendChild(svg);
      return;
    }

    var rawSeries = aggregateSeries(rows, activeX, chart.y, chart.agg, isDateX);
    if (rawSeries.length === 0) {
      box.appendChild(el("div", { class: "empty" }, "No compatible data matches the active filters."));
      return;
    }
    var limit = isDateX ? 60 : 18;
    var fullSeries = rawSeries.slice(0, limit);
    var series = fullSeries.filter(function (d) { return !hidden.has(d.name); });

    // Legend with interactive toggle for categorical charts
    if (!isDateX && fullSeries.length > 1 && fullSeries.length <= 14) {
      fullSeries.forEach(function (d, idx) {
        var item = el("span", {
          class: "leg-item" + (hidden.has(d.name) ? " off" : ""),
          onclick: function () {
            if (!state.hiddenSeries[chart.id]) state.hiddenSeries[chart.id] = new Set();
            if (state.hiddenSeries[chart.id].has(d.name)) state.hiddenSeries[chart.id].delete(d.name);
            else state.hiddenSeries[chart.id].add(d.name);
            renderAll();
          }
        });
        item.appendChild(el("span", { class: "leg-dot", style: "background:" + pal[idx % pal.length] }));
        item.appendChild(document.createTextNode(d.name));
        legendBox.appendChild(item);
      });
    }

    if (series.length === 0) {
      box.appendChild(el("div", { class: "empty" }, "All categories are hidden via legend toggles."));
      return;
    }

    var isCrossSrc = state.crossFilter && state.crossFilter.col === activeX;

    if (chart.type === "treemap") {
      var tm = el("div", { class: "treemap" });
      var tsum = series.reduce(function (a, b) { return a + Math.max(0.01, Math.abs(b.value)); }, 0);
      series.forEach(function (d, idx) {
        var share = Math.max(0.01, Math.abs(d.value)) / tsum;
        var dimmed = isCrossSrc && state.crossFilter.value !== d.name;
        var cell = el("div", {
          class: "tm-cell",
          style: "flex: " + Math.max(1, Math.round(share * 100)) + " 1 " + Math.max(85, Math.round(share * 420)) + "px; background:" + pal[idx % pal.length] + "; opacity:" + (dimmed ? "0.3" : "1"),
          onclick: function () { toggleCrossFilter(activeX, d.name, chart.id); }
        });
        cell.appendChild(el("span", null, d.name));
        cell.appendChild(el("span", null, fmtMetric(d.value, chart.y) + " (" + (share * 100).toFixed(1) + "%)"));
        cell.addEventListener("mousemove", function (e) { showTip(e, d.name + "\n" + fmtMetric(d.value, chart.y) + " (" + (share * 100).toFixed(1) + "%)\nRows: " + d.count + "\nClick to cross-filter"); });
        cell.addEventListener("mouseleave", hideTip);
        tm.appendChild(cell);
      });
      box.appendChild(tm);
      return;
    }

    if (chart.type === "funnel") {
      var fw = el("div", { class: "funnel-wrap" });
      var fmax = Math.max.apply(null, series.slice(0, 8).map(function (d) { return Math.max(0.01, Math.abs(d.value)); }));
      series.slice(0, 8).forEach(function (d, idx) {
        var pct = (Math.max(0.01, Math.abs(d.value)) / fmax) * 100;
        var dimmed = isCrossSrc && state.crossFilter.value !== d.name;
        var row = el("div", { class: "funnel-row" });
        var bar = el("div", {
          class: "funnel-bar",
          style: "width:" + Math.max(18, pct).toFixed(1) + "%; background:" + pal[idx % pal.length] + "; opacity:" + (dimmed ? "0.3" : "1"),
          onclick: function () { toggleCrossFilter(activeX, d.name, chart.id); }
        }, d.name + " · " + fmtMetric(d.value, chart.y));
        bar.addEventListener("mousemove", function (e) { showTip(e, d.name + "\n" + fmtMetric(d.value, chart.y) + "\nRows: " + d.count); });
        bar.addEventListener("mouseleave", hideTip);
        row.appendChild(bar);
        fw.appendChild(row);
      });
      box.appendChild(fw);
      return;
    }

    if (chart.type === "pie" || chart.type === "donut") {
      var posSeries = series.filter(function (d) { return d.value > 0; });
      var total = posSeries.reduce(function (a, b) { return a + b.value; }, 0);
      if (posSeries.length === 0 || total <= 0) {
        box.appendChild(el("div", { class: "empty" }, "Pie/Donut charts require positive values."));
        return;
      }
      var cx = 200, cy = 125, ro = 94, ri = chart.type === "donut" ? 56 : 0;
      var svg = svgEl("svg", { viewBox: "0 0 400 250" });

      if (posSeries.length === 1) {
        var only = posSeries[0];
        var dimmedOnly = isCrossSrc && state.crossFilter.value !== only.name;
        var fullCircle = svgEl("circle", { cx: cx, cy: cy, r: ro, fill: pal[0], opacity: dimmedOnly ? 0.3 : 1 });
        fullCircle.style.cursor = "pointer";
        fullCircle.addEventListener("mousemove", function (e) {
          showTip(e, only.name + "\n" + fmtMetric(only.value, chart.y) + " (100.0%)\nRows: " + only.count + "\nClick to toggle cross-filter");
        });
        fullCircle.addEventListener("mouseleave", hideTip);
        fullCircle.addEventListener("click", function () { toggleCrossFilter(activeX, only.name, chart.id); });
        svg.appendChild(fullCircle);
        if (ri > 0) {
          svg.appendChild(svgEl("circle", { cx: cx, cy: cy, r: ri, fill: "#FFFFFF" }));
          var ot1 = svgEl("text", { x: cx, y: cy - 10, "text-anchor": "middle", fill: "#059669", "font-size": 13, "font-weight": 800 });
          ot1.textContent = "100%";
          var ot2 = svgEl("text", { x: cx, y: cy + 6, "text-anchor": "middle", fill: "#0F172A", "font-size": 12, "font-weight": 700 });
          ot2.textContent = only.name.length > 14 ? only.name.slice(0, 12) + "…" : only.name;
          var ot3 = svgEl("text", { x: cx, y: cy + 21, "text-anchor": "middle", fill: "#64748B", "font-size": 10, "font-weight": 600 });
          ot3.textContent = fmtMetric(only.value, chart.y) + " (" + only.count + ")";
          svg.appendChild(ot1); svg.appendChild(ot2); svg.appendChild(ot3);
        }
        box.appendChild(svg);
        return;
      }

      var angle = -Math.PI / 2;
      posSeries.forEach(function (d, idx) {
        var frac = d.value / total;
        var a2 = angle + frac * Math.PI * 2;
        var large = frac > 0.5 ? 1 : 0;
        var x1 = cx + ro * Math.cos(angle), y1 = cy + ro * Math.sin(angle);
        var x2 = cx + ro * Math.cos(a2), y2 = cy + ro * Math.sin(a2);
        var pathD;
        if (ri > 0) {
          var xi1 = cx + ri * Math.cos(a2), yi1 = cy + ri * Math.sin(a2);
          var xi2 = cx + ri * Math.cos(angle), yi2 = cy + ri * Math.sin(angle);
          pathD = "M " + x1 + " " + y1 + " A " + ro + " " + ro + " 0 " + large + " 1 " + x2 + " " + y2 + " L " + xi1 + " " + yi1 + " A " + ri + " " + ri + " 0 " + large + " 0 " + xi2 + " " + yi2 + " Z";
        } else {
          pathD = "M " + cx + " " + cy + " L " + x1 + " " + y1 + " A " + ro + " " + ro + " 0 " + large + " 1 " + x2 + " " + y2 + " Z";
        }
        var dimmed = isCrossSrc && state.crossFilter.value !== d.name;
        var slice = svgEl("path", { d: pathD, fill: pal[idx % pal.length], stroke: "#fff", "stroke-width": 1.5, opacity: dimmed ? 0.3 : 1 });
        slice.style.cursor = "pointer";
        slice.addEventListener("mousemove", function (e) {
          showTip(e, d.name + "\n" + fmtMetric(d.value, chart.y) + " (" + (frac * 100).toFixed(1) + "%)\nRows: " + d.count + "\nClick to cross-filter");
        });
        slice.addEventListener("mouseleave", hideTip);
        slice.addEventListener("click", function () { toggleCrossFilter(activeX, d.name, chart.id); });
        svg.appendChild(slice);
        angle = a2;
      });
      if (ri > 0) {
        var c1 = svgEl("text", { x: cx, y: cy - 3, "text-anchor": "middle", fill: "#64748B", "font-size": 10, "font-weight": 600 });
        c1.textContent = "TOTAL";
        var c2 = svgEl("text", { x: cx, y: cy + 15, "text-anchor": "middle", fill: "#0F172A", "font-size": 14, "font-weight": 800 });
        c2.textContent = fmtMetric(total, chart.y);
        svg.appendChild(c1); svg.appendChild(c2);
      }
      box.appendChild(svg);
      return;
    }

    if (chart.type === "radar") {
      var rSeries = series.slice(0, 8);
      if (rSeries.length < 3) {
        box.appendChild(el("div", { class: "empty" }, "Radar chart requires at least 3 categories."));
        return;
      }
      var rcx = 200, rcy = 128, R = 88;
      var rmax = Math.max.apply(null, rSeries.map(function (d) { return Math.max(0.01, d.value); }));
      var svg = svgEl("svg", { viewBox: "0 0 400 256" });
      for (var ring = 1; ring <= 4; ring++) {
        var ptsRing = rSeries.map(function (_, i) {
          var ang = -Math.PI / 2 + (i / rSeries.length) * Math.PI * 2;
          return (rcx + (R * ring / 4) * Math.cos(ang)) + "," + (rcy + (R * ring / 4) * Math.sin(ang));
        }).join(" ");
        svg.appendChild(svgEl("polygon", { points: ptsRing, fill: "none", stroke: "#E2E8F0" }));
      }
      var dataPts = [];
      rSeries.forEach(function (d, i) {
        var ang = -Math.PI / 2 + (i / rSeries.length) * Math.PI * 2;
        var rad = (Math.max(0, d.value) / rmax) * R;
        dataPts.push((rcx + rad * Math.cos(ang)) + "," + (rcy + rad * Math.sin(ang)));
        var lx = rcx + (R + 18) * Math.cos(ang), ly = rcy + (R + 18) * Math.sin(ang);
        var lt = svgEl("text", { x: lx, y: ly + 3, "text-anchor": "middle", fill: "#475569", "font-size": 10 });
        lt.textContent = d.name.slice(0, 12);
        svg.appendChild(lt);
      });
      svg.appendChild(svgEl("polygon", { points: dataPts.join(" "), fill: pal[0], "fill-opacity": 0.25, stroke: pal[0], "stroke-width": 2 }));
      box.appendChild(svg);
      return;
    }

    if (chart.type === "radialbar") {
      var rbSeries = series.slice(0, 6);
      var rbMax = Math.max.apply(null, rbSeries.map(function (d) { return Math.max(0.01, d.value); }));
      var svg = svgEl("svg", { viewBox: "0 0 400 250" });
      rbSeries.forEach(function (d, i) {
        var r = 92 - i * 13;
        var frac = Math.max(0.02, Math.min(1, Math.max(0, d.value) / rbMax));
        var circ = 2 * Math.PI * r;
        svg.appendChild(svgEl("circle", { cx: 200, cy: 125, r: r, fill: "none", stroke: "#F1F5F9", "stroke-width": 9 }));
        var arc = svgEl("circle", { cx: 200, cy: 125, r: r, fill: "none", stroke: pal[i % pal.length], "stroke-width": 9, "stroke-dasharray": (circ * frac) + " " + circ, transform: "rotate(-90 200 125)", "stroke-linecap": "round" });
        arc.style.cursor = "pointer";
        arc.addEventListener("mousemove", function (e) { showTip(e, d.name + "\n" + fmtMetric(d.value, chart.y)); });
        arc.addEventListener("mouseleave", hideTip);
        arc.addEventListener("click", function () { toggleCrossFilter(activeX, d.name, chart.id); });
        svg.appendChild(arc);
      });
      box.appendChild(svg);
      return;
    }

    // Cartesian Charts: bar, composed, line, linestepped, kagitrend, area, areaspline
    var W = 560, H = 250, PL = 58, PR = 18, PT = 20, PB = series.length > 6 ? 50 : 34;
    var vals = series.map(function (d) { return d.value; });
    var minV = Math.min(0, Math.min.apply(null, vals));
    var maxV = Math.max(0, Math.max.apply(null, vals));
    if (minV === maxV) maxV = minV + 1;
    var yScale = function (v) { return PT + (1 - (v - minV) / (maxV - minV)) * (H - PT - PB); };
    var yZero = yScale(0);
    var plotW = W - PL - PR;
    var svg = svgEl("svg", { viewBox: "0 0 " + W + " " + H });

    // Grid & Y ticks
    for (var t = 0; t <= 4; t++) {
      var tv = minV + (t / 4) * (maxV - minV);
      var ty = yScale(tv);
      if (chart.showGrid) svg.appendChild(svgEl("line", { x1: PL, y1: ty, x2: W - PR, y2: ty, stroke: "#E2E8F0", "stroke-dasharray": "3 3" }));
      var yt = svgEl("text", { x: PL - 7, y: ty + 4, "text-anchor": "end", fill: "#64748B", "font-size": 10 });
      yt.textContent = fmtAxis(tv);
      svg.appendChild(yt);
    }
    svg.appendChild(svgEl("line", { x1: PL, y1: yZero, x2: W - PR, y2: yZero, stroke: "#94A3B8" }));

    if (chart.type === "bar" || chart.type === "composed") {
      var step = plotW / series.length;
      var bw = Math.max(8, Math.min(48, step * 0.64));
      var linePts = [];
      series.forEach(function (d, idx) {
        var bx = PL + idx * step + (step - bw) / 2;
        var yVal = yScale(d.value);
        var by = Math.min(yVal, yZero);
        var bh = Math.max(2, Math.abs(yZero - yVal));
        var dimmed = isCrossSrc && state.crossFilter.value !== d.name;
        var rect = svgEl("rect", { x: bx, y: by, width: bw, height: bh, rx: 4, fill: pal[idx % pal.length], opacity: dimmed ? 0.28 : 1 });
        rect.style.cursor = "pointer";
        rect.addEventListener("mousemove", function (e) {
          showTip(e, d.name + "\n" + humanize(chart.y) + ": " + fmtMetric(d.value, chart.y) + "\nRows: " + d.count + "\nClick to cross-filter");
        });
        rect.addEventListener("mouseleave", hideTip);
        rect.addEventListener("click", function () { toggleCrossFilter(activeX, d.name, chart.id); });
        svg.appendChild(rect);
        linePts.push((bx + bw / 2) + "," + yVal);
        if (chart.showLabels && series.length <= 10) {
          var lb = svgEl("text", { x: bx + bw / 2, y: by - 4, "text-anchor": "middle", fill: "#475569", "font-size": 9, "font-weight": 600 });
          lb.textContent = fmtNum(d.value, 1);
          svg.appendChild(lb);
        }
        var xl = svgEl("text", { x: bx + bw / 2, y: H - PB + 14, "text-anchor": series.length > 6 ? "end" : "middle", fill: "#64748B", "font-size": 9.5, transform: series.length > 6 ? "rotate(-28 " + (bx + bw / 2) + " " + (H - PB + 14) + ")" : null });
        xl.textContent = d.name.length > 14 ? d.name.slice(0, 12) + "…" : d.name;
        svg.appendChild(xl);
      });
      if (chart.type === "composed" && linePts.length >= 2) {
        svg.appendChild(svgEl("polyline", { points: linePts.join(" "), fill: "none", stroke: "#0F172A", "stroke-width": 2, "stroke-dasharray": "4 2" }));
      }
      box.appendChild(svg);
      return;
    }

    // Line / Area / Stepped / Kagi
    var coords = series.map(function (d, idx) {
      var x = series.length === 1 ? PL + plotW / 2 : PL + (idx / (series.length - 1)) * plotW;
      return { x: x, y: yScale(d.value), d: d };
    });
    var pathD = "";
    coords.forEach(function (c, i) {
      if (i === 0) pathD += "M " + c.x + " " + c.y;
      else if (chart.type === "linestepped" || chart.type === "kagitrend") {
        pathD += " L " + c.x + " " + coords[i - 1].y + " L " + c.x + " " + c.y;
      } else {
        pathD += " L " + c.x + " " + c.y;
      }
    });
    if (chart.type === "area" || chart.type === "areaspline") {
      var areaD = pathD + " L " + coords[coords.length - 1].x + " " + yZero + " L " + coords[0].x + " " + yZero + " Z";
      svg.appendChild(svgEl("path", { d: areaD, fill: pal[0], "fill-opacity": 0.16 }));
    }
    svg.appendChild(svgEl("path", { d: pathD, fill: "none", stroke: pal[0], "stroke-width": 2.4, "stroke-linejoin": "round" }));

    // Pixel-gap aware X-axis labels (prevents overlap between final two date labels)
    var minGapPx = 74;
    var lastLabelX = -9999;
    var finalX = coords.length > 0 ? coords[coords.length - 1].x : 0;
    coords.forEach(function (c, i) {
      var dot = svgEl("circle", { cx: c.x, cy: c.y, r: 3.4, fill: pal[0], stroke: "#fff", "stroke-width": 1 });
      dot.style.cursor = "pointer";
      dot.addEventListener("mousemove", function (e) {
        showTip(e, c.d.name + "\n" + humanize(chart.y) + ": " + fmtMetric(c.d.value, chart.y) + "\nRows: " + c.d.count + "\nClick to cross-filter");
      });
      dot.addEventListener("mouseleave", hideTip);
      dot.addEventListener("click", function () { toggleCrossFilter(activeX, c.d.name, chart.id); });
      svg.appendChild(dot);
      var isFirst = i === 0;
      var isLast = i === coords.length - 1;
      var farFromPrev = (c.x - lastLabelX) >= minGapPx;
      var farFromLast = isLast || (finalX - c.x) >= minGapPx;
      if (isFirst || (isLast && farFromPrev) || (farFromPrev && farFromLast)) {
        var anchor = isFirst ? "start" : (isLast ? "end" : "middle");
        var xt = svgEl("text", { x: c.x, y: H - PB + 15, "text-anchor": anchor, fill: "#64748B", "font-size": 9.5 });
        xt.textContent = c.d.name.length > 12 ? c.d.name.slice(0, 10) + "…" : c.d.name;
        svg.appendChild(xt);
        lastLabelX = c.x;
      }
    });
    box.appendChild(svg);
  }

  function renderForecastCard(parent, isFiltered) {
    var fc = PAYLOAD.forecast;
    if (!fc) return;
    var card = el("div", { class: "card" });
    var head = el("div", { class: "card-head" });
    var tw = el("div");
    tw.appendChild(el("h3", { class: "card-title" }, "Time-Series Forecast: " + humanize(fc.target_column || "")));
    tw.appendChild(el("div", { class: "card-meta" }, (fc.model_name || "Model") + " vs " + (fc.baseline_name || "Naive baseline")));
    head.appendChild(tw);
    head.appendChild(el("span", { class: "badge badge-amber" }, isFiltered ? "Snapshot — Original Dataset Scope" : "Original Snapshot"));
    card.appendChild(head);

    var hist = fc.historical || [];
    var fut = fc.forecast || [];
    var all = hist.map(function (h) { return { d: String(h.date).slice(0, 10), a: Number(h.actual), p: null }; })
      .concat(fut.map(function (f) { return { d: String(f.date).slice(0, 10), a: null, p: Number(f.predicted) }; }));
    if (all.length >= 2) {
      var vals = [];
      all.forEach(function (x) { if (x.a !== null) vals.push(x.a); if (x.p !== null) vals.push(x.p); });
      var minV = Math.min.apply(null, vals), maxV = Math.max.apply(null, vals);
      if (minV === maxV) maxV = minV + 1;
      var W = 560, H = 220, PL = 54, PR = 14, PT = 14, PB = 28;
      var sx = function (i) { return PL + (i / (all.length - 1)) * (W - PL - PR); };
      var sy = function (v) { return PT + (1 - (v - minV) / (maxV - minV)) * (H - PT - PB); };
      var svg = svgEl("svg", { viewBox: "0 0 " + W + " " + H });
      var hD = "", fD = "";
      all.forEach(function (pt, i) {
        if (pt.a !== null) hD += (hD ? " L " : "M ") + sx(i) + " " + sy(pt.a);
        if (pt.p !== null) fD += (fD ? " L " : "M ") + sx(i) + " " + sy(pt.p);
      });
      if (hD) svg.appendChild(svgEl("path", { d: hD, fill: "none", stroke: "#059669", "stroke-width": 2 }));
      if (fD) svg.appendChild(svgEl("path", { d: fD, fill: "none", stroke: "#2563EB", "stroke-width": 2, "stroke-dasharray": "5 3" }));
      var box = el("div", { class: "chart-box" });
      box.appendChild(svg);
      card.appendChild(box);
    }
    if (fc.evaluation && fc.evaluation.model_metrics) {
      var m = fc.evaluation.model_metrics;
      var kv = el("div", { class: "kv-list" });
      kv.appendChild(el("span", { class: "kv" }, "MAE: " + fmtNum(m.mae)));
      kv.appendChild(el("span", { class: "kv" }, "RMSE: " + fmtNum(m.rmse)));
      if (m.mape !== null && m.mape !== undefined) kv.appendChild(el("span", { class: "kv" }, "MAPE: " + fmtNum(m.mape) + "%"));
      card.appendChild(kv);
    }
    parent.appendChild(card);
  }

  function renderClusterCard(parent, isFiltered) {
    var cl = PAYLOAD.clustering;
    if (!cl) return;
    var card = el("div", { class: "card" });
    var head = el("div", { class: "card-head" });
    var tw = el("div");
    tw.appendChild(el("h3", { class: "card-title" }, "K-Means Clustering (" + (cl.algorithm || "PCA 2D") + ")"));
    tw.appendChild(el("div", { class: "card-meta" }, "Features: " + (cl.feature_columns || []).join(", ") + " · Silhouette: " + (cl.silhouette_score !== null && cl.silhouette_score !== undefined ? fmtNum(cl.silhouette_score, 3) : "N/A")));
    head.appendChild(tw);
    head.appendChild(el("span", { class: "badge badge-amber" }, isFiltered ? "Snapshot — Original Dataset Scope" : "Original Snapshot"));
    card.appendChild(head);

    var sums = cl.cluster_summaries || [];
    var twrap = el("div", { class: "table-wrap" });
    var tbl = el("table");
    var thead = el("thead"); var hr = el("tr");
    ["Cluster", "Rows", "Share %"].forEach(function (h) { hr.appendChild(el("th", null, h)); });
    thead.appendChild(hr); tbl.appendChild(thead);
    var tb = el("tbody");
    sums.forEach(function (cs) {
      var tr = el("tr");
      tr.appendChild(el("td", null, cs.label + (cs.size === 1 ? " (Singleton / Outlier?)" : "")));
      tr.appendChild(el("td", { class: "num" }, fmtNum(cs.size, 0)));
      tr.appendChild(el("td", { class: "num" }, fmtNum(cs.percentage, 1) + "%"));
      tb.appendChild(tr);
    });
    tbl.appendChild(tb); twrap.appendChild(tbl); card.appendChild(twrap);
    parent.appendChild(card);
  }

  function renderAll() {
    var root = document.getElementById("app");
    root.textContent = "";
    var isFiltered = hasActiveFilters();
    var filteredRows = getFilteredRows(null);

    // 1. Header
    var topbar = el("header", { class: "topbar" });
    var br = el("div", { class: "brand-row" });
    br.appendChild(el("div", { class: "logo-box" }, "D"));
    var tw = el("div", { class: "title-wrap" });
    var bt = el("h1", { class: "brand-title" });
    bt.appendChild(document.createTextNode("Datalyze "));
    bt.appendChild(el("span", null, "AI"));
    tw.appendChild(bt);
    tw.appendChild(el("p", { class: "dataset-sub" }, PAYLOAD.meta.dataset_name));
    br.appendChild(tw);
    topbar.appendChild(br);

    var badges = el("div", { class: "meta-badges" });
    badges.appendChild(el("span", { class: "badge badge-emerald" }, PAYLOAD.meta.version));
    badges.appendChild(el("span", { class: "badge" }, fmtNum(PAYLOAD.meta.total_rows, 0) + " rows × " + PAYLOAD.meta.total_columns + " cols"));
    if (PAYLOAD.meta.quality_score !== null && PAYLOAD.meta.quality_score !== undefined) {
      badges.appendChild(el("span", { class: "badge badge-teal" }, "Quality " + PAYLOAD.meta.quality_score + "/100"));
    }
    badges.appendChild(el("span", { class: "badge" }, "Exported " + PAYLOAD.meta.exported_at));
    badges.appendChild(el("span", { class: "badge badge-emerald" }, "Offline Standalone"));
    topbar.appendChild(badges);
    root.appendChild(topbar);

    // Scope / Security Notice
    var notice = el("div", { class: "notice" });
    notice.appendChild(el("span", null, "⚠ " + PAYLOAD.meta.scope_notice));
    notice.appendChild(el("span", null, "Click any bar, slice, or category cell to cross-filter all visuals."));
    root.appendChild(notice);

    // 2. Global Slicer Toolbar
    var slicers = el("section", { class: "slicers", "aria-label": "Global filters and slicers" });
    var srow = el("div", { class: "slicer-row" });
    var metaKeys = Object.keys(FILTER_META);
    var shownDates = 0, shownCats = 0, shownNums = 0;

    metaKeys.forEach(function (col) {
      var meta = FILTER_META[col];
      if (meta.type === "datetime" && shownDates < 2) {
        shownDates++;
        var dr = state.dateFilters[col] || { min: "", max: "" };
        var g = el("div", { class: "slicer-group" });
        g.appendChild(el("span", { class: "slicer-label" }, humanize(col) + " Range"));
        var pair = el("div", { class: "range-pair" });
        var i1 = el("input", { class: "ctrl", type: "date", value: dr.min, "aria-label": col + " start date" });
        var i2 = el("input", { class: "ctrl", type: "date", value: dr.max, "aria-label": col + " end date" });
        i1.addEventListener("change", function () { state.dateFilters[col] = { min: i1.value, max: i2.value }; state.page = 1; renderAll(); });
        i2.addEventListener("change", function () { state.dateFilters[col] = { min: i1.value, max: i2.value }; state.page = 1; renderAll(); });
        pair.appendChild(i1); pair.appendChild(el("span", null, "–")); pair.appendChild(i2);
        g.appendChild(pair); srow.appendChild(g);
      } else if (meta.type === "categorical" && shownCats < 4) {
        shownCats++;
        var selSet = state.catFilters[col] || new Set();
        var cg = el("div", { class: "slicer-group" });
        cg.appendChild(el("span", { class: "slicer-label" }, humanize(col)));
        var btn = el("button", { class: "ctrl multi-btn", type: "button" });
        var labelTxt = selSet.size === 0 ? "All (" + meta.values.length + ")" : (selSet.size === 1 ? Array.from(selSet)[0] : selSet.size + " selected");
        btn.appendChild(el("span", null, labelTxt));
        btn.appendChild(el("span", null, "▾"));
        var pop = el("div", { class: "multi-pop" });
        var searchIn = el("input", { class: "ctrl", type: "text", placeholder: "Search..." });
        var list = el("div", { class: "multi-list" });
        function fillList(term) {
          list.textContent = "";
          meta.values.filter(function (v) { return !term || v.toLowerCase().indexOf(term) >= 0; }).forEach(function (v) {
            var lbl = el("label", { class: "multi-item" });
            var cb = el("input", { type: "checkbox" });
            cb.checked = selSet.has(v);
            cb.addEventListener("change", function () {
              if (!state.catFilters[col]) state.catFilters[col] = new Set();
              if (cb.checked) state.catFilters[col].add(v); else state.catFilters[col].delete(v);
              state.page = 1;
              renderAll();
            });
            lbl.appendChild(cb);
            lbl.appendChild(document.createTextNode(v));
            list.appendChild(lbl);
          });
        }
        fillList("");
        searchIn.addEventListener("input", function () { fillList(searchIn.value.trim().toLowerCase()); });
        var acts = el("div", { class: "multi-actions" });
        acts.appendChild(el("button", { class: "btn btn-sm", type: "button", onclick: function () { state.catFilters[col] = new Set(meta.values); state.page = 1; renderAll(); } }, "All"));
        acts.appendChild(el("button", { class: "btn btn-sm", type: "button", onclick: function () { delete state.catFilters[col]; state.page = 1; renderAll(); } }, "Clear"));
        pop.appendChild(searchIn); pop.appendChild(list); pop.appendChild(acts);
        btn.addEventListener("click", function (e) {
          e.stopPropagation();
          var wasOpen = pop.classList.contains("open");
          document.querySelectorAll(".multi-pop.open").forEach(function (p) { p.classList.remove("open"); });
          if (!wasOpen) pop.classList.add("open");
        });
        pop.addEventListener("click", function (e) { e.stopPropagation(); });
        cg.appendChild(btn); cg.appendChild(pop); srow.appendChild(cg);
      } else if (meta.type === "numeric" && shownNums < 3) {
        shownNums++;
        var nr = state.numFilters[col] || { min: "", max: "" };
        var ng = el("div", { class: "slicer-group" });
        ng.appendChild(el("span", { class: "slicer-label" }, humanize(col)));
        var npair = el("div", { class: "range-pair" });
        var ni1 = el("input", { class: "ctrl", type: "number", step: "any", placeholder: "Min (" + fmtNum(meta.min, 1) + ")", value: nr.min, "aria-label": col + " minimum" });
        var ni2 = el("input", { class: "ctrl", type: "number", step: "any", placeholder: "Max (" + fmtNum(meta.max, 1) + ")", value: nr.max, "aria-label": col + " maximum" });
        ni1.addEventListener("change", function () { state.numFilters[col] = { min: ni1.value, max: ni2.value }; state.page = 1; renderAll(); });
        ni2.addEventListener("change", function () { state.numFilters[col] = { min: ni1.value, max: ni2.value }; state.page = 1; renderAll(); });
        npair.appendChild(ni1); npair.appendChild(el("span", null, "–")); npair.appendChild(ni2);
        ng.appendChild(npair); srow.appendChild(ng);
      }
    });
    if (metaKeys.length === 0) {
      srow.appendChild(el("span", { class: "row-stat" }, "No slicer-eligible columns detected in this dataset."));
    }
    slicers.appendChild(srow);

    // Active Filter Chips
    var cbar = el("div", { class: "chip-bar" });
    var chips = el("div", { class: "chips" });
    if (state.crossFilter) {
      var cc = el("span", { class: "chip" }, "Cross-Filter: " + humanize(state.crossFilter.col) + " = " + state.crossFilter.value + " ");
      cc.appendChild(el("button", { type: "button", "aria-label": "Clear cross-filter", onclick: function () { state.crossFilter = null; state.page = 1; renderAll(); } }, "×"));
      chips.appendChild(cc);
    }
    Object.keys(state.catFilters).forEach(function (c) {
      if (state.catFilters[c].size > 0) {
        var ch = el("span", { class: "chip" }, humanize(c) + ": " + Array.from(state.catFilters[c]).slice(0, 2).join(", ") + (state.catFilters[c].size > 2 ? " +" + (state.catFilters[c].size - 2) : "") + " ");
        ch.appendChild(el("button", { type: "button", onclick: function () { delete state.catFilters[c]; state.page = 1; renderAll(); } }, "×"));
        chips.appendChild(ch);
      }
    });
    Object.keys(state.numFilters).forEach(function (c) {
      var r = state.numFilters[c];
      if (r.min !== "" || r.max !== "") {
        var nch = el("span", { class: "chip" }, humanize(c) + ": " + (r.min || "…") + " – " + (r.max || "…") + " ");
        nch.appendChild(el("button", { type: "button", onclick: function () { delete state.numFilters[c]; state.page = 1; renderAll(); } }, "×"));
        chips.appendChild(nch);
      }
    });
    Object.keys(state.dateFilters).forEach(function (c) {
      var r = state.dateFilters[c];
      if (r.min !== "" || r.max !== "") {
        var dch = el("span", { class: "chip" }, humanize(c) + ": " + (r.min || "…") + " to " + (r.max || "…") + " ");
        dch.appendChild(el("button", { type: "button", onclick: function () { delete state.dateFilters[c]; state.page = 1; renderAll(); } }, "×"));
        chips.appendChild(dch);
      }
    });
    if (!isFiltered) chips.appendChild(el("span", { class: "row-stat" }, "No active filters — displaying complete dataset."));
    cbar.appendChild(chips);
    var rightSide = el("div", { style: "display:flex;align-items:center;gap:8px;" });
    var pct = PAYLOAD.meta.total_rows > 0 ? ((filteredRows.length / PAYLOAD.meta.total_rows) * 100).toFixed(1) : "0.0";
    rightSide.appendChild(el("span", { class: "row-stat" }, "Showing " + fmtNum(filteredRows.length, 0) + " of " + fmtNum(PAYLOAD.meta.total_rows, 0) + " rows (" + pct + "%)"));
    if (isFiltered) {
      rightSide.appendChild(el("button", { class: "btn btn-sm", type: "button", onclick: resetAllFilters }, "Reset All Filters"));
    }
    cbar.appendChild(rightSide);
    slicers.appendChild(cbar);
    root.appendChild(slicers);

    // 3. Dynamic KPI Cards
    var kgrid = el("section", { class: "kpi-grid", "aria-label": "Dynamic KPI metrics" });
    var rk = el("div", { class: "kpi" });
    rk.appendChild(el("div", { class: "kpi-label" }, "Matching Records"));
    rk.appendChild(el("div", { class: "kpi-val" }, fmtNum(filteredRows.length, 0)));
    rk.appendChild(el("div", { class: "kpi-sub" }, pct + "% of " + fmtNum(PAYLOAD.meta.total_rows, 0) + " total rows"));
    kgrid.appendChild(rk);

    NUM_COLS.slice(0, 4).forEach(function (col) {
      var ci = COL_IDX[col];
      var vals = [];
      for (var i = 0; i < filteredRows.length; i++) {
        var v = filteredRows[i][ci];
        if (v !== null && v !== undefined && v !== "" && !isNaN(Number(v))) vals.push(Number(v));
      }
      var kc = el("div", { class: "kpi" });
      kc.appendChild(el("div", { class: "kpi-label" }, "Total " + humanize(col)));
      if (vals.length === 0) {
        kc.appendChild(el("div", { class: "kpi-val" }, "N/A"));
        kc.appendChild(el("div", { class: "kpi-sub" }, "No numeric values"));
      } else {
        var sum = vals.reduce(function (a, b) { return a + b; }, 0);
        var avg = sum / vals.length;
        var min = Math.min.apply(null, vals);
        var max = Math.max.apply(null, vals);
        kc.appendChild(el("div", { class: "kpi-val" }, fmtMetric(sum, col)));
        kc.appendChild(el("div", { class: "kpi-sub" }, "Avg " + fmtMetric(avg, col) + " · Range " + fmtNum(min, 1) + "–" + fmtNum(max, 1)));
      }
      kgrid.appendChild(kc);
    });
    root.appendChild(kgrid);

    // 4. Interactive Chart Grid
    var cgrid = el("section", { class: "chart-grid", "aria-label": "Interactive charts" });
    var charts = PAYLOAD.charts || [];
    if (charts.length === 0) {
      var ec = el("div", { class: "card", style: "grid-column:1/-1;" });
      ec.appendChild(el("div", { class: "empty" }, "No compatible visualizations could be generated for this dataset schema."));
      cgrid.appendChild(ec);
    } else {
      charts.forEach(function (chart, idx) {
        var isLastOdd = (charts.length % 2 === 1) && (idx === charts.length - 1);
        var card = el("div", { class: "card" + (isLastOdd ? " span-full" : "") });
        var head = el("div", { class: "card-head" });
        var twrap = el("div");
        var dstack = state.drill[chart.id] || [];
        var isDrilled = dstack.length > 0 && Boolean(state.drillTarget[chart.id]);
        var activeX = isDrilled ? state.drillTarget[chart.id] : chart.x;
        var dynamicTitle = getDynamicChartTitle(chart, activeX, isDrilled);
        twrap.appendChild(el("h3", { class: "card-title" }, dynamicTitle));
        var subText = chart.type === "scatter"
          ? (humanize(chart.x) + " vs " + humanize(chart.y))
          : ((chart.agg === "mean" ? "Avg " : chart.agg === "count" ? "Count of rows" : "Sum ") + (chart.agg === "count" ? "" : humanize(chart.y)) + " by " + humanize(activeX));
        if (isDrilled) {
          subText += " · Drilled from " + dstack.map(function (s) { return humanize(s.col) + " = " + s.value; }).join(" ▸ ");
        }
        twrap.appendChild(el("div", { class: "card-meta" }, subText));
        head.appendChild(twrap);

        // Status badges distinguishing cross-highlighted context vs fully filtered values
        var ctrls = el("div", { class: "card-controls" });
        if (chart.source === "custom") ctrls.appendChild(el("span", { class: "badge badge-emerald" }, "Saved Widget"));
        var isCrossSrcCard = state.crossFilter && state.crossFilter.col === activeX && chart.type !== "scatter";
        if (isCrossSrcCard) {
          ctrls.appendChild(el("span", { class: "badge badge-teal" }, "Cross-Highlighted"));
        } else if (isFiltered && chart.type !== "unsupported") {
          ctrls.appendChild(el("span", { class: "badge badge-emerald" }, "Filtered"));
        }
        var drillChoices = CAT_COLS.filter(function (c) { return c !== chart.x; });
        if (chart.type !== "scatter" && chart.type !== "card" && chart.type !== "unsupported" && drillChoices.length > 0) {
          var sel = el("select", { class: "ctrl", style: "padding:2px 6px;font-size:11px;min-height:24px;", "aria-label": "Drill-down target for " + dynamicTitle });
          sel.appendChild(el("option", { value: "" }, "No drill-down"));
          drillChoices.forEach(function (dc) {
            var opt = el("option", { value: dc }, "Drill → " + humanize(dc));
            if (state.drillTarget[chart.id] === dc) opt.selected = true;
            sel.appendChild(opt);
          });
          sel.addEventListener("change", function () {
            state.drillTarget[chart.id] = sel.value;
            if (!sel.value) delete state.drill[chart.id];
            else if (state.crossFilter && state.crossFilter.col === chart.x) {
              state.drill[chart.id] = [{ col: chart.x, value: state.crossFilter.value }];
              state.crossFilter = null;
            }
            renderAll();
          });
          ctrls.appendChild(sel);
        }
        head.appendChild(ctrls);
        card.appendChild(head);

        if (dstack.length > 0) {
          var dbar = el("div", { class: "drill-bar" });
          dbar.appendChild(el("span", { class: "crumb", onclick: function () { delete state.drill[chart.id]; renderAll(); } }, "All"));
          dstack.forEach(function (s) {
            dbar.appendChild(el("span", null, "▸"));
            dbar.appendChild(el("span", null, humanize(s.col) + " = " + s.value));
          });
          card.appendChild(dbar);
        }

        var isRadial = ["pie", "donut", "radar", "radialbar"].indexOf(chart.type) >= 0;
        var box = el("div", { class: "chart-box" + (isRadial ? " radial-box" : "") });
        var leg = el("div", { class: "legend" });
        renderChartSVG(chart, box, leg);
        card.appendChild(box);
        if (leg.childNodes.length > 0) card.appendChild(leg);
        cgrid.appendChild(card);
      });
    }
    root.appendChild(cgrid);

    // 5. Dynamic Correlation Matrix & Data Quality / Insights
    var analyticsRow = el("section", { class: "two-col" });

    // Correlation Heatmap (recomputed live from filtered rows!)
    if (NUM_COLS.length >= 2) {
      var corr = computeCorrMatrix(filteredRows, NUM_COLS);
      var cc = el("div", { class: "card" });
      var ch = el("div", { class: "card-head" });
      var ct = el("div");
      ct.appendChild(el("h3", { class: "card-title" }, "Correlation Matrix (Pearson r)"));
      ct.appendChild(el("div", { class: "card-meta" }, "Recomputed dynamically on active filtered rows · Association ≠ Causation"));
      ch.appendChild(ct);
      ch.appendChild(el("span", { class: "badge badge-emerald" }, "Live Filtered"));
      cc.appendChild(ch);

      var tw2 = el("div", { class: "table-wrap" });
      var mt = el("table");
      var mth = el("thead"), mhr = el("tr");
      mhr.appendChild(el("th", null, "Column"));
      corr.columns.forEach(function (c) { mhr.appendChild(el("th", { style: "text-align:center;" }, humanize(c))); });
      mth.appendChild(mhr); mt.appendChild(mth);
      var mtb = el("tbody");
      corr.columns.forEach(function (rc, ri) {
        var tr = el("tr");
        tr.appendChild(el("td", { style: "font-weight:700;background:#F8FAFC;white-space:nowrap;" }, humanize(rc)));
        corr.matrix[ri].forEach(function (v) {
          var bg = "#fff", fg = "#475569";
          if (v !== null) {
            var a = Math.abs(v);
            if (v > 0) { bg = a >= 0.7 ? "#A7F3D0" : a >= 0.4 ? "#D1FAE5" : "#F8FAFC"; fg = a >= 0.4 ? "#065F46" : "#475569"; }
            else { bg = a >= 0.7 ? "#FECACA" : a >= 0.4 ? "#FEE2E2" : "#F8FAFC"; fg = a >= 0.4 ? "#991B1B" : "#475569"; }
          }
          tr.appendChild(el("td", { class: "corr-cell", style: "background:" + bg + ";color:" + fg + ";" }, v === null ? "N/A" : v.toFixed(3)));
        });
        mtb.appendChild(tr);
      });
      mt.appendChild(mtb); tw2.appendChild(mt); cc.appendChild(tw2);
      analyticsRow.appendChild(cc);
    }

    // Data Quality Scorecard (Snapshot)
    var qCard = el("div", { class: "card" });
    var qh = el("div", { class: "card-head" });
    var qt = el("div");
    qt.appendChild(el("h3", { class: "card-title" }, "Data Quality Overview"));
    qt.appendChild(el("div", { class: "card-meta" }, "Score reflects completeness, uniqueness, and type consistency only."));
    qh.appendChild(qt);
    qh.appendChild(el("span", { class: "badge badge-amber" }, isFiltered ? "Snapshot — Original Dataset Scope" : "Dataset Snapshot"));
    qCard.appendChild(qh);
    var qsum = (PAYLOAD.quality && PAYLOAD.quality.summary) || {};
    var qbd = (PAYLOAD.quality && PAYLOAD.quality.breakdown) || {};
    var qkv = el("div", { class: "kv-list" });
    qkv.appendChild(el("span", { class: "kv" }, "Score: " + (PAYLOAD.quality.score !== null && PAYLOAD.quality.score !== undefined ? PAYLOAD.quality.score + "/100" : "N/A")));
    qkv.appendChild(el("span", { class: "kv" }, "Missing Cells: " + fmtNum(qsum.missing_cells || 0, 0)));
    qkv.appendChild(el("span", { class: "kv" }, "Duplicate Rows: " + fmtNum(qsum.duplicate_rows || 0, 0)));
    qkv.appendChild(el("span", { class: "kv" }, "Type Mismatches: " + fmtNum(qsum.mismatch_cells || 0, 0)));
    if (qbd.completeness_score !== undefined) qkv.appendChild(el("span", { class: "kv" }, "Completeness: " + qbd.completeness_score));
    if (qbd.uniqueness_score !== undefined) qkv.appendChild(el("span", { class: "kv" }, "Uniqueness: " + qbd.uniqueness_score));
    if (qbd.consistency_score !== undefined) qkv.appendChild(el("span", { class: "kv" }, "Consistency: " + qbd.consistency_score));
    qCard.appendChild(qkv);
    var anoms = (PAYLOAD.quality && PAYLOAD.quality.anomalies) || [];
    if (anoms.length > 0) {
      var ul = el("ul", { class: "bullet-list" });
      anoms.slice(0, 8).forEach(function (a) { ul.appendChild(el("li", null, (a.message || String(a)))); });
      qCard.appendChild(ul);
    } else {
      qCard.appendChild(el("p", { class: "card-meta" }, "No missing values, duplicates, or type mismatches flagged."));
    }
    analyticsRow.appendChild(qCard);
    root.appendChild(analyticsRow);

    // Optional Forecast & Clustering Snapshots
    if (PAYLOAD.forecast || PAYLOAD.clustering) {
      var mlRow = el("section", { class: "two-col" });
      renderForecastCard(mlRow, isFiltered);
      renderClusterCard(mlRow, isFiltered);
      root.appendChild(mlRow);
    }

    // Insights Panel (AI / Deterministic Snapshot)
    if (PAYLOAD.insights && PAYLOAD.insights.summary) {
      var ic = el("section", { class: "card" });
      var ih = el("div", { class: "card-head" });
      var it = el("div");
      it.appendChild(el("h3", { class: "card-title" }, "Dataset Insight Summary"));
      it.appendChild(el("div", { class: "card-meta" }, PAYLOAD.insights.source === "ai" ? "AI-Assisted narrative grounded in verified metrics" : "Deterministic statistical summary"));
      ih.appendChild(it);
      ih.appendChild(el("span", { class: "badge badge-amber" }, isFiltered ? "Snapshot — Original Dataset Scope" : (PAYLOAD.insights.source === "ai" ? "AI Snapshot" : "Deterministic Snapshot")));
      ic.appendChild(ih);
      ic.appendChild(el("div", { class: "prose" }, PAYLOAD.insights.summary));
      var st = PAYLOAD.insights.structured;
      if (st && st.unusual_values && st.unusual_values.length > 0) {
        var uul = el("ul", { class: "bullet-list" });
        st.unusual_values.forEach(function (u) { uul.appendChild(el("li", null, u)); });
        ic.appendChild(uul);
      }
      root.appendChild(ic);
    }

    // 6. Searchable, Sortable, Paginated Data Table
    var tCard = el("section", { class: "card" });
    var th = el("div", { class: "tbl-toolbar" });
    var ttitle = el("div");
    ttitle.appendChild(el("h3", { class: "card-title" }, "Data Explorer Table"));
    var tRows = getTableRows();
    ttitle.appendChild(el("div", { class: "card-meta" }, fmtNum(tRows.length, 0) + " matching row(s) · Click column headers to sort · Click category cells to cross-filter"));
    th.appendChild(ttitle);

    var tacts = el("div", { style: "display:flex;flex-wrap:wrap;gap:6px;align-items:center;" });
    var sIn = el("input", { class: "ctrl", type: "text", placeholder: "Search all columns...", value: state.search, style: "min-width:190px;", "aria-label": "Search table" });
    sIn.addEventListener("input", function () { state.search = sIn.value; state.page = 1; renderTableOnly(tCard); });
    var psSel = el("select", { class: "ctrl", "aria-label": "Rows per page" });
    [10, 25, 50, 100].forEach(function (sz) {
      var o = el("option", { value: sz }, sz + " / page");
      if (state.pageSize === sz) o.selected = true;
      psSel.appendChild(o);
    });
    psSel.addEventListener("change", function () { state.pageSize = Number(psSel.value); state.page = 1; renderTableOnly(tCard); });
    tacts.appendChild(sIn);
    tacts.appendChild(psSel);
    tacts.appendChild(el("button", { class: "btn btn-primary", type: "button", onclick: exportFilteredCsv }, "Export Filtered CSV"));
    th.appendChild(tacts);
    tCard.appendChild(th);

    var bodyContainer = el("div", { id: "tbl-dynamic", style: "display:flex;flex-direction:column;gap:8px;" });
    tCard.appendChild(bodyContainer);
    root.appendChild(tCard);
    renderTableOnly(tCard);

    // 7. Compact Footer
    var foot = el("footer", { class: "footer" });
    foot.appendChild(el("span", null, "Generated by Datalyze AI · Self-contained offline BI export (zero external requests)"));
    foot.appendChild(el("span", null, PAYLOAD.meta.dataset_name + " · " + PAYLOAD.meta.exported_at));
    root.appendChild(foot);
  }

  function renderTableOnly(tCard) {
    var host = tCard.querySelector("#tbl-dynamic");
    if (!host) return;
    host.textContent = "";
    var rows = getTableRows();
    var totalPages = Math.max(1, Math.ceil(rows.length / state.pageSize));
    if (state.page > totalPages) state.page = totalPages;
    var start = (state.page - 1) * state.pageSize;
    var slice = rows.slice(start, start + state.pageSize);

    var wrap = el("div", { class: "table-wrap" });
    var tbl = el("table");
    var thead = el("thead"), hr = el("tr");
    COLS.forEach(function (c, i) {
      var arrow = state.sortCol === i ? (state.sortDir === 1 ? " ▲" : " ▼") : "";
      var th = el("th", {
        class: "sortable",
        onclick: function () {
          if (state.sortCol === i) state.sortDir *= -1;
          else { state.sortCol = i; state.sortDir = 1; }
          renderTableOnly(tCard);
        }
      }, humanize(c) + arrow);
      hr.appendChild(th);
    });
    thead.appendChild(hr); tbl.appendChild(thead);

    var tb = el("tbody");
    if (slice.length === 0) {
      var er = el("tr");
      var ed = el("td", { colspan: Math.max(1, COLS.length), style: "text-align:center;padding:22px;color:#64748B;" }, "No rows match your current search or filters.");
      er.appendChild(ed); tb.appendChild(er);
    } else {
      slice.forEach(function (r) {
        var tr = el("tr");
        r.forEach(function (v, ci) {
          var colName = COLS[ci];
          var isNum = TYPES[colName] === "numeric";
          var isCat = CAT_COLS.indexOf(colName) >= 0 && v !== null && v !== "";
          var td = el("td", {
            class: isNum ? "num" : (isCat ? "cat-cell" : ""),
            onclick: isCat ? function () { toggleCrossFilter(colName, String(v), "table"); } : null
          }, v === null || v === undefined ? "" : (isNum ? fmtNum(v, 2) : String(v)));
          tr.appendChild(td);
        });
        tb.appendChild(tr);
      });
    }
    tbl.appendChild(tb); wrap.appendChild(tbl); host.appendChild(wrap);

    var pager = el("div", { class: "tbl-pager" });
    pager.appendChild(el("span", null, rows.length === 0 ? "0 rows" : ("Rows " + (start + 1) + "–" + Math.min(start + slice.length, rows.length) + " of " + fmtNum(rows.length, 0))));
    var btns = el("div", { class: "pager-btns" });
    var prev = el("button", { class: "btn btn-sm", type: "button", onclick: function () { if (state.page > 1) { state.page--; renderTableOnly(tCard); } } }, "← Prev");
    if (state.page <= 1) prev.disabled = true;
    var next = el("button", { class: "btn btn-sm", type: "button", onclick: function () { if (state.page < totalPages) { state.page++; renderTableOnly(tCard); } } }, "Next →");
    if (state.page >= totalPages) next.disabled = true;
    btns.appendChild(prev);
    btns.appendChild(el("span", null, "Page " + state.page + " of " + totalPages));
    btns.appendChild(next);
    pager.appendChild(btns);
    host.appendChild(pager);
  }

  document.addEventListener("click", function () {
    document.querySelectorAll(".multi-pop.open").forEach(function (p) { p.classList.remove("open"); });
  });

  renderAll();
})();
</script>
</body>
</html>
"""
