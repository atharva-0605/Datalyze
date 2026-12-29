import logging
from typing import Any, Dict

import pandas as pd

from app.core.ai_engine import AIServiceError
from app.services.nlp_engine import nlp_analysis_engine
from app.services.query_executor import query_executor_service

logger = logging.getLogger("app.services.nlp_querying")


class NLPQueryingService:
    """Single-turn dataset query handler backed by validated deterministic execution."""

    async def process_chat_query(self, user_question: str, df: pd.DataFrame, dataset_metadata: dict) -> Dict[str, Any]:
        question = (user_question or "").lower().strip()
        if not question:
            return {
                "target_column": None,
                "aggregation": "NONE",
                "filters": [],
                "status": "error",
                "calculated_value": None,
                "matched_rows_count": 0,
                "error_message": "Please enter a non-empty analytical question.",
            }

        # 1. Deterministic row count query
        if any(kw in question for kw in ("row count", "how many rows", "number of rows", "total rows", "how many records")):
            return {
                "target_column": None,
                "aggregation": "COUNT",
                "filters": [],
                "status": "success",
                "calculated_value": str(int(df.shape[0])),
                "matched_rows_count": int(df.shape[0]),
                "error_message": None,
            }

        # 2. Deterministic dataset metadata summary
        if any(kw in question for kw in ("summary", "describe", "metadata", "profile", "overview", "columns")):
            col_list = ", ".join(f"'{c}'" for c in df.columns)
            summary_text = (
                f"Dataset Metadata Summary:\n"
                f"- Total Rows: {int(df.shape[0])}\n"
                f"- Total Columns: {int(df.shape[1])}\n"
                f"- Columns list: {col_list}\n"
                f"- Missing Values: {int(df.isna().sum().sum())} cells"
            )
            return {
                "target_column": None,
                "aggregation": "NONE",
                "filters": [],
                "status": "success",
                "calculated_value": summary_text,
                "matched_rows_count": int(df.shape[0]),
                "error_message": None,
            }

        # 3. Deterministic rule-based intent matching
        aggregation = "NONE"
        if any(kw in question for kw in ("highest", "maximum", "max", "greatest")):
            aggregation = "MAX"
        elif any(kw in question for kw in ("total", "sum", "combined", "cumulative")):
            aggregation = "SUM"
        elif any(kw in question for kw in ("average", "avg", "mean")):
            aggregation = "AVG"
        elif any(kw in question for kw in ("median",)):
            aggregation = "MEDIAN"
        elif any(kw in question for kw in ("lowest", "minimum", "min", "smallest")):
            aggregation = "MIN"
        elif any(kw in question for kw in ("standard deviation", "std dev", "stddev")):
            aggregation = "STD"

        def _clean(s: str) -> str:
            return s.lower().replace("_", "").replace(" ", "").replace("-", "").strip()

        target_column = None
        best_score = 0
        q_cleaned = _clean(question)
        for col in df.columns:
            col_str = str(col)
            col_cleaned = _clean(col_str)
            score = 0
            if col_cleaned and col_cleaned in q_cleaned:
                score += len(col_cleaned) + 10
            for part in col_str.lower().replace("_", " ").replace("-", " ").split():
                if len(part) > 2 and part in question:
                    score += len(part)
            if score > best_score:
                best_score = score
                target_column = col_str

        if target_column and aggregation != "NONE":
            intent = {
                "target_column": target_column,
                "aggregation": aggregation,
                "filters": [],
                "dimension": None,
                "question": user_question,
            }
            exec_res = query_executor_service.execute_intent_on_dataframe(df, intent)
            if exec_res.get("status") == "success" and exec_res.get("calculated_value") is not None:
                return {
                    "target_column": target_column,
                    "aggregation": aggregation,
                    "filters": [],
                    "status": "success",
                    "calculated_value": str(exec_res["calculated_value"]),
                    "matched_rows_count": exec_res.get("matched_rows_count", int(df.shape[0])),
                    "error_message": None,
                }
            return {
                "target_column": target_column,
                "aggregation": aggregation,
                "filters": [],
                "status": "error",
                "calculated_value": None,
                "matched_rows_count": exec_res.get("matched_rows_count", 0),
                "error_message": exec_res.get("message") or "Query calculation failed.",
            }

        # 4. Groq AI intent translation + validated backend execution
        schema_dict = {str(col): str(df[col].dtype) for col in df.columns}
        try:
            intent = await nlp_analysis_engine.translate_query_to_intent(
                user_question=user_question,
                dataset_schema=schema_dict,
            )
        except AIServiceError as exc:
            return {
                "target_column": None,
                "aggregation": "NONE",
                "filters": [],
                "status": "error",
                "calculated_value": None,
                "matched_rows_count": 0,
                "error_message": f"AI query service unavailable: {exc}",
            }
        except ValueError as exc:
            return {
                "target_column": None,
                "aggregation": "NONE",
                "filters": [],
                "status": "error",
                "calculated_value": None,
                "matched_rows_count": 0,
                "error_message": str(exc),
            }

        exec_res = query_executor_service.execute_intent_on_dataframe(df, intent)
        if exec_res.get("status") != "success" or exec_res.get("calculated_value") is None:
            return {
                "target_column": intent.get("target_column"),
                "aggregation": intent.get("aggregation", "NONE"),
                "filters": intent.get("filters", []),
                "status": "error",
                "calculated_value": None,
                "matched_rows_count": exec_res.get("matched_rows_count", 0),
                "error_message": exec_res.get("message") or "Could not execute the requested analytical query.",
            }

        return {
            "target_column": intent.get("target_column"),
            "aggregation": intent.get("aggregation", "NONE"),
            "filters": intent.get("filters", []),
            "status": "success",
            "calculated_value": str(exec_res["calculated_value"]),
            "matched_rows_count": exec_res.get("matched_rows_count", 0),
            "error_message": None,
        }


nlp_querying_service = NLPQueryingService()
