from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db.models import Count, F, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.urls import reverse_lazy
from django.utils import timezone

from injectionorder.models import FlowStatus, InjectionOrder, OrderStatus
from production.models import WorkOrder
from quality.models import (
    IncomingInspection,
    OutgoingInspection,
    OutgoingStatus,
    QCStatus,
)
from sales.models import CustomerOrderItem, SalesShipment


class CustomLoginView(LoginView):
    template_name = 'core/login_page.html'
    redirect_authenticated_user = True
    success_url = reverse_lazy('dashboard')


TREND_DAYS = 14          # 출하/생산 추이 기간
DUE_SOON_DAYS = 7        # 납기 임박 기준(일)


def _daily_series(qs, date_field, value_expr, start, days):
    """[start, start+days) 구간의 일자별 합계를 0 채움 리스트로 반환.
    DateTimeField 는 현지 일자로 절삭해 집계."""
    is_datetime = qs.model._meta.get_field(date_field).get_internal_type() == "DateTimeField"
    lookup = f"{date_field}__date__gte" if is_datetime else f"{date_field}__gte"
    day_expr = TruncDate(date_field) if is_datetime else F(date_field)
    rows = (
        qs.filter(**{lookup: start})
        .annotate(d=day_expr)
        .values("d")
        .annotate(v=value_expr)
        .order_by()
    )
    by_day = {r["d"]: r["v"] or 0 for r in rows}
    return [by_day.get(start + timedelta(days=i), 0) for i in range(days)]


@login_required
def dashboard_view(request):
    now = timezone.now()
    today = timezone.localtime(now).date() if timezone.is_aware(now) else now.date()
    month_start = today.replace(day=1)
    trend_start = today - timedelta(days=TREND_DAYS - 1)

    # ── 영업: 출하 ───────────────────────────────────────────
    shipments = SalesShipment.objects.filter(
        status="CONFIRMED", use_yn="Y", delete_yn="N"
    )
    ship_today = shipments.filter(ship_date=today).aggregate(
        cnt=Count("id"), qty=Sum("total_qty")
    )
    ship_month_qty = shipments.filter(ship_date__gte=month_start).aggregate(
        qty=Sum("total_qty")
    )["qty"] or 0

    # ── 영업: 미출고 수주(납기 지연/임박) ─────────────────────
    open_items = (
        CustomerOrderItem.objects.filter(use_yn="Y", delete_yn="N")
        .exclude(status="출고")
        .filter(order__use_yn="Y", order__delete_yn="N")
        .select_related("order__customer", "product")
    )
    overdue_cnt = open_items.filter(delivery_date__lt=today).count()
    due_soon_cnt = open_items.filter(
        delivery_date__gte=today,
        delivery_date__lte=today + timedelta(days=DUE_SOON_DAYS),
    ).count()
    due_items = open_items.filter(
        delivery_date__lte=today + timedelta(days=DUE_SOON_DAYS)
    ).order_by("delivery_date", "id")[:10]

    # ── 생산: 작업지시 ────────────────────────────────────────
    wo_status = dict(
        WorkOrder.objects.values_list("status").annotate(c=Count("id"))
    )
    wo_done_today = WorkOrder.objects.filter(
        status="생산완료", actual_end__date=today
    ).aggregate(cnt=Count("id"), qty=Sum("order_qty"))
    wo_active = (
        WorkOrder.objects.filter(status__in=["대기", "진행중"])
        .select_related("product", "customer")
        .order_by("-status", "planned_start", "-created_at")[:10]
    )

    # ── 품질 ─────────────────────────────────────────────────
    out_pending = OutgoingInspection.objects.exclude(status=OutgoingStatus.DONE).count()
    inc_pending = IncomingInspection.objects.filter(status=QCStatus.DRAFT).count()
    out_month = OutgoingInspection.objects.filter(
        inspection_date__gte=month_start
    ).aggregate(insp=Sum("inspect_qty"), defect=Sum("defect_qty"))
    insp_qty = out_month["insp"] or 0
    defect_qty = out_month["defect"] or 0
    defect_rate = round(defect_qty / insp_qty * 100, 2) if insp_qty else None

    # ── 구매: 사출 입고 대기 ──────────────────────────────────
    inj_waiting = InjectionOrder.objects.filter(
        dlt_yn="N",
        order_status=OrderStatus.NEW,
        flow_status__in=[FlowStatus.RDY, FlowStatus.PRT],
    ).count()

    # ── 추이 차트(최근 14일) ─────────────────────────────────
    labels = [(trend_start + timedelta(days=i)).strftime("%m/%d") for i in range(TREND_DAYS)]
    ship_series = _daily_series(shipments, "ship_date", Sum("total_qty"), trend_start, TREND_DAYS)
    prod_series = _daily_series(
        WorkOrder.objects.filter(status="생산완료"),
        "actual_end", Sum("order_qty"), trend_start, TREND_DAYS,
    )

    recent_shipments = shipments.select_related("customer").order_by("-ship_date", "-id")[:8]

    context = {
        "today": today,
        "kpi": {
            "ship_today_cnt": ship_today["cnt"] or 0,
            "ship_today_qty": ship_today["qty"] or 0,
            "ship_month_qty": ship_month_qty,
            "overdue_cnt": overdue_cnt,
            "due_soon_cnt": due_soon_cnt,
            "wo_wait": wo_status.get("대기", 0),
            "wo_running": wo_status.get("진행중", 0),
            "wo_done_today_cnt": wo_done_today["cnt"] or 0,
            "wo_done_today_qty": wo_done_today["qty"] or 0,
            "out_pending": out_pending,
            "inc_pending": inc_pending,
            "defect_rate": defect_rate,
            "insp_qty": insp_qty,
            "inj_waiting": inj_waiting,
        },
        "due_items": due_items,
        "wo_active": wo_active,
        "recent_shipments": recent_shipments,
        "due_soon_days": DUE_SOON_DAYS,
        "chart": {"labels": labels, "ship": ship_series, "prod": prod_series},
    }
    return render(request, 'core/dashboard.html', context)
