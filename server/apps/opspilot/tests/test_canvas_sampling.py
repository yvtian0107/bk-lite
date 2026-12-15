"""工具调用相关的模型请求用更低且确定的温度。

网关拒绝自定义温度时保持请求可用，并在结果里说明本轮没有改温度。
"""

import asyncio

import pytest
from langchain_core.messages import AIMessage

from apps.opspilot.metis.llm.agent.tool_execution_planner import ToolExecutionPlanner
from apps.opspilot.metis.llm.chain.entity import BasicLLMRequest
from apps.opspilot.metis.llm.common.llm_client_factory import resolve_gateway_temperature
from apps.opspilot.metis.llm.common.sampling_policy import (
    CANVAS_CALL_TEMPERATURE,
    is_temperature_rejection,
    plan_canvas_sampling,
    render_sampling_note,
)
from apps.opspilot.metis.llm.tools.ops_analysis_dashboard import canvas_sampling_evidence


def _request(model="gpt-4o", temperature=1.0):
    return BasicLLMRequest(model=model, temperature=temperature)


@pytest.mark.parametrize("model", ["gpt-4o", "deepseek-chat", "qwen-max"])
def test_canvas_tool_requests_use_a_low_deterministic_temperature(model):
    plan = plan_canvas_sampling(_request(model), canvas_tools=True)
    assert plan["applied"] is True
    assert plan["temperature"] == CANVAS_CALL_TEMPERATURE
    assert plan["request"].temperature == CANVAS_CALL_TEMPERATURE
    assert CANVAS_CALL_TEMPERATURE < 0.7


@pytest.mark.parametrize("model", ["gpt-5-mini", "kimi-k2", "o3-mini"])
def test_gateway_that_rejects_custom_temperature_keeps_the_request_usable(model):
    plan = plan_canvas_sampling(_request(model), canvas_tools=True)
    assert plan["applied"] is False
    assert plan["temperature"] is None
    assert resolve_gateway_temperature(model, CANVAS_CALL_TEMPERATURE, "") is None
    assert "没有改温度" in render_sampling_note(plan)


def test_requests_without_canvas_tools_keep_their_sampling():
    plan = plan_canvas_sampling(_request(), canvas_tools=False)
    assert plan["applied"] is False
    assert plan["requested"] is None
    assert plan["temperature"] == 1.0
    assert plan["request"].temperature == 1.0
    assert render_sampling_note(plan) == ""


@pytest.mark.parametrize(
    ("message", "rejected"),
    [
        ('Error code: 400 - {"error": {"message": "temperature is not supported"}}', True),
        ("Unsupported value: 'temperature' does not support 0.2 with this model", True),
        ("Request contains an invalid temperature parameter", True),
        ("connection reset by peer", False),
        ("rate limit exceeded", False),
    ],
)
def test_only_temperature_rejections_are_recognised(message, rejected):
    assert is_temperature_rejection(RuntimeError(message)) is rejected


class _RejectingLLM:
    """像真实网关一样因温度 400。"""

    def __init__(self):
        self.seen = []

    async def ainvoke(self, messages, config=None):
        self.seen.append("call")
        raise RuntimeError("400 unsupported value: temperature")


class _PlainLLM:
    """不带自定义温度重建后的客户端。"""

    def __init__(self):
        self.seen = []

    async def ainvoke(self, messages, config=None):
        self.seen.append("call")
        return AIMessage(content='{"goal": "g", "steps": []}')


def test_planner_retries_once_without_temperature_and_reports_it():
    llm = _RejectingLLM()
    plain = _PlainLLM()
    rebuilt = {}

    def factory():
        rebuilt["called"] = True
        return plain

    planner = ToolExecutionPlanner(llm, sampling={"requested": CANVAS_CALL_TEMPERATURE, "applied": True}, sampling_factory=factory)
    response = asyncio.run(planner._ainvoke_plan([{"role": "user", "content": "plan"}], config={}))

    assert response.content == '{"goal": "g", "steps": []}'
    assert llm.seen == ["call"]
    assert plain.seen == ["call"]
    assert rebuilt["called"] is True
    evidence = planner.sampling_evidence()
    assert evidence["applied"] is False
    assert evidence["temperature"] is None
    assert "没有改温度" in render_sampling_note(evidence)


def test_planner_keeps_a_non_temperature_failure_visible():
    class Broken:
        async def ainvoke(self, messages, config=None):
            raise RuntimeError("connection reset by peer")

    planner = ToolExecutionPlanner(Broken(), sampling={"requested": CANVAS_CALL_TEMPERATURE, "applied": True})
    with pytest.raises(RuntimeError, match="connection reset"):
        asyncio.run(planner._ainvoke_plan([{"role": "user", "content": "plan"}], config={}))
    assert planner.sampling_evidence()["applied"] is True


def test_tool_reads_the_sampling_evidence_from_the_turn():
    config = {
        "configurable": {
            "graph_request": type(
                "Request",
                (),
                {"extra_config": {"canvas_sampling": {"requested": CANVAS_CALL_TEMPERATURE, "temperature": None, "applied": False}}},
            )()
        }
    }
    assert canvas_sampling_evidence(config) == {"requested": CANVAS_CALL_TEMPERATURE, "temperature": None, "applied": False}
    assert canvas_sampling_evidence({"configurable": {}}) is None
