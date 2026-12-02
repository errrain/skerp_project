# purchase/views/unified/receipts.py

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_DOWN

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Max, Q, Sum
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from master.models import Warehouse
from vendor.models import Vendor
from purchase.models import (
    UnifiedOrder,
    UnifiedOrderItem,
    UnifiedReceipt,
    UnifiedReceiptLine,
)

from ._common import (
    _ensure_vendor_scope,
    _get_cat,
    get_next_lot,
    service_apply_usage_line,
    service_apply_usage_receipt,
)


def _ct_for(app_label, model_name):
    """ContentType natural_key는 model을 소문자로 요구한다."""
    return ContentType.objects.get_by_natural_key(
        (app_label or "").lower(),
        (model_name or "").lower()
    )


def _snapshot_from_item(item_obj):
    """품목 표시 스냅샷(이름/스펙) 생성."""
    name = (
        getattr(item_obj, "name", None)
        or getattr(item_obj, "item_name", None)
        or getattr(item_obj, "title", None)
        or str(item_obj)
    )
    spec = (
        getattr(item_obj, "spec", None)
        or getattr(item_obj, "spec_name", None)
        or getattr(item_obj, "model", None)
        or ""
    )
    return str(name)[:200], str(spec)[:200]


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║                             입고 목록 / 등록                             ║
# ╚══════════════════════════════════════════════════════════════════════════╝
@require_http_methods(["GET"])
def receipt_list(request):
    """
    통합 입고 목록(발주 기준)
    - UnifiedOrderItem 기준으로 발주수량, 입고수량, 미입고 수량, 입고상태, 최근 LOT/사용상태 계산
    """
    cat = _get_cat(request)

    qs = (
        UnifiedOrderItem.objects
        .select_related("order", "order__vendor")
        .filter(order__category=cat, order__is_deleted=False)
    )

    # 벤더 계정이면 자기 업체만
    if not getattr(request.user, "is_internal", False):
        vendor_id = getattr(getattr(request.user, "vendor", None), "id", None)
        if not vendor_id:
            return HttpResponseForbidden("No vendor bound to user")
        qs = qs.filter(order__vendor_id=vendor_id)

    # ── 필터 ──
    vendor_kw = (request.GET.get("vendor") or "").strip()
    product_kw = (request.GET.get("product") or "").strip()
    od_from    = (request.GET.get("order_date_from") or "").strip()
    od_to      = (request.GET.get("order_date_to") or "").strip()
    ex_from    = (request.GET.get("expected_date_from") or "").strip()
    ex_to      = (request.GET.get("expected_date_to") or "").strip()

    if vendor_kw:
        qs = qs.filter(order__vendor__name__icontains=vendor_kw)
    if product_kw:
        qs = qs.filter(
            Q(item_name_snapshot__icontains=product_kw)
            | Q(spec_snapshot__icontains=product_kw)
        )
    if od_from:
        qs = qs.filter(order__order_date__gte=od_from)
    if od_to:
        qs = qs.filter(order__order_date__lte=od_to)
    if ex_from:
        qs = qs.filter(expected_date__gte=ex_from)
    if ex_to:
        qs = qs.filter(expected_date__lte=ex_to)

    qs = qs.order_by("-order__order_date", "-order_id", "id")

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page") or 1)

    items = list(page_obj.object_list)
    item_ids = [it.id for it in items]

    rec_info = {}
    last_map = {}

    if item_ids:
        # 입고 합계 + 마지막 헤더 id
        rec_qs = UnifiedReceipt.objects.filter(
            category=cat,
            is_deleted=False,
            extra__order_item_id__in=item_ids,
        )
        agg_rows = (
            rec_qs.values("extra__order_item_id")
            .annotate(
                total_qty=Sum("qty"),
                last_id=Max("id"),
            )
        )

        for row in agg_rows:
            item_id = row["extra__order_item_id"]
            rec_info[item_id] = {
                "total_qty": row["total_qty"] or 0,
                "last_id": row["last_id"],
            }

        last_ids = [info["last_id"] for info in rec_info.values() if info.get("last_id")]
        if last_ids:
            last_map = {
                r.id: r
                for r in UnifiedReceipt.objects.filter(id__in=last_ids)
            }

    # ── 각 행에 계산 결과 주입 ──
    for it in items:
        order_qty = it.qty or 0

        info = rec_info.get(it.id, {})
        rec_total = info.get("total_qty") or 0
        try:
            rec_total_int = int(rec_total)
        except (TypeError, ValueError):
            rec_total_int = 0

        remaining = order_qty - rec_total_int
        if remaining < 0:
            remaining = 0

        it.received_qty  = rec_total_int
        it.remaining_qty = remaining
        it.can_receive   = remaining > 0   # ★ 추가: 입고 가능 여부 플래그

        # 발주 기준 입고상태
        if rec_total_int <= 0:
            it.inbound_status = "미입고"
        elif rec_total_int < order_qty:
            it.inbound_status = "부분입고"
        else:
            it.inbound_status = "입고완료"

        # 마지막 헤더 LOT / 사용상태
        last = None
        last_id = info.get("last_id")
        if last_id:
            last = last_map.get(last_id)
        it.last_receipt_lot   = getattr(last, "receipt_lot", "")
        it.last_use_status    = getattr(last, "use_status", "")
        it.last_receipt_date  = getattr(last, "date", None)

    page_obj.object_list = items

    context = {
        "cat": cat,
        "page_obj": page_obj,
        "filter": request.GET,
    }
    return render(request, "purchase/unified/receipts/list.html", context)


@require_http_methods(["POST"])
@login_required
@transaction.atomic
def receipt_add(request):
    """
    필수 POST:
      cat, vendor_id, item_app, item_model, item_id, qty, date(YYYY-MM-DD), warehouse_id
      remark? (선택)
    """
    cat = _get_cat(request)
    try:
        vendor_id = int(request.POST["vendor_id"])
        if not _ensure_vendor_scope(request.user, vendor_id):
            return HttpResponseForbidden("Vendor scope violation")

        item_ct = _ct_for(request.POST["item_app"], request.POST["item_model"])
        item_id = int(request.POST["item_id"])
        qty = int(request.POST["qty"])
        if qty <= 0:
            return HttpResponseBadRequest("qty must be > 0")

        rdate_str = (request.POST.get("date") or "").strip() or datetime.now().strftime("%Y-%m-%d")
        rdate = datetime.strptime(rdate_str, "%Y-%m-%d").date()

        wh = Warehouse.objects.get(pk=int(request.POST["warehouse_id"]))
        vendor = Vendor.objects.get(pk=vendor_id)

    except Exception as e:
        return HttpResponseBadRequest(f"Invalid payload: {e}")

    lot = get_next_lot("IN", rdate)

    item_obj = item_ct.get_object_for_this_type(pk=item_id)
    item_name, item_spec = _snapshot_from_item(item_obj)

    UnifiedReceipt.objects.create(
        receipt_lot=lot,
        date=rdate,
        qty=qty,
        remark=(request.POST.get("remark") or "").strip(),
        created_by=request.user,
        category=cat,
        vendor=vendor,
        item_ct=item_ct,
        item_id=item_id,
        warehouse=wh,
        is_used=False,
        item_name_snapshot=item_name,
        spec_snapshot=item_spec,
        extra={},
    )

    messages.success(request, f"[{cat}] 입고 등록 완료 · LOT={lot}")
    return redirect(f"{request.path}?cat={cat}")


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║               사용 처리 엔드포인트(CHEM 라인 / NF·SUP 헤더)               ║
# ╚══════════════════════════════════════════════════════════════════════════╝
@require_http_methods(["POST"])
@login_required
@transaction.atomic
def usage_line_apply(request):
    """
    CHEM: 서브 LOT 라인 단위 사용/반납/조정 처리
    body(JSON):
      - line_id: int
      - action: "use" | "return" | "adjust"
      - qty: Decimal-compatible string (use/return일 때 필수, adjust는 +/- 모두 허용)
      - occurred_at: "YYYY-MM-DD" (optional; 없으면 today)
      - remark, ref_type, ref_id (optional)
    """
    if service_apply_usage_line is None or UnifiedReceiptLine is None:
        return JsonResponse({"ok": False, "msg": "서비스 또는 모델이 준비되지 않았습니다."}, status=500)

    import json
    try:
        payload = json.loads(request.body.decode("utf-8"))
        line_id = int(payload.get("line_id"))
        action  = (payload.get("action") or "").strip().lower()  # use/return/adjust
        qty_raw = payload.get("qty")
        qty     = Decimal(str(qty_raw)) if qty_raw not in (None, "") else None
        occurred_at = (payload.get("occurred_at") or date.today().isoformat())
        remark  = (payload.get("remark") or "").strip()
        ref_type = (payload.get("ref_type") or "").strip() or None
        ref_id   = payload.get("ref_id")
        ref_id   = int(ref_id) if ref_id not in (None, "") else None
    except Exception as e:
        return JsonResponse({"ok": False, "msg": f"잘못된 요청: {e}"}, status=400)

    line = get_object_or_404(UnifiedReceiptLine, pk=line_id, receipt__is_deleted=False)

    # 권한: 외부 사용자는 자기 벤더 것만
    if not _ensure_vendor_scope(request.user, line.receipt.vendor_id):
        return JsonResponse({"ok": False, "msg": "권한 없음"}, status=403)

    try:
        res = service_apply_usage_line(
            user=request.user,
            line=line,
            action=action,
            qty=qty,
            occurred_at=occurred_at,
            remark=remark,
            ref_type=ref_type, ref_id=ref_id,
        )
        # 서비스가 헤더 동기화까지 수행한다고 가정
        data = {
            "ok": True,
            "line_id": line.id,
            "receipt_id": line.receipt_id,
            "new_line_use_status": getattr(line, "use_status", None),
            "new_receipt_use_status": getattr(line.receipt, "use_status", None),
            "used_qty": str(getattr(line, "used_qty", "")),
        }
        data.update(res if isinstance(res, dict) else {})
        return JsonResponse(data)
    except Exception as e:
        return JsonResponse({"ok": False, "msg": str(e)}, status=400)


@require_http_methods(["POST"])
@login_required
@transaction.atomic
def usage_receipt_apply(request):
    """
    NF/SUP: 헤더 단위 사용/반납/조정 처리
    body(JSON):
      - receipt_id: int
      - action: "use" | "return" | "adjust"
      - qty: Decimal-compatible string
      - occurred_at: "YYYY-MM-DD" (optional)
      - remark, ref_type, ref_id (optional)
    """
    if service_apply_usage_receipt is None:
        return JsonResponse({"ok": False, "msg": "서비스가 준비되지 않았습니다."}, status=500)

    import json
    try:
        payload = json.loads(request.body.decode("utf-8"))
        receipt_id = int(payload.get("receipt_id"))
        action  = (payload.get("action") or "").strip().lower()
        qty     = Decimal(str(payload.get("qty")))
        occurred_at = (payload.get("occurred_at") or date.today().isoformat())
        remark  = (payload.get("remark") or "").strip()
        ref_type = (payload.get("ref_type") or "").strip() or None
        ref_id   = payload.get("ref_id")
        ref_id   = int(ref_id) if ref_id not in (None, "") else None
    except Exception as e:
        return JsonResponse({"ok": False, "msg": f"잘못된 요청: {e}"}, status=400)

    receipt = get_object_or_404(UnifiedReceipt, pk=receipt_id, is_deleted=False)

    # 권한: 외부 사용자는 자기 벤더 것만
    if not _ensure_vendor_scope(request.user, receipt.vendor_id):
        return JsonResponse({"ok": False, "msg": "권한 없음"}, status=403)

    try:
        res = service_apply_usage_receipt(
            user=request.user,
            receipt=receipt,
            action=action,
            qty=qty,
            occurred_at=occurred_at,
            remark=remark,
            ref_type=ref_type, ref_id=ref_id,
        )
        data = {
            "ok": True,
            "receipt_id": receipt.id,
            "new_receipt_use_status": getattr(receipt, "use_status", None),
            "used_qty": str(getattr(receipt, "used_qty", "")),
        }
        data.update(res if isinstance(res, dict) else {})
        return JsonResponse(data)
    except Exception as e:
        return JsonResponse({"ok": False, "msg": str(e)}, status=400)


def _next_unified_receipt_lot(d: date) -> str:
    """
    통합 입고 헤더 LOT 생성:
    IN + YYYYMMDD + 3자리(001, 002, ...)
    """
    prefix = d.strftime("IN%Y%m%d")
    last = (
        UnifiedReceipt.objects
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


QTY_Q = Decimal("0.001")  # Decimal(18,3) 정책


def _to_dec(v) -> Decimal:
    try:
        d = Decimal(str(v or "0")).quantize(QTY_Q, rounding=ROUND_DOWN)
        return d if d >= 0 else Decimal("0")
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


@require_http_methods(["GET"])
@login_required
@require_http_methods(["GET"])
def receipt_candidates(request, order_id: int):
    """
    통합 입고 후보 화면 (CHEM / NF / SUP 공용)

    1) 발주수량 / 이미 입고된 수량 / 미입고 수량 계산
    2) 카테고리별 기본 창고(default_wh_id) 결정
    3) 약품(CHEM)이면 단위규격(chemical.unit_qty) 가져오기
    4) 동일 품목의 기존 입고 이력(헤더 + 서브 LOT) 조회
    """

    # 1) 주문 + 벤더 권한 체크
    order = get_object_or_404(
        UnifiedOrder.objects.select_related("vendor"),
        pk=order_id,
        is_deleted=False,
    )
    vendor = order.vendor

    if not _ensure_vendor_scope(request.user, vendor.id):
        return HttpResponseForbidden("이 발주에 접근 권한이 없습니다.")

    # 카테고리(CHEM / NF / SUP)
    cat = (request.GET.get("cat") or order.category or "").upper()

    # 2) 발주 품목 찾기(item_id 필수)
    try:
        item_id = int(request.GET.get("item_id") or 0)
    except ValueError:
        item_id = 0

    order_item = get_object_or_404(
        UnifiedOrderItem.objects.select_related("order"),
        pk=item_id,
        order=order,
    )

    # 3) 발주수량 / 입고수량 / 미입고수량 계산
    ordered_qty = _to_dec(order_item.qty)

    agg = (
        UnifiedReceipt.objects
        .filter(
            category=cat,
            vendor_id=vendor.id,
            item_ct=order_item.item_ct,
            item_id=order_item.item_id,
            is_deleted=False,
        )
        .aggregate(total=Sum("qty"))
    )
    received_qty = _to_dec(agg["total"] or Decimal("0"))
    remaining_qty = ordered_qty - received_qty
    if remaining_qty < 0:
        remaining_qty = Decimal("0")

    # 더 이상 입고 가능 여부 (미입고 0이면 False)
    can_receive = remaining_qty > Decimal("0")

    # 4) 창고 / 기본창고 결정
    warehouses = list(Warehouse.objects.all().order_by("name"))

    default_wh_code = None
    if cat in ("CHEM", "NF"):
        default_wh_code = "sk_wh_6"   # 도금 약품 창고
    elif cat == "SUP":
        default_wh_code = "sk_wh_3"   # 부자재 창고

    default_wh_id = None
    if default_wh_code:
        for w in warehouses:
            if getattr(w, "warehouse_id", None) == default_wh_code:
                default_wh_id = w.id
                break

    # 5) CHEM 인 경우 단위 규격(약품 속성 unit_qty) 가져오기
    chem_unit_qty = None
    if cat == "CHEM":
        try:
            chem = order_item.item  # GenericForeignKey
            chem_unit_qty = getattr(chem, "unit_qty", None)
        except Exception:
            chem_unit_qty = None

    # 6) 기존 입고 이력(헤더 + 서브 LOT) 조회
    existing_receipts = (
        UnifiedReceipt.objects
        .filter(
            category=cat,
            vendor_id=vendor.id,
            item_ct=order_item.item_ct,
            item_id=order_item.item_id,
            is_deleted=False,
        )
        .select_related("warehouse")
        .prefetch_related("lines")
        .order_by("date", "id")
    )

    # 성적서 파일이 있는 가장 최근 헤더 1건 (후보 화면 상단에서 링크로 사용)
    cert_receipt = (
        existing_receipts
        .filter(certificate_file__isnull=False)
        .exclude(certificate_file="")
        .order_by("-date", "-id")
        .first()
    )

    # 7) 신규 헤더 LOT 제안 (INYYYYMMDD-*** 형식)
    today = date.today()
    header_lot = get_next_lot("IN", today)

    # 8) 템플릿 컨텍스트
    ctx = {
        "cat": cat,
        "order": order,
        "item": order_item,
        "vendor": vendor,
        "ordered_qty": ordered_qty,
        "received_qty": received_qty,
        "remaining_qty": remaining_qty,
        "can_receive": can_receive,
        "header_lot": header_lot,
        "today": today,
        # 창고 관련
        "warehouses": warehouses,
        "default_wh_id": default_wh_id,
        # 카테고리 플래그
        "is_chem": cat == "CHEM",
        "is_nf":   cat == "NF",
        "is_sup":  cat == "SUP",
        "chem_unit_qty": chem_unit_qty,
        # 기존 입고 이력 / 성적서 헤더
        "existing_receipts": existing_receipts,
        "cert_receipt": cert_receipt,
    }
    return render(request, "purchase/unified/receipts/candidates.html", ctx)


@require_http_methods(["POST"])
@login_required
@transaction.atomic
def receipt_commit(request, order_id: int):
    """
    통합 입고 확정
    - CHEM : 헤더 + 서브 LOT N (라인 생성)
    - NF/SUP : 헤더만 생성
    """
    user = request.user

    # ----- 공통 입력값 -----
    order = get_object_or_404(
        UnifiedOrder.objects.select_related("vendor"),
        pk=order_id,
        is_deleted=False,
    )

    # 벤더 권한 체크
    if not _ensure_vendor_scope(user, order.vendor_id):
        return HttpResponseForbidden("이 발주건에 대한 접근 권한이 없습니다.")

    cat = (request.GET.get("cat") or request.POST.get("cat") or order.category or "").upper()

    # 품목(발주 아이템)
    try:
        item_id = int(request.POST.get("item_id") or "0")
    except ValueError:
        messages.error(request, "유효하지 않은 item_id 입니다.")
        return redirect("purchase:uni_receipt_candidates", order_id=order_id)

    item = get_object_or_404(
        UnifiedOrderItem.objects.select_related("order"),
        pk=item_id,
        order=order,
    )

    # 입고일
    raw_date = request.POST.get("receipt_date")
    if raw_date:
        try:
            receipt_date = datetime.strptime(raw_date, "%Y-%m-%d").date()
        except Exception:
            receipt_date = date.today()
    else:
        receipt_date = date.today()

    header_lot = (request.POST.get("header_lot") or "").strip()
    if not header_lot:
        messages.error(request, "헤더 LOT 는 필수입니다.")
        return redirect("purchase:uni_receipt_candidates", order_id=order_id)

    remark = (request.POST.get("remark") or "").strip()

    # 기본 창고
    default_wh = None
    default_wh_id = request.POST.get("default_wh_id")
    if default_wh_id:
        default_wh = Warehouse.objects.filter(id=default_wh_id).first()
    if default_wh is None:
        messages.error(request, "기본 창고를 선택해 주세요.")
        return redirect("purchase:uni_receipt_candidates", order_id=order_id)

    # 성적서 파일(NF 필수, CHEM 선택)
    certificate_file = request.FILES.get("certificate_file")

    # 미입고 수량 (뷰에서 hidden 으로 내려준 값, 없으면 발주수량 사용)
    remaining_qty = _to_dec(request.POST.get("remaining_qty") or item.qty)

    # ★ 미입고가 0 이하면 공통 차단
    if remaining_qty <= Decimal("0"):
        messages.error(request, "미입고 수량이 없습니다. 추가 입고를 할 수 없습니다.")
        return redirect("purchase:uni_receipt_candidates", order_id=order_id)

    created_receipt = None
    created_lines = 0

    # ------------------------------------------------------------------
    # 1) 약품(CHEM) : 헤더 + 서브 LOT 라인 생성
    # ------------------------------------------------------------------
    if cat == "CHEM":
        sub_lots    = request.POST.getlist("sub_lot[]")
        sub_qtys    = request.POST.getlist("sub_qty[]")
        sub_wh_ids  = request.POST.getlist("sub_wh_id[]")
        sub_expires = request.POST.getlist("sub_expire[]")
        sub_remarks = request.POST.getlist("sub_remark[]")

        rows: list[dict] = []
        total_qty = Decimal("0")

        for idx, lot in enumerate(sub_lots):
            lot = (lot or "").strip()
            qty = _to_dec(sub_qtys[idx] if idx < len(sub_qtys) else "")
            if qty <= 0:
                continue

            wh = default_wh
            if idx < len(sub_wh_ids) and sub_wh_ids[idx]:
                wh = Warehouse.objects.filter(id=sub_wh_ids[idx]).first() or default_wh

            expire_raw = (sub_expires[idx] if idx < len(sub_expires) else "") or ""
            line_remark = (sub_remarks[idx] if idx < len(sub_remarks) else "").strip()

            # ★ 유효기간 문자열 → DateField
            expiry_date = None
            if expire_raw.strip():
                try:
                    expiry_date = date.fromisoformat(expire_raw.strip())
                except ValueError:
                    expiry_date = None

            if not lot:
                lot = f"{header_lot}-{idx+1}"

            rows.append(
                {
                    "lot": lot,
                    "qty": qty,
                    "warehouse": wh,
                    "expiry_date": expiry_date,
                    "remark": line_remark,
                }
            )
            total_qty += qty

        if not rows:
            messages.error(request, "서브 LOT 수량이 없습니다.")
            return redirect("purchase:uni_receipt_candidates", order_id=order_id)

        if remaining_qty > Decimal("0") and total_qty > remaining_qty:
            messages.error(request, "서브 LOT 합계가 미입고 수량을 초과합니다.")
            return redirect("purchase:uni_receipt_candidates", order_id=order_id)

        # 헤더 수량은 정수 필드이므로 내림
        header_qty_int = int(total_qty.to_integral_value(rounding=ROUND_DOWN))

        # order / order_item 은 JSON 으로만 남김
        extra = {
            "order_id": order.id,
            "order_item_id": item.id,
            "order_lot": order.order_lot,
            "category": cat,
        }

        created_receipt = UnifiedReceipt.objects.create(
            receipt_lot=header_lot,
            date=receipt_date,
            qty=header_qty_int,
            remark=remark,
            created_by=user,
            category=cat,
            vendor=order.vendor,
            item_ct=item.item_ct,
            item_id=item.item_id,
            warehouse=default_wh,
            used_qty=Decimal("0"),
            use_status="미사용",
            item_name_snapshot=item.item_name_snapshot,
            spec_snapshot=item.spec_snapshot,
            extra=extra,
            certificate_file=certificate_file or None,
            is_used=False,
        )

        # 서브 LOT 라인 생성 (★ 비고 자동 조작 없음)
        for seq, r in enumerate(rows, start=1):
            UnifiedReceiptLine.objects.create(
                receipt=created_receipt,
                sub_seq=seq,
                sub_lot=r["lot"],
                qty=r["qty"],
                used_qty=Decimal("0"),
                use_status="미사용",
                warehouse=r["warehouse"],
                expiry_date=r["expiry_date"],
                remark=r["remark"],
            )
            created_lines += 1

    # ------------------------------------------------------------------
    # 2) 비철 / 부자재 : 헤더만 생성
    # ------------------------------------------------------------------
    elif cat in ("NF", "SUP"):
        # 템플릿에서 어떤 이름을 쓰든 여기서 하나라도 들어오면 사용
        qty_dec = _to_dec(
            request.POST.get("header_qty")
            or request.POST.get("nf_qty")
            or request.POST.get("sup_qty")
        )
        if qty_dec <= 0:
            messages.error(request, "입고 수량을 입력해 주세요.")
            return redirect("purchase:uni_receipt_candidates", order_id=order_id)

        if qty_dec > remaining_qty:
            messages.error(request, "입고 수량이 미입고 수량을 초과합니다.")
            return redirect("purchase:uni_receipt_candidates", order_id=order_id)

        # ★ NF 전용: 성적서 / 창고 / 비고
        if cat == "NF":
            if not certificate_file:
                messages.error(request, "비철 입고는 성적서 파일 업로드가 필요합니다.")
                return redirect("purchase:uni_receipt_candidates", order_id=order_id)

            nf_wh_id = request.POST.get("nf_wh_id")
            if nf_wh_id:
                nf_wh = Warehouse.objects.filter(id=nf_wh_id).first()
                if nf_wh:
                    default_wh = nf_wh

            nf_remark = (request.POST.get("nf_remark") or "").strip()
            if nf_remark:
                if remark:
                    remark += " "
                remark += nf_remark

        # ★ SUP 전용: 수량 확인 체크박스 / 비고
        elif cat == "SUP":
            sup_flag = (request.POST.get("sup_confirm") or "").strip().lower()
            if sup_flag not in ("y", "on", "1", "true"):
                messages.error(request, "부자재 입고 수량 확인 체크박스를 선택해 주세요.")
                return redirect("purchase:uni_receipt_candidates", order_id=order_id)

            sup_remark = (request.POST.get("sup_remark") or "").strip()
            if sup_remark:
                if remark:
                    remark += " "
                remark += sup_remark

        header_qty_int = int(qty_dec.to_integral_value(rounding=ROUND_DOWN))

        extra = {
            "order_id": order.id,
            "order_item_id": item.id,
            "order_lot": order.order_lot,
            "category": cat,
        }

        created_receipt = UnifiedReceipt.objects.create(
            receipt_lot=header_lot,
            date=receipt_date,
            qty=header_qty_int,
            remark=remark,
            created_by=user,
            category=cat,
            vendor=order.vendor,
            item_ct=item.item_ct,
            item_id=item.item_id,
            warehouse=default_wh,
            used_qty=Decimal("0"),
            use_status="미사용",
            item_name_snapshot=item.item_name_snapshot,
            spec_snapshot=item.spec_snapshot,
            extra=extra,
            certificate_file=certificate_file if cat == "NF" else None,
            is_used=False,
        )

    else:
        messages.error(request, f"지원되지 않는 카테고리입니다: {cat}")
        return redirect("purchase:uni_receipt_candidates", order_id=order_id)

    # ------------------------------------------------------------------
    # 완료 메시지 & 이동
    # ------------------------------------------------------------------
    if not created_receipt:
        messages.error(request, "생성된 입고가 없습니다.")
    else:
        msg = f"입고 완료 · 헤더 LOT {created_receipt.receipt_lot}"
        if created_lines:
            msg += f" · 서브 LOT {created_lines}건"
        messages.success(request, msg)

    return redirect(f"{reverse('purchase:uni_receipt_list')}?cat={cat}")


@require_http_methods(["GET", "POST"])
@login_required
def receipt_line_edit(request, line_id: int):
    """
    CHEM 서브 LOT( UnifiedReceiptLine ) 단건 수정 화면.

    - 헤더: 입고일(date), 창고(warehouse), 성적서 파일(certificate_file)
    - 라인: 유효기간(expiry_date), 비고(remark)
    """
    line = get_object_or_404(
        UnifiedReceiptLine.objects.select_related("receipt", "receipt__vendor", "receipt__warehouse"),
        pk=line_id,
    )
    receipt = line.receipt

    # 벤더 권한 체크
    if not _ensure_vendor_scope(request.user, receipt.vendor_id):
        return HttpResponseForbidden("이 입고 건에 대한 접근 권한이 없습니다.")

    cat = (receipt.category or "").upper()
    extra = receipt.extra or {}
    order_id = extra.get("order_id")
    order_item_id = extra.get("order_item_id")
    order_lot = extra.get("order_lot")

    # 돌아가기 URL
    if order_id and order_item_id:
        back_url = (
            f"{reverse('purchase:uni_receipt_candidates', kwargs={'order_id': order_id})}"
            f"?item_id={order_item_id}&cat={cat}"
        )
    else:
        back_url = f"{reverse('purchase:uni_receipt_list')}?cat={cat}"

    warehouses = Warehouse.objects.all().order_by("name")

    if request.method == "POST":
        receipt_date_raw = (request.POST.get("receipt_date") or "").strip()
        expiry_raw = (request.POST.get("expiry_date") or "").strip()
        remark_raw = (request.POST.get("remark") or "").strip()
        receipt_wh_id = (request.POST.get("receipt_wh_id") or "").strip()

        error = False

        # 입고일 파싱
        if receipt_date_raw:
            try:
                receipt_date = date.fromisoformat(receipt_date_raw)
            except ValueError:
                messages.error(request, "입고일 형식이 올바르지 않습니다. (YYYY-MM-DD)")
                receipt_date = receipt.date
                error = True
        else:
            receipt_date = receipt.date

        # 유효기간 파싱
        if expiry_raw:
            try:
                expiry_date = date.fromisoformat(expiry_raw)
            except ValueError:
                messages.error(request, "유효기간 형식이 올바르지 않습니다. (YYYY-MM-DD)")
                expiry_date = line.expiry_date
                error = True
        else:
            expiry_date = None

        # 헤더 창고
        new_receipt_wh = receipt.warehouse
        if receipt_wh_id:
            try:
                new_receipt_wh = Warehouse.objects.get(id=int(receipt_wh_id))
            except (Warehouse.DoesNotExist, ValueError):
                messages.error(request, "창고 선택값이 올바르지 않습니다.")
                error = True

        # 성적서 파일 처리
        delete_cert = (request.POST.get("delete_certificate") or "").strip().lower() in ("y", "on", "1", "true")
        new_cert = request.FILES.get("certificate_file")

        if error:
            ctx = {
                "cat": cat,
                "receipt": receipt,
                "line": line,
                "order_lot": order_lot,
                "item_name": receipt.item_name_snapshot,
                "spec": receipt.spec_snapshot,
                "receipt_date_raw": receipt_date_raw or (receipt.date.isoformat() if receipt.date else ""),
                "receipt_wh_id": int(receipt_wh_id or (receipt.warehouse_id or 0)),
                "expiry_raw": expiry_raw,
                "remark_raw": remark_raw,
                "warehouses": warehouses,
                "back_url": back_url,
            }
            return render(request, "purchase/unified/receipts/line_edit.html", ctx)

        # 실제 저장
        receipt.date = receipt_date
        receipt.warehouse = new_receipt_wh

        if delete_cert:
            if receipt.certificate_file:
                receipt.certificate_file.delete(save=False)
            receipt.certificate_file = None
        elif new_cert:
            receipt.certificate_file = new_cert

        receipt.save()

        line.expiry_date = expiry_date
        line.remark = remark_raw
        line.save()

        messages.success(request, f"서브 LOT {line.sub_lot} 정보가 수정되었습니다.")
        return redirect(back_url)

    # GET 초기값
    ctx = {
        "cat": cat,
        "receipt": receipt,
        "line": line,
        "order_lot": order_lot,
        "item_name": receipt.item_name_snapshot,
        "spec": receipt.spec_snapshot,
        "receipt_date_raw": receipt.date.isoformat() if receipt.date else "",
        "receipt_wh_id": receipt.warehouse_id,
        "expiry_raw": line.expiry_date.isoformat() if line.expiry_date else "",
        "remark_raw": line.remark or "",
        "warehouses": warehouses,
        "back_url": back_url,
    }
    return render(request, "purchase/unified/receipts/line_edit.html", ctx)
