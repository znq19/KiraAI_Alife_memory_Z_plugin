# 验证记录

## 2.23.2（2026-12-09）

- 修复设置页"选完模型又变回跟随默认"：`<label class="field">` 把「恢复默认」当成可标注控件 ⇒ 非控件点击（菜单留白/帮助文字/字段标题）触发 label 激活 ⇒ 清空链路。
- 守卫：捕获阶段对非控件点击 `preventDefault()`；真实控件与「恢复默认」按钮本身不受影响。
- 真浏览器验证（真插件导出的 /config + /models，141 个设置项）：点菜单空白/标题/帮助后选择仍保留；点「恢复默认」仍能清空；文本域、复选框、其它模型字段均正常；保存后服务端收到 `compress_models` 与 `compress_model`。
- KiraAI 3.4.2 / 3.1.2 全量通过。

## 2.23.1（2026-12-09）

- 修复画像页「保存修改」必然 422：`storage.edit` 白名单补 `common_scope`（v2.22.25 契约新增，白名单漏同步）。
- 作用域归一：非 common 清空 `common_scope`；common 下空值落 `world`。
- 422 报错字段级中文（实体/事实内容/关系第 N 条…）；请求体错误不再吞成英文。
- 校验只针对本次改动字段：历史遗留的非法关系不再阻塞无关编辑（主动改关系仍严格拒绝）。
- 模型选择（前端）：未选中行的「＋」原来被当成"移除"⇒ 点它无效（表现：选什么都还是跟随默认）；改为按行状态判定，另补 `<select>` 缺选项同步与"恢复默认"后的闭包同步。
- 日志：`模型下拉清单` / `默认模型/提供商补进下拉` / `模型链路失败/回退` / `JEV 回退链跳过` / `JEV 连接信息不完整` 改为「模型名 · 提供商」，不再输出 `pid:32位哈希`。
- 新增 `tests/test_edit_paths_matrix.py`（11 条，覆盖体检页快捷改重要度、删除/还原、永久记忆编辑、名字编辑、回收站还原、版本恢复、Bot 工具 update/delete/restore）+ `tests/test_fact_edit_api.py`（12 条）+ 前端 `chainPickAction` 与日志守卫用例。
- **真浏览器验证**（mock 面板 + 真 app.js）：点「＋」能加入、chip 显示模型、保存后服务端收到 `compress_models`/`compress_model`、恢复默认后再选正常。
- KiraAI **3.4.2（最新）**：`1169 passed + 16 subtests`。
- KiraAI **3.1.2（最低支持档）**：`1169 passed + 16 subtests`。
- KiraAI **3.3.0**（steer 首个可用版本）：`test_fact_edit_api` / `test_injected_capture` / `test_model_chains` / `test_ui_js_logic` / `test_framework_symbol_contract` 共 113 条通过。
- 版本矩阵说明：本次改动不涉及框架接口（只动 pydantic 契约、SQL 白名单、前端交互、日志格式）；3.2.0 与 3.1.2/3.3.0 的差异仅在 steer/on_tool_call 等未触及的接口，因此不再逐版本全量重跑。

## 2.23.0（2026-11-29）

- records 增加 `source_kind=user|assistant|tool`、`tool_kind=read_external|read_self|action`；旧库自动迁移，旧记录按 role/工具前缀推断。
- common 服务端来源门槛：仅 user/tool:read_external 可支撑 common；assistant-only、read_self、action 均降级；旧 common 启动一次性修复。
- 审计拒绝 assistant-only 升 common；合并保留来源并复查。
- **注入消息捕获**：请求尾部 user 消息 → 官方行 → 框架归档（`ctx.message_history`，按 `message_id` 锁到本会话 + incoming）→ 晚于本轮开始 → 未记过；发言人/时间以归档为准（`speaker_id=adapter:uid`）。MEDIUM 先捕一次，避免会话合并/压缩插件在 LOW 重建 `req.messages` 后丢消息。识别不确定一律跳过。
- Midflight 兼容：v1.5.0 的 steer 纯净正文（无标记、无引导语）走归档路径；更早版本的 `[[MIDFLIGHT_INBOX_START]]` / `[[MIDFLIGHT_INBOX_END]]` 标记保留 legacy 解析；tool_result 通道的引导语/标记行为不变。
- 实机契约验证（3.1.2/3.2.0/3.3.0/3.4.0）：框架官方 `_format_user_message` 输出 → midflight 真实 steer 产物（clean，无引导语/标记）→ 记忆解析 → 入库（`speaker_id=qq:789`、归档时间、正文完整）全链路 PASS。
- 事实来源标签 `[U]/[T]/[A]` + 说话人/会话；不新增 verified_at/as_of/TTL。
- KiraAI **3.1.2**：`1143 passed + 16 subtests`，0 failed。
- KiraAI **3.2.0**：`1143 passed + 16 subtests`，0 failed。
- KiraAI **3.3.0**：`1143 passed + 16 subtests`，0 failed。
- KiraAI **3.4.0（最新）**：`1143 passed + 16 subtests`，0 failed。

## 2.22.25（2026-11-27）

- 新增 `common` 常识分类与 `common_scope=world|field`；被动注入独立 `【常识】` 块，普通 facts 不重复；`common_field_mode=allow|filter|lift`（默认 allow）控制其他会话 field 的展示/过滤/拎出；主动画像跨会话行带 `@会话` 与 `会话码：xxx=会话名` 图例。
- common 按普通事实通道召回（实体/关键词/内容/下沉/轮换），不设 common_top_k/common_chars/common_core；方案 B 补回普通事实 `ceil(N×0.5)`、上限 5，轮换 common 不计 N。
- 图例补 `cm=常识`、`rl=铁律`（grouped）；审计支持 category-only correct；永久记忆被动行补类别/重要度且无类别不显示占位。
- KiraAI **3.2.0-beta.1**：`1123 passed + 16 subtests`，0 failed。
- KiraAI **3.1.2**：`1123 passed + 16 subtests`，0 failed。
- KiraAI **3.3.0**：`1123 passed + 16 subtests`，0 failed。

## 2.22.24（2026-10-20）

- 永久记忆超限：绕过 14 天冷却；无进展自动提取最低保留度条目；刚写入第一轮保护；单次安全上限 10。
- `rebuild` 代码级强制移出（keep/split 兜底 extract/archive）。
- 默认 `permanent_cap=30`、`permanent_budget_chars=5000`，配置迁移 v9。
- KiraAI **3.2.0-beta.1**：`1109 passed + 16 subtests`，0 failed。
- KiraAI **3.1.2**：`1109 passed + 16 subtests`，0 failed。

## 2.22.22（2026-10-19）

- flat 视图规则块与真实 `- <主体>｜<内容>` 渲染对齐；grouped 规则块逐字不变，缓存命中不受影响。
- KiraAI **3.0.1**：`1083 passed + 16 subtests`，0 failed。
- KiraAI **2.34.8**：`1083 passed + 16 subtests`，0 failed。

## 2.22.21（2026-10-19）

- KiraAI **3.0.1**：`1083 passed + 16 subtests`，0 failed。
- KiraAI **2.34.8**：`1083 passed + 16 subtests`，0 failed。
- 新增行为测试：相关人物（digest/smart/off、已召回不重复、名字码表只补必要 id）、轮换槽不重复注入、`overview`/`GetProfile` 主动合并、当前说话人画像优先。
- 验证边界：真实宿主事件/请求/插件注册类；模型结果为确定性夹具，未调用生产模型。合并阈值保持 0.25 / 0.4 不变。

## 2.1.1

58项测试及7个子测试通过，详见 [本轮复现、验证和限制](RELIABILITY_2_1_1.md)。

## 2.1.0 本轮验证（2026-09-08）

基于上游 main `c62f60476ab3dc61ac13ba007f58c55c449cc94c` 新建干净分支；重新核对 KiraAI HEAD 仍为 `cad046f7c6a4b071803debe589fb26881ff5fc73`。

**45项测试、7个参数化子场景通过**。Ruff、JS语法和前端格式检查通过。新增覆盖：

- 受控超时先失败，再验证重试成功；大批次6→3→2缩减后成功、全部原文与子链接保留；失败任务有可操作说明，自动冷却、手动重试；格式错误与网络故障共用总重试预算。
- 使用真实 `openai.APITimeoutError/APIConnectionError` 重现SDK提前失败，再验证KiraAI模型调用边界归一化后能重试，不只测试内置TimeoutError。
- 旧数据库升级前在线备份可读取，重复初始化不覆盖备份，旧记录逐字段一致；不修改原有记忆文件和层级。
- 新装global跨会话本地召回携带sid、users、时间和名称，无关内容排除；“猫”单字仍可检索；system前缀及原聊天历史稳定、向量默认不调用。
- 现名/曾用名查询，同名不同ID独立；迟到消息不回滚新昵称；过期编辑冲突；linked范围名称访问包含同参与者的历史存档；OneBot按真实实例名查询，未知ID不猜平台。
- 旧“认为”关系保留但隔离，模型新输出拒绝、审计可修正完整连线；纯删除允许清理旧坏关系，混合非法补丁仍拒绝；删除最后来源后相应事实停止召回。

浏览器：本地真实插件API、核心bridge脚本、**与KiraAI一致的iframe sandbox属性**、合成记忆。复现旧删除点击无效；新页内确认后记录20→19。实测新增、关键词搜索、移出/恢复永久上下文；昵称更名保留曾用名；关系图/维度图切换与视觉检查；配置说明含主动会话示例；CSS热更新恢复未保存180秒配置并保存成功。另复现嵌入页未启动导出下载，改为页内完整JSON与复制，验证显示v3记录/名称历史及“已复制完整内容”。独立页面保留下载入口。

两路独立静态审查：规范审查2项、需求审查2项P2均已修正（删除校验、linked名称范围、SDK异常与中文单字），另修正文档默认范围。前端拆分后统一格式化便于维护。

边界：没有用户生产模型延迟样本，不能断言服务商超时的具体成因或真实生成质量。OneBot测试使用符合当前核心接口的响应夹具；未连接真实QQ、未修改用户实际数据库。UI测试模拟实际沙箱与bridge，没有启动整套KiraAI管理端。父摘要在删除子记录后仍保留，界面已明确说明；模型语义正确性仍需来源核对。

## 2.0.0 历史验证

环境：Windows、Python 3.12、Pydantic 2.13；KiraAI v2.34.1，固定核心提交见 PORTING.md。

最终本地结果：**32 项测试通过，7 个参数化子场景通过**；Ruff 静态检查、JavaScript 语法检查和 `git diff --check` 通过。

已执行：

- 数据与引擎回归：原文保留、父子溯源、级联、逆序区域、同秒唯一ID、重复事件、编辑竞态事务回滚、永久记忆移出后读取。
- 检索与分类：Unicode关键词、时间交集、分页总数、会话范围、向量模型隔离、未知来源拒绝、同实体合并保留证据、跨实体合并拒绝。
- 结构化输出：围栏、前后解释、重复键、额外字段、缺字段、类型漂移、NaN均拒绝；有界重试；配置错误拒绝。
- 后台：任务去重、单次认领、重启恢复、取消重排队、配置变化放弃过期提交。
- 停用时等待 SQLite 工作线程真正完成，避免协程已取消但数据库句柄仍占用的竞态；另有确定性阻塞线程测试。
- 真实KiraAI类集成：插件导入和注册、KiraMessageBatchEvent捕获、LLMRequest上下文与非持久注入、原生工具、管理员API配置原子保存、记忆409冲突及422校验。
- 安全迁移：120/121 字符边界、默认插件长文本保留、多行/转义/时间戳、来源文件逐字节哈希不变、两次导入去重、多来源凭据、人工删除不复活、阈值调整重试、事务注入故障回滚、共享范围压缩后不丢失。
- 互斥：先提交后停用、解析错误保持旧插件、收尾快照失败恢复旧插件、手动切回旧插件后 Alife 让位。使用真实核心类与受控插件管理器替身，不声称完成生产插件生命周期验收。
- 缓存：修改永久记忆并增加感知后，两次真实 LLMRequest 的 system 内容及已有聊天消息完全一致，动态内容只出现于末尾 user 区域且先于本轮输入。
- 默认无向量：客户端解析入口设置为调用即报错，搜索/索引/遗留重建任务均通过；关闭时管理员重建接口拒绝排队。本地词语检索过滤无关项。
- 可选向量：显式开启后能生成索引；请求进行中关闭后丢弃返回向量，不写入过期索引。
- JavaScript语法检查。
- 浏览器：本地真实插件API + 合成演示数据，配置保存立即生效；记忆详情、编辑器与原文入口；修改前端文件后自动重载，未保存编辑草稿恢复，并成功保存到存档列表。
- 本次浏览器补测：默认/KiraOS 迁移共 3 条合成记忆、超长跳过 1 条的报告；重新迁移按钮可用；默认向量开关关闭且模型选择禁用，勾选后可选，关闭保存后向量重建按钮禁用。

测试模型为确定性夹具，不调用用户的生产模型或聊天适配器。**未执行**：真实模型质量/成本评估、真实QQ/Telegram等端到端主动发送、目标用户已有记忆库迁移、与原版同硬件性能对比。界面是在本地验证宿主中运行；KiraAI整套管理端的实际嵌入部署仍需安装验收。

建议安装验收顺序：配置压缩/审计模型 → 小批量对话 → 核对原文和归类 → 读取子存档 → 编辑与重载 → 核对范围隔离 → 开启指定测试会话的主动感知。
