import pytest

from apps.operation_analysis.services.analysis_write_scope import validate_analysis_write_scope

DASHBOARD = {"widgets": [{"i": "c1", "name": "主机"}, {"i": "c2", "name": "主机告警"}], "groups": [{"i": "g", "name": "图表"}]}
SCREEN = {
    "screenId": "s1",
    "items": [
        {"id": "c1", "name": "A", "kind": "widget", "chartType": "table"},
        {"id": "c2", "name": "B", "kind": "widget", "chartType": "line"},
    ],
}


def check(text, *items, canvas=DASHBOARD, **extra):
    screen = canvas is not None and "screenId" in canvas
    proposal = {"schemaVersion": "1.0", "items" if screen else "layout": list(items), **extra}
    return validate_analysis_write_scope(proposal, surface="screen" if screen else "dashboard", canvas=canvas, utterance=text)


@pytest.mark.parametrize(
    "patch",
    [
        {"id": "c2", "title": "故障"},
        {"id": "c1", "title": "故障", "h": 30},
        {"id": "c1", "title": "故障", "valueConfig": {"dataSource": 5}},
        {"id": "c1", "title": "故障", "chartType": "line"},
        {"id": "c1", "title": "错误标题"},
        {"id": "new", "title": "故障"},
    ],
)
def test_screen_write_scope_does_not_phrase_authorize_fields(patch):
    assert check("把 A 的标题改成故障", patch, canvas=SCREEN) is None


def test_screen_refuses_an_undeclared_delete_and_allows_an_explicit_one():
    frame = {"id": "c1", "valueConfig": {"appearance": {"frame": "bare"}}}
    removed = {"id": "c2", "removed": True}
    assert check("把这些组件都改成无边框", frame, removed, canvas=SCREEN)["reason"] == "write_scope"
    assert check("把 A 的标题改成故障", removed, canvas=SCREEN)["pending"][0]["fields"] == ["removed"]
    assert check("不要删除 B", removed, canvas=SCREEN)["reason"] == "write_scope"
    assert check("删除 B", removed, canvas=SCREEN) is None
    assert check("删掉 B，并把 A 改成无边框", frame, removed, canvas=SCREEN) is None
    assert check("去掉 B", removed, canvas=SCREEN) is None


def test_screen_accepts_a_title_edit_without_phrasing_the_other_canvas_settings():
    patch = {"id": "c1", "title": "B", "kind": "widget", "chartType": "table"}
    assert check("只把 A 的标题改成 B，不要改数据源", patch, canvas=SCREEN) is None
    assert check("只把 A 的标题改成 B", patch, canvas=SCREEN, viewport={"width": 2400}) is None


def test_dashboard_compares_each_component_against_its_own_edit():
    text = "把主机的标题改成服务器，主机告警高度改为 20"
    assert check(text, {"i": "c1", "name": "服务器"}, {"i": "c2", "h": 20}) is None
    assert check(text, {"i": "c1", "h": 20}, {"i": "c2", "name": "服务器"})["reason"] == "write_scope"
    assert check(text, {"i": "c1", "name": "服务器"})["reason"] == "write_scope"
    assert check("把主机告警高度改为20", {"i": "c1", "h": 20})["reason"] == "write_scope"
    assert check("把主机告警高度改为20", {"i": "c2", "h": 10})["reason"] == "write_scope"


def test_unambiguous_height_and_width_values():
    assert check("主机高度改为20，宽度改成6", {"i": "c1", "h": 20, "w": 6}) is None
    assert check("调整成20个单位", {"h": 10}, canvas=None)["reason"] == "write_scope"
    assert check("调整成20个单位", {"h": 20}, canvas=None) is None


def test_ascii_target_match_ignores_case():
    canvas = {"widgets": [{"i": "a", "name": "cpu"}, {"i": "b", "name": "内存"}]}
    assert check("把A的标题改成故障", {"i": "a", "name": "故障"}, canvas=canvas) is None
    assert check("把CPU的标题改成负载", {"i": "a", "name": "负载"}, canvas=canvas) is None
    assert check("把A的标题改成故障", {"i": "b", "name": "故障"}, canvas=canvas)["reason"] == "write_scope"


def test_ambiguous_targets_need_a_question():
    canvas = {"widgets": [{"i": "a", "name": "CPU"}, {"i": "b", "name": "CPU"}]}
    assert check("把CPU的标题改成负载", {"i": "a", "name": "负载"}, canvas=canvas)["reason"] == "instruction_unclear"
    assert check("把标题改成负载", {"i": "c1", "name": "负载"})["reason"] == "instruction_unclear"


def test_delete_requires_explicit_target_and_cannot_expand_to_other_components_or_groups():
    assert check("删除主机告警", {"i": "c2", "removed": True}) is None
    assert check("删掉图表分组", groups=[{"i": "g", "removed": True}]) is None
    assert check("删除主机告警", {"i": "c1", "removed": True})["reason"] == "write_scope"
    assert check("把主机的标题改为故障", groups=[{"i": "g", "removed": True}])["reason"] == "write_scope"
    assert check("不要删除主机告警", {"i": "c2", "removed": True})["reason"] == "write_scope"
    assert check("删除主机告警", {"i": "c2", "removed": True}, canvas=None) is not None


def test_unrelated_build_group_and_screen_settings_still_use_their_own_validation():
    assert check("搭一张折线图，标题写工单，高度用8", {"i": "new", "name": "工单", "h": 8}) is None
    assert check("把主机放进图表分组", {"i": "c1", "groupId": "g"}) is None
    assert check("把大屏标题改成值班", canvas=SCREEN, decorations={"title": "值班"}) is None
    assert check("把主机的筛选改成今日", {"i": "c1", "filterBindings": []}) is None


@pytest.mark.parametrize("text", ["删除主机告警的标题", "去掉主机告警里的图例", "删除主机告警的第1列", "标题改成删除主机告警"])
def test_remove_component_property_does_not_authorize_widget_deletion(text):
    assert check(text, {"i": "c2", "removed": True}) is not None


def test_nonexistent_target_never_defaults_to_the_only_widget():
    canvas = {"widgets": [{"i": "a", "name": "主机"}]}
    assert check("把CPU的标题改成负载", {"i": "a", "name": "负载"}, canvas=canvas)["reason"] == "instruction_unclear"
    assert check("把标题改成负载", {"i": "a", "name": "负载"}, canvas=canvas) is None


def test_action_words_in_a_screen_title_do_not_authorize_fields_by_phrase():
    text = "把 A 的标题改成新增告警"
    assert check(text, {"id": "c2", "title": "新增告警"}, canvas=SCREEN) is None
    assert check(text, {"id": "c1", "title": "新增告警"}, canvas=SCREEN) is None
    assert check("只把 A 的标题改成故障 不要改 B", {"id": "c2", "title": "故障"}, canvas=SCREEN) is None


def test_unrelated_delete_like_operations_remain_available():
    assert check("去掉主机告警的图例", {"i": "c2", "valueConfig": {"showLegend": False}})["reason"] == "legend_follows_data"
    assert check("将主机告警的标题颜色改成红色", {"i": "c2", "valueConfig": {"titleColor": "red"}}) is None


def test_named_page_operations_cannot_spill_onto_other_components_or_fields():
    assert check("把主机改成柱状图", {"i": "c1", "valueConfig": {"chartType": "bar"}}) is None
    assert check("把主机改成柱状图", {"i": "c1", "valueConfig": {"chartType": "line"}})["reason"] == "write_scope"
    assert check("把主机改成柱状图", {"i": "c1", "valueConfig": {"chartType": "bar"}}, {"i": "c2", "removed": True})["reason"] == "write_scope"
    source = {"widgets": [{"i": "c1", "name": "主机", "dataSource": 5}, {"i": "c2", "name": "主机告警", "dataSource": 8}]}
    assert check("把主机改成柱状图", {"i": "c1", "valueConfig": {"chartType": "bar", "dataSource": 5, "selectedFields": ["cpu"]}}, canvas=source) is None
    assert check("把主机改成柱状图", {"i": "c1", "valueConfig": {"chartType": "bar", "dataSource": 9}}, canvas=source)["reason"] == "write_scope"
    assert check("把主机的数据源换成告警", {"i": "c1", "valueConfig": {"dataSource": 9, "selectedFields": ["level"]}}, canvas=source) is None
    assert check("把主机的数据源换成告警", {"i": "c1", "valueConfig": {"dataSource": 9, "chartType": "bar"}}, canvas=source)["reason"] == "write_scope"
    assert check("把主机的筛选改成今日", {"i": "c1", "name": "服务器"})["reason"] == "write_scope"
    assert check("去掉主机告警的图例", {"i": "c2", "name": "告警"})["reason"] == "legend_follows_data"
    assert check("把刷新间隔改成 60 秒", refreshInterval=60) is None
    assert check("把刷新间隔改成 60 秒", {"i": "c1", "name": "服务器"}, refreshInterval=60)["reason"] == "write_scope"


def test_new_chart_cannot_rewrite_existing_components():
    created = {"i": "new", "name": "工单", "h": 8}
    assert check("搭一张折线图，标题写工单，高度用8", created, {"i": "c1", "name": "被改掉"})["reason"] == "write_scope"


def test_unrecognized_edit_asks_instead_of_writing():
    assert check("把这个调大一点", {"i": "c1", "h": 12})["reason"] == "instruction_unclear"
    assert check("那个帮我弄一下", {"i": "c2", "valueConfig": {"chartType": "bar"}})["reason"] == "instruction_unclear"
    assert check("把这个调大一点", {"i": "new", "h": 12}, canvas=None)["reason"] == "instruction_unclear"
    assert check("搭一张折线图，标题写工单，高度用8", {"i": "new", "name": "工单", "h": 8}, canvas=None) is None


def test_screen_clauses_do_not_reuse_a_phrase_grant():
    text = "把 A 的标题改成故障，同时把高度改为 20"
    assert check(text, {"id": "c1", "title": "故障", "h": 20}, canvas=SCREEN) is None
    assert check(text, {"id": "c1", "title": "故障"}, {"id": "c2", "h": 20}, canvas=SCREEN) is None
    assert check("只改 A 的标题，不要修改其它字段", {"id": "c1", "title": "负载"}, canvas=SCREEN) is None
    assert check("只改 A 的标题，不要修改其它字段", {"id": "c1", "title": "负载", "x": 8}, canvas=SCREEN) is None
