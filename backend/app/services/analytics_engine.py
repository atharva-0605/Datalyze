import math
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

SUPPORTED_AGGREGATIONS = {
    "sum",
    "mean",
    "median",
    "count",
    "distinct_count",
    "min",
    "max",
    "std",
}

NUMERIC_ONLY_AGGS = {"sum", "mean", "median", "std"}
VALID_TIME_GRANULARITIES = {"day", "week", "month", "year"}


def _clean_num(val: Any, digits: int = 4) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits)


def _classify_column(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    non_null = series.dropna()
    if len(non_null) == 0:
        return "empty"
    sample = non_null.head(200).astype(str).str.strip()
    date_like = float(
        sample.str.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}").mean()
    )
    if date_like >= 0.70:
        parsed = pd.to_datetime(non_null, errors="coerce")
        if len(non_null) > 0 and parsed.notna().sum() / len(non_null) >= 0.80:
            return "datetime"
    nunique = int(non_null.nunique())
    if nunique <= 50 and (nunique / len(non_null)) <= 0.6:
        return "categorical"
    return "text"


def apply_filters(df: pd.DataFrame, filters: Optional[List[Dict[str, Any]]]) -> pd.DataFrame:
    """Applies validated categorical, numeric-range, and date-range filters to a DataFrame."""
    if not filters:
        return df
    out = df
    for f in filters:
        col = f.get("column")
        if not col or col not in out.columns:
            raise ValueError(f"Filter column '{col}' does not exist in dataset.")
        op = str(f.get("operator", "eq")).lower()
        val = f.get("value")
        min_val = f.get("min_value")
        max_val = f.get("max_value")

        if op == "eq":
            if val is None or val == "":
                continue
            out = out[out[col].astype(str) == str(val)]
        elif op == "in":
            if not isinstance(val, list) or len(val) == 0:
                continue
            allowed = {str(v) for v in val}
            out = out[out[col].astype(str).isin(allowed)]
        elif op == "range":
            num_s = pd.to_numeric(out[col], errors="coerce")
            if num_s.notna().sum() == 0:
                raise ValueError(f"Column '{col}' is not numeric; cannot apply numeric range filter.")
            if min_val is not None:
                out = out[num_s >= float(min_val)]
                num_s = pd.to_numeric(out[col], errors="coerce")
            if max_val is not None:
                out = out[num_s <= float(max_val)]
        elif op == "date_range":
            dt_s = pd.to_datetime(out[col], errors="coerce")
            if dt_s.notna().sum() == 0:
                raise ValueError(f"Column '{col}' is not datetime; cannot apply date range filter.")
            if min_val is not None and str(min_val).strip():
                start_dt = pd.to_datetime(min_val, errors="coerce")
                if pd.isna(start_dt):
                    raise ValueError(f"Invalid start date '{min_val}' for filter on '{col}'.")
                out = out[dt_s >= start_dt]
                dt_s = pd.to_datetime(out[col], errors="coerce")
            if max_val is not None and str(max_val).strip():
                end_dt = pd.to_datetime(max_val, errors="coerce")
                if pd.isna(end_dt):
                    raise ValueError(f"Invalid end date '{max_val}' for filter on '{col}'.")
                out = out[dt_s <= end_dt]
        else:
            raise ValueError(f"Unsupported filter operator '{op}'. Use eq, in, range, or date_range.")
    return out


class AnalyticsEngineService:
    def compute_stats(
        self,
        df: pd.DataFrame,
        filters: Optional[List[Dict[str, Any]]] = None,
        group_by: Optional[str] = None,
        metric_column: Optional[str] = None,
        aggregation: str = "mean",
        time_granularity: Optional[str] = None,
        max_groups: int = 50,
    ) -> Dict[str, Any]:
        """
        Full-dataset, domain-independent statistical analytics engine.
        Never substitutes unrelated columns and never turns missing values into zero.
        """
        agg = str(aggregation or "mean").lower()
        if agg not in SUPPORTED_AGGREGATIONS:
            raise ValueError(
                f"Unsupported aggregation '{aggregation}'. Supported: {', '.join(sorted(SUPPORTED_AGGREGATIONS))}."
            )

        total_rows_unfiltered = int(len(df))
        col_types = {c: _classify_column(df[c]) for c in df.columns}
        numeric_cols = [c for c, t in col_types.items() if t == "numeric"]
        categorical_cols = [c for c, t in col_types.items() if t in ("categorical", "boolean")]
        datetime_cols = [c for c, t in col_types.items() if t == "datetime"]

        filtered = apply_filters(df, filters)
        filtered_rows = int(len(filtered))

        # Per-numeric-column KPIs (never fills missing with 0)
        kpis: Dict[str, Dict[str, Any]] = {}
        for col in numeric_cols:
            s = pd.to_numeric(filtered[col], errors="coerce").dropna()
            if len(s) == 0:
                kpis[col] = {
                    "count": 0,
                    "distinct_count": 0,
                    "sum": None,
                    "mean": None,
                    "median": None,
                    "min": None,
                    "max": None,
                    "std": None,
                }
            else:
                kpis[col] = {
                    "count": int(len(s)),
                    "distinct_count": int(s.nunique()),
                    "sum": _clean_num(s.sum()),
                    "mean": _clean_num(s.mean()),
                    "median": _clean_num(s.median()),
                    "min": _clean_num(s.min()),
                    "max": _clean_num(s.max()),
                    "std": _clean_num(s.std(ddof=1)) if len(s) > 1 else None,
                }

        # Filter option metadata (capped at 100 unique categories per column)
        filter_metadata: Dict[str, Any] = {}
        for col in categorical_cols:
            vals = sorted({str(v) for v in df[col].dropna().unique()})[:100]
            filter_metadata[col] = {"type": "categorical", "values": vals}
        for col in numeric_cols:
            s = pd.to_numeric(df[col], errors="coerce").dropna()
            if len(s) > 0:
                filter_metadata[col] = {
                    "type": "numeric",
                    "min": _clean_num(s.min()),
                    "max": _clean_num(s.max()),
                }
        for col in datetime_cols:
            dt = pd.to_datetime(df[col], errors="coerce").dropna()
            if len(dt) > 0:
                filter_metadata[col] = {
                    "type": "datetime",
                    "min": dt.min().isoformat(),
                    "max": dt.max().isoformat(),
                }

        # Schema-driven chart recommendations
        recommendations: List[Dict[str, str]] = []
        if datetime_cols and numeric_cols:
            recommendations.append({
                "chart_type": "line",
                "x_column": datetime_cols[0],
                "y_column": numeric_cols[0],
                "reason": "Time trend over datetime and numeric columns.",
            })
        if categorical_cols and numeric_cols:
            recommendations.append({
                "chart_type": "bar",
                "x_column": categorical_cols[0],
                "y_column": numeric_cols[0],
                "reason": "Category comparison across a numeric measure.",
            })
        if len(numeric_cols) >= 2:
            recommendations.append({
                "chart_type": "scatter",
                "x_column": numeric_cols[0],
                "y_column": numeric_cols[1],
                "reason": "Relationship between two numeric variables.",
            })
        if categorical_cols:
            recommendations.append({
                "chart_type": "pie",
                "x_column": categorical_cols[0],
                "y_column": categorical_cols[0],
                "reason": "Frequency distribution of a categorical column.",
            })

        # Grouped aggregation (explicit validation — never substitutes unrelated columns)
        grouped_result: Optional[Dict[str, Any]] = None
        if group_by:
            if group_by not in filtered.columns:
                raise ValueError(f"Group-by column '{group_by}' does not exist in dataset.")
            target_col = metric_column
            if agg in NUMERIC_ONLY_AGGS:
                if not target_col:
                    raise ValueError(f"Aggregation '{agg}' requires an explicit numeric metric_column.")
                if target_col not in filtered.columns:
                    raise ValueError(f"Metric column '{target_col}' does not exist in dataset.")
                num_vals = pd.to_numeric(filtered[target_col], errors="coerce")
                if filtered[target_col].notna().sum() > 0 and num_vals.notna().sum() == 0:
                    raise ValueError(
                        f"Column '{target_col}' is non-numeric and incompatible with aggregation '{agg}'."
                    )
                work = pd.DataFrame({"_grp": filtered[group_by], "_val": num_vals})
            else:
                if target_col and target_col not in filtered.columns:
                    raise ValueError(f"Metric column '{target_col}' does not exist in dataset.")
                work = pd.DataFrame({
                    "_grp": filtered[group_by],
                    "_val": filtered[target_col] if target_col else filtered[group_by],
                })

            is_time_grouped = False
            if time_granularity:
                gran = time_granularity.lower()
                if gran not in VALID_TIME_GRANULARITIES:
                    raise ValueError(f"Invalid time_granularity '{time_granularity}'. Use day, week, month, or year.")
                dt = pd.to_datetime(work["_grp"], errors="coerce")
                if dt.notna().sum() == 0:
                    raise ValueError(f"Column '{group_by}' cannot be parsed as dates for time grouping.")
                work = work.loc[dt.notna()].copy()
                dt = dt.loc[dt.notna()]
                if gran == "day":
                    work["_grp"] = dt.dt.strftime("%Y-%m-%d")
                elif gran == "week":
                    work["_grp"] = dt.dt.to_period("W").dt.start_time.dt.strftime("%Y-%m-%d")
                elif gran == "month":
                    work["_grp"] = dt.dt.strftime("%Y-%m")
                elif gran == "year":
                    work["_grp"] = dt.dt.strftime("%Y")
                is_time_grouped = True
            else:
                work = work.copy()
                work["_grp"] = work["_grp"].where(work["_grp"].notna(), "(Missing)").astype(str)

            gb = work.groupby("_grp", dropna=False)["_val"]
            if agg == "sum":
                # Keep NaN for all-missing groups instead of silently producing 0
                agg_s = gb.sum(min_count=1)
            elif agg == "mean":
                agg_s = gb.mean()
            elif agg == "median":
                agg_s = gb.median()
            elif agg == "count":
                agg_s = gb.count()
            elif agg == "distinct_count":
                agg_s = gb.nunique(dropna=True)
            elif agg == "min":
                agg_s = gb.min()
            elif agg == "max":
                agg_s = gb.max()
            elif agg == "std":
                agg_s = gb.std(ddof=1)
            else:
                agg_s = gb.count()

            counts_s = gb.count()
            if is_time_grouped:
                agg_s = agg_s.sort_index()
            else:
                agg_s = agg_s.sort_values(ascending=False, na_position="last")

            truncated = len(agg_s) > max_groups
            agg_slice = agg_s.head(max_groups)

            series_data = []
            for label, val in agg_slice.items():
                if agg in ("min", "max") and not pd.api.types.is_numeric_dtype(work["_val"]):
                    out_val: Any = None if pd.isna(val) else str(val)
                else:
                    out_val = _clean_num(val)
                series_data.append({
                    "group": str(label),
                    "value": out_val,
                    "count": int(counts_s.get(label, 0)),
                })

            grouped_result = {
                "group_by": group_by,
                "metric_column": target_col,
                "aggregation": agg,
                "time_granularity": time_granularity if is_time_grouped else None,
                "total_groups": int(len(agg_s)),
                "returned_groups": int(len(series_data)),
                "truncated": truncated,
                "series": series_data,
            }

        # Pearson correlation matrix (with explicit caveat: correlation != causation)
        correlations: Dict[str, Any] = {"columns": [], "matrix": [], "note": None}
        if len(numeric_cols) >= 2 and filtered_rows >= 3:
            num_df = filtered[numeric_cols].apply(pd.to_numeric, errors="coerce")
            # Drop constant columns from correlation matrix to avoid NaN rows everywhere
            valid_corr_cols = [c for c in num_df.columns if num_df[c].nunique(dropna=True) > 1]
            if len(valid_corr_cols) >= 2:
                corr_df = num_df[valid_corr_cols].corr(method="pearson")
                correlations = {
                    "columns": valid_corr_cols,
                    "matrix": [
                        [_clean_num(corr_df.loc[r, c], 4) for c in valid_corr_cols]
                        for r in valid_corr_cols
                    ],
                    "note": "Pearson linear correlation measures association only and does not imply causation.",
                }
            else:
                correlations["note"] = "Fewer than 2 non-constant numeric columns available for correlation."
        elif len(numeric_cols) >= 2:
            correlations["note"] = "At least 3 filtered rows are required to compute correlations."

        # Compute top category highlights using genuine non-ID numeric measures
        import re as _re
        id_pat = _re.compile(r"(^id$|_id$|^record_?id$|^uuid$|^index$|^key$)", _re.IGNORECASE)
        measure_cols = [c for c in numeric_cols if not id_pat.search(str(c).strip())] or numeric_cols
        top_categories: List[Dict[str, Any]] = []
        if measure_cols and categorical_cols and filtered_rows > 0:
            m_col = measure_cols[0]
            for cat_col in categorical_cols[:3]:
                if cat_col == m_col:
                    continue
                if filtered[cat_col].nunique(dropna=True) < 2:
                    continue
                try:
                    num_s = pd.to_numeric(filtered[m_col], errors="coerce")
                    g = pd.DataFrame({"_c": filtered[cat_col].astype(str), "_v": num_s}).dropna()
                    if g.empty:
                        continue
                    grp_sum = g.groupby("_c")["_v"].sum().sort_values(ascending=False)
                    if not grp_sum.empty:
                        top_categories.append({
                            "group_by": cat_col,
                            "metric_column": m_col,
                            "aggregation": "sum",
                            "top_group": str(grp_sum.index[0]),
                            "top_value": _clean_num(grp_sum.iloc[0], 2),
                        })
                except Exception:
                    continue

        return {
            "total_rows": total_rows_unfiltered,
            "filtered_rows": filtered_rows,
            "column_count": int(len(df.columns)),
            "column_types": col_types,
            "numeric_columns": numeric_cols,
            "categorical_columns": categorical_cols,
            "datetime_columns": datetime_cols,
            "kpis": kpis,
            "top_categories": top_categories,
            "filter_metadata": filter_metadata,
            "recommended_charts": recommendations,
            "grouped": grouped_result,
            "correlations": correlations,
        }

    def compute_distribution(
        self,
        df: pd.DataFrame,
        column: str,
        bins: int = 12,
        filters: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Computes exact full-dataset histogram (numeric) or frequency counts (categorical)."""
        if column not in df.columns:
            raise ValueError(f"Column '{column}' does not exist in dataset.")
        filtered = apply_filters(df, filters)
        col_type = _classify_column(filtered[column])

        if col_type == "numeric":
            s = pd.to_numeric(filtered[column], errors="coerce").dropna()
            if len(s) == 0:
                return {"column": column, "type": "numeric", "bins": [], "count": 0, "missing_count": int(len(filtered))}
            if s.nunique() == 1:
                v = float(s.iloc[0])
                return {
                    "column": column,
                    "type": "numeric",
                    "bins": [{"label": str(round(v, 4)), "lower": v, "upper": v, "count": int(len(s))}],
                    "count": int(len(s)),
                    "missing_count": int(len(filtered) - len(s)),
                }
            n_bins = max(2, min(50, int(bins)))
            counts, edges = np.histogram(s.to_numpy(dtype=float), bins=n_bins)
            return {
                "column": column,
                "type": "numeric",
                "count": int(len(s)),
                "missing_count": int(len(filtered) - len(s)),
                "bins": [
                    {
                        "label": f"{round(float(edges[i]), 2)} – {round(float(edges[i+1]), 2)}",
                        "lower": _clean_num(edges[i]),
                        "upper": _clean_num(edges[i + 1]),
                        "count": int(counts[i]),
                    }
                    for i in range(len(counts))
                ],
            }

        vc = filtered[column].fillna("(Missing)").astype(str).value_counts().head(25)
        return {
            "column": column,
            "type": col_type,
            "count": int(len(filtered)),
            "missing_count": int(filtered[column].isna().sum()),
            "bins": [{"label": str(k), "count": int(v)} for k, v in vc.items()],
        }


analytics_engine_service = AnalyticsEngineService()
