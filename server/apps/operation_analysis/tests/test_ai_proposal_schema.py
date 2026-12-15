"""方案入参在调用前用同一份结构校验，工具说明和目录展示都对齐这份结构。"""

from pathlib import Path

import pytest
import yaml

from apps.operation_analysis.services.ai_proposal_schema import (
    DASHBOARD_PROPOSAL_SCHEMA,
    SCREEN_PROPOSAL_SCHEMA,
    grid_columns,
    validate_proposal_structure,
)


def test_dashboard_envelope_names_its_fields_and_grid():
    assert DASHBOARD_PROPOSAL_SCHEMA["gridColumns"] == 24
    assert DASHBOARD_PROPOSAL_SCHEMA["required"] == ("schemaVersion", "layout")
    assert "layout" in DASHBOARD_PROPOSAL_SCHEMA["fields"]
    assert "items" not in DASHBOARD_PROPOSAL_SCHEMA["fields"]
    assert grid_columns("dashboard") == 24


def test_screen_envelope_has_no_groups_and_no_grid():
    assert "groups" not in SCREEN_PROPOSAL_SCHEMA["fields"]
    assert SCREEN_PROPOSAL_SCHEMA["required"] == ("schemaVersion", "items")
    assert "items" in SCREEN_PROPOSAL_SCHEMA["fields"]
    assert "layout" not in SCREEN_PROPOSAL_SCHEMA["fields"]
    assert "gridColumns" not in SCREEN_PROPOSAL_SCHEMA


@pytest.mark.parametrize(
    ("surface", "proposal", "reason"),
    [
        ("dashboard", "not-a-dict", "schema"),
        ("dashboard", {"layout": []}, "schema"),
        ("dashboard", {"schemaVersion": "2.0", "layout": []}, "schema"),
        ("dashboard", {"schemaVersion": "1.0", "layout": {}}, "layout"),
        ("dashboard", {"schemaVersion": "1.0", "panels": []}, "schema"),
        ("dashboard", {"schemaVersion": "1.0", "layout": [], "panels": []}, "schema"),
        ("dashboard", {"schemaVersion": "1.0", "layout": [], "title": "x"}, "schema"),
        ("screen", {"schemaVersion": "1.0", "items": [], "layout": []}, "schema"),
        ("screen", {"schemaVersion": "1.0", "items": "x"}, "items"),
        ("screen", {"schemaVersion": "1.0"}, "schema"),
    ],
)
def test_illegal_structure_is_rejected_before_any_rpc(surface, proposal, reason):
    result = validate_proposal_structure(proposal, surface)
    assert result["ok"] is False
    assert result["reason"] == reason


def test_rejected_structure_lists_the_allowed_top_level_keys():
    result = validate_proposal_structure({"schemaVersion": "1.0", "layout": [], "panels": []}, "dashboard")
    assert result["pending"][0]["fields"] == ["panels"]
    assert "layout" in result["pending"][0]["allowedFields"]


def test_screen_tolerates_groups_so_the_writer_can_strip_them():
    assert validate_proposal_structure({"schemaVersion": "1.0", "items": [], "groups": []}, "screen")["ok"] is True


@pytest.mark.parametrize("proposal", [{"schemaVersion": "1.0", "layout": []}, {"schemaVersion": "1.0", "layout": [{"i": "a"}]}])
def test_legal_dashboard_structure_passes(proposal):
    assert validate_proposal_structure(proposal, "dashboard")["ok"] is True


def test_legal_screen_structure_passes():
    assert validate_proposal_structure({"schemaVersion": "1.0", "items": []}, "screen")["ok"] is True


def test_catalog_display_matches_the_one_structure():
    """tools.yml 是目录展示。它不能写出和运行时不同的列数或另一种组件键。"""
    root = Path(__file__).resolve().parents[3]
    metadata = yaml.safe_load((root / "apps/opspilot/management/tools/tools.yml").read_text(encoding="utf-8"))
    toolkit = next(item for item in metadata["toolkits"] if item["id"] == "ops_analysis_dashboard")
    dashboard = next(item for item in toolkit["tools"] if item["name"] == "prepare_dashboard_proposal")
    screen = next(item for item in toolkit["tools"] if item["name"] == "prepare_screen_proposal")

    dashboard_text = dashboard["description"] + dashboard["parameters"]["proposal"]["description"]
    assert "12 列" not in dashboard_text
    assert "24 列" in dashboard_text
    assert "layout" in dashboard["parameters"]["proposal"]["description"]
    assert "items" not in dashboard["parameters"]["proposal"]["description"]

    screen_text = screen["description"] + screen["parameters"]["proposal"]["description"]
    assert "items" in screen["parameters"]["proposal"]["description"]
    assert "groups" in screen_text
    assert "24 列" not in screen_text


def test_runtime_tool_description_uses_the_same_grid_as_the_catalog():
    from apps.opspilot.metis.llm.tools.ops_analysis_dashboard import _SEARCH_HINT, prepare_dashboard_proposal, search_data_sources

    columns = grid_columns("dashboard")
    for text in (prepare_dashboard_proposal.description, search_data_sources.description, _SEARCH_HINT):
        assert "12 列" not in text
    # 列数只从同一份结构来：准备工具的说明和检索后的提示都写同一个数字。
    assert f"{columns} 列" in prepare_dashboard_proposal.description
    assert f"画布固定 {columns} 列" in _SEARCH_HINT
