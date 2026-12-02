# purchase/views/unified/orders.py

from datetime import date, datetime
from calendar import monthrange
from itertools import zip_longest
from decimal import Decimal, ROUND_HALF_UP

from django.templatetags.static import static
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.core.paginator import Paginator
from django.db import connection, transaction
from django.db.models import (
    Exists,
    F,
    IntegerField,
    Max,
    Min,
    OuterRef,
    Q,
    Subquery,
    Sum,
)
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.module_loading import import_string
from django.views.decorators.http import require_http_methods
from django.test.utils import CaptureQueriesContext

from vendor.models import Vendor
from purchase.models import UnifiedOrder, UnifiedOrderItem
from chemical.models import Chemical, ChemicalPrice

from ._common import (
    _get_cat,
    get_next_lot,
    NFItem,
    NFPrice,
    Submaterial,
    SubmaterialPrice,
)


def _month_defaults(today: date):
    """이번달 1일 ~ 말일 ISO 문자열 반환."""
    start = today.replace(day=1)
    end = today.replace(day=monthrange(today.year, today.month)[1])
    return start.isoformat(), end.isoformat()


# ──────────────────────────────────────────────────────────────────────────────
# 카테고리별 품목 모델 & '벤더 FK 필드' 매핑
# ──────────────────────────────────────────────────────────────────────────────
ITEM_MODEL_MAP = {
    # app, model, vendor_fk, name_field
    "CHEM": {"app": "chemical",    "model": "Chemical",    "vendor_fk": "customer", "name": "name"},
    "NF":   {"app": "nonferrous",  "model": "Chemical",    "vendor_fk": "customer", "name": "name"},
    "SUP":  {"app": "submaterial", "model": "Submaterial", "vendor_fk": "customer", "name": "name"},
}


def _vendors_for_cat(cat: str):
    """발주처 드롭다운 데이터."""
    vendor_fields = {f.name for f in Vendor._meta.get_fields()}
    tx_field = "transaction_type" if "transaction_type" in vendor_fields else (
        "trade_type" if "trade_type" in vendor_fields else None
    )

    base = Vendor.objects.all()
    if tx_field:
        base = base.filter(
            Q(**{f"{tx_field}__iexact": "BUY"})  |
            Q(**{f"{tx_field}__iexact": "BOTH"}) |
            Q(**{f"{tx_field}__icontains": "매입"}) |
            Q(**{f"{tx_field}__icontains": "병행"})
        )

    qs = base.filter(major_items__code=cat).distinct().order_by("name")
    if qs.exists():
        return qs

    try:
        m = ITEM_MODEL_MAP[cat]
        ct = ContentType.objects.get_by_natural_key(m["app"], m["model"].lower())
        Model = ct.model_class()
        fk = m["vendor_fk"]
        sub = Model.objects.filter(**{f"{fk}_id": OuterRef("pk")})
        return base.annotate(has_items=Exists(sub)).filter(has_items=True).distinct().order_by("name")
    except Exception:
        return base.distinct().order_by("name")


def _cancel_code():
    """
    UnifiedOrder.order_status의 choices에서 '취소' 혹은 'cancel' 라벨/코드를 찾아 반환.
    없으면 'CANCEL'→'CNL'→현재값 그대로 순으로 보수적으로 처리.
    """
    field = UnifiedOrder._meta.get_field("order_status")
    choices = list(field.choices or [])
    # 라벨/코드에 '취소' 또는 'cancel' 포함 우선 탐색
    for code, label in choices:
        text = f"{code}|{label}".lower()
        if "취소" in str(label) or "cancel" in text:
            return code
    # 흔한 코드들 시도
    for guess in ("CANCEL", "CNL"):
        if any(code == guess for code, _ in choices):
            return guess
    # 마지막 수단: 현재값 유지용 None
    return None


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║                              발주 목록                                   ║
# ╚══════════════════════════════════════════════════════════════════════════╝
@require_http_methods(["GET"])
def order_list(request):
    cat = (request.GET.get("cat") or "CHEM").upper()

    today = date.today()
    def_start, def_end = _month_defaults(today)
    order_date_start = request.GET.get("order_date_start") or def_start
    order_date_end = request.GET.get("order_date_end") or def_end
    expected_date_start = request.GET.get("expected_date_start") or ""
    expected_date_end = request.GET.get("expected_date_end") or ""

    vendor_kw = (request.GET.get("vendor") or "").strip()
    product_kw = (request.GET.get("product") or "").strip()
    order_status_kw = (request.GET.get("order_status") or "").strip()
    flow_status_kw = (request.GET.get("flow_status") or "").strip()

    qs = (
        UnifiedOrderItem.objects.select_related("order", "order__vendor")
        .filter(order__category=cat, order__is_deleted=False)
    )
    if order_date_start:
        qs = qs.filter(order__order_date__gte=order_date_start)
    if order_date_end:
        qs = qs.filter(order__order_date__lte=order_date_end)
    if expected_date_start:
        qs = qs.filter(expected_date__gte=expected_date_start)
    if expected_date_end:
        qs = qs.filter(expected_date__lte=expected_date_end)
    if vendor_kw:
        qs = qs.filter(order__vendor__name__icontains=vendor_kw)
    if product_kw:
        qs = qs.filter(item_name_snapshot__icontains=product_kw)
    if order_status_kw:
        qs = qs.filter(order__order_status=order_status_kw)
    if flow_status_kw:
        qs = qs.filter(order__flow_status=flow_status_kw)

    qs = qs.annotate(total_price=F("amount"))

    paginator = Paginator(qs.order_by("-order__order_date", "-order_id", "id"), 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    preserved = [
        "order_date_start", "order_date_end",
        "expected_date_start", "expected_date_end",
        "vendor", "product",
        "order_status", "flow_status",
        "cat",
    ]
    querystring = "&join;".join(
        [f"{k}={request.GET.get(k)}" for k in preserved if request.GET.get(k)]
    ).replace("&join;", "&")

    ctx = {
        "cat": cat,
        "order_items": page_obj.object_list,
        "page_obj": page_obj,
        "order_status_choices": UnifiedOrder._meta.get_field("order_status").choices,
        "flow_status_choices": UnifiedOrder._meta.get_field("flow_status").choices,
        "order_date_start_default": def_start,
        "order_date_end_default": def_end,
        "expected_date_start_default": "",
        "expected_date_end_default": "",
        "querystring": querystring,
        "request": request,
    }
    return render(request, "purchase/unified/orders/list.html", ctx)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║                    발주 등록(폼/저장) & 품목 AJAX 로드                    ║
# ╚══════════════════════════════════════════════════════════════════════════╝
@require_http_methods(["GET"])
def order_form(request):
    """발주 등록 화면 — 신규 작성."""
    cat = _get_cat(request)
    vendors = _vendors_for_cat(cat)
    ctx = {
        "cat": cat,
        "vendors": vendors,
        "today": date.today().isoformat(),
        "form_action": reverse("purchase:uni_order_save"),
        "edit_mode": False,
        "preset": {},  # 신규는 프리셋 없음
    }
    return render(request, "purchase/unified/orders/form.html", ctx)


@require_http_methods(["POST"])
@login_required
@transaction.atomic
def order_save(request):
    """
    신규 저장:
      cat, vendor_id, order_date, due_date?, header_remark?
      item_app[], item_model[], item_id[], qty[], unit_price[], expected_date[], item_remark[]
    """
    cat = _get_cat(request)

    try:
        vendor = Vendor.objects.get(pk=int(request.POST.get("vendor_id")))
        order_date = datetime.strptime(
            (request.POST.get("order_date") or date.today().isoformat()), "%Y-%m-%d"
        ).date()
        due_date = (
            datetime.strptime(request.POST.get("due_date"), "%Y-%m-%d").date()
            if request.POST.get("due_date") else None
        )
    except Exception as e:
        return HttpResponseBadRequest(f"Invalid header: {e}")

    order_lot = get_next_lot("PO", order_date)

    order_kwargs = dict(
        category=cat, vendor=vendor,
        order_lot=order_lot, order_date=order_date, due_date=due_date,
        created_by=request.user,
    )
    if hasattr(UnifiedOrder, "remark"):
        order_kwargs["remark"] = (request.POST.get("header_remark") or "").strip()

    order = UnifiedOrder.objects.create(**order_kwargs)

    created_cnt = _upsert_order_items_from_post(request, order, cat, replace=False)

    if created_cnt == 0:
        order.delete()
        return HttpResponseBadRequest("유효한 아이템이 없습니다.")

    messages.success(request, f"[{cat}] 발주 저장 완료 · LOT={order_lot} · 품목수={created_cnt}")
    return redirect(f"/purchase/orders/?cat={cat}")


@require_http_methods(["GET"])
def order_edit(request, order_id: int):
    """
    기존 발주 수정 폼 — form.html을 재사용하되 프리셋을 내려준다.
    """
    order = get_object_or_404(UnifiedOrder, pk=order_id, is_deleted=False)
    cat = order.category

    # 취소/확정 등 편집 불가 조건 차단(사출 UX와 동일)
    if order.order_status != "NEW" or getattr(order, "cancel_at", None):
        messages.warning(request, "이미 취소/진행된 발주는 수정할 수 없습니다.")
        return redirect(f"{reverse('purchase:uni_order_list')}?cat={cat}")

    # 드롭다운에 반드시 기존 벤더가 보이도록 보강
    qs = _vendors_for_cat(cat)
    vendors = list(qs)
    if order.vendor_id not in [v.id for v in vendors]:
        vendors.insert(0, order.vendor)

    # 아이템 프리셋
    preset_items = []
    for it in UnifiedOrderItem.objects.filter(order=order).order_by("id"):
        preset_items.append({
            "item_id": it.item_id,
            "qty": it.qty,
            "unit_price": float(it.unit_price or 0),
            "expected_date": it.expected_date.isoformat() if it.expected_date else "",
            "remark": getattr(it, "remark", "") or "",
        })

    ctx = {
        "cat": cat,
        "vendors": vendors,
        "today": order.order_date.isoformat(),
        "form_action": reverse("purchase:uni_order_update", args=[order.id]),
        "edit_mode": True,
        "preset": {
            "vendor_id": order.vendor_id,
            "order_date": order.order_date.isoformat(),
            "header_remark": getattr(order, "remark", "") or "",
            "items": preset_items,
        },
    }
    return render(request, "purchase/unified/orders/form.html", ctx)


@require_http_methods(["POST"])
@login_required
@transaction.atomic
def order_update(request, order_id: int):
    """
    기존 발주 업데이트 — 간단/안전: 기존 아이템 전부 삭제 후 재생성.
    """
    order = get_object_or_404(UnifiedOrder, pk=order_id, is_deleted=False)
    cat = order.category
    if order.order_status != "NEW" or getattr(order, "cancel_at", None):
        return HttpResponseBadRequest("이미 취소/진행된 발주는 수정할 수 없습니다.")

    try:
        vendor = Vendor.objects.get(pk=int(request.POST.get("vendor_id")))
        order_date = datetime.strptime(
            (request.POST.get("order_date") or date.today().isoformat()), "%Y-%m-%d"
        ).date()
        due_date = (
            datetime.strptime(request.POST.get("due_date"), "%Y-%m-%d").date()
            if request.POST.get("due_date") else None
        )
    except Exception as e:
        return HttpResponseBadRequest(f"Invalid header: {e}")

    # 헤더 업데이트
    order.vendor = vendor
    order.order_date = order_date
    order.due_date = due_date
    if hasattr(order, "remark"):
        order.remark = (request.POST.get("header_remark") or "").strip()
    order.updated_by = request.user if hasattr(order, "updated_by") else None
    order.save()

    # 아이템 싹 지우고 다시 작성
    UnifiedOrderItem.objects.filter(order=order).delete()
    created_cnt = _upsert_order_items_from_post(request, order, cat, replace=False)
    if created_cnt == 0:
        return HttpResponseBadRequest("유효한 아이템이 없습니다.")

    messages.success(request, f"[{cat}] 발주 수정 완료 · LOT={order.order_lot} · 품목수={created_cnt}")
    return redirect(f"{reverse('purchase:uni_order_list')}?cat={cat}")


def _upsert_order_items_from_post(request, order, cat: str, replace: bool) -> int:
    """
    POST 배열에서 항목을 읽어 UnifiedOrderItem을 생성.
    replace=True 면 기존 항목 전부 삭제 후 재생성.
    - 금액 계산은 Decimal 기반으로 변경(혼합연산 오류 방지)
    """
    item_apps   = request.POST.getlist("item_app[]")
    item_models = request.POST.getlist("item_model[]")
    item_ids    = request.POST.getlist("item_id[]")
    qtys        = request.POST.getlist("qty[]")
    unit_prices = request.POST.getlist("unit_price[]")
    exps        = request.POST.getlist("expected_date[]")
    iremarks    = request.POST.getlist("item_remark[]")

    rows = zip_longest(item_apps, item_models, item_ids, qtys, unit_prices, exps, iremarks, fillvalue="")

    if replace:
        UnifiedOrderItem.objects.filter(order=order).delete()

    created_cnt = 0
    for app, model, iid, qty, up, exp, irem in rows:
        app = (app or "").strip().lower()
        model = (model or "").strip().lower()
        if not (app and model and iid and qty):
            continue
        try:
            ct  = ContentType.objects.get_by_natural_key(app, model)
            iid = int(iid)
            q   = Decimal(str(qty))
            # 최신가 제안 포함
            upf = Decimal(str(up)) if str(up).strip() != "" else Decimal(str(_suggest_unit_price(cat, iid)))
            exp_date = datetime.strptime(exp, "%Y-%m-%d").date() if exp else None

            obj = ct.get_object_for_this_type(pk=iid)
            name = (getattr(obj, "name", None) or getattr(obj, "item_name", None) or str(obj))[:200]
            spec = (getattr(obj, "spec", None) or getattr(obj, "spec_name", None) or "")[:200]

            amount = (q * upf).quantize(Decimal("0.0001"))

            item_kwargs = dict(
                order=order, item_ct=ct, item_id=iid,
                qty=int(q), unit_price=float(upf), amount=amount,
                expected_date=exp_date,
                item_name_snapshot=name, spec_snapshot=spec,
            )
            if hasattr(UnifiedOrderItem, "remark"):
                item_kwargs["remark"] = (irem or "").strip()

            UnifiedOrderItem.objects.create(**item_kwargs)
            created_cnt += 1
        except Exception:
            continue

    return created_cnt


# ── 취소 (사출과 동일 UX: 확인 후 상태 변경 + 취소일/자 기록) ───────────────
@require_http_methods(["POST"])
@login_required
@transaction.atomic
def order_cancel(request, order_id: int):
    order = get_object_or_404(UnifiedOrder, pk=order_id, is_deleted=False)
    cat = order.category

    if getattr(order, "cancel_at", None):
        messages.info(request, "이미 취소된 발주입니다.")
        return redirect(f"{reverse('purchase:uni_order_list')}?cat={cat}")

    if order.order_status != "NEW":
        messages.warning(request, "진행중/완료된 발주는 취소할 수 없습니다.")
        return redirect(f"{reverse('purchase:uni_order_list')}?cat={cat}")

    code = _cancel_code()
    if code:
        order.order_status = code
    order.cancel_at = timezone.now()
    if hasattr(order, "cancel_by"):
        order.cancel_by = request.user
    order.save(update_fields=["order_status", "cancel_at", "cancel_by"] if hasattr(order, "cancel_by") else ["order_status", "cancel_at"])

    messages.success(request, "해당 발주를 취소했습니다.")
    return redirect(f"{reverse('purchase:uni_order_list')}?cat={cat}")


# ── (옵션) 엑셀/CSV 다운로드 ────────────────────────────────────────────────
@require_http_methods(["GET"])
def order_export(request):
    """
    현재 필터 조건 그대로 CSV로 내려줌.
    """
    cat = (request.GET.get("cat") or "CHEM").upper()
    request.GET = request.GET.copy()
    request.GET["cat"] = cat
    # 목록과 동일하게 데이터 구성
    today = date.today()
    def_start, def_end = _month_defaults(today)

    qs = (
        UnifiedOrderItem.objects.select_related("order", "order__vendor")
        .filter(order__category=cat, order__is_deleted=False)
    )

    if request.GET.get("order_date_start") or def_start:
        qs = qs.filter(order__order_date__gte=request.GET.get("order_date_start", def_start))
    if request.GET.get("order_date_end") or def_end:
        qs = qs.filter(order__order_date__lte=request.GET.get("order_date_end", def_end))
    if request.GET.get("expected_date_start"):
        qs = qs.filter(expected_date__gte=request.GET.get("expected_date_start"))
    if request.GET.get("expected_date_end"):
        qs = qs.filter(expected_date__lte=request.GET.get("expected_date_end"))
    if request.GET.get("vendor"):
        qs = qs.filter(order__vendor__name__icontains=request.GET.get("vendor"))
    if request.GET.get("product"):
        qs = qs.filter(item_name_snapshot__icontains=request.GET.get("product"))
    if request.GET.get("order_status"):
        qs = qs.filter(order__order_status=request.GET.get("order_status"))
    if request.GET.get("flow_status"):
        qs = qs.filter(order__flow_status=request.GET.get("flow_status"))

    import csv
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="orders_{cat}_{today.isoformat()}.csv"'
    writer = csv.writer(resp)
    writer.writerow([
        "LOT", "발주처", "발주일", "품명", "수량", "단가", "금액",
        "입고예정일", "발주상태", "진행상태", "등록일시", "수정일시"
    ])
    for it in qs.order_by("-order__order_date", "-order_id", "id"):
        o = it.order
        writer.writerow([
            o.order_lot, getattr(o.vendor, "name", "-"),
            o.order_date, it.item_name_snapshot, it.qty,
            it.unit_price, it.amount, it.expected_date,
            o.get_order_status_display(), o.get_flow_status_display(),
            o.created_at, o.updated_at,
        ])
    return resp


# ---------------------------------------------------------------------
# 품목 목록(AJAX) + 단가 서브쿼리
# ---------------------------------------------------------------------
@require_http_methods(["GET"])
def order_get_items(request):
    """
    GET /purchase/orders/get-items/?vendor_id=10&cat=CHEM[&debug=1]
    응답: { items: [...], sql?: ["SELECT ...", ...] }  # debug=1일 때만 sql 리스트 포함
    """
    try:
        cat = (request.GET.get("cat") or "CHEM").upper()
        vendor_id = int(request.GET.get("vendor_id"))
    except Exception:
        return JsonResponse({"items": [], "error": "잘못된 요청"}, status=400)

    debug = request.GET.get("debug") == "1"
    today = date.today().isoformat()
    items = []
    sql_list = []

    def _print_queries(label, ctx):
        for i, q in enumerate(ctx.captured_queries, 1):
            sql = q.get("sql", "")
            tm  = q.get("time", "-")
            print(f"[unified.order_get_items:{label}] #{i} ({tm}s)\n{sql}\n")
            sql_list.append(sql)

    if cat == "CHEM":
        latest_price_sq = ChemicalPrice.objects.filter(
            chemical_id=OuterRef("pk")
        ).order_by("-date").values("price")[:1]

        qs = (
            Chemical.objects
            .filter(customer_id=vendor_id, delete_yn="N", use_yn="Y")
            .annotate(unit_price=Subquery(latest_price_sq, output_field=IntegerField()))
            .values("id", "name", "spec", "unit_price")
        )
        with CaptureQueriesContext(connection) as ctx:
            rows = list(qs)
        _print_queries(f"{cat}", ctx)

        for r in rows:
            items.append({
                "id": r["id"],
                "name": f'{r["name"]}{(" " + r["spec"]) if r["spec"] else ""}',
                "unit_price": int(r["unit_price"] or 0),
                "today": today,
            })

    elif cat == "NF" and NFItem is not None:
        if NFPrice is not None:
            latest_price_sq = NFPrice.objects.filter(
                nonferrous_id=OuterRef("pk")
            ).order_by("-date").values("price")[:1]
            qs = (
                NFItem.objects.filter(customer_id=vendor_id, delete_yn="N", use_yn="Y")
                .annotate(unit_price=Subquery(latest_price_sq, output_field=IntegerField()))
                .values("id", "name", "spec", "unit_price")
            )
        else:
            qs = NFItem.objects.filter(customer_id=vendor_id, delete_yn="N", use_yn="Y") \
                               .values("id", "name", "spec")

        with CaptureQueriesContext(connection) as ctx:
            rows = list(qs)
        _print_queries(f"{cat}", ctx)

        for r in rows:
            items.append({
                "id": r["id"],
                "name": f'{r["name"]}{(" " + r.get("spec","")) if r.get("spec") else ""}',
                "unit_price": int(r.get("unit_price") or 0),
                "today": today,
            })

    elif cat == "SUP" and Submaterial is not None:
        if SubmaterialPrice is not None:
            latest_price_sq = SubmaterialPrice.objects.filter(
                submaterial_id=OuterRef("pk")
            ).order_by("-date").values("price")[:1]
            qs = (
                Submaterial.objects.filter(customer_id=vendor_id)
                .annotate(unit_price=Subquery(latest_price_sq, output_field=IntegerField()))
                .values("id", "name", "spec", "unit_price")
            )
        else:
            qs = Submaterial.objects.filter(customer_id=vendor_id).values("id", "name", "spec")

        with CaptureQueriesContext(connection) as ctx:
            rows = list(qs)
        _print_queries(f"{cat}", ctx)

        for r in rows:
            items.append({
                "id": r["id"],
                "name": f'{r["name"]}{(" " + r.get("spec","")) if r.get("spec") else ""}',
                "unit_price": int(r.get("unit_price") or 0),
                "today": today,
            })

    payload = {"items": items}
    if debug:
        payload["sql"] = sql_list
    return JsonResponse(payload)


# ---------------------------------------------------------------------
# 최신 단가 제안
# ---------------------------------------------------------------------
def _suggest_unit_price(cat: str, item_id: int) -> float:
    try:
        if cat == "CHEM":
            p = ChemicalPrice.objects.filter(chemical_id=item_id).order_by("-date").first()
            return float(getattr(p, "price", 0) or 0)
        elif cat == "NF" and NFPrice is not None:
            p = NFPrice.objects.filter(nonferrous_id=item_id).order_by("-date").first()
            return float(getattr(p, "price", 0) or 0)
        elif cat == "SUP" and SubmaterialPrice is not None:
            p = SubmaterialPrice.objects.filter(submaterial_id=item_id).order_by("-date").first()
            return float(getattr(p, "price", 0) or 0)
    except Exception:
        return 0.0
    return 0.0


# (옵션) import_string 기반 일반화 최신가
def _latest_price(price_model_path: str, fk_name: str, item_id: int) -> float:
    try:
        PriceModel = import_string(price_model_path)
    except Exception:
        return 0.0

    try:
        qs = PriceModel.objects.filter(**{fk_name: item_id}).order_by("-id")
        p = qs.first()
        if not p:
            return 0.0
        for field in ("price", "unit_price", "cost", "amount"):
            val = getattr(p, field, None)
            if val is not None:
                try:
                    return float(val)
                except Exception:
                    continue
        return 0.0
    except Exception:
        return 0.0


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║                            인쇄(발주서)                                   ║
# ╚══════════════════════════════════════════════════════════════════════════╝
@require_http_methods(["GET"])
def order_print(request, order_id):
    """
    통합 발주서 인쇄용 화면
    - '입고 요청일': order.due_date 없으면 아이템 expected_date(최소~최대)로 대체
    - 합계/부가세: Decimal 기반 계산
    - 본문 행수: 20행 고정(빈행 채움, 초과 시 자동 확장)
    """
    # 발주/아이템 조회
    order = get_object_or_404(
        UnifiedOrder.objects.select_related("vendor", "created_by"),
        pk=order_id,
    )
    items = order.items.all().order_by("id")
    item_count = items.count()

    # 입고요청일 텍스트 계산
    dates = items.aggregate(min_date=Min("expected_date"), max_date=Max("expected_date"))
    if order.due_date:
        due_text = order.due_date.strftime("%Y년 %m월 %d일")
    else:
        dmin, dmax = dates["min_date"], dates["max_date"]
        if dmin and dmax:
            if dmin == dmax:
                due_text = dmin.strftime("%Y년 %m월 %d일")
            else:
                due_text = f"{dmin.strftime('%Y년 %m월 %d일')} ~ {dmax.strftime('%Y년 %m월 %d일')}"
        else:
            due_text = "-"

    # 합계 (Decimal 기반)
    totals = items.aggregate(total_qty=Sum("qty"), total_amount=Sum("amount"))
    total_qty = totals["total_qty"] or 0
    total_amount = totals["total_amount"] or Decimal("0")

    # 부가세/총액 (모두 Decimal로 계산)
    VAT_RATE = Decimal("0.10")
    vat_amount = (total_amount * VAT_RATE).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    total_amount_vat = (total_amount + vat_amount).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    # 행수: 최소 20행, 초과 시 아이템 수만큼
    base_rows = 20
    target_rows = max(base_rows, item_count)
    filler_range = range(target_rows - item_count)

    ctx = {
        "order": order,
        "items": items,
        "due_text": due_text,
        "total_qty": total_qty,
        "total_amount": total_amount,
        "total_amount_vat": total_amount_vat,
        # 회사 정보(없으면 템플릿 기본값 사용)
        "company_tel": "(062) 716-8264",
        "company_fax": "(062) 716-8267",
        "company_logo_url": static("purchase/img/seokyung_logo.png"),
        # 현재 시각: USE_TZ 여부와 무관하게 안전
        "now": timezone.now(),
        "page_no": 1,
        "filler_range": filler_range,
    }
    return render(request, "purchase/unified/orders/print.html", ctx)
