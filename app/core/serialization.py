from typing import Any

import numpy as np


def convert_types(obj: Any) -> Any:
    """Coerce numpy scalar types so responses serialize cleanly to JSON."""
    if isinstance(obj, (np.integer, np.int64, np.int32)):
        return int(obj)
    if isinstance(obj, (np.floating, np.float64, np.float32)):
        return float(obj)
    if isinstance(obj, dict):
        return {key: convert_types(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [convert_types(item) for item in obj]
    return obj
