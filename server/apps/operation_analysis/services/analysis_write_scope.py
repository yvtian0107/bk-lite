"""用页面上已经支持的操作清单，核对这一轮画布增量。

点名的组件和字段才能改。新建组件不能连带改已有组件。
对不上唯一目标，或这句话没有落到清单里的操作时，先追问。
"""

import re

from apps.operation_analysis.services.dashboard_proposal_service import user_utterance

_REMOVE = re.compile(r"删除|删掉|移除|去掉|解散")
_NEGATIVE = re.compile(r"不要|不能|不用|勿|别(?=改|删|动)|禁止|无需|不许|不改|不删")
_CREATE = re.compile(r"新增|添加|增加|新建|创建|搭建|搭一|做一|加一|加个|再加|生成")
_RENAME = re.compile(r"(?:标题|名字|名称)\s*(?:(?:修改|设置|调整|换|改|设|写)(?:成|为|到)?|为|叫|：|:|$)\s*(.*)$")
_SIZE = re.compile(r"([高宽])度?\s*(?:修改|设置|调整|换|改|调|设|用)?(?:成|为|到|：|:)?\s*(\d+)(?![\d.])")
_UNQUALIFIED_SIZE = re.compile(r"(?:调整|调|改)(?:成|到|为)\s*(\d+)\s*(?:个单位|像素|px)")
_PAGE = re.compile(r"(?:大屏|画布|仪表盘)的?$")
_IMPLICIT = re.compile(r"(?:请|帮我|麻烦|同时|并且|再|也|只|把|将|这个|那个|它|当前|该|图表|组件|的|修改|调整|改成|换成|改为|设为|改|放|到|移|换一下|一点|\s)*")
_REMOVE_FILLER = re.compile(r"""(?:请|帮我|同时|把|将|这个|这几个|图表|组件|分组|和|与|及|、|[\s“”「」"'《》])*""")
_GROUP_MOVE = re.compile(r"放进|放到|移入|移到|拖到|拖进|加入")
_TABLE_CHART = re.compile(r"(?:改成|换成|改为|设为|设成)\s*表格")
_MISSING = object()
_NEW = "*"
_COLOR_KEYS = ("titleColor", "thresholdColors", "chartThemeMode", "color")
_UNIT_KEYS = ("unit", "unitId", "conversionFactor")
_SCROLL_KEYS = ("autoScroll", "scrollSeconds")
_POSITION_KEYS = ("x", "y")
_SIDE_RE = re.compile(r"右边|左侧|左边|右侧|上面|下面|顶部|底部")
_EXPLICIT_X_RE = re.compile(r"(?:横坐标|(?<![A-Za-z0-9])x(?![A-Za-z0-9]))\s*(?:为|是|改成|设为|设成|:|：|=)?\s*(\d+)", re.I)
_EXPLICIT_Y_RE = re.compile(r"(?:纵坐标|(?<![A-Za-z0-9])y(?![A-Za-z0-9]))\s*(?:为|是|改成|设为|设成|:|：|=)?\s*(\d+)", re.I)
_GROW_RE = re.compile(r"再大一点|大一点|放大一点|放大|调大|更大|加大")
_REDESIGN_RE = re.compile(r"重新设计|改版|换一种风格|更适合.{0,12}汇报")
_PRESENTATION_FIELDS = frozenset({"x", "y", "w", "h", "zIndex", "chartType", "kind", "titleColor", "color", "chartThemeMode", "thresholdColors"})
_BINDING_KEYS = frozenset(
    {"selectedFields", "dimensionField", "valueField", "valueFields", "seriesField", "dataSourceParams", "sources", "dataSource"}
)
_CHARTS = (
    ("柱状图", "bar"),
    ("柱形图", "bar"),
    ("折线图", "line"),
    ("饼图", "pie"),
    ("环形图", "pie"),
    ("指标卡", "single"),
)
_VETOES = (
    ("数据源", ("dataSource",)),
    ("图例", ("showLegend",)),
    ("筛选", ("filterBindings", "filters", "filterValues")),
    ("标题颜色", ("titleColor",)),
    ("标题", ("name", "title")),
    ("高度", ("h",)),
    ("宽度", ("w",)),
    ("颜色", _COLOR_KEYS),
    ("背景", ("decorations", "viewport")),
)


def _refused(field: str, reason: str = "write_scope") -> dict:
    return {"ok": False, "reason": reason, "pending": [{"fields": [field]}]}


def _id(item: dict) -> str:
    ident = item.get("i") or item.get("id")
    return ident if isinstance(ident, str) else ""


def _creating(text: str) -> bool:
    def blank(match: re.Match) -> str:
        return match.group(0)[: match.start(1) - match.start()]

    return bool(_CREATE.search(_RENAME.sub(blank, text)))


def _alias_key(alias: str) -> str:
    return alias.casefold() if alias.isascii() else alias


def _targets(subject: str, stored: dict[str, dict], deleting: bool) -> set[str] | None:
    """只匹配动作的主语。ASCII 编号和名称忽略大小写，防止新标题提到另一组件。"""
    grouped: dict[str, set[str]] = {}
    samples: dict[str, str] = {}
    for ident, item in stored.items():
        for alias in (ident, item.get("name")):
            if not isinstance(alias, str) or not alias:
                continue
            key = _alias_key(alias)
            grouped.setdefault(key, set()).add(ident)
            samples.setdefault(key, alias)
    found: set[str] = set()
    remaining = subject
    for key in sorted(grouped, key=len, reverse=True):
        sample = samples[key]
        flags = 0
        pattern = re.escape(sample)
        if sample.isascii():
            pattern = rf"(?<![\w-]){pattern}(?![\w-])"
            flags = re.IGNORECASE | re.ASCII
        remaining, count = re.subn(pattern, " ", remaining, flags=flags)
        if not count:
            continue
        idents = grouped[key]
        if len(idents) != 1:
            return None
        found.update(idents)
    if deleting and not _REMOVE_FILLER.fullmatch(remaining):
        return set()
    return found


def _slot(edits: dict, target: str) -> dict:
    slot = edits.setdefault(target, {})
    slot.setdefault("__config", {})
    slot.setdefault("__allow", set())
    slot.setdefault("__any", set())
    return slot


def _remember(edits: dict, targets: set[str], root: dict, config: dict, allow: set, any_of: set) -> None:
    for target in targets:
        slot = _slot(edits, target)
        slot.update(root)
        slot["__config"].update(config)
        slot["__allow"].update(allow)
        slot["__any"].update(any_of)


class _Grant:
    def __init__(self):
        self.edits: dict[str, dict] = {}
        self.top: dict = {}
        self.top_any: set[str] = set()
        self.veto: set[str] = set()
        self.create = False
        self.unclear = False
        self.redesign = False
        self.legend = False


class _CatalogHit:
    def __init__(self):
        self.root: dict = {}
        self.config: dict = {}
        self.allow: set[str] = set()
        self.any_of: set[str] = set()
        self.top: dict = {}
        self.top_any: set[str] = set()
        self.subject = None
        self.cut = None
        self.matched = False
        self.legend = False

    def permit(self, allow_keys, any_keys=None) -> None:
        self.allow.update(allow_keys)
        self.any_of.update(allow_keys if any_keys is None else any_keys)
        self.matched = True

    def note(self, clause: str, phrase: str) -> None:
        index = clause.find(phrase)
        if index >= 0 and (self.cut is None or index < self.cut):
            self.cut = index


def _catalog_bindings(clause: str, hit: _CatalogHit) -> None:
    if "标题颜色" in clause or "标题色" in clause:
        hit.config["titleColor"] = None
        hit.matched = True
        hit.note(clause, "标题颜色" if "标题颜色" in clause else "标题色")
    elif "颜色" in clause or "主题" in clause:
        hit.permit(_COLOR_KEYS)
        hit.note(clause, "颜色" if "颜色" in clause else "主题")
    if "图例" in clause:
        hit.legend = True
        hit.matched = True
        hit.note(clause, "图例")
    if "筛选" in clause or "过滤" in clause or "时间范围" in clause:
        hit.root["filterBindings"] = None
        hit.matched = True
        hit.note(clause, next(phrase for phrase in ("筛选", "过滤", "时间范围") if phrase in clause))
    if "数据源" in clause:
        hit.config["dataSource"] = None
        hit.allow.add("dataSource")
        hit.matched = True
        hit.note(clause, "数据源")
    if "字段" in clause or "维度" in clause or ("指标" in clause and "指标卡" not in clause):
        hit.permit({"selectedFields", "dimensionField", "valueField", "valueFields", "seriesField"})
        hit.note(clause, next(phrase for phrase in ("字段", "维度", "指标") if phrase in clause))


def _catalog_chart(clause: str, hit: _CatalogHit) -> None:
    for phrase, chart in _CHARTS:
        if phrase in clause:
            hit.root["chartType"] = chart
            hit.matched = True
            hit.note(clause, phrase)
            break
    if _TABLE_CHART.search(clause):
        hit.root["chartType"] = "table"
        hit.matched = True
        hit.note(clause, "表格")
    elif "图表类型" in clause and "chartType" not in hit.root:
        hit.root["chartType"] = None
        hit.matched = True
        hit.note(clause, "图表类型")
    if "表格配置" in clause or "表头" in clause:
        hit.config["tableConfig"] = None
        hit.matched = True
        hit.note(clause, "表格配置" if "表格配置" in clause else "表头")


_DISPLAY_NOTES = (
    "小数",
    "单位",
    "换算",
    "阈值",
    "参考线",
    "右轴",
    "叠加",
    "滚动",
    "位置",
    "坐标",
    "描述",
    "图标",
    "堆叠",
    "排序",
    "条数",
    "只看前",
    "量程",
)


def _catalog_display(clause: str, hit: _CatalogHit) -> None:
    if "小数" in clause:
        hit.config["decimalPlaces"] = None
        hit.matched = True
    if "单位" in clause or "换算" in clause:
        hit.permit(_UNIT_KEYS)
    if "阈值" in clause or "参考线" in clause:
        hit.permit({"thresholdColors", "referenceLines"})
    if "右轴" in clause or "叠加" in clause:
        hit.permit(
            {"overlayFields", "overlayRightAxis", "overlayUnit", "overlayUnitId", "overlayConversionFactor", "overlayDecimalPlaces"},
            {"overlayFields", "overlayRightAxis"},
        )
    if "滚动" in clause:
        hit.permit(_SCROLL_KEYS)
    side = _SIDE_RE.search(clause)
    if "位置" in clause or "坐标" in clause or side:
        hit.permit(_POSITION_KEYS)
        hit.note(clause, "位置" if "位置" in clause else "坐标" if "坐标" in clause else side.group(0))
    for match in _EXPLICIT_X_RE.finditer(clause):
        hit.root["x"] = int(match.group(1))
        hit.matched = True
        hit.note(clause, "横坐标" if "横坐标" in clause else match.group(0))
    for match in _EXPLICIT_Y_RE.finditer(clause):
        hit.root["y"] = int(match.group(1))
        hit.matched = True
        hit.note(clause, "纵坐标" if "纵坐标" in clause else match.group(0))
    if "描述" in clause:
        hit.root["description"] = None
        hit.matched = True
    if "图标" in clause:
        hit.permit({"singleStyle", "iconKey"})
    for phrase, field in (("堆叠", "stackBars"), ("排序", "sortByValue")):
        if phrase in clause:
            hit.config[field] = None
            hit.matched = True
    if "条数" in clause or "只看前" in clause:
        hit.permit({"displayLimit", "dataSourceParams"})
    if "量程" in clause:
        hit.permit({"gaugeMin", "gaugeMax"})
    for phrase in _DISPLAY_NOTES:
        if phrase in clause:
            hit.note(clause, phrase)


def _catalog_page(clause: str, hit: _CatalogHit) -> None:
    if "刷新" in clause:
        hit.top["refreshInterval"] = None
        hit.matched = True
        hit.note(clause, "刷新")
    if "背景" in clause:
        hit.top["viewport"] = {"background": None}
        hit.matched = True
        hit.note(clause, "背景")
    for phrase in ("视口", "分辨率", "装饰"):
        if phrase in clause:
            hit.top_any.update({"decorations", "viewport"})
            hit.matched = True
            hit.note(clause, phrase)
    move = _GROUP_MOVE.search(clause)
    if "分组" in clause and move:
        hit.root["groupId"] = None
        hit.subject = clause[: move.start()]
        hit.matched = True


def _catalog(clause: str) -> dict | None:
    """从一句原话里取出页面操作。认不出就返回 None，交给调用方决定追问。"""
    hit = _CatalogHit()
    _catalog_bindings(clause, hit)
    _catalog_chart(clause, hit)
    _catalog_display(clause, hit)
    _catalog_page(clause, hit)
    if not hit.matched:
        return None
    return {
        "root": hit.root,
        "config": hit.config,
        "allow": hit.allow,
        "any_of": hit.any_of,
        "top": hit.top,
        "top_any": hit.top_any,
        "subject": hit.subject,
        "cut": hit.cut,
        "legend": hit.legend,
    }


def _focus(canvas: dict | None, stored: dict[str, dict]) -> set[str]:
    if not isinstance(canvas, dict):
        return set()
    selected = canvas.get("selectedId") or canvas.get("selectedItemId")
    if isinstance(selected, str) and selected in stored:
        return {selected}
    focus = canvas.get("focusIds")
    if isinstance(focus, list):
        found = {item for item in focus if isinstance(item, str) and item in stored}
        if len(found) == 1:
            return found
    return set()


def _bind(
    grant: _Grant,
    stored: dict[str, dict],
    *,
    root: dict,
    config: dict,
    allow: set,
    any_of: set,
    subject: str,
    creating: bool,
    previous: set[str],
    canvas: dict | None,
) -> set[str] | None:
    if _PAGE.search(subject.strip()):
        return previous
    targets = _targets(subject, stored, False)
    if targets is None:
        grant.unclear = True
        return None
    if not targets and _IMPLICIT.fullmatch(subject):
        focused = _focus(canvas, stored)
        if focused and not creating:
            targets = focused
        else:
            targets = {_NEW} if creating and not previous else previous or focused or (set(stored) if len(stored) == 1 else set())
    elif not targets and creating:
        targets = {_NEW}
    if not targets:
        grant.unclear = True
        return None
    _remember(grant.edits, targets, root, config, allow, any_of)
    return targets


def _remember_grow(grant: _Grant, targets: set[str] | None) -> None:
    for target in targets or set():
        _slot(grant.edits, target)["__grow"] = True


def _redesign_grant(text: str) -> _Grant:
    grant = _Grant()
    grant.redesign = True
    for raw in re.split(r"[，,；;。\n]", text):
        parts = _NEGATIVE.split(raw, maxsplit=1)
        if len(parts) > 1:
            for phrase, fields in _VETOES:
                if phrase in parts[1]:
                    grant.veto.update(fields)
    return grant


def _bind_grow(grant, stored, clause, previous, canvas):
    subject = _GROW_RE.sub(" ", clause)
    bound = _bind(
        grant,
        stored,
        root={},
        config={},
        allow={"h", "w"},
        any_of={"h", "w"},
        subject=subject,
        creating=False,
        previous=previous,
        canvas=canvas,
    )
    if grant.unclear or bound is None:
        return grant, previous, True
    _remember_grow(grant, bound)
    if bound and _NEW not in bound:
        previous = bound
    return grant, previous, False


def _saved_param_mention(clause: str, stored: dict) -> str | None:
    """原话点到当前组件已有参数的名称或别名时，才允许改 dataSourceParams。组件名里的同名片段不算。"""
    if not isinstance(stored, dict):
        return None
    visible = clause
    for widget in stored.values():
        if not isinstance(widget, dict):
            continue
        name = widget.get("name")
        if isinstance(name, str) and name:
            visible = visible.replace(name, " ")
    found = None
    for widget in stored.values():
        if not isinstance(widget, dict):
            continue
        for param in widget.get("params") or []:
            if not isinstance(param, dict):
                continue
            for key in ("alias_name", "name"):
                text = param.get(key)
                if not isinstance(text, str):
                    continue
                phrase = text.strip()
                if len(phrase) < 2 or phrase not in visible:
                    continue
                if found is None or len(phrase) > len(found):
                    found = phrase
    return found


def _allow_saved_param(catalog: dict, clause: str, stored: dict) -> None:
    if _saved_param_mention(clause, stored):
        catalog["allow"].add("dataSourceParams")
        catalog["any_of"].add("dataSourceParams")


def _saved_param_subject(clause: str, stored: dict) -> str | None:
    phrase = _saved_param_mention(clause, stored)
    if phrase is None:
        return None
    return clause[: clause.find(phrase)]


def _requested(text: str, stored: dict[str, dict], title: str, *, screen: bool, canvas: dict | None = None) -> _Grant:
    if _REDESIGN_RE.search(text):
        return _redesign_grant(text)
    grant = _Grant()
    grant.create = _creating(text)
    previous: set[str] = set()
    for raw in re.split(r"[，,；;。\n]", text):
        parts = _NEGATIVE.split(raw, maxsplit=1)
        clause = parts[0].strip()
        if len(parts) > 1:
            veto_text = parts[1]
            for phrase, fields in _VETOES:
                if phrase in veto_text:
                    grant.veto.update(fields)
        if not clause:
            continue
        if _GROW_RE.search(clause):
            grant, previous, stop = _bind_grow(grant, stored, clause, previous, canvas)
            if stop:
                return grant
            continue
        rename = _RENAME.search(clause) if "数据源" not in clause and "标题颜色" not in clause and "标题色" not in clause else None
        remove = _REMOVE.search(clause)
        sizes = list(_SIZE.finditer(clause))
        catalog = None if (rename and (not remove or rename.start() < remove.start())) or sizes else _catalog(clause)
        if rename and (not remove or rename.start() < remove.start()):
            subject = clause[: rename.start()]
            value = rename[1].strip(" “”。「」《》\"'")
            if _PAGE.search(subject.strip()):
                if screen:
                    grant.top["decorations"] = {"title": value or None}
                else:
                    grant.top["name"] = value or None
                continue
            root = {title: value or None}
            bound = _bind(
                grant,
                stored,
                root=root,
                config={},
                allow=set(),
                any_of=set(),
                subject=subject,
                creating=grant.create,
                previous=previous,
                canvas=canvas,
            )
        elif sizes:
            subject = clause[: sizes[0].start()]
            root = {"h" if match[1] == "高" else "w": int(match[2]) for match in sizes}
            bound = _bind(
                grant,
                stored,
                root=root,
                config={},
                allow=set(),
                any_of=set(),
                subject=subject,
                creating=grant.create,
                previous=previous,
                canvas=canvas,
            )
        elif catalog:
            grant.top.update(catalog["top"])
            grant.top_any.update(catalog["top_any"])
            if catalog.get("legend"):
                grant.legend = True
            if not any(catalog[key] for key in ("root", "config", "allow", "any_of")):
                continue
            _allow_saved_param(catalog, clause, stored)
            subject = catalog["subject"] if catalog["subject"] is not None else clause
            if catalog["subject"] is None and catalog["cut"] is not None:
                subject = clause[: catalog["cut"]]
            bound = _bind(
                grant,
                stored,
                root=catalog["root"],
                config=catalog["config"],
                allow=catalog["allow"],
                any_of=catalog["any_of"],
                subject=subject,
                creating=grant.create,
                previous=previous,
                canvas=canvas,
            )
        elif remove:
            subject = clause[: remove.start()] + " " + clause[remove.end() :]
            if _PAGE.search(subject.strip()):
                continue
            targets = _targets(subject, stored, True)
            if targets is None:
                grant.unclear = True
                return grant
            if not targets:
                continue
            _remember(grant.edits, targets, {"removed": True}, {}, set(), set())
            bound = targets
        elif _saved_param_mention(clause, stored):
            bound = _bind(
                grant,
                stored,
                root={},
                config={},
                allow={"dataSourceParams"},
                any_of={"dataSourceParams"},
                subject=_saved_param_subject(clause, stored) or "",
                creating=grant.create,
                previous=previous,
                canvas=canvas,
            )
        else:
            continue
        if grant.unclear or bound is None:
            return grant
        if bound and _NEW not in bound:
            previous = bound
    return grant


def _stored_value(stored: dict | None, field: str):
    if not isinstance(stored, dict):
        return _MISSING
    if field in stored:
        return stored[field]
    config = stored.get("valueConfig")
    if isinstance(config, dict) and field in config:
        return config[field]
    return _MISSING


def _present(item: dict, field: str):
    if field in item:
        return item[field]
    config = item.get("valueConfig")
    if isinstance(config, dict) and field in config:
        return config[field]
    return _MISSING


def _proposal_source(item: dict):
    source = _present(item, "dataSource")
    return source if source is not _MISSING else None


def _unchanged(stored: dict | None, field: str, value) -> bool:
    current = _stored_value(stored, field)
    if current is not _MISSING and current == value:
        return True
    if field == "kind" and value == "widget" and current is _MISSING:
        return True
    return False


def _same_source(item: dict, stored: dict | None) -> bool:
    proposed = _proposal_source(item)
    current = _stored_value(stored, "dataSource")
    return proposed is not None and current is not _MISSING and proposed == current


def _binding_ok(required: dict, item: dict, stored: dict | None) -> bool:
    granted = set(required) | set(required.get("__config") or ()) | set(required.get("__allow") or ())
    if "dataSource" in granted:
        return True
    return "chartType" in granted and _same_source(item, stored)


def _value_ok(item: dict, field: str, expected, *, title: str) -> bool:
    got = _present(item, field)
    if got is _MISSING:
        return False
    if expected is None:
        return True
    if got != expected:
        return False
    return field != title or isinstance(got, str)


def _check_required(item: dict, required: dict, title: str) -> str | None:
    config = required.get("__config") or {}
    any_of = set(required.get("__any") or ())
    for field, expected in list(required.items()) + list(config.items()):
        if isinstance(field, str) and field.startswith("__"):
            continue
        if not _value_ok(item, field, expected, title=title):
            return field
    if any_of and all(_present(item, field) is _MISSING for field in any_of):
        return next(iter(any_of))
    return None


def _extra_field(item: dict, required: dict, stored: dict | None, field: str, value) -> bool:
    if field in required or field in (required.get("__allow") or ()):
        return False
    if _unchanged(stored, field, value):
        return False
    if field in _BINDING_KEYS and _binding_ok(required, item, stored):
        return False
    if field in (required.get("__config") or {}):
        return False
    if field in (required.get("__any") or ()):
        return False
    return True


def _scope_gate(proposal: dict, text: str, canvas: dict | None, key: str, screen: bool, title: str):
    """返回 (stored, grant, early)。early 为 ("done", 结果) 时调用方直接返回该结果。"""
    items = [*(proposal.get(key) or []), *(proposal.get("groups") or [])]
    if any(not isinstance(item, dict) for item in items):
        return None, None, ("done", _refused(key))
    removed = any(item.get("removed") for item in items)
    if removed and not _REMOVE.search(text):
        return None, None, ("done", _refused("removed"))
    bare = _UNQUALIFIED_SIZE.fullmatch(text)
    bare_number = int(bare.group(1)) if bare else None
    bare_matched = bare_number is not None and any(isinstance(item, dict) and bare_number in (item.get("h"), item.get("w")) for item in items)
    if bare and not bare_matched:
        return None, None, ("done", _refused("h/w"))
    canvas = canvas or {}
    current = [*(canvas.get("items" if screen else "widgets") or []), *(canvas.get("groups") or [])]
    stored = {_id(item): item for item in current if isinstance(item, dict) and _id(item)}
    if bare and bare_matched and not stored and not removed:
        return None, None, ("done", None)
    grant = _requested(text, stored, title, screen=screen, canvas=canvas)
    if not stored and not removed:
        if grant.unclear or (not grant.create and not grant.edits and not grant.top and not grant.top_any and _meaningful(proposal, key)):
            return None, None, ("done", _refused("target", "instruction_unclear"))
        if not grant.create and not grant.edits and any(isinstance(item, dict) for item in proposal.get(key) or []):
            return None, None, ("done", _refused("target"))
        return None, None, ("done", None)
    if grant.unclear:
        return None, None, ("done", _refused("target", "instruction_unclear"))
    if not grant.edits and not grant.top and not grant.top_any and not grant.create and not grant.redesign:
        if grant.legend:
            return None, None, ("done", _refused("legend", "legend_follows_data"))
        if removed or _meaningful(proposal, key):
            return None, None, ("done", _refused("removed" if removed else "target", "write_scope" if removed else "instruction_unclear"))
        return None, None, ("done", None)
    return stored, grant, None


def _grew(item: dict, stored: dict | None) -> bool:
    for axis in ("h", "w"):
        got = _present(item, axis)
        current = _stored_value(stored, axis)
        if isinstance(got, bool) or not isinstance(got, (int, float)):
            continue
        if current is _MISSING or (isinstance(current, (int, float)) and not isinstance(current, bool) and got > current):
            return True
    return False


def _check_redesign_item(item: dict, grant: _Grant, stored: dict | None, *, screen: bool) -> dict | None:
    if item.get("removed") is True:
        return _refused("removed")
    if not isinstance(stored, dict):
        return _refused("id" if screen else "i")
    frozen = {"dataSource", "dataSourceParams", "filterBindings", "selectedFields", "dimensionField", "valueField", "valueFields"}
    for field, value in item.items():
        if field in ("id", "i"):
            continue
        if field in grant.veto and not _unchanged(stored, field, value):
            return _refused(field)
        if field == "valueConfig" and isinstance(value, dict):
            for name, inner in value.items():
                if name in grant.veto and not _unchanged(stored, name, inner):
                    return _refused(name)
                if name in frozen and not _unchanged(stored, name, inner):
                    return _refused(name)
                if name not in _PRESENTATION_FIELDS and name not in frozen and not _unchanged(stored, name, inner):
                    return _refused(name)
            continue
        if field in ("title", "name") and not _unchanged(stored, field, value):
            return _refused(field)
        if field not in _PRESENTATION_FIELDS and not _unchanged(stored, field, value):
            return _refused(field)
    return None


def _check_top_scope(proposal: dict, grant: _Grant, structural: set[str]) -> dict | None:
    if grant.redesign:
        for field, value in proposal.items():
            if field in structural or value in ([], {}):
                continue
            if field in grant.veto or field not in {"viewport", "decorations"}:
                return _refused(field)
        return None
    for field, value in proposal.items():
        if field in structural or value in ([], {}):
            continue
        if field in grant.veto:
            return _refused(field)
        expected = grant.top.get(field, _MISSING)
        if field == "viewport" and expected == {"background": None}:
            if not isinstance(value, dict) or set(value) - {"background"} or "background" not in value:
                return _refused(field)
            continue
        if expected is _MISSING and field not in grant.top_any:
            return _refused(field)
        if isinstance(expected, dict):
            if (
                not isinstance(value, dict)
                or any(name not in expected for name in value)
                or any(value.get(name) != item for name, item in expected.items())
            ):
                return _refused(field)
    if grant.top_any and not any(proposal.get(field) not in (None, [], {}) for field in grant.top_any):
        if not grant.edits and not grant.create:
            return _refused(next(iter(grant.top_any)))
    for field, expected in grant.top.items():
        if expected is None and proposal.get(field) in (None, [], {}):
            return _refused(field)
    return None


def _check_scope_item(item: dict, grant: _Grant, stored: dict[str, dict], *, screen: bool, title: str) -> dict | None:
    if grant.redesign:
        return _check_redesign_item(item, grant, stored.get(_id(item)), screen=screen)
    ident = _id(item)
    current_item = stored.get(ident)
    if grant.legend and _present(item, "showLegend") is not _MISSING:
        return _refused("legend", "legend_follows_data")
    required = grant.edits.get(ident)
    if required is None and ident not in stored and (grant.create or not stored):
        return None
    if required is None:
        if current_item and _only_unchanged(item, current_item):
            return None
        return _refused("id" if screen else "i")
    for field, value in item.items():
        if field in ("id", "i") and value == ident:
            continue
        if field in grant.veto and not _unchanged(current_item, field, value):
            return _refused(field)
        if field == "valueConfig" and isinstance(value, dict):
            for name, inner in value.items():
                if name in grant.veto and not _unchanged(current_item, name, inner):
                    return _refused(name)
                if _extra_field(item, required, current_item, name, inner):
                    return _refused(name)
            continue
        if _extra_field(item, required, current_item, field, value):
            return _refused(field)
    mismatch = _check_required(item, required, title)
    if mismatch:
        return _refused(mismatch)
    if required.get("__grow") and not _grew(item, current_item):
        return _refused("h")
    grant.edits.pop(ident, None)
    return None


def _removal_requested(text: str) -> bool:
    """删除意图沿用本文件的删除词和否定切分。否定分句里的删除不算。"""
    for raw in re.split(r"[，,；;。\n]", text):
        clause = _NEGATIVE.split(raw, maxsplit=1)[0].strip()
        if clause and _REMOVE.search(clause):
            return True
    return False


def _screen_removal_refusal(proposal: dict, utterance: str) -> dict | None:
    items = proposal.get("items") or []
    if not any(isinstance(item, dict) and item.get("removed") is True for item in items):
        return None
    if _removal_requested(user_utterance(utterance)):
        return None
    return _refused("removed")


def validate_analysis_write_scope(proposal: dict, *, surface: str, canvas: dict | None, utterance: str) -> dict | None:
    """仪表盘仍按原话核对可改字段。大屏不限制可改字段，只拦住没提出的删除。"""
    if surface == "screen":
        return _screen_removal_refusal(proposal, utterance)
    text = user_utterance(utterance)
    stored, grant, early = _scope_gate(proposal, text, canvas, "layout", False, "name")
    if early:
        return early[1]
    items = [*(proposal.get("layout") or []), *(proposal.get("groups") or [])]

    refusal = _check_top_scope(proposal, grant, {"schemaVersion", "layout", "groups", "screenId"})
    if refusal:
        return refusal
    for item in items:
        refusal = _check_scope_item(item, grant, stored, screen=False, title="name")
        if refusal:
            return refusal
    leftover = [ident for ident in grant.edits if ident != _NEW]
    if leftover:
        return _refused("target")
    if _NEW in grant.edits and grant.create and not any(_id(item) not in stored for item in items):
        return _refused("target")
    return None


def _only_unchanged(item: dict, stored: dict) -> bool:
    for field, value in item.items():
        if field in ("id", "i"):
            continue
        if field == "valueConfig" and isinstance(value, dict):
            if any(not _unchanged(stored, name, inner) for name, inner in value.items()):
                return False
            continue
        if not _unchanged(stored, field, value):
            return False
    return True


def _meaningful(proposal: dict, key: str) -> bool:
    structural = {"schemaVersion", key, "groups", "screenId"}
    if any(field not in structural and value not in ([], {}) for field, value in proposal.items()):
        return True
    return any(isinstance(item, dict) for item in (proposal.get(key) or []) + (proposal.get("groups") or []))
