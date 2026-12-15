"""仪表盘的写回门禁：分享页、首页和轮播播放都不写入。"""

import json

from apps.operation_analysis.services.dashboard_proposal_service import brief_from_source, dashboard_canvas_targets, prepare_dashboard_proposal


def _brief():
    return brief_from_source({"id": 3, "name": "告警列表", "chart_type": ["table"], "field_schema": [{"key": "name", "title": "名称"}], "params": []})


def _section(content):
    return {"sections": [{"id": "dashboard-edit-state", "content": json.dumps(content, ensure_ascii=False)}]}


def test_a_locked_snapshot_is_reported_as_locked():
    page = _section({"dashboardId": 7, "mode": "view", "locked": True, "layout": []})
    assert dashboard_canvas_targets(page)["locked"] is True


def test_a_normal_edit_or_view_snapshot_is_writable():
    for mode in ("edit", "view"):
        page = _section({"dashboardId": 7, "mode": mode, "layout": []})
        assert dashboard_canvas_targets(page)["locked"] is False


def test_locked_canvas_refuses_the_whole_write():
    proposal = {"schemaVersion": "1.0", "layout": [{"i": "w1", "name": "工单列表"}]}
    canvas = {"widgets": [{"i": "w1", "name": "告警列表", "chartType": "table", "dataSource": 3}], "groups": [], "locked": True}
    result = prepare_dashboard_proposal(proposal, [_brief()], canvas=canvas)
    assert result["ok"] is False
    assert result["reason"] == "dashboard_locked"


def test_short_list_carries_the_lock_so_a_too_long_snapshot_cannot_bypass_it():
    compact = {"widgets": [{"i": "w1", "name": "告警列表"}], "groups": [], "locked": True}
    page = {
        "sections": [
            {"id": "dashboard-canvas-targets", "content": json.dumps(compact, ensure_ascii=False)},
            {"id": "dashboard-edit-state", "content": "仪表盘编辑配置过长，本轮无法安全搭盘。请先减少组件后再描述调整。"},
        ]
    }
    assert dashboard_canvas_targets(page)["locked"] is True


def test_writable_canvas_still_writes():
    proposal = {"schemaVersion": "1.0", "layout": [{"i": "w1", "name": "工单列表"}]}
    canvas = {"widgets": [{"i": "w1", "name": "告警列表", "chartType": "table", "dataSource": 3}], "groups": [], "locked": False}
    result = prepare_dashboard_proposal(proposal, [_brief()], canvas=canvas)
    assert result["ok"] is True
    assert result["proposal"]["layout"][0]["name"] == "工单列表"


def test_the_page_flags_reach_the_canvas_short_list_end_to_end():
    from apps.opspilot.services.skill_channel_chat_service import _remember_dashboard_canvas

    page = {
        "sections": [
            {
                "id": "dashboard-canvas-targets",
                "content": json.dumps({"widgets": [{"i": "w1", "name": "告警列表"}], "groups": [], "locked": True}),
            }
        ]
    }
    params = {}
    _remember_dashboard_canvas(params, page)
    assert params["dashboard_canvas"]["locked"] is True


def test_the_tool_tells_the_model_a_locked_page_was_not_written(monkeypatch):
    from apps.opspilot.metis.llm.tools.ops_analysis_dashboard import prepare_dashboard_proposal as tool

    calls = []
    monkeypatch.setattr(
        "apps.opspilot.metis.llm.tools.ops_analysis_dashboard._run_dashboard_rpc",
        lambda method, **kwargs: calls.append(method) or {"ok": False, "reason": "dashboard_locked", "pending": []},
    )
    config = {
        "configurable": {
            "caller_identity": {"username": "alice", "domain": "default", "team_id": 7, "include_children": False},
            "dashboard_canvas": {"widgets": [], "groups": [], "locked": True},
        }
    }
    result = tool.func({"schemaVersion": "1.0", "layout": [{"i": "w1", "name": "工单列表"}]}, "current", config)

    assert calls == ["prepare_dashboard_proposal"]
    assert result["success"] is False
    assert "只读" in result["_next_step_hint"]
    assert result["data"]["turn"]["pending"][0]["action"] == "stop"
