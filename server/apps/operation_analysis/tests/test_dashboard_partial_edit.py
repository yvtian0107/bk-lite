"""只改点名的内容：未点名的字段、位置和分组由画布保留。"""

from apps.operation_analysis.services.dashboard_proposal_service import brief_from_source, prepare_dashboard_proposal


def _table_brief():
    return brief_from_source({"id": 3, "name": "告警列表", "chart_type": ["table"], "field_schema": [{"key": "name", "title": "名称"}], "params": []})


def _line_brief():
    return brief_from_source(
        {
            "id": 5,
            "name": "告警趋势",
            "chart_type": ["line"],
            "field_schema": [{"key": "ts", "title": "时间"}, {"key": "count", "title": "数量"}],
            "params": [],
        }
    )


def _canvas():
    return {
        "widgets": [
            {"i": "w-table", "name": "告警列表", "chartType": "table", "dataSource": 3, "params": []},
            {"i": "w-line", "name": "告警趋势", "chartType": "line", "dataSource": 5, "params": []},
        ],
        "groups": [{"i": "g1", "name": "总览"}],
    }


def test_title_only_edit_of_an_existing_widget_is_accepted():
    prepared = prepare_dashboard_proposal(
        {"schemaVersion": "1.0", "layout": [{"i": "w-table", "name": "工单列表"}]},
        [_table_brief(), _line_brief()],
        canvas=_canvas(),
    )
    assert prepared["ok"] is True
    item = prepared["proposal"]["layout"][0]
    assert item["i"] == "w-table"
    assert item["name"] == "工单列表"
    assert "valueConfig" not in item
    assert "x" not in item and "w" not in item
    assert "groupId" not in item


def test_named_geometry_only_edit_of_an_existing_widget_is_accepted():
    prepared = prepare_dashboard_proposal(
        {"schemaVersion": "1.0", "layout": [{"i": "w-line", "h": 6}]},
        [_table_brief(), _line_brief()],
        canvas=_canvas(),
    )
    assert prepared["ok"] is True
    item = prepared["proposal"]["layout"][0]
    assert item["h"] == 6
    assert "x" not in item and "w" not in item
    assert "valueConfig" not in item


def test_partial_field_edit_is_validated_as_a_delta_not_a_whole_widget():
    prepared = prepare_dashboard_proposal(
        {
            "schemaVersion": "1.0",
            "layout": [
                {"i": "w-table", "valueConfig": {"chartType": "table", "dataSource": 3, "tableConfig": {"columns": [{"key": "name", "title": "名称"}]}}}
            ],
        },
        [_table_brief(), _line_brief()],
        canvas=_canvas(),
    )
    assert prepared["ok"] is True
    item = prepared["proposal"]["layout"][0]
    assert item["i"] == "w-table"
    column = item["valueConfig"]["tableConfig"]["columns"][0]
    assert column["key"] == "name"
    assert column["title"] == "名称"
    assert "selectedFields" not in item["valueConfig"]
    assert "dimensionField" not in item["valueConfig"]


def test_new_widget_still_needs_its_required_fields():
    rejected = prepare_dashboard_proposal(
        {"schemaVersion": "1.0", "layout": [{"i": "fresh", "name": "新表", "valueConfig": {"chartType": "table", "dataSource": 3}}]},
        [_table_brief(), _line_brief()],
        canvas=_canvas(),
    )
    assert rejected["ok"] is False
    assert rejected["reason"] == "incomplete_widget"
    assert rejected["pending"][0]["missing"] == ["tableConfig.columns"]


def test_existing_widget_with_unknown_field_is_still_refused():
    rejected = prepare_dashboard_proposal(
        {
            "schemaVersion": "1.0",
            "layout": [{"i": "w-table", "valueConfig": {"chartType": "table", "dataSource": 3, "selectedFields": ["nope"]}}],
        },
        [_table_brief(), _line_brief()],
        canvas=_canvas(),
    )
    assert rejected["ok"] is False
    assert rejected["reason"] == "unknown_field"


def test_chart_and_source_change_is_not_a_delta():
    """换图表或换数据源是整份替换，仍按完整组件要求校验。"""
    rejected = prepare_dashboard_proposal(
        {"schemaVersion": "1.0", "layout": [{"i": "w-table", "valueConfig": {"chartType": "table", "dataSource": 5}}]},
        [_table_brief(), _line_brief()],
        canvas=_canvas(),
    )
    assert rejected["ok"] is False


def test_editing_a_widget_missing_from_the_canvas_is_refused():
    rejected = prepare_dashboard_proposal(
        {"schemaVersion": "1.0", "layout": [{"i": "ghost", "name": "不存在的组件"}]},
        [_table_brief()],
        canvas={"widgets": [], "groups": []},
    )
    assert rejected["ok"] is False
    assert rejected["reason"] == "canvas_target"
