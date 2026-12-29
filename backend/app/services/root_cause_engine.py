import logging
import re
from typing import Optional

import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.ai_engine import AIServiceError, cloud_ai_engine
from app.models.anomaly import AnomalyExplanation

logger = logging.getLogger("app.services.root_cause_engine")


def _strip_duplicate_headers(text: str) -> str:
    cleaned = re.sub(r"^\s*(possible explanations|unconfirmed hypotheses|hypotheses)[:\s\-]*", "", text.strip(), flags=re.IGNORECASE)
    return cleaned.strip()


class RootCauseDetectiveEngine:
    async def analyze_anomaly_root_cause(
        self,
        df: pd.DataFrame,
        workspace_id: int,
        upload_id: str,
        column_name: str,
        db: AsyncSession,
        anomaly_kind: Optional[str] = None,
    ) -> AnomalyExplanation:
        """
        Computes verified statistical correlations behind flagged anomalies in a column.
        Never claims concentration patterns when only 1 record is affected.
        Separates verified statistical facts from cautious unconfirmed AI hypotheses.
        """
        stmt = select(AnomalyExplanation).where(
            AnomalyExplanation.workspace_id == workspace_id,
            AnomalyExplanation.upload_id == upload_id,
            AnomalyExplanation.column_name == column_name,
        )
        cached = (await db.execute(stmt)).scalars().first()
        if cached and not anomaly_kind:
            return cached

        if column_name not in df.columns:
            return AnomalyExplanation(
                workspace_id=workspace_id,
                upload_id=upload_id,
                column_name=column_name,
                explanation_text=f"Column '{column_name}' does not exist in this dataset.",
                chart_data=[],
            )

        series = df[column_name]
        is_anomaly = pd.Series(False, index=df.index)
        anomaly_type = anomaly_kind or "auto"

        if anomaly_kind == "missing_values" or anomaly_kind is None:
            miss = series.isna()
            if series.dtype == object or pd.api.types.is_string_dtype(series):
                miss = miss | (
                    series.fillna("").astype(str).str.strip().str.lower().isin({"", "na", "n/a", "null", "none", "nan"})
                )
            if miss.any() or anomaly_kind == "missing_values":
                is_anomaly = miss
                anomaly_type = "missing values"

        if not is_anomaly.any() and (anomaly_kind == "type_mismatch" or anomaly_kind is None):
            if series.dtype == object or pd.api.types.is_string_dtype(series):
                non_null = series.notna() & (
                    ~series.fillna("").astype(str).str.strip().str.lower().isin({"", "na", "n/a", "null", "none", "nan"})
                )
                coerced = pd.to_numeric(series, errors="coerce")
                ratio = float(coerced[non_null].notna().mean()) if non_null.any() else 0.0
                if anomaly_kind == "type_mismatch" or ratio >= 0.70:
                    is_anomaly = non_null & coerced.isna()
                    anomaly_type = "type format mismatches"

        if not is_anomaly.any() and anomaly_kind == "statistical_outliers":
            num_s = pd.to_numeric(series, errors="coerce")
            valid = num_s.dropna()
            if len(valid) >= 8:
                q1, q3 = float(valid.quantile(0.25)), float(valid.quantile(0.75))
                iqr = q3 - q1
                if iqr > 0:
                    is_anomaly = (num_s < (q1 - 1.5 * iqr)) | (num_s > (q3 + 1.5 * iqr))
                    anomaly_type = "statistical outliers (informational IQR check)"

        total_anomalies = int(is_anomaly.sum())
        total_rows = len(df)

        if total_anomalies == 0:
            return AnomalyExplanation(
                workspace_id=workspace_id,
                upload_id=upload_id,
                column_name=column_name,
                explanation_text=f"No verified anomalies of type '{anomaly_type}' were detected in column '{column_name}'.",
                chart_data=[],
            )

        # Find strongest categorical breakdown strictly from actual affected rows
        candidate_cols = [
            c for c in df.columns
            if c != column_name and 1 < int(df[c].nunique(dropna=True)) <= 20
        ]
        best_cat_col = None
        best_category = None
        best_percentage = 0.0
        best_count = 0

        for cat_col in candidate_cols:
            raw_vc = df.loc[is_anomaly, cat_col].value_counts(dropna=False)
            if not raw_vc.empty:
                top_cnt = int(raw_vc.iloc[0])
                top_pct = (top_cnt / total_anomalies) * 100.0
                if top_pct > best_percentage:
                    best_percentage = top_pct
                    best_count = top_cnt
                    best_category = str(raw_vc.index[0])
                    best_cat_col = cat_col

        pct_of_dataset = (total_anomalies / total_rows * 100.0) if total_rows > 0 else 0.0

        # Avoid misleading concentration claims and single-bar charts when only 1 record is affected
        if total_anomalies == 1:
            detail_bits = []
            if best_cat_col:
                detail_bits.append(f"'{best_cat_col}' = '{best_category}'")
            where_txt = f" ({', '.join(detail_bits)})" if detail_bits else ""
            statistical_finding = (
                f"Verified finding: 1 of {total_rows} row(s) ({pct_of_dataset:.2f}%) in '{column_name}' "
                f"has {anomaly_type}{where_txt}. Because only a single row is affected, no concentration pattern can be inferred."
            )
            chart_data = []
        elif best_cat_col and best_percentage >= 30.0:
            raw_counts = df.loc[is_anomaly, best_cat_col].value_counts(dropna=False).head(10)
            chart_data = [
                {
                    "category": str(k),
                    "count": int(v),
                    "percentage": round((int(v) / total_anomalies) * 100.0, 1),
                    "group_by": best_cat_col,
                }
                for k, v in raw_counts.items()
            ]
            # Drop single-bar chart when every affected row falls into 1 bucket
            if len(chart_data) <= 1:
                chart_data = []
            statistical_finding = (
                f"Verified finding: {total_anomalies} of {total_rows} row(s) ({pct_of_dataset:.2f}%) in '{column_name}' "
                f"have {anomaly_type}. Largest group: '{best_cat_col}' = '{best_category}' "
                f"({best_count} of {total_anomalies} affected rows, {best_percentage:.1f}%)."
            )
        else:
            chart_data = []
            statistical_finding = (
                f"Verified finding: {total_anomalies} of {total_rows} row(s) ({pct_of_dataset:.2f}%) in '{column_name}' "
                f"have {anomaly_type}. No single category represents 30% or more of affected rows."
            )

        prompt = f"""
Given this verified statistical finding, write 2 concise bullet points suggesting POSSIBLE unconfirmed explanations to investigate.
- Do NOT include a section heading, title, or disclaimer (the UI displays those).
- Keep each bullet under 20 words.
- Clearly frame as possibilities to check, never confirmed causes.

Column: '{column_name}'
Anomaly Type: {anomaly_type}
Finding: {statistical_finding}
"""
        system_prompt = (
            "You are a careful data quality analyst. Return only 2 concise bullet points of unconfirmed possibilities. "
            "No headings, no repetitive disclaimers."
        )

        try:
            ai_note = await cloud_ai_engine.generate_insight(
                prompt=prompt,
                system_prompt=system_prompt,
                max_tokens=700,
                temperature=0.2,
            )
            cleaned_note = _strip_duplicate_headers(ai_note)
            explanation_text = f"{statistical_finding}\n\nUnconfirmed Hypotheses:\n{cleaned_note}"
            db_exp = AnomalyExplanation(
                workspace_id=workspace_id,
                upload_id=upload_id,
                column_name=column_name,
                explanation_text=explanation_text,
                chart_data=chart_data,
            )
            db.add(db_exp)
            await db.commit()
            await db.refresh(db_exp)
            return db_exp
        except AIServiceError as e:
            logger.warning(f"AI unavailable for anomaly explanation ({e.code}); returning deterministic stats.")
            return AnomalyExplanation(
                workspace_id=workspace_id,
                upload_id=upload_id,
                column_name=column_name,
                explanation_text=(
                    f"{statistical_finding}\n\n"
                    f"AI hypothesis generation is currently unavailable ({e.code}); showing verified statistics only."
                ),
                chart_data=chart_data,
            )


root_cause_engine_service = RootCauseDetectiveEngine()
