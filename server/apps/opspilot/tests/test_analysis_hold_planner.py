import asyncio
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from ag_ui.encoder import EventEncoder
from django.test import override_settings
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apps.operation_analysis.services.analysis_ai_harness import begin_analysis_request, hold_analysis_proposal, recall_analysis_turn
from apps.opspilot.metis.llm.chain.node import ToolsNodes
from apps.opspilot.metis.llm.middleware.tool_runtime import ToolVisibilityMiddleware
from apps.opspilot.tests.test_agui_stream import _FakeBasicGraph, _parse_sse_payloads
from apps.opspilot.tests.test_deepagent_engine_service import _FakeGraphBuilder, _request, _tool
from apps.opspilot.utils.pending_question import TERMINAL_CHOICE_METADATA

IDENTITY = {"username": "alice", "domain": "default", "team_id": 7, "include_children": False}
ACTOR = {"user": "alice", "team": 7}
TOKEN = "planner-flush-token"
GRANT = {"grants": [{"target": "*", "fields": ["*"], "create": True}], "exclude": [], "values": {}, "requirements": []}


def _locmem(name):
    return {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": name}}


def _repairable(widget_id="401", reason="unknown_field"):
    return json.dumps(
        {
            "success": False,
            "error": "组件字段不合法，已暂存其他合法组件，尚未送页面。",
            "data": {
                "ok": False,
                "failureClass": "repairable",
                "reason": reason,
                "pending": [{"i": widget_id, "field": "selectedFields", "reason": reason, "allowedFields": ["value"]}],
            },
        },
        ensure_ascii=False,
    )


def _seed_hold(conversation, token=TOKEN):
    opened = begin_analysis_request(conversation, ACTOR, token=token, continued=False)
    hold_analysis_proposal(
        conversation,
        ACTOR,
        {
            "proposalId": opened["proposalId"],
            "surface": "dashboard",
            "target": "7",
            "proposal": {"schemaVersion": "1.0", "layout": [{"i": "a", "name": "A"}, {"i": "b", "name": "B"}, {"i": "c", "name": "C"}]},
            "grant": GRANT,
            "skips": [{"i": "d", "reason": "unknown_field"}, {"i": "e", "reason": "param-required"}],
            "identity": {"taskSeq": opened["taskSeq"], "baseRevision": 1, "sessionEpoch": "e1", "requestTurn": 1},
            "instruction": "搭建五个组件",
            "intent": "build",
        },
    )
    return opened


def _run_planned(
    node,
    req,
    captured,
    *,
    plan_payload=None,
    plan_payloads=None,
    failing_agent_calls=None,
    agent_replies=None,
    conversation="conv-planner",
):
    gb = _FakeGraphBuilder()

    async def _build():
        return await node.build_deepagent_nodes(gb, composite_node_name="deep_agent")

    name = asyncio.run(_build())
    wrapper = gb.nodes[name]
    input_messages = [HumanMessage(content=getattr(req, "user_message", "") or "搭建五个组件")]
    fake_agent = MagicMock()

    async def _ainvoke(payload, config=None):
        captured.setdefault("ainvoke_messages", []).append(payload["messages"])
        middleware_list = list(captured["create_kwargs"].get("middleware") or [])
        visibility = next((middleware for middleware in middleware_list if isinstance(middleware, ToolVisibilityMiddleware)), None)
        if visibility is not None:
            visible_request = visibility._filter_request(
                SimpleNamespace(
                    tools=[*captured["create_kwargs"]["tools"], _tool("write_todos"), _tool("task"), _tool("execute")],
                    override=lambda **changes: SimpleNamespace(**changes),
                )
            )
            captured.setdefault("visible_tool_calls", []).append([tool.name for tool in visible_request.tools])
        else:
            captured.setdefault("visible_tool_calls", []).append([tool.name for tool in captured["create_kwargs"]["tools"]])
        call_index = len(captured["visible_tool_calls"])
        reply_text = (agent_replies or {}).get(call_index) or f"执行结果 {call_index}"
        appended_messages = [reply_text if isinstance(reply_text, AIMessage) else AIMessage(content=reply_text)]
        fail_spec = (failing_agent_calls or {}).get(call_index)
        if isinstance(fail_spec, dict):
            call_id = f"failed-{call_index}"
            appended_messages.insert(
                0,
                ToolMessage(
                    content=fail_spec.get("content", "connection refused"),
                    name=fail_spec.get("name", "prepare_dashboard_proposal"),
                    tool_call_id=call_id,
                    status=fail_spec.get("status", "success"),
                ),
            )
            if fail_spec.get("args") is not None:
                appended_messages.insert(
                    0,
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": fail_spec.get("name", "prepare_dashboard_proposal"),
                                "id": call_id,
                                "args": fail_spec.get("args") or {},
                            }
                        ],
                    ),
                )
        return {**payload, "messages": list(payload["messages"]) + appended_messages}

    fake_agent.ainvoke = _ainvoke

    def _create(**kwargs):
        captured["create_kwargs"] = kwargs
        return fake_agent

    planned_responses = iter(plan_payloads or [])

    class _FakeLLM:
        async def ainvoke(self, messages, config=None):
            captured.setdefault("llm_calls", []).append(messages)
            joined = "\n".join(str(getattr(message, "content", "") or "") for message in messages)
            is_planner = "工具执行规划器" in joined or "紧凑工具目录" in joined
            if is_planner:
                captured.setdefault("planner_calls", []).append(messages)
                payload = next(planned_responses) if plan_payloads is not None else plan_payload or {"goal": "直接回答", "steps": []}
                return AIMessage(
                    content=json.dumps(payload, ensure_ascii=False), usage_metadata={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}
                )
            captured.setdefault("direct_reply_calls", []).append(messages)
            return AIMessage(content="轻量直答", usage_metadata={"input_tokens": 80, "output_tokens": 10, "total_tokens": 90})

    with (
        patch("apps.opspilot.metis.llm.chain.node.create_planned_agent", side_effect=_create),
        patch("apps.opspilot.metis.llm.chain.node.create_deep_agent", side_effect=_create),
        patch.object(ToolsNodes, "get_llm_client", return_value=_FakeLLM()),
        patch("apps.opspilot.metis.llm.chain.node.uuid.uuid4", return_value=SimpleNamespace(hex=TOKEN)),
    ):
        config = {
            "configurable": {
                "graph_request": req,
                "caller_identity": IDENTITY,
                "conversation_key": conversation,
            }
        }
        return asyncio.run(wrapper({"messages": input_messages}, config))


def _flushed(result):
    return [message for message in result["messages"] if isinstance(message, ToolMessage) and str(message.tool_call_id).startswith("analysis-flush-")]


def _canvas_request(message="搭建五个组件"):
    req = _request(
        user_message=message,
        extra_config={"dashboard_canvas": {"dashboardId": 7, "mode": "edit", "canvasRevision": 1, "sessionEpoch": "e1", "requestTurn": 1}},
    )
    req.model_copy = lambda update=None: SimpleNamespace(**{**req.__dict__, **(update or {})})
    return req


@pytest.mark.parametrize("widget_id", ["rank", "401", "403"])
def test_repairable_prepare_failure_replans_in_tools_nodes(widget_id):
    node = ToolsNodes()
    node.all_tools = [_tool("prepare_dashboard_proposal"), _tool("describe_dashboard_capability")]
    captured = {}
    with (
        override_settings(CACHES=_locmem(f"planner-replan-{widget_id}")),
        patch.object(ToolsNodes, "_build_knowledge_retrieve_tool", return_value=None),
    ):
        _run_planned(
            node,
            _canvas_request("搭建一个 CMDB 资源概览"),
            captured,
            plan_payloads=[
                {"goal": "搭建概览", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
                {"goal": "改正字段", "steps": [{"objective": "查阅字段", "tools": ["describe_dashboard_capability"]}]},
            ],
            failing_agent_calls={1: {"name": "prepare_dashboard_proposal", "status": "success", "content": _repairable(widget_id)}},
            conversation=f"conv-replan-{widget_id}",
        )
    assert len(captured["planner_calls"]) == 2
    replan_prompt = "\n".join(str(message.content) for message in captured["planner_calls"][1])
    assert "repairable" in replan_prompt or widget_id in replan_prompt


def test_planner_flushes_held_widgets_when_repair_stops():
    node = ToolsNodes()
    node.all_tools = [_tool("prepare_dashboard_proposal")]
    captured = {}
    conversation = "conv-planner-flush"
    with override_settings(CACHES=_locmem("planner-flush")), patch.object(ToolsNodes, "_build_knowledge_retrieve_tool", return_value=None):
        _seed_hold(conversation)
        result = _run_planned(
            node,
            _canvas_request(),
            captured,
            plan_payload={"goal": "搭建", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
            failing_agent_calls={1: {"name": "prepare_dashboard_proposal", "status": "success", "content": _repairable("401")}},
            conversation=conversation,
        )
        flushed = _flushed(result)
        assert flushed
        payload = json.loads(flushed[0].content)
        assert payload["success"] is True
        assert [item["i"] for item in payload["data"]["pageAction"]["value"]["proposal"]["layout"]] == ["a", "b", "c"]
        events, _, _ = _FakeBasicGraph([])._emit_tool_result_events_from_messages(flushed, EventEncoder(), {})
        types = [item["type"] for item in _parse_sse_payloads(events)]
        assert "TOOL_CALL_START" in types
        assert "TOOL_CALL_END" in types
        assert "TOOL_CALL_RESULT" in types
        start = next(item for item in _parse_sse_payloads(events) if item["type"] == "TOOL_CALL_START")
        assert start["toolCallName"] == "prepare_dashboard_proposal"
        assert recall_analysis_turn(conversation, ACTOR)["delivered"] is True


def test_unrelated_proposal_changes_do_not_count_as_repair_progress():
    node = ToolsNodes()
    node.all_tools = [_tool("prepare_dashboard_proposal")]
    captured = {}
    conversation = "conv-planner-unrelated"
    same_failure = _repairable("d")
    with override_settings(CACHES=_locmem("planner-unrelated")), patch.object(ToolsNodes, "_build_knowledge_retrieve_tool", return_value=None):
        _seed_hold(conversation)
        result = _run_planned(
            node,
            _canvas_request(),
            captured,
            plan_payloads=[
                {"goal": "搭建", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
                {"goal": "再修", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
                {"goal": "第三次", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
            ],
            failing_agent_calls={
                1: {
                    "name": "prepare_dashboard_proposal",
                    "status": "success",
                    "content": same_failure,
                    "args": {"proposal": {"layout": [{"i": "d", "x": 0, "color": "red"}]}},
                },
                2: {
                    "name": "prepare_dashboard_proposal",
                    "status": "success",
                    "content": same_failure,
                    "args": {"proposal": {"layout": [{"i": "d", "x": 8, "color": "blue"}]}},
                },
            },
            conversation=conversation,
        )
    assert len(captured["planner_calls"]) == 2
    flushed = _flushed(result)
    assert flushed
    assert [item["i"] for item in json.loads(flushed[0].content)["data"]["pageAction"]["value"]["proposal"]["layout"]] == ["a", "b", "c"]


def test_closeout_delivery_does_not_start_another_write_step():
    node = ToolsNodes()
    node.all_tools = [_tool("prepare_dashboard_proposal")]
    captured = {}
    conversation = "conv-planner-flush-stop"
    with override_settings(CACHES=_locmem("planner-flush-stop")), patch.object(ToolsNodes, "_build_knowledge_retrieve_tool", return_value=None):
        _seed_hold(conversation)
        result = _run_planned(
            node,
            _canvas_request(),
            captured,
            plan_payload={
                "goal": "搭建",
                "steps": [
                    {"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]},
                    {"objective": "再查阅并准备", "tools": ["describe_dashboard_capability", "prepare_dashboard_proposal"]},
                ],
            },
            failing_agent_calls={
                1: {"name": "prepare_dashboard_proposal", "status": "success", "content": _repairable("401")},
                2: {"name": "prepare_dashboard_proposal", "status": "success", "content": _repairable("401")},
            },
            conversation=conversation,
        )
        flushed = _flushed(result)
        assert flushed
        payload = json.loads(flushed[0].content)
        assert payload["success"] is True
        assert payload["data"].get("action") == "stop"
        prepare_calls = [call for call in captured.get("visible_tool_calls") or [] if "prepare_dashboard_proposal" in call]
        assert 1 <= len(prepare_calls) <= 2
        assert recall_analysis_turn(conversation, ACTOR)["delivered"] is True


def test_repeat_repairable_failure_flushes_legal_widgets():
    node = ToolsNodes()
    node.all_tools = [_tool("prepare_dashboard_proposal")]
    captured = {}
    conversation = "conv-planner-repeat"
    with override_settings(CACHES=_locmem("planner-repeat")), patch.object(ToolsNodes, "_build_knowledge_retrieve_tool", return_value=None):
        _seed_hold(conversation)
        result = _run_planned(
            node,
            _canvas_request(),
            captured,
            plan_payloads=[
                {"goal": "搭建", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
                {"goal": "再修", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
            ],
            failing_agent_calls={
                1: {"name": "prepare_dashboard_proposal", "status": "success", "content": _repairable("401")},
                2: {"name": "prepare_dashboard_proposal", "status": "success", "content": _repairable("401")},
            },
            conversation=conversation,
        )
    flushed = _flushed(result)
    assert flushed
    assert [item["i"] for item in json.loads(flushed[0].content)["data"]["pageAction"]["value"]["proposal"]["layout"]] == ["a", "b", "c"]


def test_recovery_timeout_flushes_legal_widgets():
    node = ToolsNodes()
    node.all_tools = [_tool("prepare_dashboard_proposal")]
    captured = {}
    conversation = "conv-planner-timeout"
    with (
        override_settings(CACHES=_locmem("planner-timeout")),
        patch.object(ToolsNodes, "_build_knowledge_retrieve_tool", return_value=None),
        patch("apps.opspilot.metis.llm.chain.node.elapsed_ms", return_value=10**9),
    ):
        _seed_hold(conversation)
        result = _run_planned(
            node,
            _canvas_request(),
            captured,
            plan_payloads=[
                {"goal": "搭建", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
                {"goal": "再修", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
            ],
            failing_agent_calls={
                1: {"name": "prepare_dashboard_proposal", "status": "success", "content": _repairable("401", "unknown_field")},
                2: {"name": "prepare_dashboard_proposal", "status": "success", "content": _repairable("401", "chart_type_mismatch")},
            },
            conversation=conversation,
        )
    flushed = _flushed(result)
    assert flushed
    assert [item["i"] for item in json.loads(flushed[0].content)["data"]["pageAction"]["value"]["proposal"]["layout"]] == ["a", "b", "c"]


def test_replan_without_prepare_still_flushes_held_widgets():
    node = ToolsNodes()
    node.all_tools = [_tool("prepare_dashboard_proposal"), _tool("describe_dashboard_capability")]
    captured = {}
    conversation = "conv-planner-noprepare"
    with override_settings(CACHES=_locmem("planner-noprepare")), patch.object(ToolsNodes, "_build_knowledge_retrieve_tool", return_value=None):
        _seed_hold(conversation)
        result = _run_planned(
            node,
            _canvas_request(),
            captured,
            plan_payloads=[
                {"goal": "搭建", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
                {"goal": "查阅", "steps": [{"objective": "查阅字段", "tools": ["describe_dashboard_capability"]}]},
            ],
            failing_agent_calls={1: {"name": "prepare_dashboard_proposal", "status": "success", "content": _repairable("401")}},
            conversation=conversation,
        )
    flushed = _flushed(result)
    assert flushed
    assert [item["i"] for item in json.loads(flushed[0].content)["data"]["pageAction"]["value"]["proposal"]["layout"]] == ["a", "b", "c"]


def test_ask_user_still_flushes_held_widgets():
    node = ToolsNodes()
    node.all_tools = [_tool("prepare_dashboard_proposal"), _tool("request_user_choice")]
    captured = {}
    conversation = "conv-planner-ask"
    ask = AIMessage(content="请补充 E 的参数", response_metadata={TERMINAL_CHOICE_METADATA: "ask-e"})
    with override_settings(CACHES=_locmem("planner-ask")), patch.object(ToolsNodes, "_build_knowledge_retrieve_tool", return_value=None):
        _seed_hold(conversation)
        result = _run_planned(
            node,
            _canvas_request(),
            captured,
            plan_payloads=[
                {"goal": "搭建", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
                {"goal": "追问", "steps": [{"objective": "询问参数", "tools": ["request_user_choice"]}]},
            ],
            failing_agent_calls={1: {"name": "prepare_dashboard_proposal", "status": "success", "content": _repairable("401")}},
            agent_replies={2: ask},
            conversation=conversation,
        )
    flushed = _flushed(result)
    assert flushed
    assert [item["i"] for item in json.loads(flushed[0].content)["data"]["pageAction"]["value"]["proposal"]["layout"]] == ["a", "b", "c"]


def test_cancelled_request_does_not_flush_from_planner():
    node = ToolsNodes()
    node.all_tools = [_tool("prepare_dashboard_proposal")]
    captured = {}
    conversation = "conv-planner-cancel"
    with override_settings(CACHES=_locmem("planner-cancel")), patch.object(ToolsNodes, "_build_knowledge_retrieve_tool", return_value=None):
        opened = _seed_hold(conversation)
        begin_analysis_request(conversation, ACTOR, token=TOKEN, continued=True, cancelled=True)
        result = _run_planned(
            node,
            _canvas_request("搭建五个组件"),
            captured,
            plan_payload={"goal": "搭建", "steps": [{"objective": "准备方案", "tools": ["prepare_dashboard_proposal"]}]},
            failing_agent_calls={1: {"name": "prepare_dashboard_proposal", "status": "success", "content": _repairable("401")}},
            conversation=conversation,
        )
        assert _flushed(result) == []
        current = recall_analysis_turn(conversation, ACTOR)
        assert current["cancelled"] is True
        assert current["proposalId"] == opened["proposalId"]
