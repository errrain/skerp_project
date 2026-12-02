# purchase/views/injection/issues.py

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Dict, Optional
from uuid import uuid4

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from master.models import Warehouse
from purchase.models import InjectionIssue, InjectionReceipt, InjectionReceiptLine

from ._common import _today_local, DEFAULT_WH_CODE, logger


def _new_issue_batch_id() -> str:
    """이슈 묶음(batch) 식별용 짧은 유니크 문자열"""
    return uuid4().hex


def _parse_move_date(s: Optional[str]) -> date:
    if not s:
        return _today_local()
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return _today_local()


def _parse_payload(request) -> Dict:
    from urllib.parse import parse_qs
    ctype = request.META.get("CONTENT_TYPE", "")
    raw = request.body or b""
    try:
        text = raw.decode("utf-8", errors="replace")
    except Exception:
        text = str(raw)

    logger.debug("[REQ] ctype=%s len=%s body[:200]=%r", ctype, len(raw), text[:200])

    if "application/json" in ctype:
        try:
            return json.loads(text)
        except Exception as e:
            logger.warning("JSON parse error: %s; body[:120]=%r", e, text[:120])

    if request.POST:
        return request.POST.dict()

    if text:
        try:
            qd = {k: (v[0] if isinstance(v, list) else v) for k, v in parse_qs(text).items()}
            return qd
        except Exception as e:
            logger.warning("parse_qs error: %s", e)

    return {}


def _create_issue_and_number(
    *, user, move_date, qty, from_wh, to_wh,
    receipt, remark="", receipt_line=None, batch_id=None
):
    """
    1) 임시번호로 INSERT (UNIQUE 회피)
    2) 최종번호로 UPDATE (중복 시 -01, -02 ... 접미사 부여)
    """
    if not from_wh or not to_wh:
        raise ValueError("from_warehouse, to_warehouse는 필수입니다.")
    if getattr(from_wh, "id", None) == getattr(to_wh, "id", None):
        raise ValueError("같은 창고로는 이동할 수 없습니다.")

    # 1) INSERT with TMP번호 (정확히 20자)
    tmp_no = "TMP" + uuid4().hex[:17]  # 3 + 17 = 20
    issue = InjectionIssue.objects.create(
        receipt_lot=tmp_no,
        date=move_date,
        qty=qty,
        remark=remark,
        created_by=user,
        receipt=receipt,
        from_warehouse=from_wh,
        to_warehouse=to_wh,
        receipt_line=receipt_line,
        batch_id=batch_id,
        is_used_at_issue=False,
    )

    # 2) 최종번호 산출: ISYYYYMMDD + 6자리 receipt.id
    base_no = f"IS{move_date.strftime('%Y%m%d')}{receipt.id:06d}"  # 16자
    final_no = base_no

    # 이미 같은 번호가 있으면 -01, -02 ...로 붙여서 20자 내 보장
    if InjectionIssue.objects.filter(receipt_lot=final_no).exclude(id=issue.id).exists():
        # 기존 suffix 확인
        siblings = (
            InjectionIssue.objects
            .filter(receipt_lot__startswith=base_no)
            .exclude(id=issue.id)
            .values_list("receipt_lot", flat=True)
        )
        # 존재하는 suffix 수집
        used = set()
        for s in siblings:
            if len(s) > len(base_no) and s.startswith(base_no + "-"):
                suf = s[len(base_no) + 1:]  # '-' 뒤
                if suf.isdigit():
                    used.add(int(suf))
        # 다음 번호 찾기 (01부터)
        n = 1
        while True:
            cand = f"{base_no}-{n:02d}"  # 18~19자
            if len(cand) > 20:
                # 100 이상이면 3자리 시도(최대 20자까지 허용)
                cand = f"{base_no}-{n}"
                if len(cand) > 20:
                    raise ValueError("이슈 번호가 20자를 초과합니다.")
            if n not in used and not InjectionIssue.objects.filter(receipt_lot=cand).exclude(id=issue.id).exists():
                final_no = cand
                break
            n += 1

    # UPDATE 최종번호
    issue.receipt_lot = final_no
    issue.save(update_fields=["receipt_lot"])
    return issue


def _next_issue_lot(move_date):
    """
    (예비) ISYYYYMMDD + 6자리 시퀀스.
    같은 날짜 prefix의 최댓값을 잡고 +1. (트랜잭션 내 select_for_update로 충돌 완화)
    """
    prefix = f"IS{move_date.strftime('%Y%m%d')}"
    with transaction.atomic():
        last = (
            InjectionIssue.objects
            .select_for_update()
            .filter(receipt_lot__startswith=prefix)
            .order_by('-receipt_lot')
            .values_list('receipt_lot', flat=True)
            .first()
        )
        seq = int(last[-6:]) + 1 if last else 1
    return f"{prefix}{seq:06d}"


def _bad(msg: str, *, reason: str = None, status: int = 400, extra: dict | None = None):
    # 공통 에러 응답(JSON)
    payload = {"ok": False, "msg": msg}
    if reason:
        payload["reason"] = reason
    if extra:
        payload["extra"] = extra
    return JsonResponse(payload, status=status)


@login_required
def issue_group_fragment(request, receipt_id: int):
    """
    부분/전체 이동 성공 후, 해당 receipt 그룹만 다시 렌더링해서 돌려준다.
    쿼리파라미터:
      - current_wh: 현재 리스트 필터(예: 'sk_wh_5')
    응답(JSON):
      - {ok: true, remove: true}  -> 현재 위치에 남은 서브라인이 없으므로, 프론트에서 tbody 제거
      - {ok: true, html: "<tr>...</tr>..."} -> tbody.innerHTML로 교체
    """
    current_wh = (request.GET.get("current_wh") or "").strip()

    # 헤더 조회
    r = (
        InjectionReceipt.objects
        .select_related("warehouse", "order")
        .filter(id=receipt_id, is_active=True, is_deleted=False)
        .first()
    )
    if not r:
        return JsonResponse({"ok": False, "msg": "헤더 LOT을 찾을 수 없습니다."}, status=404)

    # 제품명 계산(원래 리스트와 동일한 안전 로직)
    name = "-"
    try:
        first_item_mgr = getattr(r.order, "items", None)
        first_item = first_item_mgr.all().first() if first_item_mgr is not None else None
        if first_item:
            name = (
                getattr(getattr(first_item, "product", None), "name", None)
                or getattr(getattr(first_item, "injection", None), "name", None)
                or getattr(first_item, "name", "")
            ) or "-"
        if name == "-":
            name = (
                getattr(getattr(r.order, "product", None), "name", None)
                or getattr(r.order, "product_name", None)
                or getattr(r.order, "item_name", None)
                or "-"
            )
    except Exception:
        pass
    r.product_display = name or "-"

    # 서브라인 재조회: 현재 위치(current_wh)에 남아있는 라인만
    lines_qs = InjectionReceiptLine.objects.filter(receipt_id=r.id).select_related("warehouse").order_by("sub_seq")
    if current_wh:
        # 기본: 라인.warehouse의 code가 current_wh 인 것
        # 레거시 데이터 대비: 라인.warehouse가 NULL이면 헤더 창고 코드로 간주
        lines_qs = lines_qs.filter(
            Q(warehouse__warehouse_id=current_wh) |
            Q(warehouse__isnull=True, receipt__warehouse__warehouse_id=current_wh)
        )
    sl = list(lines_qs)

    # 창고 목록 + 기본 목적지
    warehouses = list(Warehouse.objects.filter(is_deleted="N").order_by("warehouse_id"))
    default_dest_id = next(
        (w.id for w in warehouses if getattr(w, "warehouse_id", None) == "sk_wh_9"),
        (warehouses[0].id if warehouses else None),
    )

    if not sl:
        return JsonResponse({"ok": True, "remove": True})

    html = render(
        request,
        "purchase/injection/issues/_group_rows.html",
        {"r": r, "sl": sl, "warehouses": warehouses, "default_dest_id": default_dest_id},
    ).content.decode("utf-8")

    return JsonResponse({"ok": True, "html": html})


# ─────────────────────────────────────────────────────────────────────────────
# 출고(이동) 목록/저장
# ─────────────────────────────────────────────────────────────────────────────
@require_GET
def issue_list(request):
    # 기본 기간: 오늘-7 ~ 오늘
    today = _today_local()
    default_from = today - timedelta(days=7)

    q          = (request.GET.get("q") or "").strip()
    date_from  = (request.GET.get("date_from") or default_from.strftime("%Y-%m-%d")).strip()
    date_to    = (request.GET.get("date_to") or today.strftime("%Y-%m-%d")).strip()
    wh_code_in = (request.GET.get("wh") or "").strip()
    use_status = (request.GET.get("use_status") or "").strip()

    # 요청이 없으면 기본 창고 고정(wh5)
    effective_wh = wh_code_in or DEFAULT_WH_CODE

    # 1) 기간/사용가능 헤더 먼저
    header_qs = (
        InjectionReceipt.objects
        .filter(is_active=True, is_deleted=False, is_used=False)
        .select_related("order", "warehouse")
        .order_by("-date", "-id")
    )
    if date_from:
        header_qs = header_qs.filter(date__gte=date_from)
    if date_to:
        header_qs = header_qs.filter(date__lte=date_to)

    receipts = list(header_qs)
    rec_ids  = [r.id for r in receipts] or [0]

    # 2) 라인(서브 LOT) 실위치 기준 필터
    #    - 라인.warehouse 코드가 선택값
    #    - 라인.warehouse가 NULL이면 헤더.warehouse 코드로 간주
    lines_qs = (
        InjectionReceiptLine.objects
        .filter(receipt_id__in=rec_ids)
        .select_related("warehouse", "receipt", "receipt__warehouse")
        .order_by("sub_seq")
        .filter(
            Q(warehouse__warehouse_id=effective_wh) |
            Q(warehouse__isnull=True, receipt__warehouse__warehouse_id=effective_wh)
        )
    )

    allowed_status = {"미사용", "부분사용", "사용완료"}
    if use_status in allowed_status:
        lines_qs = lines_qs.filter(use_status=use_status)

    # 3) receipt별 라인 묶기(라인이 한 개도 없으면 해당 헤더 제외)
    lines_by_receipt: dict[int, list] = {}
    for ln in lines_qs:
        lines_by_receipt.setdefault(ln.receipt_id, []).append(ln)

    filtered_receipts = [r for r in receipts if r.id in lines_by_receipt]

    # 4) 품명 표시 + 라인 부착
    q_lower = q.lower()
    items = []
    for r in filtered_receipts:
        # 품명 표시(폴백 안전)
        name = "-"
        try:
            first_item_qs = getattr(r.order, "items", None)
            first_item = first_item_qs.all().first() if first_item_qs is not None else None
            if first_item:
                name = (
                    getattr(getattr(first_item, "product", None), "name", None)
                    or getattr(getattr(first_item, "injection", None), "name", None)
                    or getattr(first_item, "name", "")
                    or "-"
                )
            if name == "-":
                name = (
                    getattr(getattr(r.order, "product", None), "name", None)
                    or getattr(r.order, "product_name", None)
                    or getattr(r.order, "item_name", None)
                    or "-"
                )
        except Exception:
            pass
        r.product_display = name or "-"
        r.sub_lines = lines_by_receipt.get(r.id, [])

        if q:
            if (r.product_display or "").lower().find(q_lower) != -1:
                items.append(r)
        else:
            items.append(r)

    # 5) 페이징
    paginator = Paginator(items, 20)
    page_num = request.GET.get("page") or 1
    page_obj = paginator.get_page(page_num)

    qd = request.GET.copy()
    qd.pop("page", None)
    querystring = qd.urlencode()

    warehouses = list(Warehouse.objects.filter(is_deleted="N").order_by("warehouse_id"))

    default_dest_id = next(
        (w.id for w in warehouses if getattr(w, "warehouse_id", None) == "sk_wh_9"),
        (warehouses[0].id if warehouses else None),
    )

    ctx = {
        "items": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "querystring": querystring,
        "warehouses": warehouses,
        "default_dest_id": default_dest_id,
        "today": today,
        "filter": {
            "q": q,
            "date_from": date_from,
            "date_to": date_to,
            "wh": effective_wh,  # 선택값 유지
            "use_status": use_status,
        },
        "selected_wh": effective_wh,
        "DEFAULT_WH_CODE": DEFAULT_WH_CODE,
    }
    return render(request, "purchase/injection/issues/list.html", ctx)


@require_POST
def issue_add(request, receipt_id: int):
    if not request.user.is_authenticated:
        return _bad("로그인이 필요합니다.", reason="auth", status=403)

    payload = _parse_payload(request)
    if not payload:
        return _bad("잘못된 요청 바디(빈 요청)", reason="empty_body")

    try:
        dest_wh_id = int(payload.get("dest_wh_id"))
    except (TypeError, ValueError):
        dest_wh_id = None
    move_date  = _parse_move_date(payload.get("move_date"))
    remark     = (payload.get("remark") or "").strip()

    raw_sub_ids = payload.get("sub_line_ids") or []
    if isinstance(raw_sub_ids, (list, tuple)):
        try:
            sub_ids = sorted({int(x) for x in raw_sub_ids})
        except (TypeError, ValueError):
            sub_ids = []
    else:
        sub_ids = []

    if not dest_wh_id:
        return _bad("이동할 창고를 선택하세요.", reason="no_dest")

    with transaction.atomic():
        receipt = (
            InjectionReceipt.objects
            .select_for_update()
            .select_related("warehouse", "order")
            .filter(id=receipt_id, is_active=True, is_deleted=False, is_used=False)
            .first()
        )
        if not receipt:
            return _bad("대상 입고 데이터를 찾을 수 없거나 이미 사용됨.",
                        reason="no_receipt", extra={"receipt_id": receipt_id})

        dest = Warehouse.objects.filter(id=dest_wh_id, is_deleted="N").first()
        if not dest:
            return _bad("이동할 창고가 존재하지 않습니다.",
                        reason="no_dest_wh", extra={"dest_wh_id": dest_wh_id})

        # ----- 부분 이동(서브 LOT 지정) -----
        if sub_ids:
            line_qs = (
                InjectionReceiptLine.objects
                .filter(receipt_id=receipt.id, id__in=sub_ids)
                .select_for_update()
            )
            lines = list(line_qs)
            if not lines:
                return _bad("선택된 서브 LOT이 없습니다.",
                            reason="no_lines", extra={"receipt_id": receipt.id, "sub_ids": sub_ids})

            movable, skipped = [], []
            for ln in lines:
                if ln.warehouse_id == dest.id:
                    skipped.append(ln)
                else:
                    movable.append(ln)

            if not movable:
                return _bad("이미 해당 창고에 있는 서브 LOT 입니다.",
                            reason="already_there",
                            extra={"dest_id": dest.id,
                                   "line_ids": [ln.id for ln in lines],
                                   "skipped_ids": [ln.id for ln in skipped]})

            batch_id = _new_issue_batch_id()
            moved_ids = []

            for ln in movable:
                from_wh = ln.warehouse or receipt.warehouse
                ln.warehouse = dest
                ln.save(update_fields=["warehouse"])
                moved_ids.append(ln.id)

                _create_issue_and_number(
                    receipt=receipt,
                    move_date=move_date,
                    qty=ln.qty,
                    remark=remark,
                    from_wh=from_wh,
                    to_wh=dest,
                    user=request.user,
                    receipt_line=ln,
                    batch_id=batch_id,
                )

            all_to_dest = not InjectionReceiptLine.objects.filter(
                receipt_id=receipt.id
            ).exclude(warehouse_id=dest.id).exists()
            if all_to_dest and receipt.warehouse_id != dest.id:
                receipt.warehouse = dest
                receipt.save(update_fields=["warehouse"])

            return JsonResponse({
                "ok": True,
                "moved": len(movable),
                "moved_ids": moved_ids,
                "skipped_ids": [ln.id for ln in skipped],
                "batch_id": batch_id,
            })

        # ----- 전체 이동(헤더 단위) -----
        lines_qs = (
            InjectionReceiptLine.objects
            .filter(receipt_id=receipt.id)
            .select_for_update()
        )

        src_ids = set(lines_qs.values_list("warehouse_id", flat=True))
        if len(src_ids) == 1:
            only_src_id = next(iter(src_ids))
            from_wh_for_issue = Warehouse.objects.filter(id=only_src_id).first() or receipt.warehouse
        else:
            from_wh_for_issue = receipt.warehouse

        movable_qs = lines_qs.exclude(warehouse_id=dest.id)
        movable_cnt = movable_qs.count()
        if movable_cnt == 0:
            return _bad("이미 모든 서브 LOT이 해당 창고에 있습니다.",
                        reason="all_there",
                        extra={"dest_id": dest.id, "receipt_id": receipt.id})

        movable_qs.update(warehouse=dest)

        if receipt.warehouse_id != dest.id:
            receipt.warehouse = dest
            receipt.save(update_fields=["warehouse"])

        total_qty = lines_qs.aggregate(total=Sum("qty"))["total"] or 0

        _create_issue_and_number(
            receipt=receipt,
            move_date=move_date,
            qty=total_qty,
            remark=remark,
            from_wh=from_wh_for_issue,
            to_wh=dest,
            user=request.user,
            receipt_line=None,
            batch_id=_new_issue_batch_id(),
        )

        return JsonResponse({"ok": True, "moved": movable_cnt})


@require_POST
def issue_add_bulk(request):
    if not request.user.is_authenticated:
        return HttpResponseForbidden("로그인이 필요합니다.")

    payload = _parse_payload(request)
    ids       = payload.get("ids") or []
    dest_wh_id= payload.get("dest_wh_id")
    move_date = _parse_move_date(payload.get("move_date"))
    remark    = (payload.get("remark") or "").strip()

    if not ids:
        return HttpResponseBadRequest("이동 대상이 없습니다.")
    if not dest_wh_id:
        return HttpResponseBadRequest("이동할 창고를 선택하세요.")

    dest = Warehouse.objects.filter(id=dest_wh_id, is_deleted="N").first()
    if not dest:
        return HttpResponseBadRequest("이동할 창고가 존재하지 않습니다.")

    results = []
    batch_id = _new_issue_batch_id()

    for rid in ids:
        with transaction.atomic():
            receipt = (
                InjectionReceipt.objects
                .select_for_update()
                .select_related("warehouse")
                .filter(id=rid, is_active=True, is_deleted=False, is_used=False)
                .first()
            )
            if not receipt:
                results.append({"id": rid, "ok": False, "msg": "입고 데이터 없음/사용불가"})
                continue

            lines_qs = InjectionReceiptLine.objects.select_for_update().filter(receipt_id=receipt.id)
            movable_qs = lines_qs.exclude(warehouse_id=dest.id)
            movable_cnt = movable_qs.count()
            if movable_cnt == 0:
                results.append({"id": rid, "ok": False, "msg": "이미 목적지"})
                continue

            # 출발 창고(from_wh) 결정
            src_ids = set(lines_qs.values_list("warehouse_id", flat=True))
            if len(src_ids) == 1:
                only_src_id = next(iter(src_ids))
                from_wh_for_issue = Warehouse.objects.filter(id=only_src_id).first() or receipt.warehouse
            else:
                from_wh_for_issue = receipt.warehouse

            # 라인 이동
            movable_qs.update(warehouse=dest)

            # 헤더 동기화
            if receipt.warehouse_id != dest.id:
                receipt.warehouse = dest
                receipt.save(update_fields=["warehouse"])

            total_qty = lines_qs.aggregate(total=Sum("qty"))["total"] or 0
            _create_issue_and_number(
                receipt=receipt,
                move_date=move_date,
                qty=total_qty,
                remark=remark,
                from_wh=from_wh_for_issue,   # ✅ 보장
                to_wh=dest,
                user=request.user,
                receipt_line=None,
                batch_id=batch_id,
            )
            results.append({"id": rid, "ok": True, "moved": movable_cnt})

    moved_total = sum(r.get("moved", 0) for r in results if r.get("ok"))
    return JsonResponse({"ok": True, "batch_id": batch_id, "moved_total": moved_total, "results": results})
