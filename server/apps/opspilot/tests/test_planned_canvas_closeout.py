"""画布提案投递后的步骤收口、停止信号和兜底回复脱敏。"""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apps.opspilot.metis.llm.chain.node import ToolsNodes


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


def _tool_turn(name, content, *, status="success", call_id="call-1", reply="继续"):
    return [
        AIMessage(content="", tool_calls=[{"id": call_id, "name": name, "args": {}}]),
        ToolMessage(content=content, name=name, tool_call_id=call_id, status=status),
        AIMessage(content=reply),
    ]


def _run_plan(*, steps, agent_turns, screen=False, replan_steps=None):
    prepare = "prepare_screen_proposal" if screen else "prepare_dashboard_proposal"
    node = ToolsNodes()
    node.all_tools = [_tool(prepare), _tool("read_file"), _tool("search_data_sources"), _tool("describe_dashboard_capability")]
    graph = _Graph()
    name = asyncio.run(node.build_deepagent_nodes(graph, composite_node_name="deep_agent"))
    wrapper = graph.nodes[name]
    req = _request(screen=screen)
    captured = {"ainvoke_messages": [], "planner_calls": [], "events": [], "agent_calls": 0}
    fake_agent = MagicMock()
    turns = list(agent_turns)

    async def _ainvoke(payload, config=None):
        captured["agent_calls"] += 1
        captured["ainvoke_messages"].append(payload["messages"])
        extra = turns.pop(0) if turns else [AIMessage(content="方案已经生成。")]
        return {**payload, "messages": list(payload["messages"]) + extra}

    fake_agent.ainvoke = _ainvoke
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

    with (
        patch("apps.opspilot.metis.llm.chain.node.create_planned_agent", return_value=fake_agent),
        patch("apps.opspilot.metis.llm.chain.node.create_deep_agent", return_value=fake_agent),
        patch.object(ToolsNodes, "get_llm_client", return_value=llm),
        patch.object(ToolsNodes, "_build_knowledge_retrieve_tool", return_value=None),
        patch("apps.opspilot.metis.llm.chain.node.adispatch_custom_event", new=AsyncMock(side_effect=_capture_event)),
    ):
        result = asyncio.run(
            wrapper(
                {"messages": [HumanMessage(content=req.user_message)]},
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
        assert "编辑态" in summary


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
    assert "编辑态" in summary or "已经写入" in summary or "已交到" in summary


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
    assert "编辑态" in delivered_summary or "请确认后再保存" in delivered_summary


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
