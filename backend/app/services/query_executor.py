from typing import Any, Dict

import pandas as pd

VALID_OPERATORS = {"==", "!=", ">", "<", ">=", "<=", "contains", "like"}
NUMERIC_AGGREGATIONS = {"SUM", "AVG", "AVERAGE", "MEAN", "MEDIAN", "MAX", "MIN", "STD"}


class QueryExecutorService:
    """Validated deterministic query executor for the legacy /nlp-query endpoint."""

    def execute_intent_on_dataframe(self, df: pd.DataFrame, intent: Dict[str, Any]) -> Dict[str, Any]:
        """
        Applies allowlisted filters and executes validated aggregations against df.
        Never coerces missing/empty results to 0.0 and fails explicitly on invalid intents.
        """
        try:
            filtered_df = df.copy()
            filters = intent.get("filters", []) or []
            if not isinstance(filters, list):
                raise ValueError("Filters must be a list.")

            for f in filters:
                if not isinstance(f, dict):
                    raise ValueError("Invalid filter specification.")
                col = f.get("column")
                op = f.get("operator")
                val = f.get("value")

                if not col or col not in filtered_df.columns:
                    raise ValueError(f"Filter column '{col}' does not exist in dataset.")
                if op not in VALID_OPERATORS:
                    raise ValueError(f"Unsupported filter operator '{op}'.")

                if op == "==":
                    filtered_df = filtered_df[filtered_df[col].astype(str) == str(val)]
                elif op == "!=":
                    filtered_df = filtered_df[filtered_df[col].astype(str) != str(val)]
                elif op == ">":
                    filtered_df = filtered_df[pd.to_numeric(filtered_df[col], errors="coerce") > float(val)]
                elif op == "<":
                    filtered_df = filtered_df[pd.to_numeric(filtered_df[col], errors="coerce") < float(val)]
                elif op == ">=":
                    filtered_df = filtered_df[pd.to_numeric(filtered_df[col], errors="coerce") >= float(val)]
                elif op == "<=":
                    filtered_df = filtered_df[pd.to_numeric(filtered_df[col], errors="coerce") <= float(val)]
                elif op in ("contains", "like"):
                    filtered_df = filtered_df[filtered_df[col].astype(str).str.contains(str(val), case=False, na=False, regex=False)]

            target_col = intent.get("target_column")
            agg = str(intent.get("aggregation") or "NONE").upper().strip()
            dimension = intent.get("dimension")

            if target_col in ("", "None", "*", "null", "undefined"):
                target_col = None

            matched_count = int(len(filtered_df))

            if agg == "COUNT":
                if target_col is not None:
                    if target_col not in filtered_df.columns:
                        raise ValueError(f"Column '{target_col}' does not exist in dataset.")
                    result = int(filtered_df[target_col].count())
                else:
                    result = matched_count
                return {
                    "status": "success",
                    "calculated_value": result,
                    "matched_rows_count": matched_count,
                }

            if agg not in NUMERIC_AGGREGATIONS:
                raise ValueError(f"Unsupported or missing aggregation '{agg}'.")

            if not target_col or target_col not in filtered_df.columns:
                raise ValueError(f"Aggregation '{agg}' requires a valid numeric column.")

            numeric_series = pd.to_numeric(filtered_df[target_col], errors="coerce").dropna()
            if numeric_series.empty:
                raise ValueError(f"Column '{target_col}' has no valid numeric values for '{agg}'.")

            if agg in ("MAX", "MIN") and dimension:
                if dimension not in filtered_df.columns:
                    raise ValueError(f"Dimension column '{dimension}' does not exist in dataset.")
                peak_idx = numeric_series.idxmax() if agg == "MAX" else numeric_series.idxmin()
                return {
                    "status": "success",
                    "calculated_value": str(filtered_df.loc[peak_idx, dimension]),
                    "matched_rows_count": matched_count,
                }

            if agg == "SUM":
                result: Any = float(numeric_series.sum())
            elif agg in ("AVG", "AVERAGE", "MEAN"):
                result = float(numeric_series.mean())
            elif agg == "MEDIAN":
                result = float(numeric_series.median())
            elif agg == "MAX":
                result = float(numeric_series.max())
            elif agg == "MIN":
                result = float(numeric_series.min())
            elif agg == "STD":
                if len(numeric_series) < 2:
                    raise ValueError(f"Column '{target_col}' requires at least 2 numeric values for 'STD'.")
                result = float(numeric_series.std(ddof=1))
            else:
                raise ValueError(f"Unsupported aggregation '{agg}'.")

            if pd.isna(result):
                raise ValueError(f"Could not compute '{agg}' on column '{target_col}'.")

            return {
                "status": "success",
                "calculated_value": round(result, 4),
                "matched_rows_count": matched_count,
            }
        except Exception as exc:
            return {
                "status": "error",
                "calculated_value": None,
                "matched_rows_count": 0,
                "message": str(exc),
            }


query_executor_service = QueryExecutorService()
