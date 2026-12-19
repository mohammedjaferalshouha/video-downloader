"""قراءة وكتابة إعدادات التطبيق من مسار محدد."""

from __future__ import annotations

import json
import os
from typing import Any


def load_configuration(path: str, default: dict[str, Any]) -> dict[str, Any]:
    """إرجاع إعدادات سليمة حتى لو كان الملف غير موجود أو تالفاً."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        if isinstance(loaded, dict):
            return {**default, **loaded}
    except (OSError, json.JSONDecodeError):
        pass
    return dict(default)


def save_configuration(path: str, config: dict[str, Any]) -> None:
    """حفظ الإعدادات بصورة ذرية لتجنب ملف جزئي عند الإغلاق المفاجئ."""
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    temporary_path = f"{path}.tmp"
    with open(temporary_path, "w", encoding="utf-8") as handle:
        json.dump(config, handle, indent=4, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary_path, path)
