"""画布提案投递后的步骤收口、停止信号和兜底回复脱敏。"""

import asyncio
import json
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apps.opspilot.metis.llm.chain.node import ToolsNodes, user_facing_planned_notice


def _tool(name):
    tool = MagicMock()
    tool.name = name
    tool.metadata = {}
    return tool


def _request(*, screen=False):
    extra = (
        {"screen_canvas": {"screenId": "7", "mode": "edit", "items": []}}
        if screen
        else {"dashboard_canvas": {"dashboardId": "7", "mode": "edit", "widgets": []}}
    )
    message = "帮我搭建一个告警监控大屏" if screen else "帮我搭建一个告警监控仪表盘"
    request = SimpleNamespace(
        system_message_prompt="你是运维助手",
        naive_rag_request=[],
        extra_config=extra,
        approval_config=None,
        user_id="u1",
        thread_id="thread-canvas-closeout",
        user_message=message,
        graph_user_message=message,
        max_output_tokens=4000,
        chat_history=[],
    )
    request.model_copy = lambda update=None: _request(screen=screen)
    return request


class _Graph:
    def __init__(self):
        self.nodes = {}

    def add_node(self, name, node):
        self.nodes[name] = node


def _delivered(prepare):
    surface = "screen" if prepare == "prepare_screen_proposal" else "dashboard"
    return json.dumps(
        {
            "success": True,
            "data": {
                "ok": True,
                "pageAction": {"name": f"{surface}_config_apply", "value": {"proposal": {"layout": []}}},
                "turn": {"delivered": True, "outcome": "prepared"},
            },
        },
        ensure_ascii=False,
    )


def _already_delivered():
    return json.dumps(
        {
            "success": False,
            "error": "这一次请求已经送过页面动作，不要再次投递。回复只能说明没有写入和原因。",
            "data": {"ok": False, "reason": "already_delivered", "action": "stop"},
            "_next_step_hint": "这一次请求已经送过页面动作，不要再次投递。不要调用方案工具。",
        },
        ensure_ascii=False,
    )


def _write_scope():
    return json.dumps(
        {
            "success": False,
            "error": "方案超出了本轮授权或与明确要求不符。只提交点名组件和字段，按要求修正后再试。",
            "data": {"ok": False, "reason": "write_scope", "action": "retry", "failureClass": "repairable"},
        },
        ensure_ascii=False,
    )


def _tool_turn(name, content, *, status="success", call_id="call-1", reply="继续", args=None):
    return [
        AIMessage(content="", tool_calls=[{"id": call_id, "name": name, "args": args or {}}]),
        ToolMessage(content=content, name=name, tool_call_id=call_id, status=status),
        AIMessage(content=reply),
    ]


def _schema_name():
    return json.dumps(
        {
            "success": False,
            "error": "改这些字段后再提交：name。这次没有写入画布。方案结构不对。",
            "data": {"ok": False, "reason": "schema", "action": "retry", "fields": ["name"]},
        },
        ensure_ascii=False,
    )


def _partial_delivered(prepare):
    surface = "screen" if prepare == "prepare_screen_proposal" else "dashboard"
    screen = surface == "screen"
    item_key = "items" if screen else "layout"
    item = {"id": "hosts", "title": "主机总数"} if screen else {"i": "hosts", "name": "主机总数"}
    return json.dumps(
        {
            "success": True,
            "data": {
                "ok": True,
                "pageAction": {"name": f"{surface}_config_apply", "value": {"proposal": {item_key: [item]}}},
                "skipped": [{"i": "rank", "name": "各业务资源排行", "reason": "param-required"}],
                "pending": [{"i": "rank", "reason": "param-required"}],
                "turn": {"delivered": True, "outcome": "prepared", "awaiting": True},
            },
        },
        ensure_ascii=False,
    )


def _run_plan(*, steps, agent_turns, screen=False, replan_steps=None, history=None, canvas=True, lock_steps=False):
    prepare = "prepare_screen_proposal" if screen else "prepare_dashboard_proposal"
    capability = "describe_screen_capability" if screen else "describe_dashboard_capability"
    node = ToolsNodes()
    node.all_tools = [
        _tool(prepare),
        _tool("read_file"),
        _tool("grep"),
        _tool("search_data_sources"),
        _tool(capability),
        _tool("describe_dashboard_capability"),
        _tool("describe_screen_capability"),
        _tool("monitor_list_hosts"),
        _tool("monitor_list_objects"),
    ]
    graph = _Graph()
    name = asyncio.run(node.build_deepagent_nodes(graph, composite_node_name="deep_agent"))
    wrapper = graph.nodes[name]
    req = _request(screen=screen)
    if not canvas:
        req.extra_config = {}
        req.user_message = "查询主机清单"
        req.graph_user_message = "查询主机清单"
        req.model_copy = lambda update=None: req
    captured = {"ainvoke_messages": [], "planner_calls": [], "events": [], "agent_calls": 0}
    turns = list(agent_turns or [])

    def _make_agent(tools=None, **_kwargs):
        fake_agent = MagicMock()

        async def _ainvoke(payload, config=None):
            captured["agent_calls"] += 1
            captured["ainvoke_messages"].append(payload["messages"])
            extra = turns.pop(0) if turns else [AIMessage(content="方案已经生成。")]
            return {**payload, "messages": list(payload["messages"]) + extra}

        fake_agent.ainvoke = _ainvoke
        return fake_agent

    planned = [{"goal": "搭建告警监控", "steps": steps}]
    if replan_steps is not None:
        planned.append({"goal": "重排", "steps": replan_steps})

    class _PlannerLLM:
        max_tokens = 4000

        async def ainvoke(self, messages, config=None):
            joined = "\n".join(str(getattr(message, "content", "") or "") for message in messages)
            if "工具执行规划器" in joined or "紧凑工具目录" in joined:
                captured["planner_calls"].append(messages)
                payload = planned.pop(0) if planned else {"goal": "重排", "steps": steps}
                return AIMessage(content=json.dumps(payload, ensure_ascii=False))
            captured.setdefault("summary_messages", []).append(messages)
            return AIMessage(content="已按步骤结果汇报。")

    llm = _PlannerLLM()

    async def _capture_event(event_name, payload, config=None):
        captured["events"].append((event_name, payload))

    patches = [
        patch("apps.opspilot.metis.llm.chain.node.create_planned_agent", side_effect=lambda **kwargs: _make_agent(**kwargs)),
        patch("apps.opspilot.metis.llm.chain.node.create_deep_agent", side_effect=lambda **kwargs: _make_agent(**kwargs)),
        patch.object(ToolsNodes, "get_llm_client", return_value=llm),
        patch.object(ToolsNodes, "_build_knowledge_retrieve_tool", return_value=None),
        patch("apps.opspilot.metis.llm.chain.node.adispatch_custom_event", new=AsyncMock(side_effect=_capture_event)),
    ]
    if lock_steps:
        from apps.opspilot.metis.llm.agent.tool_execution_planner import ToolExecutionPlan, ToolExecutionPlanner, ToolExecutionStep

        async def _locked_plan(self, *args, **kwargs):
            captured["planner_calls"].append(args)
            chosen = steps
            if captured.get("_locked_once") and replan_steps is not None:
                chosen = replan_steps
            captured["_locked_once"] = True
            return ToolExecutionPlan(
                goal="搭建告警监控",
                steps=[ToolExecutionStep(objective=item["objective"], tools=list(item["tools"])) for item in chosen],
            )

        patches.append(patch.object(ToolExecutionPlanner, "plan", new=_locked_plan))

    with ExitStack() as stack:
        for item in patches:
            stack.enter_context(item)
        result = asyncio.run(
            wrapper(
                {"messages": [*(history or []), HumanMessage(content=req.user_message)]},
                {"configurable": {"graph_request": req}},
            )
        )
    captured["result"] = result
    captured["prepare"] = prepare
    return captured


def _step_ends(captured):
    return [payload for name, payload in captured["events"] if name == "planned_execution_step" and payload.get("phase") == "end"]


def _visible_text(captured):
    return "\n".join(
        str(getattr(message, "content", "") or "") for message in captured["result"].get("messages") or [] if isinstance(message, AIMessage)
    )


def _summary_input(captured):
    if captured.get("summary_messages"):
        return "\n".join(str(getattr(message, "content", "") or "") for message in captured["summary_messages"][-1])
    if captured["ainvoke_messages"]:
        return "\n".join(str(getattr(message, "content", "") or "") for message in captured["ainvoke_messages"][-1])
    return ""


def test_delivered_proposal_step_ignores_auxiliary_read_file_failure():
    for screen in (False, True):
        prepare = "prepare_screen_proposal" if screen else "prepare_dashboard_proposal"
        captured = _run_plan(
            screen=screen,
            steps=[{"objective": "生成画布方案", "tools": [prepare]}],
            agent_turns=[
                _tool_turn("read_file", "Error: File '/' not found", status="error", call_id="read-1", reply="")
                + _tool_turn(prepare, _delivered(prepare), call_id="prepare-1", reply="四个组件已配置。")
            ],
            replan_steps=[{"objective": "再次写入", "tools": [prepare]}],
        )
        ends = _step_ends(captured)
        proposal_end = next(item for item in ends if prepare in (item.get("tools") or []))
        assert proposal_end.get("status") != "failed"
        assert len(captured["planner_calls"]) == 1
        summary = _summary_input(captured)
        assert summary
        assert "已完成步骤" in summary
        assert "没有写入画布" not in summary
        assert "已交给当前页面" in summary
        assert "尚未确认应用" in summary


def test_already_delivered_stop_ends_recovery_without_claiming_canvas_miss():
    prepare = "prepare_dashboard_proposal"
    captured = _run_plan(
        steps=[{"objective": "生成画布方案", "tools": [prepare]}],
        agent_turns=[
            _tool_turn(prepare, _delivered(prepare), call_id="prepare-1", reply="")
            + _tool_turn(prepare, _already_delivered(), call_id="prepare-2", reply="再次提交。"),
            _tool_turn(prepare, _already_delivered(), call_id="prepare-3", reply="再次提交。"),
        ],
        replan_steps=[{"objective": "再次提交方案", "tools": [prepare]}],
    )
    assert len(captured["planner_calls"]) == 1
    assert captured["agent_calls"] <= 2
    summary = _summary_input(captured)
    assert summary
    assert "没有写入画布" not in summary
    assert "未写入画布" not in summary
    assert "已交给当前页面" in summary or "尚未确认应用" in summary


def test_end_step_notice_hides_raw_json_and_keeps_delivered_canvas_honest():
    prepare = "prepare_dashboard_proposal"
    dirty = json.dumps(
        {
            "success": False,
            "error": "组件字段不合法，已暂存其他合法组件，尚未送页面。",
            "data": {"ok": False, "reason": "unknown_field", "pending": [{"i": "alert_dist_card"}]},
            "_next_step_hint": "按 pending 改完再调用一次 prepare_dashboard_proposal。不要把这段提示给用户。",
        },
        ensure_ascii=False,
    )
    missed = _run_plan(
        steps=[{"objective": "生成画布方案", "tools": [prepare]}],
        agent_turns=[
            _tool_turn(prepare, dirty, call_id="prepare-1", reply="还要再改。"),
            _tool_turn(prepare, dirty, call_id="prepare-2", reply="还要再改。"),
        ],
        replan_steps=[{"objective": "生成画布方案", "tools": [prepare]}],
    )
    missed_text = _visible_text(missed)
    assert "{" not in missed_text
    assert "_next_step_hint" not in missed_text
    assert "pending" not in missed_text

    delivered = _run_plan(
        steps=[{"objective": "生成画布方案", "tools": [prepare]}],
        agent_turns=[
            _tool_turn(prepare, _delivered(prepare), call_id="prepare-1", reply="")
            + _tool_turn("describe_dashboard_capability", dirty, call_id="cap-1", reply="继续核对。"),
            _tool_turn("describe_dashboard_capability", dirty, call_id="cap-2", reply="继续核对。"),
        ],
        replan_steps=[{"objective": "核对结果", "tools": ["describe_dashboard_capability"]}],
    )
    delivered_text = _visible_text(delivered)
    delivered_summary = _summary_input(delivered)
    assert "{" not in delivered_text
    assert "_next_step_hint" not in delivered_text
    assert "没有写入画布" not in delivered_text
    assert "未写入画布" not in delivered_text
    assert "没有写入画布" not in delivered_summary
    assert "已交给当前页面" in delivered_summary or "尚未确认应用" in delivered_summary


def test_proposal_tool_failure_without_delivery_still_replans():
    prepare = "prepare_dashboard_proposal"
    captured = _run_plan(
        steps=[{"objective": "生成画布方案", "tools": [prepare]}],
        agent_turns=[
            _tool_turn(prepare, _write_scope(), call_id="prepare-1", reply="授权不够。"),
            [AIMessage(content="已按查阅结果改正。")],
        ],
        replan_steps=[{"objective": "查阅字段", "tools": ["describe_dashboard_capability"]}],
    )
    assert len(captured["planner_calls"]) == 2
    ends = _step_ends(captured)
    assert any(item.get("status") == "failed" for item in ends)


def test_schema_failure_then_successful_delivery_does_not_replan():
    for screen in (False, True):
        prepare = "prepare_screen_proposal" if screen else "prepare_dashboard_proposal"
        captured = _run_plan(
            screen=screen,
            steps=[{"objective": "生成画布方案", "tools": [prepare]}],
            agent_turns=[
                _tool_turn(prepare, _schema_name(), call_id="prepare-1", reply="", args={"proposal": {"schemaVersion": "1.0", "name": "概览"}})
                + _tool_turn(prepare, _delivered(prepare), call_id="prepare-2", reply="方案已生成。", args={"proposal": {"schemaVersion": "1.0"}})
            ],
            replan_steps=[{"objective": "再次写入", "tools": [prepare]}],
        )
        ends = _step_ends(captured)
        proposal_end = next(item for item in ends if prepare in (item.get("tools") or []))
        assert proposal_end.get("status") != "failed"
        assert len(captured["planner_calls"]) == 1
        summary = _summary_input(captured)
        assert "已交给当前页面" in summary
        assert "尚未确认应用" in summary
        assert "尚未保存" in summary


def test_successful_delivery_skips_later_capability_and_prepare_steps():
    prepare = "prepare_screen_proposal"
    captured = _run_plan(
        screen=True,
        steps=[
            {"objective": "生成画布方案", "tools": [prepare]},
            {"objective": "再查阅并准备", "tools": ["describe_screen_capability", prepare]},
        ],
        agent_turns=[
            _tool_turn("describe_screen_capability", '{"ok": true, "category": "widget"}', call_id="cap-1", reply="已查阅。"),
            _tool_turn(prepare, _delivered(prepare), call_id="prepare-1", reply="方案已生成。"),
            _tool_turn(prepare, _schema_name(), call_id="prepare-2", reply="继续写入。"),
        ],
        replan_steps=[{"objective": "再次写入", "tools": [prepare]}],
    )
    assert len(captured["planner_calls"]) == 1
    started = [
        payload.get("tools") or [] for name, payload in captured["events"] if name == "planned_execution_step" and payload.get("phase") == "start"
    ]
    assert sum(1 for tools in started if prepare in tools) == 1
    delivered_at = next(index for index, tools in enumerate(started) if prepare in tools)
    later = started[delivered_at + 1 :]
    assert not any(prepare in tools or "describe_screen_capability" in tools for tools in later)


def test_partial_delivery_ends_write_flow_and_keeps_skipped_items():
    prepare = "prepare_dashboard_proposal"
    captured = _run_plan(
        steps=[
            {"objective": "生成画布方案", "tools": [prepare]},
            {"objective": "补齐缺参组件", "tools": [prepare]},
        ],
        agent_turns=[
            _tool_turn(prepare, _partial_delivered(prepare), call_id="prepare-1", reply="先送出合法组件。"),
            _tool_turn(prepare, _write_scope(), call_id="prepare-2", reply="继续补齐。"),
        ],
        replan_steps=[{"objective": "补齐缺参组件", "tools": [prepare]}],
    )
    assert len(captured["planner_calls"]) == 1
    summary = _summary_input(captured)
    assert "已交给当前页面" in summary
    assert "各业务资源排行" in summary
    assert "尚未确认应用" in summary
    assert "已经保存" not in summary


def test_closeout_delivery_ends_write_flow_without_another_prepare_step():
    prepare = "prepare_dashboard_proposal"
    held = json.dumps(
        {
            "success": False,
            "error": "组件字段不合法，已暂存其他合法组件，尚未送页面。",
            "data": {"ok": False, "failureClass": "repairable", "reason": "unknown_field", "pending": [{"i": "bad"}]},
        },
        ensure_ascii=False,
    )
    captured = _run_plan(
        steps=[{"objective": "生成画布方案", "tools": [prepare]}],
        agent_turns=[
            _tool_turn(prepare, held, call_id="prepare-1", reply="还要再改。"),
            _tool_turn(prepare, held, call_id="prepare-2", reply="还要再改。"),
        ],
        replan_steps=[{"objective": "再次写入", "tools": [prepare]}],
    )
    assert len(captured["planner_calls"]) == 2


def test_previous_request_delivery_does_not_end_the_new_request():
    prepare = "prepare_dashboard_proposal"
    history = [
        ToolMessage(content=_delivered(prepare), name=prepare, tool_call_id="old-prepare"),
    ]
    captured = _run_plan(
        steps=[{"objective": "生成画布方案", "tools": [prepare]}],
        agent_turns=[_tool_turn(prepare, _write_scope(), call_id="prepare-new", reply="授权不够。")],
        replan_steps=[{"objective": "查阅字段", "tools": ["describe_dashboard_capability"]}],
        history=history,
    )
    assert len(captured["planner_calls"]) == 2
    ends = _step_ends(captured)
    assert any(item.get("status") == "failed" for item in ends)


def test_delivery_does_not_stop_an_independent_followup_step():
    prepare = "prepare_dashboard_proposal"
    captured = _run_plan(
        steps=[
            {"objective": "生成画布方案", "tools": [prepare]},
            {"objective": "查询主机清单", "tools": ["monitor_list_hosts"]},
        ],
        agent_turns=[
            _tool_turn("monitor_list_hosts", '{"success": true, "data": [{"id": "h1"}]}', call_id="mon-1", reply="已查到主机。"),
            _tool_turn(prepare, _delivered(prepare), call_id="prepare-1", reply="方案已生成。"),
            _tool_turn(prepare, _schema_name(), call_id="prepare-2", reply="继续写入。"),
        ],
    )
    started = [
        payload.get("tools") or [] for name, payload in captured["events"] if name == "planned_execution_step" and payload.get("phase") == "start"
    ]
    assert any("monitor_list_hosts" in tools for tools in started)
    assert sum(1 for tools in started if prepare in tools) == 1


def test_capability_result_is_carried_into_the_next_write_step():
    prepare = "prepare_screen_proposal"
    capability = json.dumps({"ok": True, "category": "widget", "values": {"chartType": ["single"]}}, ensure_ascii=False)
    captured = _run_plan(
        screen=True,
        steps=[
            {"objective": "查阅组件能力", "tools": ["describe_screen_capability"]},
            {"objective": "生成画布方案", "tools": [prepare]},
        ],
        agent_turns=[
            _tool_turn("describe_screen_capability", capability, call_id="cap-1", reply="已查阅组件能力。", args={"category": "widget"}),
            _tool_turn(prepare, _delivered(prepare), call_id="prepare-1", reply="方案已生成。"),
        ],
    )
    assert len(captured["ainvoke_messages"]) >= 2
    later = "\n".join(str(getattr(message, "content", "") or "") for message in captured["ainvoke_messages"][1])
    assert "describe_screen_capability category=widget" in later
    assert '"chartType": ["single"]' in later
    assert "直接复用" in later


def test_ordinary_tool_action_stop_does_not_clear_later_steps():
    stop_payload = json.dumps({"success": True, "action": "stop", "data": {"note": "业务字段"}}, ensure_ascii=False)
    captured = _run_plan(
        canvas=False,
        steps=[
            {"objective": "查询对象", "tools": ["monitor_list_objects"]},
            {"objective": "查询主机清单", "tools": ["monitor_list_hosts"]},
        ],
        agent_turns=[
            _tool_turn("monitor_list_objects", stop_payload, call_id="obj-1", reply="已查到对象。"),
            _tool_turn("monitor_list_hosts", '{"success": true, "data": [{"id": "h1"}]}', call_id="host-1", reply="已查到主机。"),
        ],
    )
    started = [
        payload.get("tools") or [] for name, payload in captured["events"] if name == "planned_execution_step" and payload.get("phase") == "start"
    ]
    assert any("monitor_list_objects" in tools for tools in started)
    assert any("monitor_list_hosts" in tools for tools in started)


def test_canvas_stop_signal_still_ends_recovery():
    prepare = "prepare_dashboard_proposal"
    captured = _run_plan(
        steps=[{"objective": "生成画布方案", "tools": [prepare]}],
        agent_turns=[
            _tool_turn(prepare, _delivered(prepare), call_id="prepare-1", reply="")
            + _tool_turn(prepare, _already_delivered(), call_id="prepare-2", reply="再次提交。"),
            _tool_turn(prepare, _already_delivered(), call_id="prepare-3", reply="再次提交。"),
        ],
        replan_steps=[{"objective": "再次提交方案", "tools": [prepare]}],
    )
    assert len(captured["planner_calls"]) == 1
    summary = _summary_input(captured)
    assert "已交给当前页面" in summary or "尚未确认应用" in summary


def test_later_independent_step_keeps_failure_after_canvas_delivery():
    prepare = "prepare_dashboard_proposal"
    host_fail = json.dumps({"success": False, "error": "主机查询失败"}, ensure_ascii=False)
    captured = _run_plan(
        steps=[
            {"objective": "生成画布方案", "tools": [prepare]},
            {"objective": "查询主机清单", "tools": ["monitor_list_hosts"]},
        ],
        agent_turns=[
            _tool_turn(prepare, _delivered(prepare), call_id="prepare-1", reply="方案已生成。"),
            _tool_turn("monitor_list_hosts", host_fail, call_id="host-1", reply="查询失败。"),
            _tool_turn("monitor_list_hosts", host_fail, call_id="host-2", reply="查询失败。"),
        ],
        replan_steps=[{"objective": "查询主机清单", "tools": ["monitor_list_hosts"]}],
        lock_steps=True,
    )
    started = [
        payload.get("tools") or [] for name, payload in captured["events"] if name == "planned_execution_step" and payload.get("phase") == "start"
    ]
    ends = _step_ends(captured)
    delivered_at = next(index for index, tools in enumerate(started) if prepare in tools)
    host_started_at = next(index for index, tools in enumerate(started) if "monitor_list_hosts" in tools)
    assert host_started_at > delivered_at
    host_ends = [item for item in ends if "monitor_list_hosts" in (item.get("tools") or [])]
    assert host_ends
    host_end = host_ends[-1]
    assert host_end.get("status") == "failed"
    assert host_end.get("error")
    visible = _visible_text(captured)
    assert "主机查询失败" in visible or "monitor_list_hosts" in visible
    assert "方案已交给当前页面" not in visible


def test_ordinary_tool_failure_keeps_tool_name_in_notice():
    raw = '工具 monitor_list_objects 执行失败: {"error": "403 Forbidden"}'
    notice = user_facing_planned_notice(raw, delivered=False)
    assert "monitor_list_objects" in notice
    assert "403 Forbidden" in notice

    fail = json.dumps({"success": False, "error": "查询对象失败"}, ensure_ascii=False)
    captured = _run_plan(
        canvas=False,
        steps=[{"objective": "查询对象", "tools": ["monitor_list_objects"]}],
        agent_turns=[
            _tool_turn("monitor_list_objects", fail, call_id="obj-1", reply="查询失败。"),
            _tool_turn("monitor_list_objects", fail, call_id="obj-2", reply="查询失败。"),
        ],
        replan_steps=[{"objective": "查询对象", "tools": ["monitor_list_objects"]}],
    )
    visible = _visible_text(captured)
    summary = _summary_input(captured)
    combined = f"{visible}\n{summary}"
    assert "monitor_list_objects" in combined
    assert "查询对象失败" in combined


def test_canvas_proposal_failure_still_hides_raw_json():
    prepare = "prepare_dashboard_proposal"
    dirty = json.dumps(
        {
            "success": False,
            "error": "组件字段不合法，已暂存其他合法组件，尚未送页面。",
            "data": {"ok": False, "reason": "unknown_field", "pending": [{"i": "alert_dist_card"}]},
            "_next_step_hint": "按 pending 改完再调用一次 prepare_dashboard_proposal。不要把这段提示给用户。",
        },
        ensure_ascii=False,
    )
    captured = _run_plan(
        steps=[{"objective": "生成画布方案", "tools": [prepare]}],
        agent_turns=[
            _tool_turn(prepare, dirty, call_id="prepare-1", reply="还要再改。"),
            _tool_turn(prepare, dirty, call_id="prepare-2", reply="还要再改。"),
        ],
        replan_steps=[{"objective": "生成画布方案", "tools": [prepare]}],
    )
    text = _visible_text(captured)
    assert "{" not in text
    assert "_next_step_hint" not in text
    assert "pending" not in text


def test_truncated_repairable_receipt_with_widget_403_still_replans():
    prepare = "prepare_dashboard_proposal"
    payload = {
        "success": False,
        "error": "组件字段不合法，已暂存其他合法组件，尚未送页面。",
        "data": {
            "ok": False,
            "reason": "unknown_field",
            "pending": [{"i": "403", "field": "selectedFields", "reason": "unknown_field", "allowedFields": ["value"], "detail": "x" * 900}],
            "failureClass": "repairable",
        },
    }
    dirty = json.dumps(payload, ensure_ascii=False)
    assert len(dirty) > 800
    captured = _run_plan(
        steps=[{"objective": "生成画布方案", "tools": [prepare]}],
        agent_turns=[
            _tool_turn(prepare, dirty, call_id="prepare-1", reply="还要再改。"),
            _tool_turn(prepare, _delivered(prepare), call_id="prepare-2", reply="方案已生成。"),
        ],
        replan_steps=[{"objective": "生成画布方案", "tools": [prepare]}],
    )
    assert len(captured["planner_calls"]) == 2
    summary = _summary_input(captured)
    assert "已交给当前页面" in summary


def test_real_permission_failure_still_stops_retry():
    prepare = "prepare_dashboard_proposal"
    captured = _run_plan(
        steps=[{"objective": "生成画布方案", "tools": [prepare]}],
        agent_turns=[_tool_turn(prepare, '{"error": "403 Forbidden"}', call_id="prepare-1", reply="没有权限。")],
        replan_steps=[{"objective": "再次写入", "tools": [prepare]}],
    )
    assert len(captured["planner_calls"]) == 1
    ends = _step_ends(captured)
    assert any(str(item.get("status") or "").startswith("failed") for item in ends)
