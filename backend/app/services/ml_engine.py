import math
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler


def _safe_round(val: Optional[float], digits: int = 4) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits)


def _compute_error_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, Any]:
    err = y_true - y_pred
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err ** 2)))
    # MAPE is mathematically invalid/misleading when any actual value is zero or near-zero
    mape: Optional[float] = None
    mape_note: Optional[str] = None
    if len(y_true) > 0 and np.all(np.abs(y_true) > 1e-9):
        mape = float(np.mean(np.abs(err / y_true)) * 100.0)
    else:
        mape_note = "MAPE omitted because actual values contain zero or near-zero observations."
    return {
        "mae": _safe_round(mae, 4),
        "rmse": _safe_round(rmse, 4),
        "mape": _safe_round(mape, 2),
        "mape_note": mape_note,
    }


def _infer_cadence_and_freq(dates: pd.Series) -> Dict[str, Any]:
    if len(dates) < 2:
        return {"cadence": "irregular", "pandas_freq": "D", "median_gap_days": None, "missing_periods_estimate": 0}
    diffs = dates.sort_values().diff().dropna()
    gap_days = diffs.dt.total_seconds() / 86400.0
    median_gap = float(gap_days.median()) if len(gap_days) > 0 else 1.0
    if median_gap <= 0:
        median_gap = 1.0

    if 0.8 <= median_gap <= 1.2:
        cadence, freq = "daily", "D"
    elif 6.0 <= median_gap <= 8.0:
        cadence, freq = "weekly", "W"
    elif 27.0 <= median_gap <= 32.0:
        cadence, freq = "monthly", "MS"
    elif 85.0 <= median_gap <= 95.0:
        cadence, freq = "quarterly", "QS"
    elif 355.0 <= median_gap <= 375.0:
        cadence, freq = "yearly", "YS"
    else:
        cadence, freq = "irregular", "D"

    missing_est = int((gap_days > median_gap * 1.5).sum()) if median_gap > 0 else 0
    return {
        "cadence": cadence,
        "pandas_freq": freq,
        "median_gap_days": _safe_round(median_gap, 2),
        "missing_periods_estimate": missing_est,
    }


class MLEngineService:
    def forecast_trend(
        self,
        historical_data: List[float],
        horizon_days: int = 30,
        what_if_growth: float = 0.0,
    ) -> Dict[str, Any]:
        """Lightweight OLS trend helper kept for backward compatibility (no negative clamping)."""
        n = len(historical_data)
        if n < 2:
            raise ValueError("At least 2 numeric observations are required to compute a trend.")

        x = np.arange(n, dtype=float)
        y = np.array(historical_data, dtype=float)
        x_mean = float(np.mean(x))
        y_mean = float(np.mean(y))
        den = float(np.sum((x - x_mean) ** 2))
        slope = float(np.sum((x - x_mean) * (y - y_mean)) / den) if den != 0 else 0.0
        intercept = y_mean - slope * x_mean

        projection: List[float] = []
        what_if_baseline: List[float] = []
        for step in range(1, horizon_days + 1):
            future_idx = n - 1 + step
            forecast_val = slope * future_idx + intercept
            projection.append(round(float(forecast_val), 4))
            what_if_val = forecast_val * (1.0 + what_if_growth / 100.0)
            what_if_baseline.append(round(float(what_if_val), 4))

        return {
            "projection": projection,
            "what_if_baseline": what_if_baseline,
            "slope": float(slope),
            "intercept": float(intercept),
        }

    def forecast_time_series(
        self,
        df: pd.DataFrame,
        date_column: str,
        target_column: str,
        horizon_periods: int = 14,
        what_if_growth: float = 0.0,
    ) -> Dict[str, Any]:
        """
        Chronological time-series forecasting with strict validation, zero data leakage
        train/test evaluation, naive baseline comparison, and OLS residual prediction intervals.
        Never fabricates observations or clamps legitimate negative values.
        """
        if date_column not in df.columns:
            raise ValueError(f"Datetime column '{date_column}' not found in dataset.")
        if target_column not in df.columns:
            raise ValueError(f"Target column '{target_column}' not found in dataset.")
        if horizon_periods < 1 or horizon_periods > 365:
            raise ValueError("Forecast horizon must be between 1 and 365 periods.")

        work = pd.DataFrame({
            "ds": pd.to_datetime(df[date_column], errors="coerce"),
            "y": pd.to_numeric(df[target_column], errors="coerce"),
        })
        raw_rows = len(work)
        dropped_invalid = int((work["ds"].isna() | work["y"].isna()).sum())
        work = work.dropna(subset=["ds", "y"])

        if len(work) < 5:
            raise ValueError(
                f"Insufficient valid paired observations for time-series forecasting "
                f"(found {len(work)}, minimum required is 5)."
            )

        warnings: List[str] = []
        if dropped_invalid > 0:
            warnings.append(f"Excluded {dropped_invalid} of {raw_rows} row(s) with missing or invalid date/numeric values.")

        # Detect and aggregate duplicate timestamps transparently
        dup_timestamps = int(work["ds"].duplicated().sum())
        if dup_timestamps > 0:
            warnings.append(
                f"Aggregated {dup_timestamps} duplicate timestamp(s) using mean of '{target_column}'."
            )
            work = work.groupby("ds", as_index=False)["y"].mean()

        work = work.sort_values("ds").reset_index(drop=True)
        n = len(work)
        if n < 5:
            raise ValueError(
                f"Insufficient unique timestamps after aggregation (found {n}, minimum required is 5)."
            )

        cadence_info = _infer_cadence_and_freq(work["ds"])
        if cadence_info["missing_periods_estimate"] > 0:
            warnings.append(
                f"Detected approximately {cadence_info['missing_periods_estimate']} gap(s) larger than 1.5x the median interval ({cadence_info['median_gap_days']} days)."
            )

        y_all = work["y"].to_numpy(dtype=float)
        x_all = np.arange(n, dtype=float)
        if float(np.std(y_all)) == 0.0:
            warnings.append("Target series is constant (zero variance); trend slope is 0.")

        # Chronological holdout evaluation (no shuffling / no leakage)
        evaluation: Optional[Dict[str, Any]] = None
        if n >= 10:
            test_size = max(2, int(round(n * 0.2)))
            train_size = n - test_size
            x_tr, y_tr = x_all[:train_size], y_all[:train_size]
            x_te, y_te = x_all[train_size:], y_all[train_size:]

            x_tr_mean = float(np.mean(x_tr))
            y_tr_mean = float(np.mean(y_tr))
            sxx_tr = float(np.sum((x_tr - x_tr_mean) ** 2))
            tr_slope = float(np.sum((x_tr - x_tr_mean) * (y_tr - y_tr_mean)) / sxx_tr) if sxx_tr > 0 else 0.0
            tr_intercept = y_tr_mean - tr_slope * x_tr_mean

            y_pred_te = tr_slope * x_te + tr_intercept
            naive_val = float(y_tr[-1])
            y_naive_te = np.full_like(y_te, naive_val, dtype=float)

            model_metrics = _compute_error_metrics(y_te, y_pred_te)
            baseline_metrics = _compute_error_metrics(y_te, y_naive_te)

            beats_baseline: Optional[bool] = None
            if model_metrics["mae"] is not None and baseline_metrics["mae"] is not None:
                beats_baseline = bool(model_metrics["mae"] < baseline_metrics["mae"])

            evaluation = {
                "train_size": int(train_size),
                "test_size": int(test_size),
                "model_metrics": model_metrics,
                "naive_baseline_metrics": baseline_metrics,
                "beats_naive_baseline": beats_baseline,
                "test_series": [
                    {
                        "date": work["ds"].iloc[train_size + i].isoformat(),
                        "actual": _safe_round(float(y_te[i]), 4),
                        "predicted": _safe_round(float(y_pred_te[i]), 4),
                        "naive": _safe_round(float(y_naive_te[i]), 4),
                    }
                    for i in range(test_size)
                ],
            }
        else:
            warnings.append(
                f"Holdout evaluation skipped: {n} unique timestamps available (minimum 10 required for reliable chronological train/test split)."
            )

        # Fit final OLS linear trend on all historical observations
        x_mean = float(np.mean(x_all))
        y_mean = float(np.mean(y_all))
        sxx = float(np.sum((x_all - x_mean) ** 2))
        slope = float(np.sum((x_all - x_mean) * (y_all - y_mean)) / sxx) if sxx > 0 else 0.0
        intercept = y_mean - slope * x_mean

        residuals = y_all - (slope * x_all + intercept)
        dof = n - 2
        residual_std = float(np.sqrt(np.sum(residuals ** 2) / dof)) if dof > 0 else None
        # Only expose 95% interval if degrees of freedom >= 3 and residual variance is strictly positive
        interval_valid = residual_std is not None and dof >= 3 and residual_std > 0 and sxx > 0
        # Use conservative t-approx multiplier (exact normal 1.96 for dof >= 30, wider for small dof)
        t_crit = 1.96 if dof >= 30 else (2.262 if dof >= 9 else 2.776)

        last_date = work["ds"].iloc[-1]
        step_delta = (
            pd.DateOffset(months=1) if cadence_info["cadence"] == "monthly"
            else pd.DateOffset(months=3) if cadence_info["cadence"] == "quarterly"
            else pd.DateOffset(years=1) if cadence_info["cadence"] == "yearly"
            else pd.Timedelta(days=max(1, int(round(cadence_info["median_gap_days"] or 1))))
        )

        forecast_points: List[Dict[str, Any]] = []
        projection: List[float] = []
        what_if_baseline: List[float] = []

        for step in range(1, horizon_periods + 1):
            x_star = float(n - 1 + step)
            pred = slope * x_star + intercept
            what_if_val = pred * (1.0 + what_if_growth / 100.0)
            future_date = last_date + (step_delta * step) if isinstance(step_delta, pd.Timedelta) else last_date + pd.DateOffset(months=(step * (1 if cadence_info["cadence"] == "monthly" else 3 if cadence_info["cadence"] == "quarterly" else 12)))

            lower_95: Optional[float] = None
            upper_95: Optional[float] = None
            if interval_valid and residual_std is not None:
                pred_se = residual_std * math.sqrt(1.0 + (1.0 / n) + (((x_star - x_mean) ** 2) / sxx))
                margin = t_crit * pred_se
                lower_95 = _safe_round(pred - margin, 4)
                upper_95 = _safe_round(pred + margin, 4)

            p_round = round(float(pred), 4)
            w_round = round(float(what_if_val), 4)
            projection.append(p_round)
            what_if_baseline.append(w_round)
            forecast_points.append({
                "date": future_date.isoformat(),
                "step": step,
                "predicted": p_round,
                "what_if": w_round,
                "lower_95": lower_95,
                "upper_95": upper_95,
            })

        if not interval_valid:
            warnings.append("Uncertainty intervals omitted because residual variance or degrees of freedom are insufficient.")

        historical_points = [
            {"date": work["ds"].iloc[i].isoformat(), "actual": _safe_round(float(y_all[i]), 4)}
            for i in range(n)
        ]

        return {
            "model_name": "OLS Linear Trend",
            "baseline_name": "Naive Last-Value",
            "date_column": date_column,
            "target_column": target_column,
            "observations_used": int(n),
            "dropped_invalid_rows": dropped_invalid,
            "duplicate_timestamps_aggregated": dup_timestamps,
            "cadence": cadence_info["cadence"],
            "median_gap_days": cadence_info["median_gap_days"],
            "missing_periods_estimate": cadence_info["missing_periods_estimate"],
            "horizon_periods": int(horizon_periods),
            "what_if_growth": float(what_if_growth),
            "slope": _safe_round(slope, 6),
            "intercept": _safe_round(intercept, 4),
            "interval_valid": interval_valid,
            "evaluation": evaluation,
            "warnings": warnings,
            "historical": historical_points,
            "forecast": forecast_points,
            # Backward-compatible flat arrays
            "projection": projection,
            "what_if_baseline": what_if_baseline,
        }

    def kmeans_clustering(self, data_points: List[float], k: int = 3) -> Dict[str, Any]:
        """Backward-compatible single-feature clustering delegating to multivariate implementation."""
        df = pd.DataFrame({"value": data_points})
        return self.kmeans_multivariate(df=df, feature_columns=["value"], k=k)

    def kmeans_multivariate(
        self,
        df: pd.DataFrame,
        feature_columns: List[str],
        k: int = 3,
        random_state: int = 42,
    ) -> Dict[str, Any]:
        """
        Reproducible scaled K-Means clustering on user-selected numeric features.
        Uses neutral cluster identifiers (no fabricated business/customer segment labels).
        """
        if not feature_columns:
            raise ValueError("Select at least one numeric feature column for clustering.")
        missing_cols = [c for c in feature_columns if c not in df.columns]
        if missing_cols:
            raise ValueError(f"Feature column(s) not found in dataset: {', '.join(missing_cols)}.")

        if k < 2:
            raise ValueError("Cluster count k must be at least 2.")

        work = df[feature_columns].copy()
        for col in feature_columns:
            work[col] = pd.to_numeric(work[col], errors="coerce")

        # Validate that every requested feature actually has numeric values
        non_numeric_cols = [c for c in feature_columns if work[c].notna().sum() == 0]
        if non_numeric_cols:
            raise ValueError(
                f"Feature column(s) contain no valid numeric values: {', '.join(non_numeric_cols)}."
            )

        rows_before = len(work)
        work = work.dropna(subset=feature_columns)
        dropped_rows = rows_before - len(work)

        # Reject zero-variance features (cannot contribute meaningful separation)
        variances = work[feature_columns].var(ddof=0)
        zero_var_cols = [c for c in feature_columns if pd.isna(variances[c]) or float(variances[c]) == 0.0]
        if zero_var_cols:
            raise ValueError(
                f"Feature column(s) have zero variance and cannot be clustered: {', '.join(zero_var_cols)}."
            )

        n_samples = len(work)
        if n_samples < 4 or k >= n_samples:
            raise ValueError(
                f"Insufficient valid rows ({n_samples}) for k={k} clusters. "
                f"Need at least 4 valid rows and strictly more rows than clusters (k < n)."
            )

        X_raw = work[feature_columns].to_numpy(dtype=float)
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X_raw)

        # Also validate distinct points >= k
        n_unique_pts = int(np.unique(np.round(X_scaled, 10), axis=0).shape[0])
        if n_unique_pts < k:
            raise ValueError(
                f"Only {n_unique_pts} distinct feature combination(s) exist; cannot form k={k} distinct clusters."
            )

        km = KMeans(n_clusters=k, n_init=10, random_state=random_state)
        labels_arr = km.fit_predict(X_scaled)
        unique_labels = np.unique(labels_arr)

        # Silhouette score only mathematically valid when 2 <= n_labels <= n_samples - 1.
        # Bound pairwise distance matrix memory with reproducible sampling for large datasets.
        from app.core.config import settings as _settings
        sil_cap = max(10, int(getattr(_settings, "SILHOUETTE_MAX_SAMPLES", 1000)))
        sil_score: Optional[float] = None
        sil_sampled = False
        sil_sample_size = 0
        if 2 <= len(unique_labels) < n_samples:
            sil_sampled = n_samples > sil_cap
            sil_sample_size = sil_cap if sil_sampled else n_samples
            sil_score = _safe_round(
                float(
                    silhouette_score(
                        X_scaled,
                        labels_arr,
                        sample_size=sil_cap if sil_sampled else None,
                        random_state=random_state if sil_sampled else None,
                    )
                ),
                4,
            )

        # PCA 2D coordinates strictly for visualization when >= 2 features exist
        pca_coords: Optional[np.ndarray] = None
        pca_variance: Optional[List[float]] = None
        if len(feature_columns) >= 2:
            pca = PCA(n_components=2, random_state=random_state)
            pca_coords = pca.fit_transform(X_scaled)
            pca_variance = [round(float(v), 4) for v in pca.explained_variance_ratio_.tolist()]

        # Cluster summaries in original feature units (neutral names)
        cluster_summaries: List[Dict[str, Any]] = []
        labels_map: Dict[str, str] = {}
        for cid in sorted(int(c) for c in unique_labels):
            mask = labels_arr == cid
            subset = work.iloc[np.where(mask)[0]]
            label_name = f"Cluster {cid}"
            labels_map[str(cid)] = label_name
            feature_stats: Dict[str, Dict[str, Optional[float]]] = {}
            for col in feature_columns:
                s = subset[col]
                feature_stats[col] = {
                    "mean": _safe_round(float(s.mean()), 4),
                    "median": _safe_round(float(s.median()), 4),
                    "min": _safe_round(float(s.min()), 4),
                    "max": _safe_round(float(s.max()), 4),
                }
            cluster_summaries.append({
                "cluster_id": cid,
                "label": label_name,
                "size": int(mask.sum()),
                "percentage": _safe_round(float(mask.sum()) / n_samples * 100.0, 2),
                "features": feature_stats,
            })

        # Unscaled centroids in original units
        centroids_raw = scaler.inverse_transform(km.cluster_centers_)
        centroids_out = [
            {feature_columns[j]: _safe_round(float(centroids_raw[i, j]), 4) for j in range(len(feature_columns))}
            for i in range(centroids_raw.shape[0])
        ]

        # Cap returned scatter points cleanly with explicit sampling flag for huge datasets
        max_points = 500
        sampled = n_samples > max_points
        if sampled:
            rng = np.random.default_rng(random_state)
            sample_idx = np.sort(rng.choice(n_samples, size=max_points, replace=False))
        else:
            sample_idx = np.arange(n_samples)

        assignments: List[Dict[str, Any]] = []
        for idx in sample_idx:
            cid = int(labels_arr[idx])
            row_idx = int(work.index[idx])
            item: Dict[str, Any] = {
                "row_index": row_idx,
                "cluster_id": cid,
                "label": labels_map[str(cid)],
                "values": {c: _safe_round(float(X_raw[idx, j]), 4) for j, c in enumerate(feature_columns)},
            }
            if len(feature_columns) == 1:
                item["value"] = _safe_round(float(X_raw[idx, 0]), 4)
            if pca_coords is not None:
                item["pc1"] = _safe_round(float(pca_coords[idx, 0]), 4)
                item["pc2"] = _safe_round(float(pca_coords[idx, 1]), 4)
            assignments.append(item)

        return {
            "algorithm": "K-Means (StandardScaler)",
            "random_state": random_state,
            "k": int(k),
            "feature_columns": feature_columns,
            "samples_used": int(n_samples),
            "dropped_missing_rows": int(dropped_rows),
            "inertia": _safe_round(float(km.inertia_), 4),
            "silhouette_score": sil_score,
            "silhouette_sampled": sil_sampled,
            "silhouette_sample_size": int(sil_sample_size),
            "evaluation_note": (
                f"Unsupervised clustering measures separation (silhouette computed on a reproducible sample of {sil_sample_size} of {n_samples} rows), not prediction accuracy."
                if sil_sampled
                else "Unsupervised clustering measures separation (silhouette), not prediction accuracy."
            ),
            "pca_used": pca_coords is not None,
            "pca_explained_variance_ratio": pca_variance,
            "cluster_summaries": cluster_summaries,
            "centroids": centroids_out,
            "labels": labels_map,
            "assignments": assignments,
            "assignments_sampled": sampled,
            "assignments_total_rows": int(n_samples),
        }


ml_engine_service = MLEngineService()
