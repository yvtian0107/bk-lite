"""两套方案工具共用一份结果：写入、跳过、待确认、原因和下一步动作。"""

import json

import pytest

from apps.operation_analysis.services.ai_turn_result import recall_turn_result, render_previous_turn_result

_LEGAL = {
    "schemaVersion": "1.0",
    "layout": [{"i": "alarm-trend", "name": "告警趋势", "valueConfig": {"chartType": "line", "dataSource": 193}}],
}


class _Request:
    model = "judge"
    extra_config = {}

    def model_copy(self, update=None):
        copied = _Request()
        copied.extra_config = dict((update or {}).get("extra_config") or {})
        copied.temperature = (update or {}).get("temperature")
        return copied


def _config(conversation_key="skill:s1"):
    return {
        "configurable": {
            "caller_identity": {"username": "alice", "domain": "default", "team_id": 7, "include_children": False},
            "user_message": "把告警趋势的标题改一下",
            "conversation_key": conversation_key,
            "graph_request": _Request(),
        }
    }


@pytest.fixture
def locmem_cache(settings):
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    from django.core.cache import cache

    cache.clear()
    return cache


def test_applied_turn_is_reported_to_the_model_and_stored_for_the_next_turn(monkeypatch, locmem_cache):
    from apps.opspilot.metis.llm.tools.ops_analysis_dashboard import prepare_dashboard_proposal

    monkeypatch.setattr(
        "apps.opspilot.metis.llm.tools.ops_analysis_dashboard._run_dashboard_rpc",
        lambda method, **kwargs: {"ok": True, "proposal": _LEGAL, "skipped": [{"i": "w9", "name": "资产", "reason": "group-unmatched"}]},
    )
    monkeypatch.setattr(
        "apps.opspilot.metis.llm.tools.ops_analysis_dashboard._invoke_coverage",
        lambda request, prompt: '{"covered": true}',
    )
    result = prepare_dashboard_proposal.func(_LEGAL, "current", _config())

    turn = result["data"]["turn"]
    assert turn["status"] == "applied"
    assert turn["written"] == [{"i": "alarm-trend", "name": "告警趋势"}]
    assert turn["skipped"] == [{"i": "w9", "name": "资产", "reason": "group-unmatched", "action": "skip"}]
    assert turn["coverage"] == "checked"
    assert turn["surface"] == "dashboard"

    stored = recall_turn_result("skill:s1", {"user": "alice", "team": 7})
    assert stored == turn
    text = render_previous_turn_result(stored)
    assert "已写入：告警趋势" in text
    assert "已跳过：资产 原因 group-unmatched 后续动作 skip" in text


def test_unchecked_coverage_is_visible_and_does_not_block_a_legal_proposal(monkeypatch, locmem_cache):
    from apps.opspilot.metis.llm.tools.ops_analysis_dashboard import prepare_dashboard_proposal

    monkeypatch.setattr(
        "apps.opspilot.metis.llm.tools.ops_analysis_dashboard._run_dashboard_rpc",
        lambda method, **kwargs: {"ok": True, "proposal": _LEGAL},
    )

    def explode(request, prompt):
        raise RuntimeError("judge unavailable")

    monkeypatch.setattr("apps.opspilot.metis.llm.tools.ops_analysis_dashboard._invoke_coverage", explode)
    result = prepare_dashboard_proposal.func(_LEGAL, "current", _config())

    assert result["data"]["ok"] is True
    assert result["data"]["pageAction"]["name"] == "dashboard_config_apply"
    assert result["data"]["turn"]["coverage"] == "unchecked"
    assert "没有核对" in result["_next_step_hint"]


def test_non_string_coverage_answer_is_unchecked_not_passed(monkeypatch, locmem_cache):
    from apps.opspilot.metis.llm.tools.ops_analysis_dashboard import prepare_dashboard_proposal

    monkeypatch.setattr(
        "apps.opspilot.metis.llm.tools.ops_analysis_dashboard._run_dashboard_rpc",
        lambda method, **kwargs: {"ok": True, "proposal": _LEGAL},
    )
    monkeypatch.setattr(
        "apps.opspilot.metis.llm.tools.ops_analysis_dashboard._invoke_coverage",
        lambda request, prompt: {"covered": True},
    )
    result = prepare_dashboard_proposal.func(_LEGAL, "current", _config())

    assert result["data"]["turn"]["coverage"] == "unchecked"
    assert result["data"]["turn"].get("advisories")


def test_rejected_turn_keeps_reason_and_action_for_the_page(monkeypatch, locmem_cache):
    from apps.opspilot.metis.llm.tools.ops_analysis_dashboard import prepare_dashboard_proposal

    monkeypatch.setattr(
        "apps.opspilot.metis.llm.tools.ops_analysis_dashboard._run_dashboard_rpc",
        lambda method, **kwargs: {"ok": False, "reason": "pending", "pending": [{"index": 0, "reason": "required_param"}]},
    )
    result = prepare_dashboard_proposal.func(_LEGAL, "current", _config())

    turn = result["data"]["turn"]
    assert result["success"] is False
    assert turn["status"] == "rejected"
    assert turn["pending"] == [{"i": None, "name": None, "reason": "required_param", "action": "ask_user", "detail": "0"}]


def test_screen_turn_is_the_same_shape(monkeypatch, locmem_cache):
    from apps.opspilot.metis.llm.tools.ops_analysis_dashboard import prepare_screen_proposal

    prepared = {
        "schemaVersion": "1.0",
        "screenId": "a",
        "items": [{"id": "alarm", "kind": "widget", "chartType": "table", "title": "告警"}],
    }
    monkeypatch.setattr(
        "apps.opspilot.metis.llm.tools.ops_analysis_dashboard._run_dashboard_rpc",
        lambda method, **kwargs: {"ok": True, "proposal": prepared, "skipped": [{"i": "b", "reason": "screen-chart-unsupported"}]},
    )
    result = prepare_screen_proposal.func({"schemaVersion": "1.0", "items": []}, "current", _config())

    turn = result["data"]["turn"]
    assert turn["surface"] == "screen"
    assert turn["written"] == [{"i": "alarm", "name": "告警"}]
    assert turn["skipped"][0]["action"] == "skip"
    assert recall_turn_result("skill:s1", {"user": "alice", "team": 7})["surface"] == "screen"


def test_next_tool_call_shows_the_previous_turn_result(monkeypatch, locmem_cache):
    from apps.operation_analysis.services.ai_turn_result import remember_turn_result
    from apps.opspilot.metis.llm.tools.ops_analysis_dashboard import search_data_sources

    remember_turn_result(
        "skill:s1",
        {"user": "alice", "team": 7},
        {
            "schemaVersion": "1.0",
            "surface": "dashboard",
            "status": "rejected",
            "written": [],
            "skipped": [],
            "pending": [{"i": None, "name": None, "reason": "required_param", "action": "ask_user"}],
            "coverage": "checked",
        },
    )
    monkeypatch.setattr(
        "apps.opspilot.metis.llm.tools.ops_analysis_dashboard._run_dashboard_rpc",
        lambda method, **kwargs: {"candidates": [{"id": 193, "name": "告警趋势", "chart_type": ["line"], "fields": [{"name": "v"}]}]},
    )
    result = search_data_sources.func([{"text": "告警"}], _config())

    hint = result["_next_step_hint"]
    assert "上一轮仪表盘 AI 配置结果" in hint
    assert "未写入待处理" in hint
    assert "后续动作 ask_user" in hint


def test_turn_payload_is_json_serialisable(monkeypatch, locmem_cache):
    from apps.opspilot.metis.llm.tools.ops_analysis_dashboard import prepare_dashboard_proposal

    monkeypatch.setattr(
        "apps.opspilot.metis.llm.tools.ops_analysis_dashboard._run_dashboard_rpc",
        lambda method, **kwargs: {"ok": True, "proposal": _LEGAL},
    )
    monkeypatch.setattr(
        "apps.opspilot.metis.llm.tools.ops_analysis_dashboard._invoke_coverage",
        lambda request, prompt: '{"covered": true}',
    )
    result = prepare_dashboard_proposal.func(_LEGAL, "current", _config())
    assert json.loads(json.dumps(result["data"]["turn"], ensure_ascii=False))["status"] == "applied"
