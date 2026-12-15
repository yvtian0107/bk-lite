"""本轮执行结果：对话、页面和下一轮读同一份结构。"""

import pytest

from apps.operation_analysis.services.ai_turn_result import (
    ACTION_ASK_USER,
    ACTION_RETRY,
    ACTION_SKIP,
    ACTION_STOP,
    action_for_reason,
    build_turn_result,
    recall_turn_result,
    remember_turn_result,
    render_previous_turn_result,
)

_USER = {"user": "alice", "team": 7}

_LOCMEM = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "ai-turn-result-tests",
    }
}


def test_every_reason_has_one_fixed_action():
    assert action_for_reason("required_param") == ACTION_ASK_USER
    assert action_for_reason("unknown_field") == ACTION_RETRY
    assert action_for_reason("group-unmatched") == ACTION_SKIP
    assert action_for_reason("screen_locked") == ACTION_STOP
    assert action_for_reason("something-nobody-mapped") == ACTION_STOP


def test_applied_turn_lists_what_was_written_and_skipped():
    proposal = {
        "layout": [
            {"i": "w1", "name": "告警趋势", "valueConfig": {"chartType": "line"}},
            {"i": "g1", "name": "分组", "itemType": "group"},
            {"i": "w2", "removed": True},
        ]
    }
    turn = build_turn_result(
        surface="dashboard",
        result={"ok": True, "skipped": [{"i": "w3", "name": "资产", "reason": "group-unmatched"}]},
        proposal=proposal,
    )
    assert turn["status"] == "applied"
    assert turn["written"] == [{"i": "w1", "name": "告警趋势"}]
    assert turn["skipped"] == [{"i": "w3", "name": "资产", "reason": "group-unmatched", "action": ACTION_SKIP}]
    assert turn["pending"] == []


def test_rejected_turn_keeps_the_reason_and_the_next_action():
    turn = build_turn_result(
        surface="screen",
        result={"ok": False, "reason": "screen_locked", "pending": []},
        proposal=None,
    )
    assert turn["status"] == "rejected"
    assert turn["written"] == []
    assert turn["pending"] == [{"i": None, "name": None, "reason": "screen_locked", "action": ACTION_STOP}]


def test_unchecked_coverage_is_reported_not_hidden():
    turn = build_turn_result(
        surface="dashboard",
        result={"ok": True},
        proposal={"layout": [{"i": "w1", "name": "告警趋势"}]},
        coverage="unchecked",
        sampling={"temperature": 0.2, "applied": False},
    )
    text = render_previous_turn_result(turn)
    assert "没有核对" in text
    assert "不支持自定义温度" in text


def test_previous_turn_round_trips_through_the_conversation_ledger():
    from django.core.cache import cache
    from django.test import override_settings

    proposal = {"items": [{"id": "a", "title": "告警"}]}
    turn = build_turn_result(
        surface="screen",
        result={"ok": True, "skipped": [{"i": "b", "name": "资产", "reason": "screen-chart-unsupported"}]},
        proposal=proposal,
        coverage="checked",
    )
    with override_settings(CACHES=_LOCMEM):
        cache.clear()
        remember_turn_result("skill:s1", _USER, turn)
        recalled = recall_turn_result("skill:s1", _USER)
        assert recalled == turn
        text = render_previous_turn_result(recalled)
        assert "已写入：告警" in text
        assert "已跳过：资产 原因 screen-chart-unsupported 后续动作 skip" in text
        assert recall_turn_result("skill:other", _USER) is None


def test_no_conversation_key_writes_nothing():
    turn = build_turn_result(surface="dashboard", result={"ok": True}, proposal={"layout": []})
    remember_turn_result("", _USER, turn)
    assert recall_turn_result("", _USER) is None


@pytest.mark.parametrize("value", [None, {}, {"schemaVersion": "0.9"}])
def test_render_ignores_unknown_payloads(value):
    assert render_previous_turn_result(value) == ""
