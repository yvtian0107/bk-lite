"""订阅创建/恢复只校验引用数据源存在且属于当前组织，不叠加数据源规则。"""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from apps.operation_analysis.models.datasource_models import DataSourceAPIModel
from apps.operation_analysis.models.models import Dashboard, Directory
from apps.system_mgmt.models import Channel

pytestmark = pytest.mark.django_db

SUBSCRIPTION_URL = "/api/v1/operation_analysis/api/dashboard_subscription/"


def _client(user):
    user.is_superuser = False
    user.permission = {"ops-analysis": {"view-View"}}
    user.group_list = [{"id": 1, "name": "Default"}]
    client = APIClient()
    client.force_authenticate(user=user)
    client.cookies["current_team"] = "1"
    client.cookies["include_children"] = "0"
    return client


def _dashboard_with_datasource(datasource_id):
    directory = Directory.objects.create(name="订阅组织目录", groups=[1], created_by="owner")
    return Dashboard.objects.create(
        name="订阅组织盘",
        groups=[1],
        directory=directory,
        created_by="owner",
        view_sets=[{"id": "w1", "itemType": "chart", "valueConfig": {"dataSource": datasource_id}}],
    )


def _channel():
    return Channel.objects.create(
        name="订阅组织通道",
        channel_type="email",
        config={},
        description="测试",
        team=[1],
    )


def _create_payload(dashboard, channel, name):
    return {
        "dashboard": dashboard.id,
        "name": name,
        "recipient_email": "ops@example.com",
        "email_channel": channel.id,
    }


def _pause_and_resume(client, created):
    paused = client.patch(
        f"{SUBSCRIPTION_URL}{created.data['id']}/",
        {"status": "paused", "revision": created.data["revision"]},
        format="json",
    )
    assert paused.status_code == status.HTTP_200_OK
    return client.patch(
        f"{SUBSCRIPTION_URL}{created.data['id']}/",
        {"status": "active", "revision": paused.data["revision"]},
        format="json",
    )


def test_same_org_datasource_without_datasource_rule_can_create_and_resume(authenticated_user, monkeypatch):
    datasource = DataSourceAPIModel.objects.create(
        name="同组织源",
        rest_api="monitor/same-org",
        groups=[1],
        created_by="owner",
    )
    dashboard = _dashboard_with_datasource(datasource.id)
    channel = _channel()

    def get_rules(user, current_team, app_name, permission_key, include_children=False):
        del user, current_team, app_name, include_children
        if permission_key == "datasource":
            return {"instance": [], "team": []}
        return {"instance": [], "team": [{"id": 1, "permission": ["View", "Operate"]}]}

    for target in (
        "apps.core.utils.viewset_utils.get_permission_rules",
        "apps.core.utils.serializers.get_permission_rules",
        "apps.operation_analysis.services.data_permission.get_permission_rules",
    ):
        monkeypatch.setattr(target, get_rules)

    client = _client(authenticated_user)
    created = client.post(SUBSCRIPTION_URL, _create_payload(dashboard, channel, "同组织订阅"), format="json")
    assert created.status_code == status.HTTP_201_CREATED
    resumed = _pause_and_resume(client, created)
    assert resumed.status_code == status.HTTP_200_OK
    assert resumed.data["status"] == "active"


@pytest.mark.parametrize(
    "groups,include_children,team_tree",
    [
        ([], "0", None),
        ([1], "0", None),
        ([2], "1", [{"id": 1, "name": "父", "subGroups": [{"id": 2, "name": "子"}]}]),
    ],
)
def test_visible_builtin_datasource_can_create_and_resume(
    authenticated_user,
    groups,
    include_children,
    team_tree,
):
    datasource = DataSourceAPIModel.objects.create(
        name=f"内置源-{groups}-{include_children}",
        rest_api="monitor/builtin-sub",
        groups=groups,
        created_by="system",
        is_build_in=True,
        build_in_key=f"builtin-sub-{groups}-{include_children}",
    )
    dashboard = _dashboard_with_datasource(datasource.id)
    channel = _channel()
    client = _client(authenticated_user)
    client.cookies["include_children"] = include_children
    if team_tree:
        authenticated_user.group_list = [{"id": 1, "name": "父"}, {"id": 2, "name": "子"}]
        authenticated_user.group_tree = team_tree

    created = client.post(
        SUBSCRIPTION_URL,
        _create_payload(dashboard, channel, f"内置订阅-{groups}-{include_children}"),
        format="json",
    )
    assert created.status_code == status.HTTP_201_CREATED
    resumed = _pause_and_resume(client, created)
    assert resumed.status_code == status.HTTP_200_OK


def test_cross_org_datasource_blocks_create_and_resume(authenticated_user):
    local = DataSourceAPIModel.objects.create(
        name="本地源",
        rest_api="monitor/local",
        groups=[1],
        created_by="owner",
    )
    foreign = DataSourceAPIModel.objects.create(
        name="外组织源",
        rest_api="monitor/foreign",
        groups=[99],
        created_by="other",
    )
    dashboard = _dashboard_with_datasource(foreign.id)
    channel = _channel()
    client = _client(authenticated_user)

    blocked = client.post(SUBSCRIPTION_URL, _create_payload(dashboard, channel, "跨组织订阅"), format="json")
    assert blocked.status_code == status.HTTP_400_BAD_REQUEST
    assert "不属于当前组织" in str(blocked.data)

    dashboard.view_sets = [{"id": "w1", "itemType": "chart", "valueConfig": {"dataSource": local.id}}]
    dashboard.save(update_fields=["view_sets"])
    created = client.post(SUBSCRIPTION_URL, _create_payload(dashboard, channel, "先本地后跨组织"), format="json")
    assert created.status_code == status.HTTP_201_CREATED

    dashboard.view_sets = [{"id": "w1", "itemType": "chart", "valueConfig": {"dataSource": foreign.id}}]
    dashboard.save(update_fields=["view_sets"])
    resumed = _pause_and_resume(client, created)
    assert resumed.status_code == status.HTTP_400_BAD_REQUEST
    assert "不属于当前组织" in str(resumed.data)


def test_missing_datasource_still_blocks_create_and_resume(authenticated_user):
    local = DataSourceAPIModel.objects.create(
        name="恢复用本地源",
        rest_api="monitor/resume-local",
        groups=[1],
        created_by="owner",
    )
    dashboard = _dashboard_with_datasource(999999)
    channel = _channel()
    client = _client(authenticated_user)

    blocked = client.post(SUBSCRIPTION_URL, _create_payload(dashboard, channel, "缺失源订阅"), format="json")
    assert blocked.status_code == status.HTTP_400_BAD_REQUEST
    assert "不存在" in str(blocked.data)

    dashboard.view_sets = [{"id": "w1", "itemType": "chart", "valueConfig": {"dataSource": local.id}}]
    dashboard.save(update_fields=["view_sets"])
    created = client.post(SUBSCRIPTION_URL, _create_payload(dashboard, channel, "先存在后缺失"), format="json")
    assert created.status_code == status.HTTP_201_CREATED

    dashboard.view_sets = [{"id": "w1", "itemType": "chart", "valueConfig": {"dataSource": 999999}}]
    dashboard.save(update_fields=["view_sets"])
    resumed = _pause_and_resume(client, created)
    assert resumed.status_code == status.HTTP_400_BAD_REQUEST
    assert "不存在" in str(resumed.data)
