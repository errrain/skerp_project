# purchase/views/unified/_common.py
"""공통 헬퍼/상수 (여러 기능 모듈에서 공유)."""

from django.db import connection

from purchase.models import CATEGORY_CHOICES


# 서비스 함수(없어도 ImportError 나지 않게 안전 로딩)
try:
    from purchase.services import (
        apply_usage_line as service_apply_usage_line,
        apply_usage_receipt as service_apply_usage_receipt,
    )
except Exception:
    service_apply_usage_line = None
    service_apply_usage_receipt = None


# 비철(앱명 nonferrous, 모델명은 Chemical/ChemicalPrice)
try:
    from nonferrous.models import Chemical as NFItem, ChemicalPrice as NFPrice
except Exception:
    NFItem, NFPrice = None, None


# 부자재
try:
    from submaterial.models import Submaterial, SubmaterialPrice
except Exception:
    Submaterial, SubmaterialPrice = None, None


# ──────────────────────────────────────────────────────────────────────────────
# LOT 헬퍼 (단일 정의)
# ──────────────────────────────────────────────────────────────────────────────
try:
    from utils.lot import get_next_lot
except Exception:
    try:
        from core.utils.lot import get_next_lot
    except Exception:
        from lot import get_next_lot  # 최후 fallback


# ──────────────────────────────────────────────────────────────────────────────
# 내부 유틸
# ──────────────────────────────────────────────────────────────────────────────
def _get_cat(request):
    """CHEM | NF | SUP 중 하나를 반환 (기본 CHEM)."""
    cat = (request.GET.get("cat") or request.POST.get("cat") or "").upper()
    valid = {c for c, _ in CATEGORY_CHOICES}
    return cat if cat in valid else "CHEM"


def _ensure_vendor_scope(user, vendor_id: int) -> bool:
    """
    접근 정책:
      - 내부 사용자(is_internal=True): 모든 vendor OK
      - 외부 사용자: 본인 vendor 만 허용
    """
    is_internal = getattr(user, "is_internal", False)
    if is_internal:
        return True
    user_vendor_id = getattr(getattr(user, "vendor", None), "id", None)
    return bool(user_vendor_id and int(user_vendor_id) == int(vendor_id))


def _qs_sql(qs):
    """QuerySet SQL 문자열을 최대한 안전하게 추출."""
    try:
        return str(qs.query)
    except Exception:
        list(qs[:1])
        try:
            return connection.queries[-1]["sql"]
        except Exception:
            return "(cannot introspect SQL)"
