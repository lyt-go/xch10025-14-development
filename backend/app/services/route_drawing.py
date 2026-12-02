"""补点整组复核与迁徙路线绘制工作流。

一次“补点整组复核”把同一设备、同一补传组的定位点一次性摆到桌面上：
复核人先看到哪些点依据可核实、哪些点不能用，再决定路线按哪些实际通过的点继续画。

核心规则（与业务说明一一对应）：
- 只选中四个点也要按设备补传组整组展开复核，不是只看被选中的点；
- T5 的更正坐标与早前已核的同刻坐标冲突，冲突未核实前不得进入候选路线；
- 原 T5 已从本次绘制撤下，只能在历史已验证路线里按原凭据回看；
- 河口支段必须经过 T5 才能连到北坡，T5 未核准前该段既不能绘制也不能派工；
- 同一次绘制里，任何一个原始定位只能用一次（按定位记录 ID 判重）；
- 路线一旦开始绘制就归绘制人持有，另一人不能重复开单。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from app.store import store

SESSION = "drawing_session"
CREDENTIAL = "route_credential"
POINT_USE = "route_point_use"
ASSIGNMENT = "assignment_queue"
UNASSIGNED = "route_unassigned_segment"

NORTH = "north"
ESTUARY = "estuary"
SEGMENT_NAMES = {NORTH: "北坡连续路段", ESTUARY: "河口支段"}
NAME_TO_KEY = {name: key for key, name in SEGMENT_NAMES.items()}
SEGMENT_CODES = {NORTH: ["T2", "T3", "T4"], ESTUARY: ["T5", "T6", "T7"]}

T5_TIME = "2026-04-05 06:20:00"
T5_ORIGINAL_ID = 12
T5_CORRECTION_ID = 13

WORKFLOW_MODULES = [SESSION, CREDENTIAL, POINT_USE, ASSIGNMENT, UNASSIGNED]


class WorkflowError(Exception):
    """带业务语义的失败；路由层据此返回 4xx。"""

    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _int_list(values: Any) -> list[int]:
    if isinstance(values, (list, tuple)):
        items = values
    else:
        items = _text(values).replace("，", ",").split(",")
    result = []
    for item in items:
        try:
            result.append(int(item))
        except (TypeError, ValueError):
            continue
    return result


def _code_list(values: list[str]) -> str:
    return ",".join(str(value) for value in values)


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _codes(value: Any) -> list[str]:
    return [item for item in _text(value).replace("，", ",").split(",") if item]


def _sessions() -> list[dict[str, Any]]:
    return store.rows(SESSION)


def _find_session(session_id: int) -> dict[str, Any]:
    session = next((row for row in _sessions() if row.get("id") == session_id), None)
    if session is None:
        raise WorkflowError(f"整组复核 {session_id} 不存在", 404)
    return session


def _active_session_for_route(route_id: int) -> dict[str, Any] | None:
    return next(
        (
            row
            for row in _sessions()
            if str(row.get("路线记录ID")) == str(route_id)
            and row.get("processing") not in ("已下发",)
        ),
        None,
    )


def _latest_session_for_route(route_id: int) -> dict[str, Any] | None:
    sessions = [
        row for row in _sessions()
        if str(row.get("路线记录ID")) == str(route_id)
    ]
    return max(sessions, key=lambda row: int(row.get("id", 0)), default=None)


def _active_session_for_group(device: str, group: str) -> dict[str, Any] | None:
    return next(
        (
            row
            for row in _sessions()
            if row.get("设备编号") == device
            and row.get("补传组") == group
            and row.get("processing") not in ("已下发",)
        ),
        None,
    )


def _require_owner(session: dict[str, Any], actor: str) -> None:
    owner = _text(session.get("绘制人"))
    if actor and owner and actor != owner:
        raise WorkflowError(
            f"另一人已在绘制这条路线（绘制人：{owner}），当前角色「{actor}」不能操作"
        )


def _segment_key(value: str) -> str:
    value = _text(value)
    if value in SEGMENT_NAMES:
        return value
    if value in NAME_TO_KEY:
        return NAME_TO_KEY[value]
    raise WorkflowError(f"未知路段「{value}」，只支持北坡连续路段与河口支段", 400)


def _group_rows(session: dict[str, Any]) -> list[dict[str, Any]]:
    device = _text(session.get("设备编号"))
    group = _text(session.get("补传组"))
    return sorted(
        (
            row
            for row in store.rows("location_record")
            if _text(row.get("设备编号")) == device and _text(row.get("补传组")) == group
        ),
        key=lambda row: (str(row.get("点位")), int(row.get("id", 0))),
    )


def _rows_for_codes(rows: list[dict[str, Any]], codes: list[str]) -> list[dict[str, Any]]:
    return [row for row in rows if _text(row.get("点位")) in codes]


def _t5_resolved(session: dict[str, Any]) -> bool:
    return session.get("T5核准") == "已核准"


def _t5_state(session: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    original = next((r for r in rows if r.get("id") == T5_ORIGINAL_ID), None)
    correction = next((r for r in rows if r.get("id") == T5_CORRECTION_ID), None)
    return {
        "点位": "T5",
        "冲突时刻": T5_TIME,
        "状态": session.get("T5核准", "未核准"),
        "决策": session.get("T5决策", ""),
        "决策人": session.get("T5决策人", ""),
        "决策时间": session.get("T5决策时间", ""),
        "决策说明": session.get("T5决策说明", ""),
        "本次采用定位记录ID": T5_CORRECTION_ID if _t5_resolved(session) else None,
        "坐标": [
            {
                "定位记录ID": original.get("id") if original else None,
                "点位": "T5",
                "来源": "早前已核的同刻坐标",
                "批次": original.get("批次", "") if original else "",
                "经纬度": original.get("经纬度", "") if original else "",
                "海拔高度": original.get("海拔高度", "") if original else "",
                "采集依据": original.get("采集依据", "") if original else "",
                "审核状态": original.get("审核状态", "") if original else "",
                "本次绘制": original.get("本次绘制", "") if original else "",
                "可用于本次绘制": False,
            },
            {
                "定位记录ID": correction.get("id") if correction else None,
                "点位": "T5",
                "来源": "设备补传的更正坐标",
                "批次": correction.get("批次", "") if correction else "",
                "经纬度": correction.get("经纬度", "") if correction else "",
                "海拔高度": correction.get("海拔高度", "") if correction else "",
                "采集依据": correction.get("采集依据", "") if correction else "",
                "审核状态": correction.get("审核状态", "") if correction else "",
                "本次绘制": correction.get("本次绘制", "") if correction else "",
                "可用于本次绘制": _t5_resolved(session),
            },
        ],
    }


def _point_view(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "定位记录ID": row.get("id"),
        "点位": row.get("点位", ""),
        "设备编号": row.get("设备编号", ""),
        "补传组": row.get("补传组", ""),
        "批次": row.get("批次", ""),
        "经纬度": row.get("经纬度", ""),
        "海拔高度": row.get("海拔高度", ""),
        "采集依据": row.get("采集依据", ""),
        "审核状态": row.get("审核状态", ""),
        "本次绘制": row.get("本次绘制", ""),
        "状态": row.get("status", ""),
        "异常": bool(row.get("abnormal")),
    }


def _segment_codes(session: dict[str, Any], key: str) -> list[str]:
    field = "北坡点" if key == NORTH else "河口支段点"
    codes = _codes(session.get(field))
    if codes:
        return codes
    if key == NORTH:
        # 没有单独记录北坡点时，取本次选中的北坡点；T5 属于河口支段。
        selected = _codes(session.get("选中点位")) or SEGMENT_CODES[NORTH] + SEGMENT_CODES[ESTUARY]
        codes = [code for code in SEGMENT_CODES[NORTH] if code in selected]
    else:
        codes = list(SEGMENT_CODES[ESTUARY])
    return codes


def _is_withdrawn(row: dict[str, Any]) -> bool:
    return "撤下" in _text(row.get("本次绘制"))


def _segment_points(
    session: dict[str, Any], key: str
) -> tuple[list[dict[str, Any]], str]:
    """返回该段本次可进入候选路线的点位，以及不能用的原因（空串表示可用）."""
    rows = _group_rows(session)
    codes = _segment_codes(session, key)
    if key == NORTH:
        # 撤下的点（如原T5）不算“实际通过的点”，不能出现在持续绘制的草图里。
        return [
            row for row in _rows_for_codes(rows, codes)
            if not _is_withdrawn(row)
        ], ""

    # 河口支段必须经过 T5；T5 未核准前，整段都不能进入候选路线。
    if not _t5_resolved(session):
        if session.get("T5核准") == "已驳回":
            reason = (
                "T5更正坐标已被驳回，需现场复测后重新补传；"
                "河口支段必须经过T5才能连到北坡，当前不能绘制或派工"
            )
        else:
            reason = (
                "河口支段必须经过T5才能连到北坡；T5同刻两份坐标冲突"
                "（早前已核坐标#12 与更正坐标#13）未核准，冲突坐标不得进入候选路线"
            )
        return [], reason

    # 核准更正坐标后，本次只采用更正坐标 #13；原坐标 #12 已撤下，留给历史已验证路线。
    points = []
    for code in codes:
        if code == "T5":
            candidates = [
                row for row in rows
                if row.get("点位") == "T5" and row.get("id") == T5_CORRECTION_ID
            ]
        else:
            candidates = [
                row for row in rows if row.get("点位") == code and not _is_withdrawn(row)
            ]
        points.extend(candidates)
    unusable = [row for row in points if row.get("审核状态") != "已核实"]
    if unusable:
        names = "、".join(str(row.get("点位")) for row in unusable)
        return points, f"点位{names}审核状态未核实，不能进入候选路线"
    return points, ""


def _segment_credential(session: dict[str, Any], key: str) -> dict[str, Any] | None:
    return next(
        (
            row for row in store.rows(CREDENTIAL)
            if str(row.get("绘制单ID")) == str(session.get("id"))
            and row.get("段") == SEGMENT_NAMES[key]
        ),
        None,
    )


def _segment_assignment(session: dict[str, Any], key: str) -> dict[str, Any] | None:
    return next(
        (
            row for row in store.rows(ASSIGNMENT)
            if str(row.get("绘制单ID")) == str(session.get("id"))
            and row.get("段") == SEGMENT_NAMES[key]
            and row.get("status") != "已取消"
        ),
        None,
    )


def _used_point_ids(session_id: int) -> set[int]:
    return {
        int(row.get("定位记录ID"))
        for row in store.rows(POINT_USE)
        if str(row.get("绘制单ID")) == str(session_id)
    }


def _segment_state(session: dict[str, Any], key: str) -> dict[str, Any]:
    credential = _segment_credential(session, key)
    assignment = _segment_assignment(session, key)
    points, reason = _segment_points(session, key)
    codes = _segment_codes(session, key)

    drawable = False
    state = "阻塞"
    if credential:
        state = "已提交"
        reason = f"已按凭据{credential.get('凭据编号')}参与本次绘制"
    elif session.get("processing") == "暂缓" and not _t5_resolved(session):
        state = "本轮暂缓"
        reason = "本轮已暂缓派工；待T5核准后才能继续本轮绘制和派工"
    elif key == ESTUARY and not _t5_resolved(session):
        state = "冲突待核"
    elif points and all(row.get("审核状态") == "已核实" for row in points):
        drawable = True
        state = "可绘制"
        reason = ""

    assignment_state = "未下发"
    if assignment:
        assignment_state = assignment.get("status", "已下发")

    return {
        "段": SEGMENT_NAMES[key],
        "key": key,
        "点位": codes,
        "候选定位记录ID": [row.get("id") for row in points] if points else [],
        "候选点位": [_point_view(row) for row in points],
        "状态": state,
        "可绘制": drawable,
        "原因": reason,
        "凭据": credential,
        "派工": assignment,
        "派工状态": assignment_state,
    }


def _processing_text(session: dict[str, Any]) -> str:
    north = session.get("北坡提交") == "是"
    estuary = session.get("河口提交") == "是"
    if session.get("processing") == "暂缓" and not _t5_resolved(session):
        return "本轮暂缓：T5仍待复核，北坡与河口两段都保留在原单、尚未下发"
    if north and estuary:
        return "两段均已确认并按凭据下发复测"
    if north:
        if _t5_resolved(session):
            return "北坡草图已提交并安排复测；T5已核准，河口支段现在可以继续绘制"
        return "北坡草图已提交并安排复测；河口支段仍受T5冲突阻塞"
    if estuary:
        return "河口支段已提交并安排复测；北坡草图尚未提交"
    if _t5_resolved(session):
        return "T5已核准：北坡与河口两段均可继续绘制和派工"
    return "整组复核待处理：北坡可继续绘制，河口受T5冲突阻塞"


def _summary(
    session: dict[str, Any], rows: list[dict[str, Any]], north_state: dict, estuary_state: dict
) -> tuple[list[str], list[str]]:
    """本次确认了什么、还有什么不能用；两个清单都要能落到具体点位。"""
    north_codes = _segment_codes(session, NORTH)
    confirmed = [
        f"设备{_text(session.get('设备编号'))}补传组{_text(session.get('补传组'))}"
        f"共{len(rows)}个定位点按整组复核，不只是复核被选中的 {session.get('选中点位') or '四点'}",
        f"{'、'.join(north_codes)}采集依据可核实，属于北坡连续路段",
    ]
    if north_state.get("凭据"):
        confirmed.append(
            f"北坡草图已按实际通过的点 {north_state['凭据'].get('点位')} 继续绘制，"
            f"签发凭据{north_state['凭据'].get('凭据编号')}"
        )
    if estuary_state.get("凭据"):
        confirmed.append(
            f"河口支段已按实际通过的点 {estuary_state['凭据'].get('点位')} 继续绘制，"
            f"签发凭据{estuary_state['凭据'].get('凭据编号')}"
        )

    unusable = []
    original = next((row for row in rows if row.get("id") == T5_ORIGINAL_ID), None)
    if original is not None and _text(original.get("本次绘制")).startswith("撤下"):
        unusable.append(
            f"原T5(位置#{original.get('id')})已从本次绘制撤下，"
            "只能在历史已验证路线#1按原凭据RC-2025-0002回看"
        )
    if not _t5_resolved(session):
        unusable.append(
            "T5同刻两份坐标冲突：早前已核坐标#12与更正坐标#13未核实，"
            "冲突坐标不能进入候选路线"
        )
        if not estuary_state.get("凭据"):
            unusable.append(
                "河口支段T5/T6/T7必须经过T5才能连到北坡；当前既不能绘制也不能派工"
            )
    elif session.get("T5核准") == "已驳回":
        unusable.append(
            "T5更正坐标已被驳回，河口支段T5/T6/T7需现场复测后重新补传"
        )
    return confirmed, unusable


def build_state(session: dict[str, Any]) -> dict[str, Any]:
    rows = _group_rows(session)
    route = store.find("migration_track", int(session.get("路线记录ID")))
    uses = [
        row for row in store.rows(POINT_USE)
        if str(row.get("绘制单ID")) == str(session.get("id"))
    ]
    credentials = [
        row for row in store.rows(CREDENTIAL)
        if str(row.get("绘制单ID")) == str(session.get("id"))
    ]
    assignments = [
        row for row in store.rows(ASSIGNMENT)
        if str(row.get("绘制单ID")) == str(session.get("id"))
    ]
    unassigned = [
        row for row in store.rows(UNASSIGNED)
        if str(row.get("绘制单ID")) == str(session.get("id"))
        and row.get("status") != "已下发"
    ]
    used_ids = _used_point_ids(int(session.get("id")))
    north_state = _segment_state(session, NORTH)
    estuary_state = _segment_state(session, ESTUARY)
    confirmed, unusable = _summary(session, rows, north_state, estuary_state)

    def _is_available(row: dict[str, Any]) -> bool:
        text = _text(row.get("本次绘制"))
        # 撤下的点只能在历史已验证路线回看；已参与的点在同一次绘制里不能再出现。
        return (
            row.get("审核状态") == "已核实"
            and int(row.get("id", 0)) not in used_ids
            and "撤下" not in text
            and not text.startswith("已参与")
        )

    usable = [row for row in rows if _is_available(row)]
    unusable_points = [
        row for row in rows if row.get("id") not in {r.get("id") for r in usable}
    ]

    return {
        "session": session,
        "session_id": session.get("id"),
        "路线": route,
        "路线记录ID": session.get("路线记录ID"),
        "绘制人": session.get("绘制人", ""),
        "processing": session.get("processing", ""),
        "状态说明": _processing_text(session),
        "点位": [_point_view(row) for row in rows],
        "本次确认": confirmed,
        "不能用": unusable,
        "可用点位": [row.get("点位") for row in usable],
        "不可用点位": [
            f"{row.get('点位')}(位置#{row.get('id')})" for row in unusable_points
        ],
        "T5": _t5_state(session, rows),
        "路段": [north_state, estuary_state],
        "北坡": north_state,
        "河口支段": estuary_state,
        "凭据": credentials,
        "已参与点位": uses,
        "派工": assignments,
        "未下发段落": unassigned,
    }


def get_session_state(session_id: int) -> dict[str, Any]:
    return build_state(_find_session(session_id))


def list_sessions() -> list[dict[str, Any]]:
    return [build_state(row) for row in _sessions()]


def list_groups() -> list[dict[str, Any]]:
    """按设备 + 补传组列出补传点，供位置记录页选择多条定位做一次复核。"""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in store.rows("location_record"):
        device = _text(row.get("设备编号"))
        group = _text(row.get("补传组"))
        if not group:
            continue
        grouped.setdefault((device, group), []).append(row)

    groups = []
    for (device, group), rows in grouped.items():
        rows = sorted(rows, key=lambda row: (str(row.get("点位")), int(row.get("id", 0))))
        active = _active_session_for_group(device, group)
        groups.append({
            "设备编号": device,
            "补传组": group,
            "点数": len(rows),
            "点位": [_point_view(row) for row in rows],
            "整组复核": build_state(active) if active else None,
            "整组复核ID": active.get("id") if active else None,
            "绘制人": active.get("绘制人", "") if active else "",
            "路线记录ID": active.get("路线记录ID") if active else "",
        })
    return groups


def _infer_route(device_code: str) -> int | None:
    """从设备佩戴对象推断本轮要绘制的开放路线。"""
    device = next(
        (row for row in store.rows("tracking_device")
         if _text(row.get("设备编号")) == device_code),
        None,
    )
    if device is None:
        return None
    animal = _text(device.get("佩戴对象"))
    candidates = [
        row for row in store.rows("migration_track")
        if row.get("追踪个体") == animal and row.get("status") != "已验证"
    ]
    if candidates:
        return int(candidates[0]["id"])
    verified = [
        row for row in store.rows("migration_track")
        if row.get("追踪个体") == animal
    ]
    return int(verified[0]["id"]) if verified else None


def start_session(values: dict[str, Any]) -> dict[str, Any]:
    selected_ids = _int_list(values.get("选中定位记录ID"))
    if not selected_ids:
        raise WorkflowError("请先选中同一设备刚补传的定位点", 400)

    rows = store.rows("location_record")
    selected = [row for row in rows if row.get("id") in selected_ids]
    if len(selected) != len(selected_ids):
        raise WorkflowError("选中的定位记录中有不存在的记录", 400)
    devices = {_text(row.get("设备编号")) for row in selected}
    groups = {_text(row.get("补传组")) for row in selected}
    if len(devices) != 1 or len(groups) != 1 or "" in groups:
        raise WorkflowError("选中的定位点必须来自同一设备的同一补传组", 400)
    device, group = next(iter(devices)), next(iter(groups))

    route_id_raw = values.get("路线记录ID")
    try:
        route_id = int(route_id_raw) if route_id_raw not in (None, "") else _infer_route(device)
    except (TypeError, ValueError):
        route_id = None
    if route_id is None:
        raise WorkflowError("无法从设备佩戴对象推断路线，请指定路线记录ID", 400)
    route = store.find("migration_track", route_id)
    if route is None:
        raise WorkflowError(f"迁徙路线 {route_id} 不存在", 404)

    active = _active_session_for_route(route_id)
    if active is None:
        active = _active_session_for_group(device, group)
    if active is not None:
        raise WorkflowError(
            f"另一人已在绘制这条路线（绘制人：{active.get('绘制人')}，"
            f"整组复核#{active.get('id')}），不能重复开单"
        )

    group_rows = _group_rows({"设备编号": device, "补传组": group})
    group_codes = [_text(row.get("点位")) for row in group_rows]
    selected_codes = [_text(row.get("点位")) for row in selected]
    north_codes = [code for code in SEGMENT_CODES[NORTH] if code in selected_codes]
    estuary_codes = [code for code in SEGMENT_CODES[ESTUARY] if code in group_codes]

    drawer = _text(values.get("绘制人")) or "未指定"
    session = {
        "id": _next_id(_sessions()),
        "status": "待复核",
        "pending": True,
        "abnormal": True,
        "路线记录ID": str(route_id),
        "追踪个体": route.get("追踪个体", ""),
        "绘制人": drawer,
        "设备编号": device,
        "补传组": group,
        "整组点数": str(len(group_rows)),
        "选中点位": _code_list(selected_codes),
        "北坡点": _code_list(north_codes),
        "河口支段点": _code_list(estuary_codes),
        "processing": "待复核",
        "T5核准": "未核准",
        "北坡提交": "否",
        "河口提交": "否",
        "开始时间": _now(),
        "更新时间": _now(),
        "说明": "同一设备补传的多个定位点整组复核；冲突坐标未核实前不得进入候选路线",
    }
    with store.edit_many([SESSION, *WORKFLOW_MODULES]) as records:
        records[SESSION].append(session)
    return build_state(session)


def _next_credential_no(records: list[dict[str, Any]]) -> str:
    current = [
        row for row in records
        if _text(row.get("凭据编号")).startswith("RC-2026-")
    ]
    return f"RC-2026-{len(current) + 1:04d}"


def _ensure_assignment(
    session: dict[str, Any],
    key: str,
    credential: dict[str, Any],
) -> dict[str, Any]:
    existing = _segment_assignment(session, key)
    if existing is not None:
        return existing
    next_day = (date.today() + timedelta(days=1)).isoformat()
    assignment = {
        "id": _next_id(store.rows(ASSIGNMENT)),
        "status": "待领取",
        "pending": True,
        "abnormal": False,
        "班次": f"{next_day} {SEGMENT_NAMES[key]}复测班",
        "测绘对象": session.get("追踪个体", ""),
        "段": SEGMENT_NAMES[key],
        "点位": credential.get("点位", ""),
        "凭据编号": credential.get("凭据编号", ""),
        "路线记录ID": session.get("路线记录ID", ""),
        "绘制单ID": session.get("id"),
        "下发时间": _now(),
        "领取": "",
        "说明": f"由整组复核#{session.get('id')}下发，下一班可领取",
    }
    store.rows(ASSIGNMENT).append(assignment)
    return assignment


def submit_segment(
    session_id: int,
    segment: str,
    actor: str = "",
    dispatch: bool = True,
) -> dict[str, Any]:
    key = _segment_key(segment)
    session = _find_session(session_id)
    _require_owner(session, actor)
    existing = _segment_credential(session, key)
    if existing:
        raise WorkflowError(
            f"{SEGMENT_NAMES[key]}已提交过（凭据{existing.get('凭据编号')}）；"
            "同一次绘制里点位不能使用两遍"
        )
    if session.get("processing") == "暂缓" and not _t5_resolved(session):
        raise WorkflowError("本轮已暂缓派工；必须等T5核准后才能继续本轮绘制和派工")
    if key == ESTUARY and not _t5_resolved(session):
        raise WorkflowError(
            "河口支段必须经过T5才能连到北坡；冲突坐标未核实前不能进入候选路线，"
            "当前不能绘制或派工"
        )

    points, reason = _segment_points(session, key)
    if not points:
        raise WorkflowError(reason or "该段没有可用的候选点位")
    if reason:
        raise WorkflowError(reason)
    used = _used_point_ids(session_id)
    duplicated = [row for row in points if int(row.get("id")) in used]
    if duplicated:
        codes = "、".join(str(row.get("点位")) for row in duplicated)
        raise WorkflowError(
            f"点位{codes}已参与同一次绘制，任何一个原始定位不得在同一次绘制使用两遍"
        )
    not_verified = [row for row in points if row.get("审核状态") != "已核实"]
    if not_verified:
        codes = "、".join(str(row.get("点位")) for row in not_verified)
        raise WorkflowError(f"点位{codes}审核状态未核实，不能进入候选路线")

    with store.edit_many(
        [SESSION, CREDENTIAL, POINT_USE, ASSIGNMENT, UNASSIGNED, "location_record", "migration_track"]
    ) as records:
        session = next(row for row in records[SESSION] if row.get("id") == session_id)
        credential_no = _next_credential_no(records[CREDENTIAL])
        point_codes = [str(row.get("点位")) for row in points]
        credential = {
            "id": _next_id(records[CREDENTIAL]),
            "status": "已签发",
            "pending": False,
            "abnormal": False,
            "凭据编号": credential_no,
            "路线记录ID": str(session.get("路线记录ID")),
            "绘制单ID": session.get("id"),
            "追踪个体": session.get("追踪个体", ""),
            "段": SEGMENT_NAMES[key],
            "点组": f"{point_codes[0]}-{point_codes[-1]}" if point_codes else "",
            "点位": _code_list(point_codes),
            "定位记录ID": _code_list([str(row.get("id")) for row in points]),
            "签发时间": _now(),
            "用途": "本次绘制补点使用",
            "说明": "点位审核通过，按实际通过的点继续绘制",
        }
        records[CREDENTIAL].append(credential)

        for point in points:
            point_id = int(point.get("id"))
            records[POINT_USE].append({
                "id": _next_id(records[POINT_USE]),
                "status": "已入档",
                "pending": False,
                "abnormal": False,
                "路线记录ID": str(session.get("路线记录ID")),
                "绘制单ID": session.get("id"),
                "凭据编号": credential_no,
                "定位记录ID": str(point_id),
                "点位": point.get("点位"),
                "使用时间": _now(),
                "说明": f"{SEGMENT_NAMES[key]}的一次性使用",
            })
            location = next(
                (row for row in records["location_record"] if row.get("id") == point_id),
                None,
            )
            if location is not None:
                location["本次绘制"] = f"已参与（凭据{credential_no}）"

        if key == NORTH:
            session["北坡提交"] = "是"
            session["北坡凭据"] = credential_no
        else:
            session["河口提交"] = "是"
            session["河口凭据"] = credential_no
        if session.get("北坡提交") == "是" and session.get("河口提交") == "是":
            session["processing"] = "已下发"
        elif session.get("北坡提交") == "是":
            session["processing"] = "北坡草图"
        else:
            session["processing"] = "河口支段"
        session["pending"] = not (
            session.get("北坡提交") == "是" and session.get("河口提交") == "是"
        )
        session["abnormal"] = False
        session["更新时间"] = _now()

        assignment = _ensure_assignment(session, key, credential) if dispatch else None

        for row in records[UNASSIGNED]:
            if str(row.get("绘制单ID")) == str(session_id) and row.get("段") == SEGMENT_NAMES[key]:
                row["status"] = "已下发"
                row["pending"] = False
                row["下发凭据"] = credential_no

        route = next(
            (row for row in records["migration_track"]
             if row.get("id") == int(session.get("路线记录ID"))),
            None,
        )
        if route is not None:
            submitted = []
            for name in ("北坡连续路段", "河口支段"):
                if next((row for row in records[CREDENTIAL]
                         if str(row.get("绘制单ID")) == str(session_id) and row.get("段") == name), None):
                    submitted.append(name)
            route["status"] = "已绘制"
            route["pending"] = session.get("processing") != "已下发"
            route["备注说明"] = (
                f"整组复核#{session.get('id')}已确认：{'、'.join(submitted)}；"
                "冲突坐标未核实前不进入候选路线"
            )

    result = build_state(_find_session(session_id))
    if assignment is not None:
        result["本次派工"] = assignment
    return result


def dispatch_segment(session_id: int, segment: str, actor: str = "") -> dict[str, Any]:
    key = _segment_key(segment)
    session = _find_session(session_id)
    _require_owner(session, actor)
    if key == ESTUARY and not _t5_resolved(session):
        raise WorkflowError(
            "河口支段必须经过T5才能连到北坡；T5冲突坐标未核准，不能安排河口复测"
        )
    if session.get("processing") == "暂缓" and not _t5_resolved(session):
        raise WorkflowError("本轮已暂缓派工；等T5核准后才能继续本轮绘制和派工")
    credential = _segment_credential(session, key)
    if credential is None:
        raise WorkflowError(f"{SEGMENT_NAMES[key]}尚未提交草图，不能先安排复测")
    existing = _segment_assignment(session, key)
    if existing is not None:
        return {
            "session": build_state(session),
            "派工": existing,
            "message": f"{SEGMENT_NAMES[key]}已有派工单（{existing.get('status')}），不能重复下发",
        }
    with store.edit_many([ASSIGNMENT, SESSION]) as records:
        session = next(row for row in records[SESSION] if row.get("id") == session_id)
        assignment = _ensure_assignment(session, key, credential)
        session["更新时间"] = _now()
    return {
        "session": build_state(_find_session(session_id)),
        "派工": assignment,
        "message": f"{SEGMENT_NAMES[key]}复测已下发给下一班",
    }


def hold_round(session_id: int, actor: str = "") -> dict[str, Any]:
    session = _find_session(session_id)
    _require_owner(session, actor)
    if session.get("北坡提交") == "是" or session.get("河口提交") == "是":
        raise WorkflowError("已有段落提交，不能整轮暂缓；请继续处理剩余路段")
    if session.get("processing") == "暂缓":
        raise WorkflowError("本轮已经是暂缓状态")
    with store.edit_many([SESSION, UNASSIGNED, ASSIGNMENT]) as records:
        session = next(row for row in records[SESSION] if row.get("id") == session_id)
        session["processing"] = "暂缓"
        session["暂缓说明"] = "本轮暂缓派工，等河口坐标核准后一起派"
        session["更新时间"] = _now()
        existing = {
            row.get("段")
            for row in records[UNASSIGNED]
            if str(row.get("绘制单ID")) == str(session_id)
        }
        for key in (NORTH, ESTUARY):
            if SEGMENT_NAMES[key] in existing:
                continue
            codes = _segment_codes(session, key)
            records[UNASSIGNED].append({
                "id": _next_id(records[UNASSIGNED]),
                "status": "阻塞",
                "pending": True,
                "abnormal": True,
                "路线记录ID": str(session.get("路线记录ID")),
                "绘制单ID": session.get("id"),
                "段": SEGMENT_NAMES[key],
                "点位": _code_list(codes),
                "原因": (
                    "T5同刻两份坐标冲突(#12/#13)未核实，本段暂缓下发"
                    if key == ESTUARY
                    else "本轮选择暂缓派工，北坡连续路段也一并留待T5核准后下发"
                ),
                "下发": "未下发",
                "说明": "保留在原单，核准T5后才能继续本轮绘制和派工",
            })
    return build_state(_find_session(session_id))


def resolve_t5(
    session_id: int,
    decision: str,
    location_id: int | None,
    actor: str = "",
    note: str = "",
) -> dict[str, Any]:
    session = _find_session(session_id)
    _require_owner(session, actor)
    decision = _text(decision)
    if session.get("T5核准") != "未核准":
        raise WorkflowError(
            f"T5已经处理过（{session.get('T5核准')}），不能重复处理"
        )
    if decision not in ("核准更正坐标", "驳回更正坐标"):
        raise WorkflowError(
            "T5处理决策只支持「核准更正坐标」或「驳回更正坐标」", 400
        )
    if decision == "核准更正坐标" and location_id not in (None, T5_CORRECTION_ID):
        raise WorkflowError(
            "原T5(#12)已从本次绘制撤下，只能回看历史已验证路线；"
            "本次只能核准更正坐标(#13)"
        )

    with store.edit_many([SESSION, "location_record"]) as records:
        session = next(row for row in records[SESSION] if row.get("id") == session_id)
        correction = next(
            (row for row in records["location_record"] if row.get("id") == T5_CORRECTION_ID),
            None,
        )
        original = next(
            (row for row in records["location_record"] if row.get("id") == T5_ORIGINAL_ID),
            None,
        )
        if decision == "核准更正坐标":
            if correction is None:
                raise WorkflowError("更正坐标#13不存在，无法核准", 404)
            correction["审核状态"] = "已核实"
            correction["status"] = "已标注"
            correction["abnormal"] = False
            correction["pending"] = False
            correction["本次绘制"] = "冲突已核准，可进入候选路线"
            session["T5核准"] = "已核准"
            session["abnormal"] = False
            session["T5决策说明"] = note or "核准设备补传的更正坐标，原坐标留给历史已验证路线"
        else:
            if correction is not None:
                correction["审核状态"] = "已驳回"
                correction["status"] = "异常数据"
                correction["abnormal"] = True
                correction["pending"] = False
                correction["本次绘制"] = "更正坐标被驳回，需现场复测后重新补传"
            session["T5核准"] = "已驳回"
            session["T5决策说明"] = note or "更正坐标被驳回，需现场复测后重新补传"
        if original is not None:
            original["本次绘制"] = "已撤下（仅历史已验证路线可回看）"
        session["T5决策"] = decision
        session["T5决策人"] = actor or session.get("绘制人", "")
        session["T5决策时间"] = _now()
        if session.get("processing") == "暂缓" and decision == "核准更正坐标":
            session["processing"] = "待复核"
            session["待复核说明"] = "T5已核准，可继续本轮绘制；已保留的原单段落待提交"
        session["pending"] = True
        session["更新时间"] = _now()

    return build_state(_find_session(session_id))


def route_detail(route_id: int) -> dict[str, Any]:
    route = store.find("migration_track", route_id)
    if route is None:
        raise WorkflowError(f"迁徙路线 {route_id} 不存在", 404)
    session = _latest_session_for_route(route_id)
    credentials = [
        row for row in store.rows(CREDENTIAL)
        if str(row.get("路线记录ID")) == str(route_id)
    ]
    point_uses = [
        row for row in store.rows(POINT_USE)
        if str(row.get("路线记录ID")) == str(route_id)
    ]
    assignments = [
        row for row in store.rows(ASSIGNMENT)
        if str(row.get("路线记录ID")) == str(route_id)
    ]
    unassigned = [
        row for row in store.rows(UNASSIGNED)
        if str(row.get("路线记录ID")) == str(route_id)
    ]

    # 早前已验证路线：同一追踪个体、状态已验证。凭据与点位原样返回，不改写。
    historical = []
    for other in store.rows("migration_track"):
        if other.get("id") == route_id or other.get("status") != "已验证":
            continue
        if other.get("追踪个体") != route.get("追踪个体"):
            continue
        historical.append({
            "路线": other,
            "凭据": [
                row for row in store.rows(CREDENTIAL)
                if str(row.get("路线记录ID")) == str(other.get("id"))
            ],
            "已参与点位": [
                row for row in store.rows(POINT_USE)
                if str(row.get("路线记录ID")) == str(other.get("id"))
            ],
            "历史T5": {
                "定位记录ID": T5_ORIGINAL_ID,
                "点位": "T5",
                "说明": "早前已核坐标，按原凭据（RC-2025-0002）回看，不参与本次绘制",
            },
        })

    return {
        "路线": route,
        "整组复核": build_state(session) if session else None,
        "整组复核ID": session.get("id") if session else None,
        "凭据": credentials,
        "已参与点位": point_uses,
        "派工": assignments,
        "未下发段落": unassigned,
        "历史已验证路线": historical,
    }


def list_assignments(status: str = "") -> list[dict[str, Any]]:
    rows = store.rows(ASSIGNMENT)
    if status:
        rows = [row for row in rows if row.get("status") == status]
    return rows


def claim_assignment(assignment_id: int, claimer: str = "") -> dict[str, Any]:
    assignment = next(
        (row for row in store.rows(ASSIGNMENT) if row.get("id") == assignment_id),
        None,
    )
    if assignment is None:
        raise WorkflowError(f"派工单 {assignment_id} 不存在", 404)
    if assignment.get("status") == "已领取":
        raise WorkflowError(
            f"派工单已被{assignment.get('领取') or '他人'}领取，不能重复领取"
        )
    if assignment.get("status") != "待领取":
        raise WorkflowError(f"派工单状态为{assignment.get('status')}，不能领取")
    with store.edit_many([ASSIGNMENT]) as records:
        row = next(item for item in records[ASSIGNMENT] if item.get("id") == assignment_id)
        row["status"] = "已领取"
        row["pending"] = False
        row["领取"] = claimer or "下一班"
        row["领取时间"] = _now()
    return row
