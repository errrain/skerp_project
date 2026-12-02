# purchase/views/unified/returns.py

from datetime import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from purchase.models import UnifiedReceipt, UnifiedReturn

from ._common import _ensure_vendor_scope, _get_cat, get_next_lot


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║                              반품 목록 / 등록                             ║
# ╚══════════════════════════════════════════════════════════════════════════╝
@require_http_methods(["GET"])
def return_list(request):
    cat = _get_cat(request)
    qs = (
        UnifiedReturn.objects.select_related("receipt", "from_warehouse")
        .filter(category=cat)
    )

    if not getattr(request.user, "is_internal", False):
        user_vendor_id = getattr(getattr(request.user, "vendor", None), "id", None)
        if not user_vendor_id:
            return HttpResponseForbidden("No vendor bound to user")
        qs = qs.filter(receipt__vendor_id=user_vendor_id)

    lot_kw = (request.GET.get("lot") or "").strip()
    wh_from = (request.GET.get("from_warehouse_id") or "").strip()
    date_f = (request.GET.get("date_from") or "").strip()
    date_t = (request.GET.get("date_to") or "").strip()

    if lot_kw:
        qs = qs.filter(receipt_lot__icontains=lot_kw)
    if wh_from.isdigit():
        qs = qs.filter(from_warehouse_id=int(wh_from))
    if date_f:
        qs = qs.filter(date__gte=date_f)
    if date_t:
        qs = qs.filter(date__lte=date_t)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "purchase/unified/returns/list.html",
        {
            "cat": cat,
            "page_obj": page_obj,
            "page_range": paginator.get_elided_page_range(number=page_obj.number),
            "filter": request.GET,
        },
    )


@require_http_methods(["POST"])
@login_required
@transaction.atomic
def return_add(request):
    """
    필수 POST:
      cat, receipt_id, date(YYYY-MM-DD)
      remark? (선택) reason_code? (선택)
    """
    cat = _get_cat(request)
    try:
        receipt = get_object_or_404(
            UnifiedReceipt, pk=int(request.POST["receipt_id"]), is_deleted=False
        )
        if not _ensure_vendor_scope(request.user, receipt.vendor_id):
            return HttpResponseForbidden("Vendor scope violation")

        qty = receipt.qty

        rdate_str = (request.POST.get("date") or "").strip() or datetime.now().strftime("%Y-%m-%d")
        rdate = datetime.strptime(rdate_str, "%Y-%m-%d").date()

    except Exception as e:
        return HttpResponseBadRequest(f"Invalid payload: {e}")

    lot = get_next_lot("OT", rdate)

    UnifiedReturn.objects.create(
        receipt_lot=lot,
        date=rdate,
        qty=qty,
        remark=(request.POST.get("remark") or "").strip(),
        created_by=request.user,
        category=cat,
        receipt=receipt,
        from_warehouse_id=receipt.warehouse_id,
        reason_code=(request.POST.get("reason_code") or "").strip(),
    )

    receipt.is_active = False
    receipt.is_deleted = True
    receipt.save(update_fields=["is_active", "is_deleted"])

    messages.success(request, f"[{cat}] 반품 등록 완료 · LOT={lot}")
    return redirect(f"{request.path}?cat={cat}")
