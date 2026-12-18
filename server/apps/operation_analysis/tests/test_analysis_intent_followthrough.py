"""意图、续接、参数、检索和部分完成的行为回归。

这些断言看最终授权和画布增量，不要求固定的工具顺序或逐字相同的方案。
"""

import json
from pathlib import Path

from apps.operation_analysis.services.analysis_ai_harness import (
    classify_analysis_turn,
    gate_analysis_tool_plan,
    resolve_analysis_turn,
    unmet_requirements,
)
from apps.operation_analysis.services.analysis_write_scope import validate_analysis_write_scope
from apps.operation_analysis.services.dashboard_proposal_service import brief_from_source, prepare_dashboard_proposal, search_briefs
from apps.operation_analysis.services.screen_proposal_service import prepare_screen_proposal
from apps.opspilot.metis.llm.agent.tool_execution_planner import ToolExecutionPlan, ToolExecutionStep

NAMES = {"search_data_sources", "prepare_dashboard_proposal", "prepare_screen_proposal", "request_user_choice", "resolve_dashboard_data_origin"}
CMDB = "帮我做一个 CMDB 资源概览，展示主机总数、资源类型分布、各业务资源数量和近一个月资源增长趋势"
SOURCE_API = Path(__file__).resolve().parents[1] / "support-files" / "source_api.json"


def _plan(steps):
    return ToolExecutionPlan(goal="配置", steps=[ToolExecutionStep(objective=objective, tools=tools) for objective, tools in steps])


def _tools(plan):
    return [list(step.tools) for step in plan.steps]


def _gate(message, steps, *, screen=False, prior=None, canvas=None):
    return gate_analysis_tool_plan(
        _plan(steps),
        message=message,
        available_names=NAMES,
        screen_canvas=screen,
        on_canvas=screen or canvas is not None,
        max_steps=4,
        prior=prior,
        canvas=canvas,
        surface="screen" if screen else "dashboard",
    )


def test_cmdb_overview_enters_configuration_without_handing_metrics_back():
    canvas = {"screenId": "s1", "items": []}
    assert classify_analysis_turn(CMDB, on_canvas=True) == "build"
    planned = _gate(CMDB, [("检索", ["search_data_sources"]), ("追问", ["request_user_choice"])], screen=True, canvas=canvas)
    assert _tools(planned) == [["search_data_sources"], ["prepare_screen_proposal"]]
    overview = _gate("帮我做一个 CMDB 资源概览", [("检索", ["search_data_sources"]), ("追问", ["request_user_choice"])], screen=True, canvas=canvas)
    assert "prepare_screen_proposal" in _tools(overview)[-1]
    assert "request_user_choice" not in [tool for step in _tools(overview) for tool in step]
    assert classify_analysis_turn("这种概览怎么做") == "read_only"
    assert _tools(_gate("停止", [("套用", ["prepare_screen_proposal"])], screen=True, canvas=canvas)) == []


def test_redesign_is_authorized_and_a_mixed_task_is_not_hijacked():
    redesign = _gate(
        "帮我重新设计一下这个大屏，让它更适合领导汇报",
        [("追问", ["request_user_choice"])],
        screen=True,
        canvas={"screenId": "s1", "items": [{"id": "a"}]},
    )
    assert _tools(redesign) == [["prepare_screen_proposal"]]
    logs = _gate("看看这个 pod 为什么重启", [("查日志", ["search_logs"])])
    assert _tools(logs) == [["search_logs"]]


def test_choice_continuation_keeps_the_original_task_and_a_correction_wins():
    prior = {"intent": "build", "instruction": "给我加一个展示告警数量的组件", "awaiting": True, "surface": "dashboard", "targetId": "7"}
    canvas = {"dashboardId": "7", "widgets": []}
    resolved = resolve_analysis_turn("当前未恢复的", prior=prior, canvas=canvas, surface="dashboard")
    assert resolved["continued"] is True
    assert resolved["intent"] == "build"
    assert "告警数量" in resolved["instruction"]
    assert resolved["instruction"].endswith("当前未恢复的")
    corrected = resolve_analysis_turn("改成已恢复的", prior={**prior, "instruction": resolved["instruction"]}, canvas=canvas, surface="dashboard")
    assert corrected["instruction"].endswith("已恢复的")
    switched = resolve_analysis_turn("当前未恢复的", prior=prior, canvas={"dashboardId": "8", "widgets": []}, surface="dashboard")
    assert switched["continued"] is False
    assert classify_analysis_turn("停止") == "read_only"


def test_position_growth_background_and_explicit_coordinates():
    screen = {"screenId": "s1", "items": [{"id": "pie", "name": "资源类型分布", "chartType": "pie", "h": 200, "w": 300}]}
    both = {"id": "pie", "chartType": "bar", "x": 1400}
    assert (
        validate_analysis_write_scope({"schemaVersion": "1.0", "items": [both]}, surface="screen", canvas=screen, utterance="把资源类型分布改成柱状图，再把它放到右边")
        is None
    )
    chart_only = validate_analysis_write_scope(
        {"schemaVersion": "1.0", "items": [{"id": "pie", "chartType": "bar"}]},
        surface="screen",
        canvas=screen,
        utterance="把资源类型分布改成柱状图，再把它放到右边",
    )
    assert chart_only["ok"] is False
    grown = validate_analysis_write_scope(
        {"schemaVersion": "1.0", "items": [{"id": "pie", "h": 280}]},
        surface="screen",
        canvas={**screen, "selectedId": "pie"},
        utterance="再大一点",
    )
    assert grown is None
    same_size = validate_analysis_write_scope(
        {"schemaVersion": "1.0", "items": [{"id": "pie", "h": 200}]},
        surface="screen",
        canvas={**screen, "selectedId": "pie"},
        utterance="再大一点",
    )
    assert same_size["ok"] is False
    background = validate_analysis_write_scope(
        {"schemaVersion": "1.0", "items": [{"id": "new", "chartType": "line"}], "viewport": {"background": {"type": "preset"}}},
        surface="screen",
        canvas={"screenId": "s1", "items": []},
        utterance="只改背景",
    )
    assert background["ok"] is False
    pinned = validate_analysis_write_scope(
        {"schemaVersion": "1.0", "items": [{"id": "pie", "x": 1200}]},
        surface="screen",
        canvas=screen,
        utterance="横坐标为 1200",
    )
    assert pinned is None
    replaced = validate_analysis_write_scope(
        {"schemaVersion": "1.0", "items": [{"id": "pie", "x": 48}]},
        surface="screen",
        canvas=screen,
        utterance="横坐标为 1200",
    )
    assert replaced["ok"] is False


def test_two_same_names_ask_only_for_the_target():
    canvas = {"widgets": [{"i": "a", "name": "CPU"}, {"i": "b", "name": "CPU"}]}
    missed = validate_analysis_write_scope(
        {"schemaVersion": "1.0", "layout": [{"i": "a", "valueConfig": {"chartType": "bar"}}]},
        surface="dashboard",
        canvas=canvas,
        utterance="改成柱状图",
    )
    assert missed["reason"] == "instruction_unclear"
    selected = validate_analysis_write_scope(
        {"schemaVersion": "1.0", "layout": [{"i": "b", "valueConfig": {"chartType": "bar"}}]},
        surface="dashboard",
        canvas={**canvas, "selectedId": "b"},
        utterance="改成柱状图",
    )
    assert selected is None


def _status_brief(*, default="active"):
    param = {
        "name": "status",
        "alias_name": "状态",
        "required": True,
        "filterType": "params",
        "inputConfig": {
            "control": "select",
            "optionsSource": {
                "type": "static",
                "staticItems": [{"label": "启用", "value": "active"}, {"label": "停用", "value": "inactive"}],
            },
        },
    }
    if default is not None:
        param["default"] = default
    return brief_from_source(
        {
            "id": 11,
            "name": "告警分布",
            "chart_type": ["single", "bar", "pie"],
            "field_schema": [
                {"key": "status", "title": "状态", "value_type": "string"},
                {"key": "total", "title": "数量", "value_type": "number"},
            ],
            "params": [param],
        }
    )


def _screen_status(utterance):
    return prepare_screen_proposal(
        {
            "schemaVersion": "1.0",
            "items": [
                {
                    "id": "alert",
                    "title": "告警分布",
                    "chartType": "bar",
                    "valueConfig": {"chartType": "bar", "dataSource": 11, "dimensionField": "status", "valueField": "total"},
                }
            ],
        },
        [_status_brief()],
        canvas={"screenId": "s1", "mode": "edit", "items": []},
        utterance=utterance,
    )


def _param_map(config):
    return {item["name"]: item.get("value") for item in config.get("dataSourceParams") or [] if isinstance(item, dict)}


def test_screen_and_dashboard_keep_named_param_values():
    for surface in ("screen", "dashboard"):
        if surface == "screen":
            prepared = _screen_status("看停用的")
            config = prepared["proposal"]["items"][0]["valueConfig"]
        else:
            prepared = prepare_dashboard_proposal(
                {
                    "schemaVersion": "1.0",
                    "layout": [
                        {
                            "i": "alert",
                            "name": "告警分布",
                            "valueConfig": {
                                "chartType": "bar",
                                "dataSource": 11,
                                "dimensionField": "status",
                                "valueField": "total",
                                "dataSourceParams": [{"name": "status", "value": "active"}],
                            },
                        }
                    ],
                },
                [_status_brief()],
                utterance="看停用的",
            )
            config = prepared["proposal"]["layout"][0]["valueConfig"]
        assert prepared["ok"] is True
        assert _param_map(config)["status"] == "inactive"


def _alarm_brief():
    def static_param(name, alias, items):
        return {
            "name": name,
            "alias_name": alias,
            "required": True,
            "filterType": "params",
            "inputConfig": {"control": "select", "optionsSource": {"type": "static", "staticItems": items}},
        }

    return brief_from_source(
        {
            "id": 178,
            "name": "告警中心分布",
            "chart_type": ["bar"],
            "field_schema": [{"key": "name", "title": "名称"}, {"key": "count", "title": "数量", "value_type": "number"}],
            "params": [
                static_param("group_by", "分组", [{"label": "状态", "value": "status"}, {"label": "级别", "value": "level"}]),
                static_param("time_field", "时间字段", [{"label": "创建时间", "value": "created_at"}, {"label": "更新时间", "value": "updated_at"}]),
                {"name": "time_range", "alias_name": "时间范围", "type": "timeRange", "required": True, "filterType": "params"},
            ],
        }
    )


def _alarm_config(params=None):
    config = {"chartType": "bar", "dataSource": 178, "dimensionField": "name", "valueField": "count"}
    if params is not None:
        config["dataSourceParams"] = params
    return config


def test_named_thirty_days_wins_when_the_model_omits_or_misstates_it():
    utterance = "按状态分组，用创建时间，最近30天"
    variants = (
        None,
        [{"name": "time_range", "value": 10080}],
        [{"name": "group_by", "value": "status"}, {"name": "time_field", "value": "created_at"}, {"name": "time_range", "value": 43200}],
    )
    for params in variants:
        screen = prepare_screen_proposal(
            {"schemaVersion": "1.0", "items": [{"id": "alarm", "title": "告警分布", "chartType": "bar", "valueConfig": _alarm_config(params)}]},
            [_alarm_brief()],
            canvas={"screenId": "s1", "mode": "edit", "items": []},
            utterance=utterance,
        )
        dashboard = prepare_dashboard_proposal(
            {"schemaVersion": "1.0", "layout": [{"i": "alarm", "name": "告警分布", "valueConfig": _alarm_config(params)}]},
            [_alarm_brief()],
            utterance=utterance,
        )
        assert screen["ok"] is True and dashboard["ok"] is True
        for config in (
            screen["proposal"]["items"][0]["valueConfig"],
            dashboard["proposal"]["layout"][0]["valueConfig"],
        ):
            written = _param_map(config)
            assert written["group_by"] == "status"
            assert written["time_field"] == "created_at"
            assert written["time_range"] == 43200


def _cmdb_count_brief():
    raw = next(item for item in json.loads(SOURCE_API.read_text(encoding="utf-8")) if item.get("name") == "CMDB 实例数值")
    brief = brief_from_source({**raw, "id": 501, "tags": list(raw.get("tag") or [])})
    assert brief is not None
    model = next(item for item in brief["params"] if item["name"] == "model_id")
    assert model["required"] is True
    assert model["inputConfig"]["optionsSource"]["queryParams"]["classification_id"]["ref"] == "classification_id"
    return brief


def _cmdb_rows(calls):
    def option_rows(_source_id, source_ref, query):
        calls.append((source_ref, dict(query)))
        value = source_ref.get("value") if isinstance(source_ref, dict) else ""
        if "classification" in str(value):
            return [
                {"classification_id": "biz", "classification_name": "业务"},
                {"classification_id": "host_set", "classification_name": "主机管理"},
            ]
        return [
            {"model_id": "bk_host", "model_name": "主机"},
            {"model_id": "bk_switch", "model_name": "交换机"},
        ]

    return option_rows


def _cmdb_widget(surface, params):
    config = {"chartType": "single", "dataSource": 501, "selectedFields": ["value"], "dataSourceParams": params}
    if surface == "screen":
        return {"id": "hosts", "title": "主机总数", "chartType": "single", "valueConfig": config}
    return {"i": "hosts", "name": "主机总数", "valueConfig": config}


def _prepare_cmdb(surface, params, utterance, option_rows):
    widget = _cmdb_widget(surface, params)
    if surface == "screen":
        return prepare_screen_proposal(
            {"schemaVersion": "1.0", "items": [widget]},
            [_cmdb_count_brief()],
            canvas={"screenId": "s1", "mode": "edit", "items": []},
            utterance=utterance,
            option_rows=option_rows,
        )
    return prepare_dashboard_proposal(
        {"schemaVersion": "1.0", "layout": [widget]},
        [_cmdb_count_brief()],
        utterance=utterance,
        option_rows=option_rows,
    )


def _written_model(surface, prepared):
    if surface == "screen":
        config = prepared["proposal"]["items"][0]["valueConfig"]
    else:
        config = prepared["proposal"]["layout"][0]["valueConfig"]
    return _param_map(config)


def test_cmdb_instance_count_resolves_host_and_refuses_unknown_values():
    utterance = "模型分类用主机管理，模型是主机"
    for surface in ("screen", "dashboard"):
        calls = []
        prepared = _prepare_cmdb(surface, [{"name": "model_id", "value": "主机"}], utterance, _cmdb_rows(calls))
        assert prepared["ok"] is True
        written = _written_model(surface, prepared)
        assert written["classification_id"] == "host_set"
        assert written["model_id"] == "bk_host"
        assert any("classification" in str(ref) for ref, _query in calls)
        assert any(query.get("classification_id") == "host_set" for _ref, query in calls)

        calls.clear()
        missing = _prepare_cmdb(surface, [{"name": "model_id", "value": "主机"}], "看一下主机数量", _cmdb_rows(calls))
        pending = missing["pending"] if surface == "dashboard" else missing["skipped"][0]["pending"]
        if surface == "screen":
            assert missing["proposal"]["items"] == []
        else:
            assert missing["ok"] is False
        assert pending[0]["missingUpstream"] == "classification_id"
        assert all(query.get("classification_id") in (None, "") for _ref, query in calls)

        foreign = _prepare_cmdb(
            surface,
            [{"name": "classification_id", "value": "host_set"}, {"name": "model_id", "value": "飞船"}],
            "模型是飞船",
            _cmdb_rows([]),
        )
        foreign_pending = foreign["pending"] if surface == "dashboard" else foreign["skipped"][0]["pending"]
        if surface == "screen":
            assert foreign["proposal"]["items"] == []
        else:
            assert foreign["ok"] is False
            assert "proposal" not in foreign
        assert foreign_pending[0]["choices"] == [{"label": "主机", "value": "bk_host"}, {"label": "交换机", "value": "bk_switch"}]


def _five_widgets(surface, *, fill_last=False):
    names = ("主机总数", "证书到期数", "链路清单", "机柜数量", "资源类型分布")
    charts = ("single", "single", "single", "single", "pie")
    widgets = []
    for index, (name, chart) in enumerate(zip(names, charts)):
        config = {"chartType": chart, "dataSource": 11}
        if chart == "pie":
            config["dimensionField"] = "status"
            config["valueField"] = "total"
        else:
            config["selectedFields"] = ["total"]
            config["dataSourceParams"] = [{"name": "status", "value": "active"}]
        if fill_last and index == 4:
            config["dataSourceParams"] = [{"name": "status", "value": "inactive"}]
        if surface == "screen":
            widgets.append({"id": f"again-{index}" if fill_last else f"w-{index}", "title": name, "chartType": chart, "valueConfig": config})
        else:
            widgets.append({"i": f"again-{index}" if fill_last else f"w-{index}", "name": name, "valueConfig": config})
    return widgets


def test_follow_up_completes_only_the_missing_widget():
    first_utterance = "展示主机总数、证书到期数、链路清单、机柜数量和资源类型分布"
    follow = f"{first_utterance}\n状态用停用"
    for surface in ("screen", "dashboard"):
        if surface == "screen":
            first = prepare_screen_proposal(
                {"schemaVersion": "1.0", "items": _five_widgets("screen")},
                [_status_brief(default=None)],
                canvas={"screenId": "s1", "mode": "edit", "items": []},
                utterance=first_utterance,
            )
            titles = [item.get("title") for item in first["proposal"]["items"]]
            gap = first["skipped"][0]
        else:
            first = prepare_dashboard_proposal(
                {"schemaVersion": "1.0", "layout": _five_widgets("dashboard")},
                [_status_brief(default=None)],
                utterance=first_utterance,
            )
            titles = [item.get("name") for item in first["proposal"]["layout"]]
            gap = first["skipped"][0]
        assert first["ok"] is True
        assert titles == ["主机总数", "证书到期数", "链路清单", "机柜数量"]
        assert gap["reason"] == "param-required"
        assert "status" in gap["missing"]
        assert {"label": "停用", "value": "inactive"} in gap["choices"]
        if surface == "screen":
            canvas_items = [{"id": item["id"], "title": item["title"], "kind": "widget"} for item in first["proposal"]["items"]]
            second = prepare_screen_proposal(
                {"schemaVersion": "1.0", "items": _five_widgets("screen", fill_last=True)},
                [_status_brief(default=None)],
                canvas={"screenId": "s1", "mode": "edit", "items": canvas_items},
                utterance=follow,
            )
            assert second["ok"] is True
            assert [item.get("title") for item in second["proposal"]["items"]] == ["资源类型分布"]
            assert _param_map(second["proposal"]["items"][0]["valueConfig"])["status"] == "inactive"
            assert sorted(item["reason"] for item in second["skipped"]) == ["duplicate-widget"] * 4
            continue
        stored = {item["i"] for item in first["proposal"]["layout"]}
        canvas = {"dashboardId": "7", "widgets": [{"i": item["i"], "name": item["name"]} for item in first["proposal"]["layout"]]}
        second = prepare_dashboard_proposal(
            {"schemaVersion": "1.0", "layout": _five_widgets("dashboard", fill_last=True)},
            [_status_brief(default=None)],
            canvas=canvas,
            utterance=follow,
        )
        assert second["ok"] is True
        layout = second["proposal"]["layout"]
        fresh = [item for item in layout if item.get("i") not in stored]
        assert [item.get("name") for item in fresh] == ["资源类型分布"]
        assert _param_map(fresh[0]["valueConfig"])["status"] == "inactive"
        assert {item.get("i") for item in layout if item.get("name") != "资源类型分布"} == stored


def test_offline_replay_keeps_meaning_outside_the_sample_domain():
    canvas = {"screenId": "s1", "items": []}
    paraphrases = (
        CMDB,
        "请帮我在这张空白大屏上配置 CMDB 资源概览，要主机总数、资源类型分布、各业务资源数量和近一个月资源增长趋势",
        "做一份资源概览大屏：主机总数、按类型的分布、每个业务的资源数量、最近一个月的增长趋势",
    )
    for text in paraphrases:
        planned = _gate(text, [("检索", ["search_data_sources"]), ("追问", ["request_user_choice"])], screen=True, canvas=canvas)
        tools = [tool for step in _tools(planned) for tool in step]
        assert tools[0] == "search_data_sources"
        assert "prepare_screen_proposal" in tools
        assert "request_user_choice" not in tools
    certificate = "帮我做一个证书到期概览，展示即将到期的证书数量和按颁发机构的分布"
    planned = _gate(certificate, [("检索", ["search_data_sources"]), ("追问", ["request_user_choice"])], screen=True, canvas=canvas)
    assert "prepare_screen_proposal" in [tool for step in _tools(planned) for tool in step]
    assert classify_analysis_turn("这种证书概览怎么做") == "read_only"
    count = _brief(40, "证书库存计数", "留空时是证书计数", ["single"], ["certificate"])
    cost = _brief(2, "证书费用分布", "按费用统计证书成本金额分布", ["pie"], ["certificate"])
    ranked = search_briefs([{"text": "即将到期的证书数量", "domain": "certificate"}], [cost, count])
    assert ranked[0]["name"] == "证书库存计数"
    assert search_briefs([{"text": "交换机端口光功率", "domain": "network"}], [cost, count]) == []


def test_partial_success_keeps_the_valid_widgets_and_names_the_gap():
    ready = {
        "i": "ready",
        "name": "主机总数",
        "valueConfig": {
            "chartType": "single",
            "dataSource": 11,
            "selectedFields": ["total"],
            "dataSourceParams": [{"name": "status", "value": "inactive"}],
        },
    }
    missing = {
        "i": "later",
        "name": "资源类型分布",
        "valueConfig": {"chartType": "pie", "dataSource": 11, "dimensionField": "status", "valueField": "total"},
    }
    prepared = prepare_dashboard_proposal(
        {"schemaVersion": "1.0", "layout": [ready, missing]},
        [_status_brief(default=None)],
        utterance="展示主机总数和资源类型分布",
    )
    assert prepared["ok"] is True
    names = [item.get("name") for item in prepared["proposal"]["layout"]]
    assert names == ["主机总数"]
    skipped = prepared["skipped"]
    assert skipped[0]["reason"] == "param-required"
    assert "status" in skipped[0]["missing"]
    gaps = unmet_requirements("展示主机总数、资源类型分布、各业务资源数量和近一个月资源增长趋势", prepared["proposal"]["layout"])
    assert any("分布" in item or "数量" in item or "趋势" in item for item in gaps)
    assert all("总数" not in item for item in gaps)


def _brief(source_id, name, desc, charts, tags):
    loaded = brief_from_source(
        {
            "id": source_id,
            "name": name,
            "desc": desc,
            "tags": tags,
            "chart_type": charts,
            "field_schema": [{"key": "value", "title": "数值", "value_type": "number"}],
        }
    )
    assert loaded is not None
    return loaded


def test_builtin_catalog_separates_the_four_cmdb_demands_without_file_order():
    raw = json.loads(SOURCE_API.read_text(encoding="utf-8"))
    briefs = []
    for index, item in enumerate(reversed(raw), start=1):
        loaded = brief_from_source({**item, "id": index, "tags": list(item.get("tag") or [])})
        if loaded:
            briefs.append(loaded)
    hosts = search_briefs([{"text": "主机总数", "domain": "cmdb"}], briefs)
    assert hosts[0]["name"] == "CMDB 实例数值"
    assert "费用" not in hosts[0]["name"] and "成本" not in hosts[0]["name"]
    distribution = search_briefs([{"text": "资源类型分布", "domain": "cmdb"}], briefs)
    assert distribution
    assert "费用" not in distribution[0]["name"] and "成本" not in distribution[0]["name"]
    assert set(distribution[0]["chart_type"]) & {"pie", "bar", "multiValue"}
    business = search_briefs([{"text": "各业务资源数量", "domain": "cmdb"}], briefs)
    assert business == []
    growth = search_briefs([{"text": "近一个月资源增长趋势", "domain": "cmdb"}], briefs)
    assert growth == []
    from apps.operation_analysis.services.dashboard_proposal_service import requirement_gap

    gap = requirement_gap("展示主机总数、资源类型分布、各业务资源数量和近一个月资源增长趋势", growth)
    assert "业务" in gap and "净增" in gap


def test_search_ranks_by_capability_not_file_order_or_sample_id():
    count = _brief(90, "CMDB 实例数值", "聚合属性和聚合方式都留空时是实例数", ["single"], ["cmdb"])
    cost = _brief(1, "费用分布", "按费用科目统计成本金额分布", ["pie"], ["cmdb"])
    changes = _brief(2, "CMDB 变更趋势", "统计实例新增、修改和删除趋势", ["line", "bar"], ["cmdb"])
    typed = _brief(80, "CMDB 实例分布", "按模型类型分组统计实例分布", ["pie", "bar"], ["cmdb"])
    growth = _brief(70, "资源新增趋势", "按天统计新增实例", ["line"], ["cmdb"])
    briefs = [cost, changes, typed, growth, count]
    found = search_briefs([{"text": "主机总数", "domain": "cmdb"}], briefs)
    assert found[0]["name"] == "CMDB 实例数值"
    distribution = search_briefs([{"text": "资源类型分布", "domain": "cmdb"}], briefs)
    assert distribution[0]["name"] == "CMDB 实例分布"
    assert "费用分布" not in [item["name"] for item in distribution[:1]]
    trend = search_briefs([{"text": "近一个月资源增长趋势", "domain": "cmdb"}], briefs)
    assert trend[0]["name"] == "资源新增趋势"
    assert "CMDB 变更趋势" not in [item["name"] for item in trend]
    real = next(item for item in json.loads(SOURCE_API.read_text(encoding="utf-8")) if item.get("name") == "CMDB 变更趋势")
    real = {**real, "id": 3, "tags": real.get("tag") or []}
    public_source = brief_from_source(real)
    assert public_source is not None
    assert public_source["chart_type"] == ["line", "bar"]
    assert public_source["fields"] == []


def test_redesign_keeps_bindings_and_allows_presentation():
    canvas = {
        "screenId": "s1",
        "items": [
            {
                "id": "a",
                "name": "主机总数",
                "chartType": "single",
                "valueConfig": {"dataSource": 4, "dataSourceParams": [{"name": "model_id", "value": "host"}]},
            }
        ],
    }
    moved = validate_analysis_write_scope(
        {"schemaVersion": "1.0", "items": [{"id": "a", "chartType": "gauge", "x": 80, "y": 80}], "viewport": {"background": {"type": "preset"}}},
        surface="screen",
        canvas=canvas,
        utterance="帮我重新设计一下这个大屏，让它更适合领导汇报",
    )
    assert moved is None
    rebound = validate_analysis_write_scope(
        {"schemaVersion": "1.0", "items": [{"id": "a", "valueConfig": {"dataSource": 9}}]},
        surface="screen",
        canvas=canvas,
        utterance="帮我重新设计一下这个大屏，让它更适合领导汇报",
    )
    assert rebound["ok"] is False
