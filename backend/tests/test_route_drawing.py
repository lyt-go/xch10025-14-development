"""补点整组复核与路线绘制工作流的关键不变量检查。

运行：
    cd backend && .venv/bin/python tests/test_route_drawing.py

每个用例都用独立临时库，避免互相污染；失败时以非零退出码结束。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_results: list[tuple[str, bool, str]] = []


def case(name: str):
    def register(fn):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["WORKBENCH_DB"] = str(Path(tmp) / "wb.sqlite3")
            # 每个用例重新导入，拿到只属于该临时库的 store 单例。
            for module in list(sys.modules):
                if module.startswith("app"):
                    del sys.modules[module]
            from app.services import route_drawing as rd
            try:
                fn(rd)
                _results.append((name, True, ""))
            except AssertionError as error:
                _results.append((name, False, str(error)))
        return fn
    return register


@case("整组复核按补传组展开，选中四点仍覆盖七点")
def _(rd):
    state = rd.list_groups()[0]["整组复核"]
    assert len(state["点位"]) == 7, state["点位"]
    assert state["本次确认"][0].count("7") >= 1


@case("T2-T4 北坡可绘制，河口支段受 T5 冲突阻塞")
def _(rd):
    state = rd.list_groups()[0]["整组复核"]
    assert state["北坡"]["可绘制"], state["北坡"]
    assert [p["点位"] for p in state["北坡"]["候选点位"]] == ["T2", "T3", "T4"]
    assert not state["河口支段"]["可绘制"]
    assert any("T5" in item for item in state["不能用"])


@case("先出北坡草图：下一班可领取，河口仍不能绘制或派工")
def _(rd):
    state = rd.submit_segment(1, "north", actor="张凤龙")
    assert state["北坡"]["凭据"]["点位"] == "T2,T3,T4"
    claimable = [a for a in state["派工"] if a["status"] == "待领取"]
    assert claimable and claimable[0]["段"] == "北坡连续路段"
    assert state["河口支段"]["派工状态"] == "未下发"
    try:
        rd.dispatch_segment(1, "estuary", actor="张凤龙")
    except rd.WorkflowError:
        pass
    else:
        raise AssertionError("T5 未核准时不应能安排河口复测")


@case("核准 T5 更正坐标后，河口支段可绘制且只用更正坐标")
def _(rd):
    rd.submit_segment(1, "north", actor="张凤龙")
    state = rd.resolve_t5(1, "核准更正坐标", 13, actor="张凤龙")
    assert state["T5"]["本次采用定位记录ID"] == 13
    points = [p["定位记录ID"] for p in state["河口支段"]["候选点位"]]
    assert 13 in points and 12 not in points
    after = rd.submit_segment(1, "estuary", actor="张凤龙")
    assert after["processing"] == "已下发"


@case("原 T5 不能作为本次绘制候选点")
def _(rd):
    try:
        rd.resolve_t5(1, "核准更正坐标", 12, actor="张凤龙")
    except rd.WorkflowError as error:
        assert "只能回看历史已验证路线" in error.message
    else:
        raise AssertionError("原 T5 不应能核准进入本次绘制")


@case("同一原始定位不能在同一次绘制用两遍")
def _(rd):
    from app.store import store
    with store.edit("drawing_session") as rows:
        rows[0]["北坡点"] = "T2,T3,T4,T5"
        rows[0]["T5核准"] = "已核准"
    with store.edit_many(["location_record"]) as records:
        for row in records["location_record"]:
            if row["id"] == 13:
                row["审核状态"] = "已核实"
    rd.submit_segment(1, "north", actor="张凤龙")
    try:
        rd.submit_segment(1, "estuary", actor="张凤龙")
    except rd.WorkflowError as error:
        assert "不得在同一次绘制使用两遍" in error.message
    else:
        raise AssertionError("重复使用同一点位应被拒绝")


@case("另一人不能操作已被持有的路线")
def _(rd):
    for action in (
        lambda: rd.submit_segment(1, "north", actor="李雪茹"),
        lambda: rd.hold_round(1, actor="李雪茹"),
        lambda: rd.resolve_t5(1, "核准更正坐标", 13, actor="李雪茹"),
    ):
        try:
            action()
        except rd.WorkflowError as error:
            assert "另一人已在绘制这条路线" in error.message
        else:
            raise AssertionError("非绘制人不应能操作")


@case("本轮暂缓：两段留原单，T5 核准后才能继续")
def _(rd):
    state = rd.hold_round(1, actor="张凤龙")
    assert state["processing"] == "暂缓"
    assert {u["段"] for u in state["未下发段落"]} == {"北坡连续路段", "河口支段"}
    try:
        rd.submit_segment(1, "north", actor="张凤龙")
    except rd.WorkflowError as error:
        assert "必须等T5核准后" in error.message
    else:
        raise AssertionError("暂缓期间不应能提交")
    rd.resolve_t5(1, "核准更正坐标", 13, actor="张凤龙")
    after = rd.submit_segment(1, "north", actor="张凤龙")
    assert after["北坡"]["凭据"]["凭据编号"].startswith("RC-2026-")
    assert [u["段"] for u in after["未下发段落"]] == ["河口支段"]


@case("详情回查：本次凭据与已参与点位齐全，历史凭据原样")
def _(rd):
    rd.submit_segment(1, "north", actor="张凤龙")
    rd.resolve_t5(1, "核准更正坐标", 13, actor="张凤龙")
    rd.submit_segment(1, "estuary", actor="张凤龙")
    detail = rd.route_detail(7)
    pairs = {(u["点位"], u["定位记录ID"]) for u in detail["已参与点位"]}
    assert pairs == {("T2", "9"), ("T3", "10"), ("T4", "11"), ("T5", "13"), ("T6", "14"), ("T7", "15")}
    history = detail["历史已验证路线"][0]
    assert {c["凭据编号"] for c in history["凭据"]} == {"RC-2025-0001", "RC-2025-0002"}
    assert history["历史T5"]["定位记录ID"] == 12


failed = [item for item in _results if not item[1]]
for name, ok, detail in _results:
    print(("PASS" if ok else "FAIL"), name, detail if not ok else "")
print(f"\n{len(_results) - len(failed)}/{len(_results)} passed")
sys.exit(1 if failed else 0)
