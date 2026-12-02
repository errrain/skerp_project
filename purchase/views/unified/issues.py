# purchase/views/unified/issues.py

from datetime import date, datetime, timedelta
from types import SimpleNamespace

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from master.models import Warehouse
from purchase.models import UnifiedIssue, UnifiedReceipt, UnifiedReceiptLine

from ._common import _ensure_vendor_scope, _get_cat, get_next_lot


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║                           출고(창고이동) 목록 / 등록                      ║
# ╚══════════════════════════════════════════════════════════════════════════╝
@require_http_methods(["GET"])
def issue_list(request):
    """
    통합 출고(이동) 목록
    - CHEM: 서브 LOT 단위(실제 UnifiedReceiptLine 존재)
    - NF/SUP: 헤더 LOT 단일 관리 → 서브라인이 없으면 헤더를 '가상 라인' 1개로 만들어 내려줌
    기본 현재창고:
      CHEM/NF -> sk_wh_6,  SUP -> sk_wh_3
    """
    cat = _get_cat(request)

    # 기간(최근 7일 기본)
    today = date.today()
    default_from = today - timedelta(days=7)
    raw_from = (request.GET.get("date_from") or "").strip()
    raw_to   = (request.GET.get("date_to") or "").strip()

    try:
        date_from = date.fromisoformat(raw_from) if raw_from else default_from
    except ValueError:
        date_from = default_from
    try:
        date_to = date.fromisoformat(raw_to) if raw_to else today
    except ValueError:
        date_to = today

    # 필터
    q          = (request.GET.get("q") or "").strip()
    wh_code_in = (request.GET.get("wh") or "").strip()
    use_status = (request.GET.get("use_status") or "").strip()
    allowed_status = {"미사용", "부분사용", "사용완료"}

    # 카테고리별 현재창고 기본값
    if cat in ("CHEM", "NF"):
        default_wh_code = "sk_wh_6"   # 도금 약품 창고
    elif cat == "SUP":
        default_wh_code = "sk_wh_3"   # 도금 C동창고
    else:
        default_wh_code = ""
    effective_wh = wh_code_in or default_wh_code

    # 헤더 조회
    header_qs = (
        UnifiedReceipt.objects
        .select_related("warehouse", "vendor")
        .filter(
            category=cat, is_active=True, is_deleted=False,
            date__gte=date_from, date__lte=date_to,
        )
        .order_by("-date", "-id")
    )
    # 외부사용자 벤더 제한
    if not getattr(request.user, "is_internal", False):
        vendor_id = getattr(getattr(request.user, "vendor", None), "id", None)
        header_qs = header_qs.filter(vendor_id=vendor_id) if vendor_id else header_qs.none()

    headers = list(header_qs)
    receipt_ids = [h.id for h in headers] or [0]

    # 서브라인 조회(있을 때)
    lines_by_receipt: dict[int, list[UnifiedReceiptLine]] = {}
    if receipt_ids:
        line_qs = (
            UnifiedReceiptLine.objects
            .select_related("warehouse", "receipt", "receipt__warehouse")
            .filter(receipt_id__in=receipt_ids)
            .order_by("sub_seq", "id")
        )
        # 현재창고 필터: 라인 창고가 있으면 그 창고, 없으면 헤더 창고
        if effective_wh:
            line_qs = line_qs.filter(
                Q(warehouse__warehouse_id=effective_wh) |
                Q(warehouse__isnull=True, receipt__warehouse__warehouse_id=effective_wh)
            )
        if use_status in allowed_status:
            line_qs = line_qs.filter(use_status=use_status)

        for ln in line_qs:
            lines_by_receipt.setdefault(ln.receipt_id, []).append(ln)

    # 화면 아이템 구성
    items = []
    q_lower = q.lower()
    for h in headers:
        h.product_display = h.item_name_snapshot or "-"
        sub_lines = lines_by_receipt.get(h.id)

        if cat == "CHEM":
            # 약품은 서브라인 반드시 있어야 출력
            if not sub_lines:
                continue
        else:
            # NF/SUP: 서브라인 없으면 헤더 기준으로 '가상 라인' 1개 생성
            if not sub_lines:
                # 헤더 창고가 현재창고와 다르면 스킵
                header_is_in_wh = (h.warehouse and h.warehouse.warehouse_id == effective_wh)
                if not header_is_in_wh:
                    continue
                # 가상 라인(템플릿 호환용). id=0 → 이동 버튼은 당장 비활성 쪽으로 처리됨(다음 단계에 header move 지원)
                pseudo = SimpleNamespace(
                    id=0,
                    sub_lot=h.receipt_lot,
                    qty=h.qty,
                    use_status="미사용",
                    warehouse=None,   # 템플릿에서 없으면 헤더창고를 표시
                )
                sub_lines = [pseudo]

        # 품명 검색
        if q and q_lower not in h.product_display.lower():
            continue

        h.sub_lines = sub_lines
        items.append(h)

    # 페이징
    paginator = Paginator(items, 20)
    page_obj = paginator.get_page(request.GET.get("page") or 1)

    # page 제외 쿼리스트링
    qd = request.GET.copy()
    qd.pop("page", None)
    querystring = qd.urlencode()

    # 창고 목록 + 목적지 기본값
    warehouses = list(Warehouse.objects.filter(is_deleted="N").order_by("warehouse_id"))
    DEFAULT_DEST_CODE = "sk_wh_9"
    default_dest_id = None
    for w in warehouses:
        if getattr(w, "warehouse_id", "") == DEFAULT_DEST_CODE:
            default_dest_id = w.id
            break
    if default_dest_id is None and warehouses:
        default_dest_id = warehouses[0].id

    context = {
        "cat": cat,
        "items": page_obj.object_list,
        "page_obj": page_obj,
        "querystring": querystring,
        "warehouses": warehouses,
        "default_dest_id": default_dest_id,
        "today": today,
        "filter": {
            "q": q,
            "date_from": date_from.isoformat() if date_from else "",
            "date_to": date_to.isoformat() if date_to else "",
            "wh": effective_wh,
            "use_status": use_status,
        },
        "selected_wh": effective_wh,
    }
    return render(request, "purchase/unified/issues/list.html", context)


@require_http_methods(["POST"])
@login_required
@transaction.atomic
def issue_add(request):
    """
    필수 POST:
      cat, receipt_id, to_warehouse_id, date(YYYY-MM-DD), qty(전량 이동 권장)
      remark? (선택), is_used_at_issue? (선택: 'on')
    """
    cat = _get_cat(request)
    try:
        receipt = get_object_or_404(
            UnifiedReceipt, pk=int(request.POST["receipt_id"]), is_deleted=False
        )
        if not _ensure_vendor_scope(request.user, receipt.vendor_id):
            return HttpResponseForbidden("Vendor scope violation")

        qty = int(request.POST["qty"])
        if qty <= 0:
            return HttpResponseBadRequest("qty must be > 0")

        if qty != receipt.qty:
            return HttpResponseBadRequest("Only full-quantity move is allowed at this phase")

        to_wh = Warehouse.objects.get(pk=int(request.POST["to_warehouse_id"]))
        if to_wh.id == receipt.warehouse_id:
            return HttpResponseBadRequest("from/to warehouse must be different")

        idate_str = (request.POST.get("date") or "").strip() or datetime.now().strftime("%Y-%m-%d")
        idate = datetime.strptime(idate_str, "%Y-%m-%d").date()

    except Exception as e:
        return HttpResponseBadRequest(f"Invalid payload: {e}")

    lot = get_next_lot("OT", idate)

    UnifiedIssue.objects.create(
        receipt_lot=lot,
        date=idate,
        qty=qty,
        remark=(request.POST.get("remark") or "").strip(),
        created_by=request.user,
        category=cat,
        receipt=receipt,
        from_warehouse_id=receipt.warehouse_id,
        to_warehouse=to_wh,
        is_used_at_issue=bool(request.POST.get("is_used_at_issue")),
    )

    receipt.warehouse_id = to_wh.id
    receipt.save(update_fields=["warehouse"])

    messages.success(request, f"[{cat}] 창고이동 등록 완료 · LOT={lot}")
    return redirect(f"{request.path}?cat={cat}")
