"""画布提案步的输出上限、零工具调用收口和总结诚实性。"""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage

from apps.opspilot.metis.llm.chain.node import ToolsNodes


def _tool(name):
    tool = MagicMock()
    tool.name = name
    tool.metadata = {}
    return tool


def _request(**overrides):
    base = dict(
        system_message_prompt="你是运维助手",
        naive_rag_request=[],
        extra_config={"dashboard_canvas": {"dashboardId": "7", "mode": "edit", "widgets": []}},
        approval_config=None,
        user_id="u1",
        thread_id="thread-proposal-step",
        user_message="帮我搭建一个告警监控仪表盘",
        graph_user_message="帮我搭建一个告警监控仪表盘",
        max_output_tokens=4000,
        chat_history=[],
    )
    base.update(overrides)
    request = SimpleNamespace(**base)
    request.model_copy = lambda update=None: _request(**{**base, **(update or {})})
    return request


class _Graph:
    def __init__(self):
        self.nodes = {}

    def add_node(self, name, node):
        self.nodes[name] = node


def _run_proposal_plan(*, replies, capture_limits=False, screen=False):
    prepare = "prepare_screen_proposal" if screen else "prepare_dashboard_proposal"
    node = ToolsNodes()
    node.all_tools = [_tool("search_data_sources"), _tool(prepare), _tool("request_user_choice")]
    graph = _Graph()
    name = asyncio.run(node.build_deepagent_nodes(graph, composite_node_name="deep_agent"))
    wrapper = graph.nodes[name]
    extra = (
        {"screen_canvas": {"screenId": "7", "mode": "edit", "items": []}}
        if screen
        else {"dashboard_canvas": {"dashboardId": "7", "mode": "edit", "widgets": []}}
    )
    message = "帮我搭建一个告警监控大屏" if screen else "帮我搭建一个告警监控仪表盘"
    req = _request(extra_config=extra, user_message=message, graph_user_message=message)
    captured = {"limits": [], "ainvoke_messages": [], "events": []}
    fake_agent = MagicMock()
    replies = list(replies)

    async def _ainvoke(payload, config=None):
        captured["ainvoke_messages"].append(payload["messages"])
        if capture_limits:
            captured["limits"].append(
                {
                    "llm": getattr(llm, "max_tokens", None),
                    "request": getattr(req, "max_output_tokens", None),
                }
            )
        reply = replies.pop(0) if replies else "方案已经生成。"
        return {**payload, "messages": list(payload["messages"]) + [AIMessage(content=reply)]}

    fake_agent.ainvoke = _ainvoke

    class _PlannerLLM:
        max_tokens = 4000

        async def ainvoke(self, messages, config=None):
            joined = "\n".join(str(getattr(message, "content", "") or "") for message in messages)
            if "工具执行规划器" in joined or "紧凑工具目录" in joined:
                return AIMessage(
                    content=json.dumps(
                        {
                            "goal": "搭建告警监控仪表盘",
                            "steps": [
                                {"objective": "检索数据源", "tools": ["search_data_sources"]},
                                {"objective": "生成画布方案", "tools": [prepare]},
                            ],
                        },
                        ensure_ascii=False,
                    )
                )
            captured.setdefault("summary_messages", []).append(messages)
            return AIMessage(content="画布未写入。")

    llm = _PlannerLLM()

    async def _capture_event(name, payload, config=None):
        captured["events"].append((name, payload))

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
    captured["llm"] = llm
    captured["request"] = req
    captured["prepare"] = prepare
    return captured


def test_proposal_step_raises_output_tokens_then_restores():
    for screen in (False, True):
        captured = _run_proposal_plan(
            replies=["已检索到可用数据源。", "方案已经生成。"],
            capture_limits=True,
            screen=screen,
        )
        proposal_limits = [item for item in captured["limits"] if item["llm"] == 8000 or item["request"] == 8000]
        assert proposal_limits, captured["limits"]
        assert captured["llm"].max_tokens == 4000
        assert captured["request"].max_output_tokens == 4000


def test_proposal_step_without_tools_nudges_once_then_fails_honestly():
    for screen in (False, True):
        prepare = "prepare_screen_proposal" if screen else "prepare_dashboard_proposal"
        captured = _run_proposal_plan(
            replies=[
                "已检索到可用数据源。",
                "方案已经生成。",
                "方案已经生成。",
            ],
            screen=screen,
        )
        proposal_calls = [
            messages
            for messages in captured["ainvoke_messages"]
            if any(prepare in str(getattr(message, "content", "")) for message in messages)
            or any("本步" in str(getattr(message, "content", "")) for message in messages)
        ]
        nudge_texts = [
            str(getattr(message, "content", ""))
            for messages in captured["ainvoke_messages"]
            for message in messages
            if "提案" in str(getattr(message, "content", "")) or prepare in str(getattr(message, "content", ""))
        ]
        assert any("调用" in text and prepare in text for text in nudge_texts), nudge_texts
        finished = [payload for name, payload in captured["events"] if name == "planned_execution_step" and payload.get("phase") == "end"]
        proposal_end = next(item for item in finished if prepare in (item.get("tools") or []))
        assert proposal_end.get("status") == "failed"
        summary_input = "\n".join(
            str(getattr(message, "content", "")) for message in (captured["ainvoke_messages"][-1] if captured["ainvoke_messages"] else [])
        )
        assert "本步未调用画布提案工具，画布未写入" in summary_input
        assert proposal_calls or nudge_texts
