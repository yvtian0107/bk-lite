"""大屏方案：未点名的字段由画布保留，写回门禁与仪表盘同一套约定。"""

from apps.operation_analysis.services.dashboard_proposal_service import brief_from_source
from apps.operation_analysis.services.screen_proposal_service import prepare_screen_proposal


def _table_brief():
    return brief_from_source({"id": 3, "name": "告警列表", "chart_type": ["table"], "field_schema": [{"key": "name", "title": "名称"}], "params": []})


def _canvas(mode="edit"):
    return {
        "screenId": "a",
        "mode": mode,
        "items": [{"id": "alarm", "name": "告警列表", "kind": "widget", "chartType": "table"}],
    }


def test_screen_title_only_edit_keeps_the_rest_of_the_widget():
    prepared = prepare_screen_proposal(
        {"schemaVersion": "1.0", "items": [{"id": "alarm", "title": "工单列表"}]},
        [_table_brief()],
        canvas=_canvas(),
    )
    assert prepared["ok"] is True
    item = prepared["proposal"]["items"][0]
    assert item == {"id": "alarm", "kind": "widget", "chartType": "table", "title": "工单列表"}
    assert "valueConfig" not in item


def test_screen_partial_config_edit_is_not_treated_as_a_new_chart():
    prepared = prepare_screen_proposal(
        {"schemaVersion": "1.0", "items": [{"id": "alarm", "valueConfig": {"tableConfig": {"columns": [{"key": "name"}]}}}]},
        [_table_brief()],
        canvas=_canvas(),
    )
    assert prepared["ok"] is True
    item = prepared["proposal"]["items"][0]
    assert item["valueConfig"]["tableConfig"]["columns"][0]["key"] == "name"
    assert "dataSourceParams" not in item["valueConfig"]
    assert prepared.get("skipped") is None


def test_screen_playback_and_share_refuse_every_write():
    proposal = {"schemaVersion": "1.0", "items": [{"id": "alarm", "title": "工单列表"}]}
    for mode in ("share", "playback"):
        result = prepare_screen_proposal(proposal, [_table_brief()], canvas=_canvas(mode))
        assert result["ok"] is False
        assert result["reason"] == "screen_locked"


def test_screen_rejects_a_proposal_that_carries_groups():
    prepared = prepare_screen_proposal(
        {
            "schemaVersion": "1.0",
            "items": [{"id": "alarm", "groupId": "g1", "title": "工单列表"}],
            "groups": [{"i": "g1", "name": "分组"}],
        },
        [_table_brief()],
        canvas=_canvas(),
    )
    assert prepared["ok"] is True
    assert any(item.get("reason") == "screen-no-groups" for item in prepared["skipped"])
    assert "groupId" not in prepared["proposal"]["items"][0]
    assert "groups" not in prepared["proposal"]


def test_screen_unknown_target_is_skipped_not_written():
    prepared = prepare_screen_proposal(
        {"schemaVersion": "1.0", "items": [{"id": "ghost", "title": "不存在"}]},
        [_table_brief()],
        canvas=_canvas(),
    )
    assert prepared["ok"] is True
    assert prepared["proposal"]["items"] == []
    assert any(item.get("reason") == "screen-target-unknown" for item in prepared["skipped"])
