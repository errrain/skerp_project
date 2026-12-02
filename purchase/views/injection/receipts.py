# purchase/views/injection/receipts.py

from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from io import StringIO
from typing import Optional

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import (
    Case,
    CharField,
    Exists,
    Max,
    OuterRef,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import TruncDate
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.timezone import now
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from master.models import Warehouse
from injectionorder.models import FlowStatus, InjectionOrder
from partnerorder.models import PartnerShipmentGroup, PartnerShipmentLine
from purchase.models import InjectionReceipt, InjectionReceiptLine
from quality.inspections.models import (
    IncomingInspection,
    IncomingInspectionDetail,
    QCStatus,
)

from ._common import _today_local, DEFAULT_WH_CODE, logger


PAGE_SIZE = 20  # 리스트 페이징 크기


def _date_7days_window() -> tuple[date, date]:
    """(from, to) = (오늘-7일, 오늘)"""
    to_d = _today_local()
    from_d = to_d - timedelta(days=7)
    return from_d, to_d


def _next_receipt_lot(d: date) -> str:
    """헤더 LOT: IN + YYYYMMDD + 3자리"""
    prefix = d.strftime("IN%Y%m%d")
    last = (
        InjectionReceipt.objects
        .filter(receipt_lot__startswith=prefix)
        .order_by("-id")
        .values_list("receipt_lot", flat=True)
        .first()
    )
    if last and len(last) > len(prefix) and last[len(prefix):].isdigit():
        seq = int(last[len(prefix):]) + 1
    else:
        seq = 1
    return f"{prefix}{seq:03d}"


def _get_default_wh() -> Optional[Warehouse]:
    return (
        Warehouse.objects
        .filter(is_deleted="N", warehouse_id=DEFAULT_WH_CODE)
        .first()
        or Warehouse.objects.filter(is_deleted="N").order_by("id").first()
    )


def _resolve_receipt_warehouse(request) -> Optional[Warehouse]:
    qs = Warehouse.objects.filter(is_deleted="N")
    code = (request.POST.get("warehouse_code") or "").strip()
    if code:
        wh = qs.filter(warehouse_id=code).first()
        if wh:
            return wh
    wh = qs.filter(warehouse_id=DEFAULT_WH_CODE).first()
    if wh:
        return wh
    return qs.order_by("id").first()


def _sync_receipt_header_warehouse(receipt: InjectionReceipt):
    """
    모든 라인의 창고가 동일하면 헤더 창고를 그 값으로 동기화.
    혼재되어 있으면 헤더는 그대로 둔다(표시/레거시 호환).
    """
    qs = InjectionReceiptLine.objects.filter(receipt=receipt).values_list('warehouse_id', flat=True)
    wh_ids = list(qs)
    if not wh_ids:
        return
    uniq = set(wh_ids)
    if len(uniq) == 1:
        only_id = next(iter(uniq))
        if receipt.warehouse_id != only_id:
            receipt.warehouse_id = only_id
            receipt.save(update_fields=['warehouse'])


# ─────────────────────────────────────────────────────────────────────────────
# Subquery: 최신 검사 상태/일시, 최신 입고 LOT
# ─────────────────────────────────────────────────────────────────────────────
_latest_insp_status = (
    IncomingInspection.objects
    .filter(order=OuterRef("pk"))
    .order_by("-created_at", "-id")
    .values("status")[:1]
)


_latest_insp_date = (
    IncomingInspection.objects
    .filter(order=OuterRef("pk"))
    .order_by("-created_at", "-id")
    .values("inspection_date")[:1]
)


_latest_receipt_lot = (
    InjectionReceipt.objects
    .filter(order=OuterRef("pk"))
    .order_by("-created_at", "-id")
    .values("receipt_lot")[:1]
)


# ─────────────────────────────────────────────────────────────────────────────
# 공통: 주문 리스트 쿼리 + 필터 + 기본 날짜(오늘-7 ~ 오늘)
# ─────────────────────────────────────────────────────────────────────────────
def _build_receipt_order_queryset(request, for_export: bool = False):
    """
    리스트/엑셀 공통 쿼리 구성.
    - 기본 필터: 진행상태 PRT/RCV & dlt_yn='N'
    - 검색 파라미터 적용
    - 날짜 필터 기본값: 제공 안 되었을 때 '오늘-7일 ~ 오늘'
    """
    has_receipt = Exists(
        InjectionReceipt.objects.filter(order=OuterRef("pk"), is_deleted=False)
    )

    qs = (
        InjectionOrder.objects
        .filter(flow_status__in=[FlowStatus.PRT, FlowStatus.RCV], dlt_yn="N")
        .select_related("vendor")
        .prefetch_related("items")
        .annotate(
            qty_sum=Sum("items__quantity"),
            latest_insp_status=Subquery(_latest_insp_status),
            latest_insp_date=Subquery(_latest_insp_date),
            latest_receipt_lot=Subquery(_latest_receipt_lot),
            shipping_date=TruncDate("shipping_registered_at"),
            insp_status_display=Case(
                When(latest_insp_status__in=[QCStatus.PASS, "PASS", "합격"], then=Value("합격")),
                When(latest_insp_status__in=[QCStatus.FAIL, "FAIL", "불합격"], then=Value("불합격")),
                When(latest_insp_status__in=[QCStatus.HOLD, "HOLD", "보류"], then=Value("보류")),
                When(latest_insp_status__in=[QCStatus.DRAFT, "DRAFT", "대기"], then=Value("대기")),
                default=Value("-"),
                output_field=CharField(),
            ),
            status_display=Case(
                When(has_receipt, then=Value("입고완료")),
                default=Value("입고대기"),
                output_field=CharField(),
            ),
        )
        .order_by("-latest_insp_date", "-id")
    )

    # 파라미터
    vendor          = (request.GET.get("vendor") or "").strip()
    product         = (request.GET.get("product") or "").strip()
    order_date_from = (request.GET.get("order_date_from") or "").strip()
    order_date_to   = (request.GET.get("order_date_to") or "").strip()
    insp_date_from  = (request.GET.get("insp_date_from") or "").strip()
    insp_date_to    = (request.GET.get("insp_date_to") or "").strip()
    status          = (request.GET.get("status") or "").strip()

    # 기본 날짜(오늘-7 ~ 오늘) 적용: 사용자가 아무것도 안 준 경우만
    odf_default, odt_default = _date_7days_window()
    idf_default, idt_default = odf_default, odt_default  # 검사도 동일 기준

    use_order_default = not order_date_from and not order_date_to
    use_insp_default  = not insp_date_from and not insp_date_to

    if vendor:
        qs = qs.filter(vendor__name__icontains=vendor)
    if product:
        qs = qs.filter(items__injection__name__icontains=product)

    if use_order_default:
        qs = qs.filter(order_date__range=[odf_default, odt_default])
    else:
        if order_date_from:
            qs = qs.filter(order_date__gte=order_date_from)
        if order_date_to:
            qs = qs.filter(order_date__lte=order_date_to)

    if use_insp_default:
        qs = qs.filter(latest_insp_date__range=[idf_default, idt_default])
    else:
        if insp_date_from:
            qs = qs.filter(latest_insp_date__gte=insp_date_from)
        if insp_date_to:
            qs = qs.filter(latest_insp_date__lte=insp_date_to)

    if status in ("입고대기", "입고완료"):
        qs = qs.filter(status_display=status)

    # 템플릿/엑셀에서 현재 필터 값을 알 수 있도록 반환용 dict 구성
    filter_ctx = {
        "vendor": vendor,
        "product": product,
        "order_date_from": order_date_from or odf_default.strftime("%Y-%m-%d"),
        "order_date_to":   order_date_to   or odt_default.strftime("%Y-%m-%d"),
        "insp_date_from":  insp_date_from  or idf_default.strftime("%Y-%m-%d"),
        "insp_date_to":    insp_date_to    or idt_default.strftime("%Y-%m-%d"),
        "status": status,
    }
    return qs.distinct(), filter_ctx


# ─────────────────────────────────────────────────────────────────────────────
# 입고 목록 (주문 단위)
# ─────────────────────────────────────────────────────────────────────────────
@require_http_methods(["GET"])
def receipt_list(request):
    """
    사출 입고 목록(주문단위)
    - 기존 로직 유지 + 페이징 + 기본 날짜 필터(오늘-7 ~ 오늘)
    """
    qs, filter_ctx = _build_receipt_order_queryset(request)

    paginator = Paginator(qs, PAGE_SIZE)
    page_number = request.GET.get("page") or 1
    page_obj = paginator.get_page(page_number)

    # 페이징 번호(±2) + querystring(엑셀/페이징 유지)
    num = page_obj.number
    start = max(1, num - 2)
    end = min(paginator.num_pages, num + 2)
    page_range = range(start, end + 1)

    qd = request.GET.copy()
    querystring = qd.urlencode()  # 엑셀 버튼에서 그대로 사용
    qd.pop("page", None)
    querystring_wo_page = qd.urlencode()

    return render(request, "purchase/injection/receipts/list.html", {
        "page_obj": page_obj,
        "page_range": page_range,
        "today": _today_local(),
        "filter": filter_ctx,
        "querystring": querystring,
        "querystring_wo_page": querystring_wo_page,
    })


# 기존 템플릿/URL에서 사용 중인 이름이 'inj_receipt_list' 이면 아래 alias 로 호환
inj_receipt_list = receipt_list


# ─────────────────────────────────────────────────────────────────────────────
# 엑셀(CSV) 다운로드 – 현재 검색조건 유지
# ─────────────────────────────────────────────────────────────────────────────
@require_GET
def inj_receipt_export(request):
    """
    사출 입고 목록 CSV 내보내기
    - 인코딩: UTF-8 with BOM (Excel 한글 깨짐 방지)
    - prefetch_related() 이후 iterator() 사용 시 chunk_size 필수
    """
    has_receipt = Exists(
        InjectionReceipt.objects.filter(order=OuterRef("pk"), is_deleted=False)
    )

    qs = (
        InjectionOrder.objects
        .filter(flow_status__in=[FlowStatus.PRT, FlowStatus.RCV], dlt_yn="N")
        .select_related("vendor")
        .prefetch_related("items")
        .annotate(
            qty_sum=Sum("items__quantity"),
            latest_insp_status=Subquery(_latest_insp_status),
            latest_insp_date=Subquery(_latest_insp_date),
            latest_receipt_lot=Subquery(_latest_receipt_lot),
            shipping_date=TruncDate("shipping_registered_at"),
            insp_status_display=Case(
                When(latest_insp_status__in=[QCStatus.PASS, "PASS", "합격"], then=Value("합격")),
                When(latest_insp_status__in=[QCStatus.FAIL, "FAIL", "불합격"], then=Value("불합격")),
                When(latest_insp_status__in=[QCStatus.HOLD, "HOLD", "보류"], then=Value("보류")),
                When(latest_insp_status__in=[QCStatus.DRAFT, "DRAFT", "대기"], then=Value("대기")),
                default=Value("-"),
                output_field=CharField(),
            ),
            status_display=Case(
                When(has_receipt, then=Value("입고완료")),
                default=Value("입고대기"),
                output_field=CharField(),
            ),
        )
        .order_by("-latest_insp_date", "-id")
    )

    # 동일한 필터 적용
    vendor          = (request.GET.get("vendor") or "").strip()
    product         = (request.GET.get("product") or "").strip()
    order_date_from = (request.GET.get("order_date_from") or "").strip()
    order_date_to   = (request.GET.get("order_date_to") or "").strip()
    insp_date_from  = (request.GET.get("insp_date_from") or "").strip()
    insp_date_to    = (request.GET.get("insp_date_to") or "").strip()
    status          = (request.GET.get("status") or "").strip()

    if vendor:
        qs = qs.filter(vendor__name__icontains=vendor)
    if product:
        qs = qs.filter(items__injection__name__icontains=product)
    if order_date_from:
        qs = qs.filter(order_date__gte=order_date_from)
    if order_date_to:
        qs = qs.filter(order_date__lte=order_date_to)
    if insp_date_from:
        qs = qs.filter(latest_insp_date__gte=insp_date_from)
    if insp_date_to:
        qs = qs.filter(latest_insp_date__lte=insp_date_to)
    if status in ("입고대기", "입고완료"):
        qs = qs.filter(status_display=status)

    # CSV 작성 (UTF-8 with BOM)
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["발주LOT", "발주처", "품명", "수량", "발주일", "배송일", "검사일", "검사결과", "상태", "입고헤더LOT"])

    for o in qs.iterator(chunk_size=1000):
        first = getattr(o, "items", None)
        first = first.first() if first is not None else None
        item_name = (
            (getattr(getattr(first, "injection", None), "name", None) if first else None)
            or getattr(getattr(o, "product", None), "name", None)
            or getattr(o, "product_name", None)
            or getattr(o, "item_name", None)
            or "-"
        )

        writer.writerow([
            o.order_lot or "",
            getattr(o.vendor, "name", "") or "",
            item_name,
            (o.qty_sum or 0),
            o.order_date.strftime("%Y-%m-%d") if o.order_date else "",
            o.shipping_date.strftime("%Y-%m-%d") if o.shipping_date else "",
            o.latest_insp_date.strftime("%Y-%m-%d") if o.latest_insp_date else "",
            o.insp_status_display or "-",
            o.status_display or "-",
            o.latest_receipt_lot or "",
        ])

    csv_data = buffer.getvalue()
    buffer.close()

    bom = "\ufeff"  # BOM
    filename = f"injection_receipts_{_today_local().strftime('%Y%m%d')}.csv"
    resp = HttpResponse(
        (bom + csv_data),
        content_type="text/csv; charset=utf-8",
    )
    resp["Content-Disposition"] = f'attachment; filename="{filename}"; filename*=UTF-8\'\'{filename}'
    return resp


# ─────────────────────────────────────────────────────────────────────────────
# 입고 저장 (주문 단위 일괄)
# ─────────────────────────────────────────────────────────────────────────────
@require_http_methods(["POST"])
@transaction.atomic
def receipt_add(request, order_id: int | None = None):
    selected_ids = request.POST.getlist("selected_ids")
    if order_id and str(order_id) not in selected_ids:
        selected_ids.append(str(order_id))
    if not selected_ids:
        messages.warning(request, "선택된 행이 없습니다.")
        return redirect("purchase:inj_receipt_list")

    rec_date_str = request.POST.get("receipt_date") or _today_local().strftime("%Y-%m-%d")
    try:
        rec_date = datetime.strptime(rec_date_str, "%Y-%m-%d").date()
    except ValueError:
        rec_date = _today_local()

    wh = _get_default_wh()
    if not wh:
        messages.error(request, "기본 창고(wh5)를 찾을 수 없습니다.")
        return redirect("purchase:inj_receipt_list")

    orders = (
        InjectionOrder.objects
        .select_for_update()
        .select_related("vendor")
        .prefetch_related("items")
        .filter(pk__in=selected_ids, dlt_yn="N")
    )

    success = skipped = 0
    PASS_VALUES = {QCStatus.PASS, "PASS", "합격"}

    for order in orders:
        latest = (
            IncomingInspection.objects
            .filter(order=order)
            .order_by("-created_at", "-id")
            .first()
        )
        if not latest or latest.status not in PASS_VALUES:
            skipped += 1
            continue

        qty_sum = order.items.aggregate(s=Sum("quantity"))["s"] or 0
        if qty_sum <= 0:
            skipped += 1
            continue

        remark = (request.POST.get(f"remark_{order.pk}", "") or "").strip()
        lot = _next_receipt_lot(rec_date)

        try:
            InjectionReceipt.objects.create(
                order=order,
                warehouse=wh,
                receipt_lot=lot,
                date=rec_date,
                qty=qty_sum,
                remark=remark,
                created_by=request.user,
                is_active=True,
                is_deleted=False,
                order_lot_snapshot=order.order_lot,
            )
            success += 1
        except Exception as e:
            logger.exception("입고 저장 실패 (order_id=%s, lot=%s) : %s", order.pk, lot, e)
            skipped += 1

    if success:
        messages.success(request, f"입고 완료 {success}건 (스킵 {skipped}건)")
    else:
        messages.warning(request, f"처리된 입고 건이 없습니다. (스킵 {skipped}건)")
    return redirect("purchase:inj_receipt_list")


# ─────────────────────────────────────────────────────────────────────────────
# PASS 라인 후보(발주 LOT) – 입고상태/LOT 주석 포함
# ─────────────────────────────────────────────────────────────────────────────
@require_http_methods(["GET"])
def receipt_candidates(request, order_id):
    """
    발주(order_id)의 '최신 검사 기준 PASS' 배송 하위라인 후보 표시
    - 입고 여부/최근 LOT은 IncomingInspectionDetail → ReceiptLine → Receipt를 통해 계산
    - 헤더 LOT은 receipt__receipt_lot로 직접 서브쿼리
    """
    order = get_object_or_404(InjectionOrder, pk=order_id)

    # 1) 라인별 최신 검사(detail)
    latest_detail_qs = (
        IncomingInspectionDetail.objects
        .filter(shipment_line=OuterRef("pk"))
        .order_by("-created_at", "-id")
    )

    # 2) 라인 전체 기준으로 ReceiptLine/LOT 서브쿼리
    rl_for_line = InjectionReceiptLine.objects.filter(
        detail__shipment_line=OuterRef("pk")
    )
    last_rl_id_sq = Subquery(rl_for_line.order_by("-id").values("id")[:1])
    last_rcpt_lot_sq = Subquery(
        rl_for_line.order_by("-id").values("receipt__receipt_lot")[:1]
    )
    last_sub_lot_sq = Subquery(
        rl_for_line.order_by("-id").values("sub_lot")[:1]
    )

    # 3) 기본 라인 쿼리 + 주석치기
    base_lines = (
        PartnerShipmentLine.objects
        .select_related("shipment", "shipment__order")
        .filter(
            shipment__order=order,
            shipment__dlt_yn="N",
            dlt_yn="N",
        )
        .annotate(
            latest_status=Subquery(latest_detail_qs.values("status")[:1]),
            latest_detail_id=Subquery(latest_detail_qs.values("id")[:1]),
            latest_detail_qty=Subquery(latest_detail_qs.values("qty")[:1]),
            latest_insp_date=Subquery(
                latest_detail_qs.values("inspection__inspection_date")[:1]
            ),
            ship_date=Subquery(
                PartnerShipmentGroup.objects
                .filter(pk=OuterRef("shipment_id"))
                .values("ship_date")[:1]
            ),
            already_received=Exists(rl_for_line),
            rl_id=last_rl_id_sq,
            receipt_lot=last_rcpt_lot_sq,  # 헤더 LOT
            sub_lot=last_sub_lot_sq,        # 서브 LOT
        )
        .filter(latest_status__in=[QCStatus.PASS, "PASS", "합격"])
        .order_by("shipment__group_no", "sub_seq", "id")
    )

    # 4) 템플릿용 dict
    candidates = []
    for ln in base_lines:
        qty = int(ln.latest_detail_qty or getattr(ln, "qty", 0) or 0)
        label = f"{getattr(ln.shipment, 'group_no', '')}-{ln.sub_seq} : {qty}"
        candidates.append({
            "label": label,
            "detail_id": ln.latest_detail_id,     # 커밋 시 사용
            "qty": qty,
            "production_date": getattr(ln, "production_date", None),
            "ship_date": ln.ship_date,
            "insp_date": ln.latest_insp_date,
            "already_received": bool(ln.already_received),
            "rl_id": ln.rl_id,                    # 취소 시 사용
            "receipt_lot": ln.receipt_lot,        # 헤더 LOT
            "sub_lot": ln.sub_lot,                # 서브 LOT
        })

    # 5) 상단 발주 요약(발주처/품명/수량/발주일)
    try:
        partner_name = (
            getattr(getattr(order, "vendor", None), "name", None)
            or getattr(getattr(order, "partner", None), "name", None)
            or getattr(order, "partner_name", "")
            or getattr(order, "vendor_name", "")
        )
    except Exception:
        partner_name = ""

    item_name = ""
    try:
        first_item = getattr(order, "items", None)
        first_item = first_item.all().first() if first_item is not None else None
        if first_item:
            item_name = (
                getattr(getattr(first_item, "injection", None), "name", None)
                or getattr(getattr(first_item, "product", None), "name", None)
                or getattr(first_item, "name", "")
            ) or ""
        if not item_name:
            item_name = getattr(order, "item_name", "") or getattr(order, "product_name", "")
    except Exception:
        pass

    try:
        ordered_qty = order.items.aggregate(s=Sum("quantity"))["s"]
    except Exception:
        ordered_qty = getattr(order, "order_qty", None) or getattr(order, "ordered_qty", None)

    order_info = {
        "lot": getattr(order, "order_lot", ""),
        "partner": partner_name,
        "item": item_name,
        "ordered_qty": ordered_qty or 0,
        "order_date": getattr(order, "order_date", None),
    }

    # 커밋 직후 전달된 헤더 LOT(상단 알림용)
    rcpt_lot = (request.GET.get("rcpt") or "").strip()

    return render(
        request,
        "purchase/injection/receipts/candidates.html",
        {
            "order": order,
            "order_info": order_info,
            "candidates": candidates,
            "today": now().date(),
            "rcpt_lot": rcpt_lot,
        },
    )


# ─────────────────────────────────────────────────────────────────────────────
# 선택 라인 커밋(입고확정) – 배송그룹별 헤더, 서브LOT 1:1
# ─────────────────────────────────────────────────────────────────────────────
@login_required
@require_POST
@transaction.atomic
def receipt_commit(request, order_id):
    user = request.user
    order = get_object_or_404(InjectionOrder, pk=order_id, dlt_yn='N')

    # 날짜 정규화
    raw_receipt_date = request.POST.get("receipt_date")
    if raw_receipt_date:
        try:
            receipt_date = datetime.strptime(raw_receipt_date, "%Y-%m-%d").date()
        except Exception:
            receipt_date = _today_local()
    else:
        receipt_date = _today_local()

    remark = (request.POST.get("remark") or "").strip()

    # wh5 고정(없으면 사용가능 첫 창고)
    target_wh = (
        Warehouse.objects.filter(is_deleted="N", warehouse_id=DEFAULT_WH_CODE).first()
        or Warehouse.objects.filter(is_deleted="N").order_by("id").first()
    )
    if not target_wh:
        messages.error(request, "입고창고(wh5)를 찾을 수 없습니다.")
        return HttpResponseRedirect(reverse("purchase:inj_receipt_candidates", args=[order_id]))

    # 선택된 PASS detail 수집
    raw_ids = request.POST.getlist("detail_ids") or request.POST.get("detail_ids", "")
    if isinstance(raw_ids, str):
        raw_ids = [i for i in raw_ids.split(",") if i.strip()]
    detail_ids = [int(i) for i in raw_ids if str(i).isdigit()]
    if not detail_ids:
        messages.warning(request, "선택된 PASS 라인이 없습니다.")
        return HttpResponseRedirect(reverse("purchase:inj_receipt_candidates", args=[order_id]))

    details_qs = (
        IncomingInspectionDetail.objects
        .select_related("shipment_line__shipment")
        .filter(id__in=detail_ids, status="PASS", qty__gt=0)
    )

    # 배송그룹별 묶기
    groups = {}
    for d in details_qs:
        grp = d.shipment_line.shipment  # PartnerShipmentGroup
        if not grp:
            continue
        groups.setdefault(grp.id, []).append(d)

    if not groups:
        messages.warning(request, "입고 가능한 PASS 라인이 없습니다.")
        return HttpResponseRedirect(reverse("purchase:inj_receipt_candidates", args=[order_id]))

    created_headers = 0
    reused_headers = 0
    created_lines = 0
    total_qty_all = 0
    created_receipt_lots = []

    for grp_id, dlist in groups.items():
        grp_total = sum(int(d.qty) for d in dlist if d.qty and d.qty > 0)
        if grp_total <= 0:
            continue

        # 헤더 재사용 시도
        header = (
            InjectionReceipt.objects
            .select_for_update(skip_locked=True)
            .filter(
                order=order,
                warehouse=target_wh,
                date=receipt_date,
                shipment_group_id=grp_id,
                is_deleted=False,
            )
            .first()
        )

        header_created = False
        if header is None:
            lot_date = receipt_date
            receipt_lot = _next_receipt_lot(lot_date)

            header = InjectionReceipt.objects.create(
                order=order,
                warehouse=target_wh,
                date=receipt_date,
                receipt_lot=receipt_lot,
                qty=grp_total,
                remark=remark,
                shipment_group_id=grp_id,
                created_by=user,
            )
            header_created = True
            created_headers += 1
            created_receipt_lots.append(receipt_lot)
        else:
            reused_headers += 1

        existing_detail_ids = set(
            InjectionReceiptLine.objects
            .filter(detail_id__in=[d.id for d in dlist])
            .values_list("detail_id", flat=True)
        )

        # 서브 LOT 생성
        for d in dlist:
            if d.id in existing_detail_ids:
                continue
            if not d.qty or d.qty <= 0:
                continue

            header = (
                InjectionReceipt.objects
                .select_for_update(skip_locked=True)
                .get(pk=header.pk)
            )
            max_seq = (
                InjectionReceiptLine.objects
                .filter(receipt=header)
                .aggregate(m=Max("sub_seq"))["m"]
            ) or 0
            sub_seq = max_seq + 1
            sub_lot = f"{header.receipt_lot}-{sub_seq:02d}"

            InjectionReceiptLine.objects.create(
                receipt=header,
                sub_seq=sub_seq,
                sub_lot=sub_lot,
                qty=d.qty,
                detail=d,
            )
            created_lines += 1

        # 헤더 qty 재계산
        new_total = (
            InjectionReceiptLine.objects
            .filter(receipt=header)
            .aggregate(s=Sum("qty"))["s"]
        ) or 0

        if new_total <= 0:
            if header_created:
                header.delete()
                created_headers -= 1
                if header.receipt_lot in created_receipt_lots:
                    created_receipt_lots.remove(header.receipt_lot)
        else:
            InjectionReceipt.objects.filter(pk=header.pk).update(qty=new_total)
            total_qty_all += int(new_total)

    if created_headers or created_lines:
        msg = (
            f"입고완료 · 헤더 {created_headers}건(신규 {created_headers} · 재사용 {reused_headers}) · "
            f"라인 {created_lines}건"
        )
        if created_receipt_lots:
            msg += f" · LOT {', '.join(created_receipt_lots)}"
        messages.success(request, msg)
    else:
        messages.info(request, "변경된 입고가 없습니다. (중복 처리 또는 유효 라인 없음)")

    return HttpResponseRedirect(reverse("purchase:inj_receipt_candidates", args=[order_id]))


# ─────────────────────────────────────────────────────────────────────────────
# 선택 라인 입고 취소 – 서브 LOT 단위
# ─────────────────────────────────────────────────────────────────────────────
@require_http_methods(["POST"])
@transaction.atomic
def receipt_revert(request, order_id):
    """
    ✅ 서브 LOT(라인) 단위 입고 취소
    - rl_id(단건) 또는 rl_ids[](복수) 지원
    - 헤더 qty 재계산, 남은 라인이 0이면 헤더 삭제
    """
    # 파라미터 파싱
    ids = []
    one = request.POST.get("rl_id")
    if one and str(one).isdigit():
        ids.append(int(one))
    ids += [int(x) for x in request.POST.getlist("rl_ids") if str(x).isdigit()]
    ids = list(dict.fromkeys(ids))  # 중복 제거

    if not ids:
        messages.warning(request, "취소할 라인이 선택되지 않았습니다.")
        return redirect("purchase:inj_receipt_candidates", order_id=order_id)

    # 대상 라인 잠금
    lines = (
        InjectionReceiptLine.objects
        .select_for_update()
        .select_related("receipt")
        .filter(id__in=ids, receipt__order_id=order_id)
    )
    if not lines.exists():
        messages.warning(request, "취소 대상 라인을 찾을 수 없습니다.")
        return redirect("purchase:inj_receipt_candidates", order_id=order_id)

    affected = {}
    count = 0
    for rl in lines:
        rid = rl.receipt_id
        affected.setdefault(rid, 0)
        affected[rid] += int(rl.qty or 0)
        rl.delete()
        count += 1

    # 헤더 정리
    for rid in list(affected.keys()):
        remain = (InjectionReceiptLine.objects
                  .filter(receipt_id=rid)
                  .aggregate(s=Sum("qty"))["s"]) or 0
        if remain == 0:
            InjectionReceipt.objects.filter(id=rid).delete()
        else:
            InjectionReceipt.objects.filter(id=rid).update(qty=remain)

    messages.success(request, f"입고취소 완료 · {count} 라인")
    return redirect("purchase:inj_receipt_candidates", order_id=order_id)
