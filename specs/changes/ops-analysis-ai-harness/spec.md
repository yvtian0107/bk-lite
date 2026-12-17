# 运营分析 AI harness

## 状态

已实现。基线是 `cursor/screen-ai-config-52dc` 的 `cd2b028204`。不改变仪表盘分组入组和大屏专有能力的边界。

## 契约

1. 本轮意图先于工具。`catalog`、`clarify`、`add_datasource`、`unsupported` 不写画布。`clarify` 保留或补上 `request_user_choice`。只有 `build` 和 `revise` 在检索后补方案工具，并且不为此删掉提问。
2. 模型只写本轮点名的增量。已有组件只改标题、尺寸或分组时，服务端放行且不补空的 `valueConfig`。页面合并时保留未点名的配置、位置、尺寸和分组。
3. `validate_proposal_envelope` 是仪表盘和大屏方案入参的结构来源。非法顶层键和 `row` / `children` / `panels` 在进入业务逻辑前拒绝，并指出要改的字段。运行时说明和 `tools.yml` 共用 24 列与像素几何这两句。
4. 二次语义对照只记 `advisory`。没跑成、异常、非字符串或解析失败记 `unchecked`。二者都不把已通过确定性校验的方案打回。
5. 用户数据权限不变。写入门禁分开：仪表盘 `share` / `homepage` / `playback` / `render` 拒绝；大屏 `share` / `playback` 拒绝。只读页发布带 mode 的上下文，页面展示可读原因，不写画布。仍是先写入编辑态，用户手动保存才持久化。
6. 每个失败、跳过、待处理原因映射 `ask_user` / `retry` / `skip` / `stop`。对话回执和页面读同一份本轮结果。结果写入会话缓存，下一轮规划（含非检索路径）能读到。
7. 工具调用规划在网关允许时把请求副本的温度设为 `0.2`。网关拒绝该参数时不带温度重试，并在本轮结果写「本轮未改温度」。不改用户的模型配置。

## 非目标

不新增全局 `conditionFilter`。不做拓扑、架构图、报表、网络拓扑的 AI 配置。不训练模型。大屏不写 `groups` / `groupId`。
