"""本轮画布写入授权。

授权只根据用户原话和画布对象生成，看不到即将提交的方案。
执行时按 grants、exclude、values 核对字段；明确否定的删除另有独立否决。
"""

from __future__ import annotations

import asyncio
import json
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from apps.core.logger import operation_analysis_logger as logger
from apps.operation_analysis.services.dashboard_editor_catalog import field_classes as dashboard_field_classes
from apps.operation_analysis.services.dashboard_proposal_service import user_utterance
from apps.operation_analysis.services.screen_editor_catalog import field_classes as screen_field_classes

_KEEP_RE = re.compile(r"(?:不要删除|别删除|不要删|别删|勿删|不许删|不能删|不要动|别动|保留)")
_KEEP_PRONOUN_RE = re.compile(r"它们|这些|那些|上述|二者|两者")
_OBJECT_SPLIT_RE = re.compile(r"[和与、及]|以及")
_PROPERTY_REMOVE_RE = re.compile(r"(?:去掉|删除|删掉|移除|去除).{0,16}(?:边框|图例|背景|颜色|标题|图例开关)")
_CLAUSE_SPLIT_RE = re.compile(r"[，,；;。\n]")
_JSON_RE = re.compile(r"\{.*\}", re.S)
_VALUE_FIELD_HINTS = frozenset({"h", "w", "x", "y", "name", "title", "limit", "model", "color"})
_LAYOUT_VALUE_FIELDS = frozenset({"h", "w", "x", "y", "name", "title", "color", "chartType", "dataSource"})


def field_classes(surface: str) -> dict[str, frozenset[str]]:
    return screen_field_classes() if surface == "screen" else dashboard_field_classes()


def binding_fields(surface: str) -> frozenset[str]:
    return field_classes(surface)["binding"]


def _ident(item: dict) -> str:
    value = item.get("i") or item.get("id")
    return value if isinstance(value, str) else ""


def _name(item: dict) -> str:
    value = item.get("name") or item.get("title")
    return value.strip() if isinstance(value, str) else ""


def canvas_objects(canvas: dict | None, surface: str) -> list[dict]:
    if not isinstance(canvas, dict):
        return []
    key = "items" if surface == "screen" else "widgets"
    rows = []
    for item in list(canvas.get(key) or []) + list(canvas.get("groups") or []):
        if isinstance(item, dict) and _ident(item):
            rows.append(item)
    return rows


def _index(canvas: dict | None, surface: str) -> dict[str, dict]:
    stored = {}
    for item in canvas_objects(canvas, surface):
        stored[_ident(item)] = item
        name = _name(item)
        if name and name not in stored:
            stored[name] = item
    return stored


def resolve_target(token: str, canvas: dict | None, surface: str) -> str | None:
    text = str(token or "").strip()
    if not text:
        return None
    matches = []
    for item in canvas_objects(canvas, surface):
        ident = _ident(item)
        name = _name(item)
        if text == ident or text.casefold() == ident.casefold():
            matches.append(ident)
        elif name and (text == name or text.casefold() == name.casefold()):
            matches.append(ident)
    unique = list(dict.fromkeys(matches))
    return unique[0] if len(unique) == 1 else None


def _mentioned_ids(text: str, canvas: dict | None, surface: str) -> set[str]:
    found = set()
    for item in canvas_objects(canvas, surface):
        ident = _ident(item)
        name = _name(item)
        if ident and ident in text:
            resolved = resolve_target(ident, canvas, surface)
            if resolved:
                found.add(resolved)
        if name and name in text:
            resolved = resolve_target(name, canvas, surface)
            if resolved:
                found.add(resolved)
    return found


def independent_keep_ids(utterance: str, canvas: dict | None, surface: str) -> set[str]:
    """用户明确要求保留或不要删除的对象。授权漏写 exclude 时仍然生效。"""
    text = user_utterance(utterance)
    kept = set()
    mentioned = _mentioned_ids(text, canvas, surface)
    for clause in _CLAUSE_SPLIT_RE.split(text):
        match = _KEEP_RE.search(clause)
        if not match:
            continue
        tail = clause[match.end() :].strip("的了吧啊呀 「」\"“'")
        tokens = [item.strip("的了吧啊呀 ") for item in _OBJECT_SPLIT_RE.split(tail) if item.strip("的了吧啊呀 ")]
        ambiguous = False
        for token in tokens:
            if not token or _KEEP_PRONOUN_RE.fullmatch(token):
                continue
            resolved = resolve_target(token, canvas, surface)
            if resolved:
                kept.add(resolved)
                continue
            hits = [item for item in canvas_objects(canvas, surface) if _name(item) and _name(item) in token]
            unique = {resolve_target(_name(item), canvas, surface) for item in hits}
            unique.discard(None)
            if len(unique) == 1:
                kept.update(unique)
            elif unique:
                kept.update(unique)
                ambiguous = True
        if _KEEP_PRONOUN_RE.search(tail) and mentioned:
            kept.update(mentioned)
        elif ambiguous:
            kept.update(mentioned)
    return kept


def property_only_removal(utterance: str) -> bool:
    text = user_utterance(utterance)
    if not _PROPERTY_REMOVE_RE.search(text):
        return False
    for clause in _CLAUSE_SPLIT_RE.split(text):
        if re.search(r"(?:删除|删掉|移除)\s*(?:这个|那个|该)?(?:组件|图表|图)", clause) and not _PROPERTY_REMOVE_RE.search(clause):
            return False
    return True


def normalize_grant(raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        return None
    grants = []
    for item in raw.get("grants") or []:
        if not isinstance(item, dict):
            continue
        target = item.get("target")
        if not isinstance(target, str) or not target.strip():
            continue
        fields = [field for field in item.get("fields") or [] if isinstance(field, str) and field]
        grants.append(
            {
                "target": target.strip(),
                "fields": fields,
                "create": item.get("create") is True,
                "delete": item.get("delete") is True or "removed" in fields or "delete" in fields,
            }
        )
    exclude = [item.strip() for item in raw.get("exclude") or [] if isinstance(item, str) and item.strip()]
    keep = [item.strip() for item in raw.get("keep") or [] if isinstance(item, str) and item.strip()]
    values = _normalize_values(raw.get("values") if isinstance(raw.get("values"), dict) else {})
    requirements = []
    for item in raw.get("requirements") or []:
        if isinstance(item, dict) and str(item.get("text") or "").strip():
            requirements.append({"id": str(item.get("id") or f"r{len(requirements) + 1}"), "text": str(item["text"]).strip()})
        elif isinstance(item, str) and item.strip():
            requirements.append({"id": f"r{len(requirements) + 1}", "text": item.strip()})
    if not grants and not exclude and not keep and not requirements:
        return None
    return {"grants": grants, "exclude": exclude, "keep": keep, "values": values, "requirements": requirements}


def _normalize_values(raw: dict) -> dict:
    if not raw:
        return {}
    nested = all(isinstance(value, dict) for value in raw.values())
    flat = any(key in _VALUE_FIELD_HINTS or not isinstance(value, dict) for key, value in raw.items())
    if nested and not flat:
        return raw
    if flat and "*" not in raw:
        return {"*": raw}
    return raw


def _grant_for(grant: dict, ident: str, canvas: dict | None, surface: str, *, existing: bool = False) -> dict | None:
    matched = []
    for item in grant.get("grants") or []:
        target = item["target"]
        if target == ident:
            matched.append(item)
            continue
        if target == "*":
            if existing and item.get("create") is True:
                allowed = [field for field in item["fields"] if field != "*" and field not in binding_fields(surface)]
                if allowed or item.get("delete"):
                    matched.append({**item, "fields": allowed, "create": False})
                continue
            matched.append(item)
            continue
        resolved = resolve_target(target, canvas, surface)
        if resolved == ident:
            matched.append(item)
    if not matched:
        return None
    fields: list[str] = []
    create = False
    delete = False
    for item in matched:
        fields.extend(item["fields"])
        create = create or item["create"]
        delete = delete or item["delete"]
    return {"fields": list(dict.fromkeys(fields)), "create": create, "delete": delete}


def _resolved_ids(tokens, canvas: dict | None, surface: str, ident: str) -> set[str]:
    found = set()
    for token in tokens or []:
        resolved = resolve_target(token, canvas, surface) or (token if token == ident else None)
        if resolved:
            found.add(resolved)
        elif token == ident:
            found.add(ident)
    return found


def _excluded(grant: dict, ident: str, canvas: dict | None, surface: str) -> bool:
    return ident in _resolved_ids(grant.get("exclude") or [], canvas, surface, ident)


def _kept(grant: dict, ident: str, canvas: dict | None, surface: str, utterance: str) -> bool:
    blocked = set(independent_keep_ids(utterance, canvas, surface))
    blocked.update(_resolved_ids(grant.get("keep") or [], canvas, surface, ident))
    return ident in blocked


def _allows(entry: dict | None, field: str) -> bool:
    if not entry:
        return False
    fields = entry["fields"]
    short = field.split(".")[-1]
    if "*" in fields or field in fields or short in fields:
        return True
    if field == "dataSourceParams" or field.endswith("dataSourceParams"):
        return any(item == "dataSourceParams" or item.startswith("dataSourceParams.") for item in fields)
    return False


def _param_name(item) -> str:
    return item.get("name") if isinstance(item, dict) and isinstance(item.get("name"), str) else ""


def _allowed_param_names(entry: dict | None, values: dict) -> set[str] | None:
    names = set()
    if entry:
        for field in entry["fields"]:
            if field.startswith("dataSourceParams.") and field != "dataSourceParams":
                names.add(field.split(".", 1)[1])
    for key in values:
        if key.startswith("dataSourceParams."):
            names.add(key.split(".", 1)[1])
        elif key not in _LAYOUT_VALUE_FIELDS:
            names.add(key)
    if names:
        return names
    if entry and ("*" in entry["fields"] or "dataSourceParams" in entry["fields"]):
        return None
    return None


def _source_id(config: dict | None, stored: dict | None = None):
    if isinstance(config, dict) and config.get("dataSource") not in (None, ""):
        return config.get("dataSource")
    if isinstance(stored, dict):
        nested = stored.get("valueConfig") if isinstance(stored.get("valueConfig"), dict) else {}
        value = nested.get("dataSource", stored.get("dataSource"))
        if value not in (None, ""):
            return value
    return None


def _merge_params(submitted, stored, entry: dict | None, values: dict, *, source_changed: bool = False) -> list:
    incoming = [dict(item) for item in submitted or [] if isinstance(item, dict)]
    if source_changed:
        kept = []
        for item in incoming:
            name = _param_name(item)
            if not name:
                continue
            kept.append(item)
        return kept
    baseline = [dict(item) for item in stored or [] if isinstance(item, dict)]
    allowed = _allowed_param_names(entry, values)
    by_name = {_param_name(item): dict(item) for item in baseline if _param_name(item)}
    order = [_param_name(item) for item in baseline if _param_name(item)]
    for item in incoming:
        name = _param_name(item)
        if not name:
            continue
        if allowed is not None and name not in allowed:
            continue
        expected = values.get(name, values.get(f"dataSourceParams.{name}"))
        before = by_name.get(name, {}).get("value")
        after = item.get("value") if "value" in item else before
        if expected is not None and not _value_ok(expected, before, after):
            continue
        current = by_name.get(name, {"name": name})
        current.update(item)
        by_name[name] = current
        if name not in order:
            order.append(name)
    return [by_name[name] for name in order if name in by_name]


def _current_value(stored: dict, field: str):
    if field in stored:
        return stored[field]
    config = stored.get("valueConfig") if isinstance(stored.get("valueConfig"), dict) else {}
    if field in config:
        return config[field]
    if field.startswith("valueConfig."):
        return config.get(field.split(".", 1)[1])
    return stored.get(field)


def _as_number(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return float(value) if "." in value else int(value)
        except ValueError:
            return None
    return None


def _value_ok(expected, before, after) -> bool:
    if isinstance(expected, dict) and expected.get("compare") in {"gt", "lt"}:
        left = _as_number(before)
        right = _as_number(after)
        if left is None or right is None:
            return False
        return right > left if expected["compare"] == "gt" else right < left
    return after == expected


def _item_values(grant: dict, ident: str) -> dict:
    values = grant.get("values") if isinstance(grant.get("values"), dict) else {}
    found = values.get(ident)
    if isinstance(found, dict):
        return found
    fallback = values.get("*")
    return fallback if isinstance(fallback, dict) else {}


def _strip_config(config: dict, stored: dict, entry: dict | None, values: dict, surface: str) -> dict:
    kept = {}
    stored_config = stored.get("valueConfig") if isinstance(stored.get("valueConfig"), dict) else {}
    stored_source = _source_id(stored_config, stored)
    incoming_source = _source_id(config, None)
    source_changed = incoming_source is not None and stored_source is not None and incoming_source != stored_source
    source_allowed = _allows(entry, "dataSource") or _allows(entry, "valueConfig.dataSource")
    for key, value in config.items():
        field = key
        before = stored_config.get(key, stored.get(key))
        if before == value:
            kept[key] = value
            continue
        if key != "dataSourceParams" and not _allows(entry, field) and not _allows(entry, f"valueConfig.{field}"):
            continue
        if key == "dataSourceParams":
            if source_changed and source_allowed:
                kept[key] = _merge_params(value, [], entry, values, source_changed=True)
                continue
            if not _allows(entry, field) and not _allows(entry, f"valueConfig.{field}"):
                continue
            kept[key] = _merge_params(
                value,
                stored_config.get("dataSourceParams") or stored.get("dataSourceParams"),
                entry,
                values,
            )
            continue
        expected = values.get(field, values.get(f"valueConfig.{field}"))
        if expected is not None and not _value_ok(expected, before, value):
            continue
        kept[key] = value
    if source_changed and source_allowed:
        incoming_params = config.get("dataSourceParams") if "dataSourceParams" in config else []
        kept["dataSourceParams"] = _merge_params(incoming_params, [], entry, values, source_changed=True)
    return kept


def _grant_removed_item(item, ident, grant, canvas, surface, utterance, next_items, stripped) -> None:
    target = ident or resolve_target(_name(item), canvas, surface)
    entry = _grant_for(grant, target or "", canvas, surface, existing=True) if target else None
    blocked = (
        not target
        or _excluded(grant, target, canvas, surface)
        or _kept(grant, target, canvas, surface, utterance)
        or property_only_removal(utterance)
        or not entry
        or not entry["delete"]
    )
    if blocked:
        stripped.append({"i": target or ident, "field": "removed"})
        return
    next_items.append(item)


def _grant_for_created(grant: dict, canvas: dict | None, surface: str) -> dict | None:
    matched = [item for item in grant.get("grants") or [] if item.get("create") is True and resolve_target(item["target"], canvas, surface) is None]
    if not matched:
        return None
    fields: list[str] = []
    for item in matched:
        fields.extend(item["fields"])
    return {"fields": list(dict.fromkeys(fields)), "create": True, "delete": False}


def _grant_created_item(item, ident, grant, canvas, surface, next_items, stripped) -> None:
    entry = (
        _grant_for(grant, ident or "*", canvas, surface, existing=False)
        or _grant_for(grant, "*", canvas, surface, existing=False)
        or _grant_for_created(grant, canvas, surface)
    )
    if not entry or not (entry["create"] or "*" in entry["fields"]):
        stripped.append({"i": ident, "field": "created"})
        return
    values = _item_values(grant, ident or "*")
    created = dict(item)
    if values.get("h") is not None and created.get("h") is not None and not _value_ok(values["h"], None, created.get("h")):
        created.pop("h", None)
        stripped.append({"i": ident, "field": "h"})
    next_items.append(created)


def _grant_existing_item(item, ident, current, grant, canvas, surface, stripped) -> dict | None:
    entry = _grant_for(grant, ident, canvas, surface, existing=True)
    values = _item_values(grant, ident)
    written = {"i": ident} if surface != "screen" else {"id": ident}
    if surface == "screen" and item.get("kind"):
        written["kind"] = item["kind"]
    changed = False
    for field, value in item.items():
        if field in {"i", "id", "kind"}:
            continue
        if field == "valueConfig" and isinstance(value, dict):
            config = _strip_config(value, current, entry, values, surface)
            stored_config = current.get("valueConfig") if isinstance(current.get("valueConfig"), dict) else {}
            delta = {key: inner for key, inner in config.items() if stored_config.get(key) != inner and current.get(key) != inner}
            if delta:
                written["valueConfig"] = delta
                changed = True
            elif value:
                stripped.append({"i": ident, "field": "valueConfig"})
            continue
        before = _current_value(current, field)
        if before == value:
            continue
        if not _allows(entry, field):
            stripped.append({"i": ident, "field": field})
            continue
        expected = values.get(field)
        if expected is not None and not _value_ok(expected, before, value):
            stripped.append({"i": ident, "field": field})
            continue
        written[field] = value
        changed = True
    return written if changed else None


def _grant_groups(groups_in, grant, canvas, surface, utterance, stripped) -> list:
    groups = []
    for item in groups_in:
        if not isinstance(item, dict):
            continue
        ident = _ident(item)
        if item.get("removed") is True:
            entry = _grant_for(grant, ident, canvas, surface, existing=True)
            if (
                not ident
                or _excluded(grant, ident, canvas, surface)
                or _kept(grant, ident, canvas, surface, utterance)
                or not entry
                or not entry["delete"]
            ):
                stripped.append({"i": ident, "field": "removed"})
                continue
        groups.append(item)
    return groups


def _canvas_grant_allows_top(grant, top, canvas, surface) -> bool:
    for item in grant.get("grants") or []:
        if item.get("target") not in {"*", top}:
            continue
        entry = _grant_for(grant, item["target"], canvas, surface, existing=True)
        if _allows(entry, top):
            return True
    return False


def _grant_top_fields(result, proposal, grant, canvas, surface, stripped) -> None:
    for top in ("filters", "filterValues", "refreshInterval", "otherConfig", "viewport", "decorations", "name", "description"):
        if top not in proposal:
            continue
        if not _canvas_grant_allows_top(grant, top, canvas, surface):
            if canvas and canvas.get(top) != proposal.get(top):
                result.pop(top, None)
                stripped.append({"field": top})


def apply_write_grant(
    proposal: dict,
    grant: dict,
    *,
    surface: str,
    canvas: dict | None,
    utterance: str,
) -> dict:
    """按授权剔除未授权变化。exclude 禁止改属性，keep 只禁止删除。"""
    grant = normalize_grant(grant) or {"grants": [], "exclude": [], "keep": [], "values": {}, "requirements": []}
    key = "items" if surface == "screen" else "layout"
    stored_items = {_ident(item): item for item in canvas_objects(canvas, surface)}
    next_items = []
    stripped = []
    for item in proposal.get(key) or []:
        if not isinstance(item, dict):
            continue
        ident = _ident(item)
        current = stored_items.get(ident)
        if current is None and ident:
            current = stored_items.get(resolve_target(ident, canvas, surface) or "")
        if item.get("removed") is True:
            _grant_removed_item(item, ident, grant, canvas, surface, utterance, next_items, stripped)
            continue
        if current is None:
            _grant_created_item(item, ident, grant, canvas, surface, next_items, stripped)
            continue
        if _excluded(grant, ident, canvas, surface):
            stripped.append({"i": ident, "field": "exclude"})
            continue
        written = _grant_existing_item(item, ident, current, grant, canvas, surface, stripped)
        if written is not None:
            next_items.append(written)
    result = dict(proposal)
    result.pop("grants", None)
    result.pop("exclude", None)
    result.pop("values", None)
    result.pop("requirements", None)
    result.pop("grant", None)
    result[key] = next_items
    if surface != "screen" and isinstance(proposal.get("groups"), list):
        result["groups"] = _grant_groups(proposal["groups"], grant, canvas, surface, utterance, stripped)
    _grant_top_fields(result, proposal, grant, canvas, surface, stripped)
    result["_stripped"] = stripped
    return result


def bind_grant_targets(grant: dict, canvas: dict | None, surface: str, utterance: str = "") -> dict:
    """把授权里的组件名收成画布编号，页面只按编号核对。"""
    bound = []
    for item in grant.get("grants") or []:
        target = item["target"]
        if target != "*":
            target = resolve_target(target, canvas, surface) or target
        bound.append({**item, "target": target})
    exclude = [resolve_target(token, canvas, surface) or token for token in grant.get("exclude") or []]
    keep = [resolve_target(token, canvas, surface) or token for token in grant.get("keep") or []]
    for ident in independent_keep_ids(utterance, canvas, surface):
        if ident not in keep:
            keep.append(ident)
    values = {}
    for key, value in (grant.get("values") or {}).items():
        values[resolve_target(str(key), canvas, surface) or key] = value
    return {**grant, "grants": bound, "exclude": exclude, "keep": keep, "values": values}


def grant_has_writes(proposal: dict, surface: str) -> bool:
    key = "items" if surface == "screen" else "layout"
    if any(isinstance(item, dict) for item in proposal.get(key) or []):
        return True
    if surface != "screen" and any(isinstance(item, dict) for item in proposal.get("groups") or []):
        return True
    return any(
        field in proposal for field in ("filters", "filterValues", "refreshInterval", "otherConfig", "viewport", "decorations", "name", "description")
    )


def canvas_brief(canvas: dict | None, surface: str) -> list[dict]:
    selected = ""
    if isinstance(canvas, dict):
        selected = str(canvas.get("selectedId") or canvas.get("selectedItemId") or "")
    rows = []
    for item in canvas_objects(canvas, surface):
        rows.append({"id": _ident(item), "name": _name(item), "selected": _ident(item) == selected})
    return rows


def grant_prompt(utterance: str, canvas: dict | None, surface: str, pending: list | None = None) -> str:
    classes = field_classes(surface)
    return (
        "根据用户原话和当前画布对象，给出本轮允许的操作授权。不要假设即将提交的方案，也不要读取方案。\n"
        "只输出 JSON，字段为 grants、exclude、keep、values、requirements。\n"
        'grants 每项含 target（组件编号）、fields（允许改的字段，全部可写时用 ["*"]）、'
        '新建时 create 为 true，删除时 delete 为 true。新建组件时 target 写 "*"。\n'
        'exclude 是不能改任何属性的对象编号。keep 是不能删除但仍可改已授权属性的对象编号。values 按对象编号书写，例如 {"cpu": {"h": 20}} 或 {"cpu": {"h": {"compare": "gt"}}}。\n'
        "requirements 列出用户要完成的业务需求。\n"
        "用户没指定图表或布局时，开放搭建或整理可以授权相应展示字段，不要因为没说字段名就收成空授权。\n"
        "绑定类字段只有用户要求改数据、筛选或口径时才授权。\n"
        f"展示类字段：{sorted(classes['presentation'])}\n"
        f"绑定类字段：{sorted(classes['binding'])}\n"
        f"画布对象：{json.dumps(canvas_brief(canvas, surface), ensure_ascii=False)}\n"
        f"待补字段：{json.dumps(pending or [], ensure_ascii=False)}\n"
        f"用户原话：\n{user_utterance(utterance)}"
    )


def _parse_grant_text(raw: str) -> dict | None:
    text = str(raw or "").strip()
    match = _JSON_RE.search(text)
    if not match:
        return None
    try:
        payload = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return normalize_grant(payload)


def _invoke_grant(request, prompt: str) -> str:
    from apps.opspilot.metis.llm.common.llm_client_factory import LLMClientFactory

    messages = [{"role": "user", "content": prompt}]

    def _call():
        return LLMClientFactory.invoke_isolated(request, messages)

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _call()
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_call).result()


def obtain_write_grant(
    utterance: str,
    canvas: dict | None,
    *,
    surface: str,
    config: dict | None = None,
    pending: list | None = None,
    prior: dict | None = None,
) -> dict | None:
    configurable = config.get("configurable") if isinstance(config, dict) else {}
    injected = normalize_grant((configurable or {}).get("analysis_write_grant"))
    if injected:
        return injected
    token = (configurable or {}).get("_analysis_request_token")
    cached_slot = (configurable or {}).get("_analysis_write_grant_cache")
    if isinstance(cached_slot, dict) and token and cached_slot.get("token") == token:
        cached = normalize_grant(cached_slot.get("grant"))
        if cached:
            return cached
    if isinstance(prior, dict) and token and prior.get("requestToken") == token:
        cached = normalize_grant(prior.get("grant"))
        if cached:
            return cached
    request = (configurable or {}).get("graph_request")
    if request is None or not getattr(request, "model", None):
        return None
    try:
        raw = _invoke_grant(request, grant_prompt(utterance, canvas, surface, pending))
    except Exception as exc:
        logger.error(
            "event=analysis_write_grant_failed failed_stage=grant error_type=%s",
            type(exc).__name__,
            exc_info=(RuntimeError, RuntimeError("analysis write grant failed"), exc.__traceback__),
        )
        return None
    grant = _parse_grant_text(raw if isinstance(raw, str) else "")
    if grant and token and isinstance(configurable, dict):
        configurable["_analysis_write_grant_cache"] = {"token": token, "grant": grant}
    return grant
