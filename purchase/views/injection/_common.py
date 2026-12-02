# purchase/views/injection/_common.py
"""공통 헬퍼/상수 (여러 기능 모듈에서 공유)."""

from __future__ import annotations

import logging
from datetime import date

from django.conf import settings
from django.utils import timezone


logger = logging.getLogger("purchase.views.injection")  # 분리 전 로거 이름 유지


# ─────────────────────────────────────────────────────────────────────────────
# 상수/유틸
# ─────────────────────────────────────────────────────────────────────────────

# 기본 입고창고 코드(사출품 전용)
DEFAULT_WH_CODE = "sk_wh_5"


def _today_local() -> date:
    try:
        if getattr(settings, "USE_TZ", False):
            return timezone.localdate()
        return date.today()
    except Exception:
        return date.today()
