from datetime import date, datetime
from typing import Any

import pandas as pd

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_excel_value(val: Any) -> Any:
    """
    Neutralizes spreadsheet formula injection in untrusted string cells by prefixing
    dangerous leading characters with an apostrophe, while preserving legitimate
    numeric, boolean, date, and null values untouched.
    """
    if val is None or isinstance(val, (bool, int, float, date, datetime)):
        if isinstance(val, float) and pd.isna(val):
            return None
        return val
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(val, str) and val.startswith(_FORMULA_PREFIXES):
        return "'" + val
    return val


def sanitize_dataframe_for_excel(df: pd.DataFrame) -> pd.DataFrame:
    """Returns a copy of df with text columns neutralized against Excel formula injection."""
    safe = df.copy()
    for col in safe.columns:
        if safe[col].dtype == object or pd.api.types.is_string_dtype(safe[col]):
            safe[col] = safe[col].map(sanitize_excel_value)
    return safe
