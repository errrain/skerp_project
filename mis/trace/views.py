# mis/trace/views.py
"""
LOT 추적(Trace)

흐름:  OR(발주) → IN(입고 헤더) → IN-SS(입고 서브) → JB(작업) → C-LOT(완성 박스) → SH(출하)

어떤 LOT 을 입력하든
  - 위쪽(원자재 방향)으로 부모를 끝까지 따라가고
  - 아래쪽(출하 방향)으로 자식을 끝까지 따라가서
하나의 그래프로 그린다. 옆 가지(같은 박스에 섞인 다른 작업의 원자재 등)는
기준 LOT 과 직접 이어진 경로만 포함한다.
"""

import logging
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from injectionorder.models import InjectionOrder
from production.models import WorkOrder, WorkOrderInjectionUsage
from purchase.models import InjectionReceipt, InjectionReceiptLine
from quality.models import FinishedBox, FinishedBoxFill
from sales.models import SalesShipment, SalesShipmentLine

logger = logging.getLogger(__name__)

# 그래프가 비정상적으로 커지는 것을 막는 상한
MAX_NODES = 300


# ─────────────────────────────────────────────
#  LOT 타입
# ─────────────────────────────────────────────

class LotType:
    ORDER = "ORDER"                # OR 발주 LOT
    RECEIPT_HEADER = "RECEIPT"     # IN 입고 헤더 LOT
    RECEIPT_LINE = "RECEIPT_LINE"  # IN-SS 입고 서브 LOT
    WORK = "WORK"                  # JB 작업 LOT
    CLOT = "CLOT"                  # C-LOT 완성 박스
    SHIP = "SHIP"                  # SH 출하 LOT
    UNKNOWN = "UNKNOWN"


LOT_TYPE_LABEL = {
    LotType.ORDER: "발주 LOT",
    LotType.RECEIPT_HEADER: "입고 헤더 LOT",
    LotType.RECEIPT_LINE: "입고 서브 LOT",
    LotType.WORK: "작업 LOT",
    LotType.CLOT: "완성 LOT",
    LotType.SHIP: "출하 LOT",
    LotType.UNKNOWN: "LOT",
}

# Mermaid classDef 이름 (아래 MERMAID_CLASSDEFS 와 반드시 같은 이름)
LOT_CLASS_MAP = {
    LotType.ORDER: "lotOrder",
    LotType.RECEIPT_HEADER: "lotIn",
    LotType.RECEIPT_LINE: "lotInss",
    LotType.WORK: "lotWork",
    LotType.CLOT: "lotClot",
    LotType.SHIP: "lotShip",
}

MERMAID_CLASSDEFS = [
    "  classDef lotOrder fill:#fff3cd,stroke:#ffb300,stroke-width:1.5px,color:#333;",
    "  classDef lotIn fill:#e3f2fd,stroke:#1976d2,stroke-width:1.5px,color:#333;",
    "  classDef lotInss fill:#e8f5e9,stroke:#2e7d32,stroke-width:1.5px,color:#333;",
    "  classDef lotWork fill:#ede7f6,stroke:#673ab7,stroke-width:1.5px,color:#333;",
    "  classDef lotClot fill:#fff8e1,stroke:#f9a825,stroke-width:1.5px,color:#333;",
    "  classDef lotShip fill:#ffebee,stroke:#d32f2f,stroke-width:1.5px,color:#333;",
    "  classDef root stroke:#000,stroke-width:3px;",
]


def detect_lot_type(lot_no: str) -> str:
    """LOT 번호 접두어로 타입 판별 (대소문자 무시)."""
    lot_no = (lot_no or "").strip().upper()

    if lot_no.startswith("OR"):
        return LotType.ORDER
    if lot_no.startswith("IN"):
        # IN20260210001-02 처럼 '-' 가 있으면 서브 LOT
        return LotType.RECEIPT_LINE if "-" in lot_no else LotType.RECEIPT_HEADER
    # 실제 데이터: JB20261201003 (하이픈 없음). 예전 형식 JB20251211-001 도 허용
    if re.match(r"^JB\d{8}-?\d{3,}$", lot_no):
        return LotType.WORK
    if lot_no.startswith("C-"):
        return LotType.CLOT
    if lot_no.startswith("SH"):
        return LotType.SHIP
    return LotType.UNKNOWN


# ─────────────────────────────────────────────
#  그래프 구조
# ─────────────────────────────────────────────

@dataclass
class LotNode:
    key: str         # Mermaid 노드 ID (N0, N1, ...)
    lot_no: str
    lot_type: str
    is_root: bool = False


@dataclass
class LotEdge:
    src: str         # 위쪽(원자재) 노드 key
    dst: str         # 아래쪽(출하) 노드 key


@dataclass
class LotGraph:
    nodes: List[LotNode] = field(default_factory=list)
    edges: List[LotEdge] = field(default_factory=list)
    truncated: bool = False


# (LotType, 모델 객체) 한 쌍을 "LOT 하나"로 다룬다
Ref = Tuple[str, object]


def _lot_no_of(lot_type: str, obj) -> str:
    return {
        LotType.ORDER: lambda o: o.order_lot,
        LotType.RECEIPT_HEADER: lambda o: o.receipt_lot,
        LotType.RECEIPT_LINE: lambda o: o.sub_lot,
        LotType.WORK: lambda o: o.work_lot,
        LotType.CLOT: lambda o: o.lot_no,
        LotType.SHIP: lambda o: o.sh_lot,
    }[lot_type](obj) or f"(LOT 없음 #{obj.pk})"


def find_root(lot_type: str, lot_no: str) -> Optional[object]:
    """입력한 LOT 번호에 해당하는 DB 객체 (대소문자 무시)."""
    lookup = {
        LotType.ORDER: (InjectionOrder, "order_lot"),
        LotType.RECEIPT_HEADER: (InjectionReceipt, "receipt_lot"),
        LotType.RECEIPT_LINE: (InjectionReceiptLine, "sub_lot"),
        LotType.WORK: (WorkOrder, "work_lot"),
        LotType.CLOT: (FinishedBox, "lot_no"),
        LotType.SHIP: (SalesShipment, "sh_lot"),
    }.get(lot_type)
    if not lookup:
        return None
    model, field_name = lookup
    return model.objects.filter(**{f"{field_name}__iexact": lot_no}).order_by("pk").first()


def parents_of(lot_type: str, obj) -> List[Ref]:
    """한 단계 위(원자재 방향) LOT 목록."""
    if lot_type == LotType.RECEIPT_HEADER:
        return [(LotType.ORDER, obj.order)] if obj.order_id else []
    if lot_type == LotType.RECEIPT_LINE:
        return [(LotType.RECEIPT_HEADER, obj.receipt)] if obj.receipt_id else []
    if lot_type == LotType.WORK:
        qs = WorkOrderInjectionUsage.objects.filter(workorder=obj, line__isnull=False).select_related("line")
        return [(LotType.RECEIPT_LINE, u.line) for u in qs]
    if lot_type == LotType.CLOT:
        qs = FinishedBoxFill.objects.filter(box=obj, inspection__workorder__isnull=False) \
                                    .select_related("inspection__workorder")
        return [(LotType.WORK, f.inspection.workorder) for f in qs]
    if lot_type == LotType.SHIP:
        qs = SalesShipmentLine.objects.filter(shipment=obj, finished_box__isnull=False).select_related("finished_box")
        return [(LotType.CLOT, ln.finished_box) for ln in qs]
    return []


def children_of(lot_type: str, obj) -> List[Ref]:
    """한 단계 아래(출하 방향) LOT 목록."""
    if lot_type == LotType.ORDER:
        return [(LotType.RECEIPT_HEADER, r) for r in InjectionReceipt.objects.filter(order=obj)]
    if lot_type == LotType.RECEIPT_HEADER:
        return [(LotType.RECEIPT_LINE, ln) for ln in InjectionReceiptLine.objects.filter(receipt=obj)]
    if lot_type == LotType.RECEIPT_LINE:
        qs = WorkOrderInjectionUsage.objects.filter(line=obj, workorder__isnull=False).select_related("workorder")
        return [(LotType.WORK, u.workorder) for u in qs]
    if lot_type == LotType.WORK:
        qs = FinishedBoxFill.objects.filter(inspection__workorder=obj, box__isnull=False).select_related("box")
        return [(LotType.CLOT, f.box) for f in qs]
    if lot_type == LotType.CLOT:
        qs = SalesShipmentLine.objects.filter(finished_box=obj, shipment__isnull=False).select_related("shipment")
        return [(LotType.SHIP, ln.shipment) for ln in qs]
    return []


def build_trace_graph(lot_type: str, root_obj) -> LotGraph:
    """기준 LOT 에서 위/아래로 BFS 하여 그래프 생성."""
    graph = LotGraph()
    keys: Dict[Tuple[str, int], str] = {}
    edge_set = set()

    def node(ref: Ref, is_root: bool = False) -> str:
        t, o = ref
        ident = (t, o.pk)
        if ident not in keys:
            keys[ident] = f"N{len(keys)}"
            graph.nodes.append(LotNode(keys[ident], _lot_no_of(t, o), t, is_root))
        return keys[ident]

    def edge(src: str, dst: str) -> None:
        if (src, dst) not in edge_set:
            edge_set.add((src, dst))
            graph.edges.append(LotEdge(src, dst))

    root: Ref = (lot_type, root_obj)
    root_key = node(root, is_root=True)

    for direction in ("up", "down"):
        queue = deque([root])
        visited = {(lot_type, root_obj.pk)}
        while queue:
            if len(keys) >= MAX_NODES:
                graph.truncated = True
                break
            cur = queue.popleft()
            cur_key = keys[(cur[0], cur[1].pk)]
            nexts = parents_of(*cur) if direction == "up" else children_of(*cur)
            for nxt in nexts:
                nxt_key = node(nxt)
                if direction == "up":
                    edge(nxt_key, cur_key)
                else:
                    edge(cur_key, nxt_key)
                ident = (nxt[0], nxt[1].pk)
                if ident not in visited:
                    visited.add(ident)
                    queue.append(nxt)

    assert root_key == "N0"
    return graph


# ─────────────────────────────────────────────
#  Mermaid 코드 생성
# ─────────────────────────────────────────────

def _mermaid_label(node: LotNode) -> str:
    lot = node.lot_no.replace('"', "#quot;")
    return f'{lot}<br/>({LOT_TYPE_LABEL.get(node.lot_type, "LOT")})'


def build_mermaid_from_graph(graph: LotGraph) -> str:
    lines: List[str] = ["graph LR", *MERMAID_CLASSDEFS]

    # 노드 정의 (한 번씩)
    for n in graph.nodes:
        lines.append(f'  {n.key}["{_mermaid_label(n)}"]')
    # 연결
    for e in graph.edges:
        lines.append(f"  {e.src} --> {e.dst}")
    # 색상 클래스
    for n in graph.nodes:
        cls = LOT_CLASS_MAP.get(n.lot_type)
        if cls:
            lines.append(f"  class {n.key} {cls};")
    root = next((n for n in graph.nodes if n.is_root), None)
    if root:
        lines.append(f"  class {root.key} root;")
    return "\n".join(lines)


def _summary(lot_no: str, lot_type: str, graph: LotGraph) -> str:
    order = [LotType.ORDER, LotType.RECEIPT_HEADER, LotType.RECEIPT_LINE,
             LotType.WORK, LotType.CLOT, LotType.SHIP]
    counts = {t: 0 for t in order}
    for n in graph.nodes:
        counts[n.lot_type] = counts.get(n.lot_type, 0) + 1
    parts = [f"{LOT_TYPE_LABEL[t]} {counts[t]}" for t in order if counts[t]]
    text = f"{lot_no} ({LOT_TYPE_LABEL.get(lot_type, 'LOT')}) 기준 · " + " / ".join(parts)
    if graph.truncated:
        text += f" · ⚠ 노드가 {MAX_NODES}개를 넘어 일부만 표시"
    return text


# ─────────────────────────────────────────────
#  Views
# ─────────────────────────────────────────────

def lot_trace_page(request):
    """LOT Trace 메인 화면 (/mis/trace/). ?lot_no= 로 바로 조회 가능."""
    return render(request, "mis/trace/lot_trace.html", {"lot_no": request.GET.get("lot_no", "")})


@require_GET
def lot_trace_api(request):
    """
    LOT Trace API (/mis/trace/api/?lot_no=...)
    응답: { success, message | (summary, mermaid, root, node_count) }
    """
    lot_no = (request.GET.get("lot_no") or "").strip()
    if not lot_no:
        return JsonResponse({"success": False, "message": "LOT 번호를 입력해 주세요."}, status=400)

    lot_type = detect_lot_type(lot_no)
    if lot_type == LotType.UNKNOWN:
        return JsonResponse(
            {"success": False,
             "message": f"인식할 수 없는 LOT 형식입니다: {lot_no} (OR / IN / IN-서브 / JB / C- / SH 로 시작)"},
            status=400,
        )

    try:
        root_obj = find_root(lot_type, lot_no)
        if root_obj is None:
            return JsonResponse(
                {"success": False,
                 "message": f"{lot_no} ({LOT_TYPE_LABEL[lot_type]}) 을(를) DB 에서 찾을 수 없습니다."},
                status=404,
            )

        graph = build_trace_graph(lot_type, root_obj)
        return JsonResponse({
            "success": True,
            "root": _lot_no_of(lot_type, root_obj),
            "summary": _summary(_lot_no_of(lot_type, root_obj), lot_type, graph),
            "node_count": len(graph.nodes),
            "mermaid": build_mermaid_from_graph(graph),
        })
    except Exception as e:  # noqa: BLE001 - 화면에 원인을 보여주기 위해 전체 포착
        logger.exception("LOT TRACE ERROR lot_no=%s", lot_no)
        return JsonResponse({"success": False, "message": f"LOT Trace 처리 중 오류: {e}"}, status=500)
