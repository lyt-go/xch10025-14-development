"""位置记录补点整组复核与迁徙路线绘制接口。

路由层只做参数整形和错误映射；业务判断全部在 services/route_drawing.py。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel, Field

from app.services import route_drawing

router = APIRouter(prefix="/api", tags=["路线绘制"])


def _run(fn, *args, **kwargs) -> Any:
    try:
        return fn(*args, **kwargs)
    except route_drawing.WorkflowError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message)


class StartSessionPayload(BaseModel):
    route_id: int | None = None
    point_ids: list[int] = Field(default_factory=list)
    actor: str | None = None


class SegmentPayload(BaseModel):
    actor: str | None = None
    dispatch: bool = True


class DispatchPayload(BaseModel):
    actor: str | None = None


class ResolveT5Payload(BaseModel):
    actor: str | None = None
    decision: str = "核准更正坐标"
    location_id: int | None = None
    note: str = ""


class ClaimPayload(BaseModel):
    claimer: str | None = None


@router.get("/route-groups")
def route_groups() -> dict[str, Any]:
    """位置记录页用：按设备补传组列出多条定位，供一次整组复核。"""
    return {"groups": route_drawing.list_groups()}


@router.get("/route-sessions")
def route_sessions() -> dict[str, Any]:
    return {"sessions": route_drawing.list_sessions()}


@router.post("/route-sessions")
def start_route_session(payload: StartSessionPayload) -> dict[str, Any]:
    state = _run(
        route_drawing.start_session,
        {
            "路线记录ID": payload.route_id,
            "选中定位记录ID": payload.point_ids,
            "绘制人": payload.actor,
        },
    )
    return {"ok": True, "message": "整组复核已建立", "entry": state}


@router.get("/route-sessions/{session_id}")
def route_session(session_id: int) -> dict[str, Any]:
    return _run(route_drawing.get_session_state, session_id)


@router.post("/route-sessions/{session_id}/segments/{segment}/submit")
def submit_route_segment(
    session_id: int, segment: str, payload: SegmentPayload
) -> dict[str, Any]:
    state = _run(
        route_drawing.submit_segment,
        session_id,
        segment,
        actor=payload.actor or "",
        dispatch=payload.dispatch,
    )
    return {"ok": True, "message": state["状态说明"], "entry": state}


@router.post("/route-sessions/{session_id}/segments/{segment}/dispatch")
def dispatch_route_segment(
    session_id: int, segment: str, payload: DispatchPayload
) -> dict[str, Any]:
    result = _run(
        route_drawing.dispatch_segment, session_id, segment, actor=payload.actor or ""
    )
    return {"ok": True, **result}


@router.post("/route-sessions/{session_id}/hold")
def hold_route_round(session_id: int, payload: DispatchPayload) -> dict[str, Any]:
    state = _run(route_drawing.hold_round, session_id, actor=payload.actor or "")
    return {"ok": True, "message": state["状态说明"], "entry": state}


@router.post("/route-sessions/{session_id}/t5")
def resolve_route_t5(session_id: int, payload: ResolveT5Payload) -> dict[str, Any]:
    state = _run(
        route_drawing.resolve_t5,
        session_id,
        payload.decision,
        payload.location_id,
        actor=payload.actor or "",
        note=payload.note,
    )
    return {"ok": True, "message": state["T5"]["状态"], "entry": state}


@router.get("/routes/{route_id}/detail")
def route_detail(route_id: int) -> dict[str, Any]:
    """迁徙路线详情：本次整组复核、凭据、已参与点位、历史已验证路线。"""
    return _run(route_drawing.route_detail, route_id)


@router.get("/assignments")
def assignments(status: str | None = Query(default=None)) -> dict[str, Any]:
    return {"assignments": route_drawing.list_assignments(status or "")}


@router.post("/assignments/{assignment_id}/claim")
def claim_assignment(assignment_id: int, payload: ClaimPayload) -> dict[str, Any]:
    row = _run(
        route_drawing.claim_assignment, assignment_id, payload.claimer or "下一班"
    )
    return {"ok": True, "message": f"已领取{row.get('段')}复测", "entry": row}
