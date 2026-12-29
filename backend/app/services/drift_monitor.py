import logging
import math
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency, ks_2samp
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.dataset import Dataset
from app.models.monitor import DatasetFingerprint
from app.services.doctor import doctor_service

logger = logging.getLogger("app.services.drift_monitor")

MIN_DRIFT_SAMPLE_SIZE = 5


def _safe_float(val: Any, digits: int = 6) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits)


def _is_numeric_like(series: pd.Series) -> bool:
    if pd.api.types.is_bool_dtype(series):
        return False
    if pd.api.types.is_numeric_dtype(series):
        return True
    non_null = series.dropna()
    if len(non_null) == 0:
        return False
    coerced = pd.to_numeric(non_null, errors="coerce")
    return int(coerced.notna().sum()) == len(non_null)


def _categorical_tvd_and_chi2(old_s: pd.Series, new_s: pd.Series) -> Dict[str, Any]:
    old_vc = old_s.dropna().astype(str).value_counts()
    new_vc = new_s.dropna().astype(str).value_counts()
    all_cats = sorted(set(old_vc.index) | set(new_vc.index))
    if len(all_cats) <= 1:
        return {"tvd": 0.0, "chi2_stat": None, "p_value": None, "status": "STABLE", "note": "Constant category across both datasets."}

    old_arr = np.array([old_vc.get(c, 0) for c in all_cats], dtype=float)
    new_arr = np.array([new_vc.get(c, 0) for c in all_cats], dtype=float)
    old_p = old_arr / old_arr.sum() if old_arr.sum() > 0 else np.zeros_like(old_arr)
    new_p = new_arr / new_arr.sum() if new_arr.sum() > 0 else np.zeros_like(new_arr)
    tvd = float(0.5 * np.sum(np.abs(old_p - new_p)))

    p_val: Optional[float] = None
    chi2_stat: Optional[float] = None
    if len(all_cats) <= 50 and old_arr.sum() >= MIN_DRIFT_SAMPLE_SIZE and new_arr.sum() >= MIN_DRIFT_SAMPLE_SIZE:
        try:
            chi2, p, _, _ = chi2_contingency(np.vstack([old_arr, new_arr]))
            chi2_stat = _safe_float(chi2, 4)
            p_val = _safe_float(p, 6)
        except Exception as exc:
            logger.debug(f"Chi2 test skipped: {exc}")

    if p_val is not None:
        status = "DRIFTED" if p_val < 0.05 else ("WARNING" if p_val < 0.20 else "STABLE")
    else:
        status = "DRIFTED" if tvd >= 0.25 else ("WARNING" if tvd >= 0.12 else "STABLE")

    return {"tvd": _safe_float(tvd, 4), "chi2_stat": chi2_stat, "p_value": p_val, "status": status, "note": None}


class DatasetDriftMonitorService:
    def compare_datasets(
        self,
        baseline_df: pd.DataFrame,
        current_df: pd.DataFrame,
        baseline_info: Optional[Dict[str, Any]] = None,
        current_info: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Compares two genuine, workspace-authorized datasets across shared compatible columns.
        Uses KS 2-sample test for numeric columns and Chi-square / TVD for categorical columns.
        """
        base_cols = set(baseline_df.columns)
        curr_cols = set(current_df.columns)
        shared_cols = [c for c in current_df.columns if c in base_cols]
        missing_in_current = sorted(base_cols - curr_cols)
        added_in_current = sorted(curr_cols - base_cols)

        if not shared_cols:
            return {
                "compatible": False,
                "status": "INCOMPATIBLE",
                "message": "Baseline and current datasets share no column names; drift cannot be computed.",
                "baseline": baseline_info,
                "current": current_info,
                "shared_columns": [],
                "missing_columns": missing_in_current,
                "added_columns": added_in_current,
                "columns": [],
            }

        results: List[Dict[str, Any]] = []
        for col in shared_cols:
            old_col = baseline_df[col]
            new_col = current_df[col]
            old_num = _is_numeric_like(old_col)
            new_num = _is_numeric_like(new_col)

            if old_num != new_num and old_col.dropna().shape[0] > 0 and new_col.dropna().shape[0] > 0:
                results.append({
                    "column_name": str(col),
                    "data_type": "incompatible",
                    "test_used": None,
                    "drift_status": "INCOMPATIBLE",
                    "p_value": None,
                    "statistic": None,
                    "baseline_mean": None,
                    "current_mean": None,
                    "baseline_std": None,
                    "current_std": None,
                    "baseline_cardinality": int(old_col.nunique(dropna=True)),
                    "current_cardinality": int(new_col.nunique(dropna=True)),
                    "note": "Column data types differ between baseline and current datasets.",
                })
                continue

            if old_num and new_num:
                old_s = pd.to_numeric(old_col, errors="coerce").dropna()
                new_s = pd.to_numeric(new_col, errors="coerce").dropna()
                base_mean = _safe_float(old_s.mean(), 4) if len(old_s) > 0 else None
                curr_mean = _safe_float(new_s.mean(), 4) if len(new_s) > 0 else None
                base_std = _safe_float(old_s.std(ddof=1), 4) if len(old_s) > 1 else None
                curr_std = _safe_float(new_s.std(ddof=1), 4) if len(new_s) > 1 else None

                if len(old_s) < MIN_DRIFT_SAMPLE_SIZE or len(new_s) < MIN_DRIFT_SAMPLE_SIZE:
                    results.append({
                        "column_name": str(col),
                        "data_type": "numeric",
                        "test_used": "ks_2samp",
                        "drift_status": "INSUFFICIENT_DATA",
                        "p_value": None,
                        "statistic": None,
                        "baseline_mean": base_mean,
                        "current_mean": curr_mean,
                        "baseline_std": base_std,
                        "current_std": curr_std,
                        "baseline_cardinality": int(old_s.nunique()),
                        "current_cardinality": int(new_s.nunique()),
                        "note": f"Need at least {MIN_DRIFT_SAMPLE_SIZE} non-null observations in both datasets.",
                    })
                    continue

                stat, p_val = ks_2samp(new_s.to_numpy(dtype=float), old_s.to_numpy(dtype=float))
                p_clean = _safe_float(p_val, 6)
                stat_clean = _safe_float(stat, 4)
                status = "DRIFTED" if p_val < 0.05 else ("WARNING" if p_val < 0.20 else "STABLE")
                results.append({
                    "column_name": str(col),
                    "data_type": "numeric",
                    "test_used": "ks_2samp",
                    "drift_status": status,
                    "p_value": p_clean,
                    "statistic": stat_clean,
                    "baseline_mean": base_mean,
                    "current_mean": curr_mean,
                    "baseline_std": base_std,
                    "current_std": curr_std,
                    "baseline_cardinality": int(old_s.nunique()),
                    "current_cardinality": int(new_s.nunique()),
                    "note": None,
                })
            else:
                old_cnt = int(old_col.dropna().shape[0])
                new_cnt = int(new_col.dropna().shape[0])
                if old_cnt < MIN_DRIFT_SAMPLE_SIZE or new_cnt < MIN_DRIFT_SAMPLE_SIZE:
                    results.append({
                        "column_name": str(col),
                        "data_type": "categorical",
                        "test_used": "chi2_tvd",
                        "drift_status": "INSUFFICIENT_DATA",
                        "p_value": None,
                        "statistic": None,
                        "baseline_mean": None,
                        "current_mean": None,
                        "baseline_std": None,
                        "current_std": None,
                        "baseline_cardinality": int(old_col.nunique(dropna=True)),
                        "current_cardinality": int(new_col.nunique(dropna=True)),
                        "note": f"Need at least {MIN_DRIFT_SAMPLE_SIZE} non-null observations in both datasets.",
                    })
                    continue

                cat_res = _categorical_tvd_and_chi2(old_col, new_col)
                results.append({
                    "column_name": str(col),
                    "data_type": "categorical",
                    "test_used": "chi2_contingency" if cat_res["p_value"] is not None else "total_variation_distance",
                    "drift_status": cat_res["status"],
                    "p_value": cat_res["p_value"],
                    "statistic": cat_res["chi2_stat"] if cat_res["chi2_stat"] is not None else cat_res["tvd"],
                    "tvd": cat_res["tvd"],
                    "baseline_mean": None,
                    "current_mean": None,
                    "baseline_std": None,
                    "current_std": None,
                    "baseline_cardinality": int(old_col.nunique(dropna=True)),
                    "current_cardinality": int(new_col.nunique(dropna=True)),
                    "note": cat_res["note"],
                })

        statuses = {r["drift_status"] for r in results}
        if "DRIFTED" in statuses:
            overall = "DRIFTED"
        elif "WARNING" in statuses:
            overall = "WARNING"
        elif "STABLE" in statuses:
            overall = "STABLE"
        elif "INSUFFICIENT_DATA" in statuses:
            overall = "INSUFFICIENT_DATA"
        else:
            overall = "INCOMPATIBLE"

        return {
            "compatible": True,
            "status": overall,
            "message": None,
            "baseline": baseline_info,
            "current": current_info,
            "shared_columns": shared_cols,
            "missing_columns": missing_in_current,
            "added_columns": added_in_current,
            "columns": results,
        }

    async def evaluate_dataset_drift(
        self,
        workspace_id: int,
        upload_id: str,
        df: pd.DataFrame,
        db: AsyncSession,
    ) -> List[DatasetFingerprint]:
        """
        Records column fingerprints for an uploaded dataset and compares against the most recent
        compatible baseline in the same workspace. Never reports drift when no baseline exists.
        """
        prev_stmt = (
            select(DatasetFingerprint.upload_id)
            .where(
                DatasetFingerprint.workspace_id == workspace_id,
                DatasetFingerprint.upload_id != upload_id,
            )
            .order_by(DatasetFingerprint.created_at.desc())
            .limit(1)
        )
        prev_upload_id = (await db.execute(prev_stmt)).scalars().first()

        prev_df: Optional[pd.DataFrame] = None
        if prev_upload_id:
            try:
                ds_stmt = select(Dataset).where(
                    Dataset.workspace_id == workspace_id,
                    Dataset.uuid == prev_upload_id,
                )
                prev_ds = (await db.execute(ds_stmt)).scalars().first()
                if prev_ds:
                    prev_df = doctor_service.load_dataframe(prev_ds.storage_path, workspace_id=workspace_id)
            except Exception as load_err:
                logger.error(f"Failed to load previous dataset for drift check: {load_err}")

        comparison_map: Dict[str, Dict[str, Any]] = {}
        if prev_df is not None:
            cmp = self.compare_datasets(prev_df, df)
            for item in cmp.get("columns", []):
                comparison_map[item["column_name"]] = item

        fingerprints: List[DatasetFingerprint] = []
        for col in df.columns:
            col_name = str(col)
            cardinality = int(df[col].nunique(dropna=True))
            mean_val: Optional[float] = None
            std_val: Optional[float] = None
            p_val: Optional[float] = None

            if _is_numeric_like(df[col]):
                s = pd.to_numeric(df[col], errors="coerce").dropna()
                if len(s) > 0:
                    mean_val = _safe_float(s.mean(), 6)
                    std_val = _safe_float(s.std(ddof=1), 6) if len(s) > 1 else 0.0

            if prev_df is None:
                # Truthful baseline marker — never claim STABLE/DRIFTED with no baseline
                drift_status = "BASELINE"
            elif col_name in comparison_map:
                cmp_item = comparison_map[col_name]
                drift_status = cmp_item["drift_status"]
                p_val = cmp_item["p_value"]
            else:
                drift_status = "BASELINE"

            fp = DatasetFingerprint(
                workspace_id=workspace_id,
                upload_id=upload_id,
                column_name=col_name,
                mean_value=mean_val,
                std_dev_value=std_val,
                cardinality=cardinality,
                drift_status=drift_status,
                p_value=p_val,
            )
            db.add(fp)
            fingerprints.append(fp)

        await db.commit()
        logger.info(f"Ingested {len(fingerprints)} dataset fingerprints for run {upload_id}.")
        return fingerprints


drift_monitor_service = DatasetDriftMonitorService()
