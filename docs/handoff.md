# 项目交接文档

> 项目：商业资讯与客户服务的 Agent 系统  
> 更新日期：2026-12-26  
> 本次主题：**商品客户服务 Skill（`product_cs 1.0.0`，动态识别商品、按需公开检索、证据不足拒答，第 36 节）**；保留 2026-12-25 的管理员工作流管理页（第 35 节）、订阅检索与飞书摘要质量优化（第 34 节）、模型差异化计价与模型配置管理（第 33 节）、2026-12-24 的归档会话查看/恢复（第 32 节）、外部 OpenAI 兼容 LLM 网关与 API 级限流（第 31 节）、Agent 动态 Skill 自动路由（第 30 节）、会话归档交互修复（第 29 节）、2026-12-23 的动态接入 Skill（第 28 节）、2026-12-22 的 Token 账本与额度控制（第 27 节）及此前订阅调度纠偏、订阅彻底删除、智能体实测修复、P2 Agent 多步工具循环、P1 Skill 封装与包规范对齐、P0 并发加固、知识库清理和“本地知识库 → 百度/360 通用搜索 → 中国新闻网/钛媒体固定站点降级并入库”口径
> 适用环境：Windows 原生后端与前端；开发阶段 SQLite + 嵌入式 Chroma + Ollama

## 1. 交接摘要

当前已完成数据与 RAG 最小闭环、百度/360 纯爬虫搜索、JWT 认证、会话与消息、流式聊天页、最小 MCP 服务、Skill Registry（5 个业务 Skill：`news_search`、`subscription_search`、`subscription_manage`、`notification_push`、`product_cs`；历史实验骨架 `cs_faq` 已删除）、独立非流式的 `business_news 1.1.0`，以及**订阅摘要推送后端 MVP + 并发加固 + 两个订阅/推送 Skill**。商业资讯支持最近 6 条短期记忆、相关性追问、无关话题隔离、实际引用和成功消息落库；用户已确认其真实搜索与 Ollama 在线验收通过，但未提供 run_id 或结果快照。订阅前端管理页已于 2026-12-19 追加实现，见第 15 节。

本次新增 `subscription_search 1.0.0` 与第二条工作流 `subscription_digest 1.0.0`，实现订阅 CRUD、秒数/`30m`/`1h`/`1d` 等 interval、五字段 cron、15 秒数据库轮询、手动执行、增量摘要、飞书自定义机器人 Webhook、运行与投递记录。只有投递成功才推进最多 500 个文档 ID 的已推送游标；无增量为 `NO_CHANGE`，不调用模型、不推送。推送失败为 `DELIVERY_FAILED`，已生成报告保留在投递记录中，只通过重试接口重投，不重新搜索或生成。

Webhook 与可选签名密钥使用 Fernet 加密，接口只返回掩码。进程启动时会把中断的分析和未确认投递标为失败；`SENDING` 阶段遇到进程崩溃时，第三方是否收到无法确认，必须先人工核对再重试，本项目不能宣称端到端严格 exactly-once。当前仅支持单后端实例调度、飞书纯文本消息和 `NEWS` 主题；用户已口头确认订阅真实验收，脱敏在线证据仍待归档；竞品/渠道订阅类型尚未完成；订阅前端管理页已于 2026-12-19 追加实现，见第 15 节。

2026-12-20 复核补充（本轮只读核查代码、数据库与文档，未修改业务代码、未发送第三方消息、未重跑真实搜索/Ollama）：工作树干净（HEAD `fbfde00`），本地复测 `pytest -q` 为 `117 passed`。但发现两处必须优先处理的事实偏差：① 开发库 `data/agent.db` 当前只有 45 篇文档 / 132 个切片（Chroma 132 向量），其中种子文档仅 10 篇（中国新闻网 5 + 钛媒体 5），与文档所写“200 篇 / 1803 切片”不符——12-18 12:40 一次每源 5 篇的采集覆盖了种子知识库与 `real_news.jsonl`（10 行），原始快照仍在，需先恢复；② 库内存在 1 条 2026-12-19 19:13 CST 的手动订阅投递 `SUCCEEDED` 记录（`attempt_count=3`、`response_summary=success`、3 条引用），但 3 次订阅运行全部为 `MANUAL`，没有任何 `SCHEDULED` 运行记录；该次投递是否真实发往飞书尚未归档确认，15 秒定时触发与重启恢复仍需实测。实际版本为 `subscription_search 1.0.1`、`subscription_digest 1.1.0`。下一阶段设计（P0 收口与并发加固、P1 两个订阅/推送 Skill、P2 Agent 多步工具循环、P3 评测与平台）见第 16 节。

2026-12-20 实施记录（用户决策：知识库只保留搜索形成的知识，不恢复种子库；同日修正降级口径）：① 知识库清理：已从开发库删除 10 篇固定来源种子文档（中国新闻网 5 篇 id 1–5 + 钛媒体 5 篇 id 6–10，共 47 个切片/向量），清理后知识库为 **35 篇搜索入库文档 / 85 个切片**（同日 13:12–13:22 因真实对话检索自然增长至 46 篇 / 125 切片，见下文 P0 实施记录），SQLite 切片与 Chroma 集合向量一一对应、无种子来源元数据残留；原 16.2.1 的“恢复 200 篇种子库”方案作废，原始种子快照 `data/raw/news/` 与 `data/raw/real_news.jsonl` 仅作历史存档保留、不参与检索；新增幂等清理命令 `python -m app.rag.collectors --remove-seed`（只删来源恰为“中国新闻网”/“钛媒体”的旧种子，不删“（站内检索）”降级入库文档）。② 检索链路（经用户澄清后修正）：**先查本地知识库（强命中阈值 0.66 才直接回答）→ 未命中/置信度不足则百度优先、360 兜底的通用搜索（搜索后入库并回查；平台检索为空回退通用搜索）→ 百度、360 与平台检索都没有可用结果（搜索为空、全部引擎失败或抓取后无可入库片段）时，非商品问题降级到固定来源站点中国新闻网、钛媒体的公开滚动列表 / RSS / 首页与栏目页，按查询关键词匹配文章并入库回查（`tool_calls` 记录 `fixed_site_search`，来源标注“中国新闻网（站内检索）”/“钛媒体（站内检索）”）→ 两个固定站点也无匹配结果或搜索被禁用时回答“检索暂时失败”**。此前误实现的“回退本地知识库低置信度片段（`kb_fallback`）”及 Prompt【降级说明】已撤回，`prompt.py`、`chat.py`、`workflows/engine.py`、`skills/news_search.py` 不再包含该标记；商品/价格问题不走固定站点降级，订阅增量检索 `subscription_search` 不降级；`business_news` 经 `news_search(ingest=true)` 自动复用固定站点降级。③ 验证：后端测试更新为 **`131 passed`**（原 117，新增种子移除 1 项 + 固定站点站内检索 7 项 + 编排降级 6 项）；钛媒体 RSS 在线冒烟命中 1 篇候选（未写库）。README、backend/README、data/README、architecture、experiments、scope、thesis-outline、api、architecture-v2.html 已统一口径；详见第 17 节。上段“需先恢复”的结论已被本节取代。

2026-12-20 P0 并发加固实施记录（第 18 节）：`subscription_runs` 新增 `active_key`（`RUNNING` 写入 `str(subscription_id)`，终态/中断恢复清空，唯一索引 `ux_subscription_runs_active_key` 兜底并发执行）；`deliver_delivery` 改为先原子 CAS `claim_delivery`（`PENDING/FAILED → SENDING` 且 `attempt_count+1`），并发重试返回 409/40903“投递正在发送中”且不重复发送；新增 `backend/app/db/migrations.py::ensure_runtime_schema` 在 `init_db()` 末尾幂等补列/索引，开发库 `data/agent.db` 已完成迁移（`active_key` 列与唯一索引就绪）；新增 4 项离线并发/语义测试，`pytest -q` 为 **`135 passed`**（订阅专项 12 项）。另：开发库因用户本机后端在 13:12–13:22 CST 进行真实对话检索，知识库自然增长为 **46 篇 / 125 个切片**（无种子来源，Chroma 125 向量一致）。

2026-12-20 P1 实施记录（第 19 节）：按 16.3 与用户要求完成并删除 `cs_faq`：① 删除 `backend/app/skills/cs_faq.py`、`manifests/cs_faq.json`、相关测试用例及开发库 `cs_faq` 的 `skills`/`skill_versions` 记录；② 新增 `subscription_manage 1.0.0` 与 `notification_push 1.0.0`（均 `data_scope=self`、`confirm` 确认门、入参不含 Webhook/密钥/任意文本或接收人、输出与审计只含掩码），`subscriptions.request_key` 与 `(user_id, request_key)` 唯一索引迁移就绪，`create` 幂等、无投递目标返回 `NEED_DELIVERY_TARGET`；`send_test` 固定模板 + 60 秒冷却 + 同 `request_key` 不重发，`retry_delivery` 仅对 `FAILED` 生效并复用 `claim_delivery` CAS；③ 权限改为按角色授予（USER 拥有 `news:search/subscription:manage/notification:push`，SERVICE 仅 `news:search`，ADMIN 全部），MCP `skill_list` 过滤 `data_scope=self` 与无权限 Skill，不暴露两个新 Skill；④ 新增 `tests/test_subscription_skills.py` 12 项，全量 **`146 passed in 25.98s`**；开发库当前 `skills` 为 `news_search 1.0.0`、`subscription_search 1.0.1`、`subscription_manage 1.0.0`、`notification_push 1.0.0`，知识库校验为 **49 篇 / 137 切片**（无种子来源，以实际查询为准）。用户表示已完成真实订阅验收（口头确认），但库内仍只有 4 条 `MANUAL` 运行、1 条历史 `SUCCEEDED` 投递，`SCHEDULED` 与重启恢复的脱敏证据仍待归档。

2026-12-20 P2 实施记录（第 20 节）：按 16.4 完成自研 Agent Runtime：新增 `backend/app/agent/intent.py`（SUBSCRIPTION / UNSUPPORTED / NEWS 规则路由）、`backend/app/agent/runtime.py`（最多 6 轮工具循环、120 秒总超时、重复调用去重、参数校验失败最多重试一次、工具结果截断为不可信观察、写操作强制首次 `confirm=false` 并进入 `WAITING_CONFIRMATION`、用户下一条消息确认后以 `confirm=true` 重放、取消清空 pending）、`AgentRun` 表、`/api/v1/agent/*` 与 `/api/v1/agent-runs*` 接口，以及前端聊天输入区默认关闭的“智能体模式”开关、步骤时间线、确认卡片与最终回答/引用展示；NEWS 意图继续委托 `business_news` 不重复落库，UNSUPPORTED 返回固定说明不调用模型/工具；`news_search` 在 Agent 直调时强制 `ingest=false`。新增 `backend/tests/test_agent_runtime.py` 12 项，后端全量 **`158 passed in 29.23s`**；`compileall` 与前端 `npm run build` 通过（含最后一次 `ChatView.vue` pending 可操作小改后的重跑）；`data/logs/mcp_audit.jsonl` 测试副作用已 `git checkout --` 恢复。仍沿用既有验收边界：未重跑真实 Ollama 端到端智能体对话，未提交 Git。

2026-12-20 Skill 包规范对齐记录（第 21 节）：将 `backend/app/skills/manifests/*.json` 迁移为 `backend/app/skills/packages/<skill_id>/{SKILL.md,manifest.json}`；新增 `app/skills/package.py` 解析 YAML frontmatter（必填 `name`、`description`，可选 `metadata`/`compatibility`/`license`）并校验目录名、`name`、`skill_id` 与两处 `description` 一致；`registry.py` 启动时按包加载，`list_skills()`/`get_skill()` 返回附加 `instructions`（`SKILL.md` 正文），`runtime.py` 将 `instructions` 注入系统 Prompt 的工具说明；数据库 `skill_versions` 内容与版本号未变。新增/更新 2 项 Skill 包测试并在 Agent 专项中断言 Prompt 含 `SKILL.md` 正文，后端全量 **`160 passed in 32.28s`**，`compileall` 通过；前端无改动。仍沿用既有验收边界：未做真实 Ollama 多步对话与浏览器端到端验收，未提交 Git。

2026-12-21 智能体实测修复记录（第 23、24 节）：用户用真实提问“帮我建立一个关于小米公司的消息订阅”验收智能体模式时，界面三次显示 `subscription_manage 参数无效`，模型却回复“已为您创建订阅”。核查开发库 `agent_runs` id=1 与 `subscriptions` 后确认：调用参数把可选字段 `copy_delivery_from_subscription_id` 传成 `null`，JSON Schema 因类型为 integer 校验失败；随后 `final_answer` 未校验工具结果，模型在写操作失败后编造成功，数据库实际没有“小米公司动态追踪”订阅。已在 `backend/app/agent/runtime.py` 修复：① 调用前清理非必填可选字段的 `null`，必填字段的 `null` 仍交给 Schema 报错；② 新增 `_final_answer_failure_reason`，最后一步失败或写操作未确认成功时，把运行置为 `FAILED` 并如实回答“本次操作未完成”，不写会话消息；③ 系统 Prompt 明确要求写操作未成功不得声称完成、可选参数不确定时省略而不是传 `null`；④ Skill 参数校验失败时把字段路径与错误信息写入步骤摘要。另修复 `app/skills/package.py::iter_skill_packages` 误把 `packages/__pycache__` 当 Skill 包扫描的问题，跳过 `__`/`.` 开头的目录。重启后端复测时又出现“模型输出格式异常，已停止本次运行”：查明模型照抄了注入的 `SKILL.md` 中裸 arguments 示例（如 `{"action":"create",...}`、`{"action":"list"}`），而 `_parse_action` 只接受 `{"action":"tool","tool":...,"arguments":{...}}` 包装。第 24 节已增加按工具 `action` 枚举反推唯一工具、兼容无 action 的 `{tool, arguments}`、Prompt 明确说明示例须包装、没有写操作步骤时拦截“已创建/已发送”等成功声明、失败时在 `state.errors` 记录原始输出摘要；同时重新用真实 Ollama 单次调用验证可直接解析为 `subscription_manage create` 工具调用。全量 **`164 passed in 26.71s`**，`compileall` 通过；需再次重启本机后端后用同一提问复测，确认先进入待确认预览并在点击确认后才创建订阅。

2026-12-21 订阅彻底删除功能（第 25 节）：订阅此前只有“停用”没有删除，测试/废弃订阅会持续累积。新增 `app/services/subscriptions.py::delete_subscription`，在同一事务内删除订阅及其全部 `deliveries`、`subscription_runs` 记录；若存在 `RUNNING` 运行或 `SENDING` 投递则返回 409 拒绝删除。REST 原 `DELETE /subscriptions/{id}` 由“停用”改为彻底删除，新增 `POST /subscriptions/{id}/disable` 保留停用语义；`subscription_manage` 升至 `1.2.0`，新增受确认门保护的 `delete` 动作（`confirm=false` 只返回预览，`confirm=true` 才删除），Agent Runtime 将 `delete` 纳入 `WRITE_ACTIONS`；前端订阅卡片新增“删除”按钮、二次确认和不可恢复提示，停用改调 `/disable`。后端全量 **`166 passed in 30.71s`**，`compileall` 与前端 `npm run build` 通过；用户需重启后端和前端 dev server（或使用新构建）后使用。

2026-12-22 智能体订阅调度时间修复（第 26 节）：用户反馈在智能体模式提出“每天早上 9 点推送”，确认创建后实际运行时间却是对话时间。核查开发库 `agent_runs` id=6/7 与 `subscriptions` id=4：模型把请求翻译成 `schedule_type="interval"`、`schedule_expr="1d"`，`next_run_at` 被计算为对话时间 + 1 天（2026-12-23 04:55 UTC / 12:55 CST）；用户随后在订阅页手动改成 `cron` `0 9 * * *`。修复：新增 `backend/app/services/schedule.py` 解析常见中文固定时刻，Agent Runtime 在 `subscription_manage create/update` 执行前确定性纠偏为 Cron；`subscription_manage` 升至 **1.3.0**，manifest Schema 描述与 `SKILL.md` 明确 `interval` 与 `cron` 的边界并新增“每天早上 9 点”示例；预览与确认结果显示中文计划（如“每天 09:00”）；同时修正前端“每周一”预设和星期显示为 APScheduler 语义（0=周一、6=周日）。后端全量 **`184 passed in 33.88s`**，`compileall` 与 `npm run build` 通过；当前本机 Ollama 未启动，未做真实模型/浏览器复测，需重启后端后复测。

2026-12-22 Token 账本与额度控制（第 27 节）：新增 `token_accounts`、`token_ledger`、`token_holds` 三张表与 `backend/app/services/token_ledger.py`（条件 UPDATE 原子预扣、按实际 usage 多退少补、失败/取消整笔回滚、管理员模拟充值幂等、流水/余额/活动预扣对账）；新用户注册赠送 `INITIAL_TOKEN_GRANT=100000`，单次 LLM 调用按 `llm_num_ctx + llm_max_tokens`（默认 5120）保守预扣。接入 `/chat/stream`（进入检索和创建消息前预扣，余额不足 HTTP 429 / code 42902，不产生消息；正常结束结算，模型失败/取消且无 usage 时回滚）、工作流 `llm` 节点（创建运行前预检余额，调用前后预扣/结算/回滚）与 Agent 工具循环每次 LLM 调用。新增 `GET /api/v1/account/balance`、`GET /api/v1/account/ledger`、`POST /api/v1/admin/recharge`、`GET /api/v1/admin/accounts`、`GET /api/v1/admin/ledger`、`GET /api/v1/admin/accounts/{user_id}/reconcile`；前端新增 `/account`“账户与额度”页，普通用户查看余额/冻结/流水，ADMIN 可模拟充值、查看用户流水并一键对账。新增 `backend/tests/test_token_ledger.py` 9 项（含 12 线程并发预扣不透支、幂等、回滚、429 不落消息、工作流/Agent 扣费），后端全量 **`193 passed in 42.26s`**，`compileall` 与前端 `npm run build` 通过；Redis Lua 预扣/限流与 MySQL 迁移验收仍未实现。

2026-12-23 动态接入 Skill（第 28 节）：新增 `backend/app/skills/lifecycle.py` 与管理员接口，支持上传 ZIP 在线校验、安装、递增版本升级、卸载；校验 ZIP 路径穿越/加密文件/文件类型/体积/数量，要求 `SKILL.md + manifest.json + scripts/adapter.py` 一致，内置 Skill 禁止上传覆盖与卸载，同版本禁止重复安装；适配器从新包源码直接编译加载并清理旧模块，安装后无需重启即可调用，升级后立即执行新代码或失败回滚原包。新增 `skill_role_policies` 表与 `GET /api/v1/skills/permissions`、`PUT /api/v1/skills/roles/{role}/permissions`，USER/SERVICE 权限改为数据库策略优先并动态驱动 `invoke_skill`、Agent `_available_tools` 与 MCP `skill_list`。Agent 新增 `SKILL` 意图：用户明确点名动态安装 Skill 的 `skill_id` 或名称时进入通用工具循环；未点名时保持原 NEWS 路由。前端新增 `/skills` 管理页（上传安装、包列表/启停/卸载、USER/SERVICE 权限勾选保存），管理员在聊天/订阅/账户页可见入口。新增 `tests/test_dynamic_skill.py` 5 项，后端全量 **`198 passed in 45.92s`**，`compileall` 与前端 `npm run build` 通过；未做真实浏览器点击与真实模型端到端复测。

2026-12-24 会话归档交互修复（第 29 节）：用户反馈连续归档多个会话后点击归档偶发无反应，稍后重试恢复。核查后端 `DELETE /api/v1/sessions/{id}` 为幂等归档且开发库 `conversations` 历史归档记录状态正确，问题定位在前端：归档使用原生 `window.confirm`（连续弹窗会被浏览器限制/自动拒绝，表现为点击无反应），且归档成功后与后台 `refreshSessionsSilently()` 列表响应存在竞态，旧列表响应可能把已归档会话重新写回；同时归档请求无单飞保护。已改为聊天页内确认弹窗、归档进行中禁用按钮并显示“归档中…”，并用请求序号丢弃过期列表响应、归档成功后使在途列表刷新失效。后端未改，前端 `npm run build` 通过；未做真实浏览器多轮归档点击复测。

2026-12-24 Agent 动态 Skill 自动路由（第 30 节）：在保留 `NEWS` 默认委托 `business_news` 的前提下，对未命中订阅意图、未点名动态 Skill 的普通请求增加一次轻量 LLM 路由：仅当当前用户存在已授权的动态上传 Skill 时才调用，模型从候选 `skill_id/name/description/instructions/input_fields` 中选择 0～3 个 Skill；选中后进入 `SKILL` 工具循环并只暴露所选 Skill，返回空数组、非法/未授权 ID、输出非 JSON 或模型调用失败时回退原 `business_news` 工作流。路由调用的 Token 预扣/结算/回滚复用现有账本并计入 `state.usage`，路由结果写入 `state.route`（`mode=auto/explicit`、候选与所选 ID）；显式点名仍走原确定性路由，不再调用路由模型。新增 2 项离线测试（自动选择并调用未点名动态 Skill、返回非法 Skill 回退 NEWS 且保留路由用量），后端全量 **`200 passed in 49.75s`**，`compileall` 通过；未做真实 Ollama 自动路由与前端端到端复测。

2026-12-24 外部 OpenAI 兼容 LLM 接入与 API 级限流（第 31 节）：`LLMGateway` 增加 `provider` 路由（`LLM_PROVIDER=auto`：外部 URL+模型均配置时走 `external`，否则 `ollama`；支持显式 `ollama`/`external`），实现外部 `/chat/completions` 非流式与 SSE 流式解析（Bearer Key、timeout、`stream_options.include_usage`；usage 缺失时按字符保守估算；错误含 HTTP 状态码），流式/非流式 usage 继续由聊天、工作流、Agent 原 Token 账本结算；新增 `backend/app/core/rate_limit.py` 进程内滑动窗口限流，`/chat/stream`、`/workflows/{id}/run`、`/agent/run`、`/subscriptions/{id}/run` 共用用户级 `llm` 桶，默认 60 次/60 秒，超限抛 HTTP 429 / code 42901 并带 `Retry-After`。新增 `tests/test_llm_gateway.py` 7 项与 `tests/test_rate_limit.py` 3 项，后端全量 **`210 passed in 48.21s`**，`compileall` 通过；未用真实外部 API Key 联调，Redis Lua 预扣/多实例共享限流与 MySQL 迁移仍待后续。

2026-12-24 归档会话查看/恢复（第 32 节）：后端 `GET /api/v1/sessions` 新增 `status=ACTIVE|ARCHIVED` 精确筛选（保留 `include_archived` 兼容语义），新增 `POST /api/v1/sessions/{conversation_id}/restore` 将本人归档会话恢复为 `ACTIVE`（幂等、越权 404、`updated_at` 不变），归档状态仍可读取详情/消息但不能续聊。前端聊天页侧栏改为“最近会话 / 已归档”双 Tab，已归档列表懒加载并分页展示（最多 100 条），可只读查看历史消息并恢复；查看归档会话时隐藏输入区、展示只读提示与“恢复会话”按钮，待确认卡片不再可点；恢复后移回最近列表并同步排序。会话接口专项测试扩展覆盖归档筛选、归档消息可读、越权恢复 404、恢复幂等与恢复后列表状态；后端全量 **`210 passed in 47.54s`**，`compileall` 与前端 `npm run build` 通过；未做真实浏览器点击复测。

2026-12-25 模型差异化计价与模型配置管理（第 33 节）：新增 `model_configs` 表与 `backend/app/services/model_configs.py`，按 `(provider, model_name)` 配置输入/输出 Token 倍率（Decimal 4 位小数，0～1000），支持启用/停用与增删改查；未配置、已停用或旧库查表失败时回退默认 1:1，保持历史账本口径不变。预扣改为按 `llm_num_ctx × 输入倍率 + llm_max_tokens × 输出倍率` 向上取整；聊天 SSE、工作流 LLM 节点、Agent 工具循环及自动路由统一按 `prompt_tokens × 输入倍率 + completion_tokens × 输出倍率` 向上取整结算，并把模型名与计价公式写入 SETTLE 流水备注；`TokenHold.actual_tokens` 记录折算后的实际额度消耗。新增管理员接口 `GET/POST /api/v1/admin/models`、`PUT/DELETE /api/v1/admin/models/{model_id}` 与账户页“模型计费配置”面板（展示当前生效模型、增删改倍率/启用状态，API Key 仍只放 `.env`）；新增 `tests/test_model_pricing.py` 4 项，后端全量 **`214 passed in 52.53s`**，`compileall` 与前端 `npm run build` 通过；开发库已创建 `model_configs` 表。未用真实外部 API Key 联调。

2026-12-25 管理员工作流管理页（第 35 节）：新增 `backend/app/workflows/registry.py` 管理员查询与运维函数（全部工作流汇总、定义与版本详情、启停、版本切换、全局执行记录过滤分页与运行摘要），以及 `api/workflows.py` 六个 ADMIN 接口 `/api/v1/admin/workflows*`；普通用户访问返回 `403/40301`，不存在的工作流/版本返回 `404/40406`。`register_definition(..., preserve_state=True)` 调整为：磁盘版本已登记过且管理员已回滚到其他版本时，启动同步保留管理员的 `current_version`；仅首次发现的新版本自动成为当前版本。前端新增 `frontend/src/api/workflows.js`、`frontend/src/views/WorkflowsView.vue` 与 `/workflows` 路由，管理员侧栏入口同步到聊天、订阅、账户、Skill 管理页；页面支持工作流总览、全部工作流（含停用）、节点编排、版本历史与回滚、全局执行记录状态过滤/分页及完整运行状态弹窗。新增 `tests/test_admin_workflows.py` 4 项，后端全量 **`225 passed in 54.41s`**，`compileall -q app` 与前端 `npm run build` 通过；测试副作用 `data/logs/mcp_audit.jsonl` 已恢复；未做真实浏览器点击复测。

2026-12-26 商品客户服务 Skill（第 36 节）：新增内置 `product_cs 1.0.0`（`SKILL.md + manifest.json + scripts/adapter.py`，权限 `product:search`，默认仅 USER/ADMIN 可用，SERVICE/MCP 不暴露）。该 Skill 不绑定具体商品、不要求全量商品入库：从用户问题提取品牌、品类、型号、京东商品链接/SKU；没有型号或链接时返回 `NEED_MORE_INFO` 请用户补充；有型号或链接后按需调用百度/360 公开搜索与京东等平台域名限定检索，抓取公开商品页/说明书/问答，抓取失败时仅用足够长的搜索摘要兜底，只保留包含该型号/SKU 的候选证据，证据不足返回 `INSUFFICIENT_EVIDENCE`，不写长期知识库。Agent 增加商品使用/故障问法规则路由（“电饭煲怎么预约定时”不会因含“定时”误入订阅），商品问题只向模型暴露 `product_cs`；证据结果映射为前端参考资料，拒答时用 Skill 的确定性文案兜底，防止模型用常识补全。新增 `backend/tests/test_product_cs.py` 6 项，后端全量 **`231 passed in 55.08s`**；对 `MB-FB40Simple101` 在线试跑因只搜到 `Simple111` 而严格拒答，对 `MB-FB40Simple111` 在线试跑为 `EVIDENCE_FOUND`（1 条搜索摘要，未写库）；未做浏览器渲染在线验证、真实模型/浏览器点击复测与重启后端登记。

最近实际验证结果（按时间顺序）：
- 2026-12-26 商品客户服务 Skill 后复测：后端全量 `pytest -q` 为 **`231 passed in 55.08s`**（新增 `test_product_cs.py` 6 项：商品提取与信息不足拒答、公开证据收集且不入库、仅商品链接时按 SKU 检索并抓取商品页、无证据拒答、Agent 商品意图只路由 `product_cs` 并生成引用、缺失商品信息时确定性拒答兜底）；`python -m compileall -q app` 通过；在线直接调用 Skill：`MB-FB40Simple101` 返回 `INSUFFICIENT_EVIDENCE`（搜索结果均为 `Simple111`，未用其他型号代替），`MB-FB40Simple111` 返回 `EVIDENCE_FOUND`（1 条什么值得买摘要，候选 9、抓取 2 页、摘要兜底 1 次）；本次在线为百度安全验证、360 返回结果，`use_browser=False`，未写长期知识库。未做真实 Ollama 智能体对话、浏览器模式抓取与重启后端后的页面复测。
- 2026-12-25 管理员工作流管理页后复测：后端全量 `pytest -q` 为 **`225 passed in 54.41s`**（新增 `test_admin_workflows.py` 4 项：权限拒绝、全部工作流与版本详情、启停与版本回滚重启持久化、全局执行记录过滤/分页/详情/最近运行摘要）；`python -m compileall -q app` 通过；前端 `npm run build` 通过（新增 `WorkflowsView` 与 `api/workflows.js`）；`data/logs/mcp_audit.jsonl` 测试副作用已恢复。未做真实浏览器点击复测与重启后的在线工作流运行验证。
- 2026-12-24 归档会话查看/恢复后复测：后端全量 `pytest -q` 为 **`210 passed in 47.54s`**（扩展 `test_auth_sessions.py` 会话流用例，未新增用例数）；`compileall -q app` 通过；前端 `npm run build` 通过（`ChatView` 重新构建）；`data/logs/mcp_audit.jsonl` 测试副作用已恢复。未做真实浏览器点击复测。
- 2026-12-24 外部 LLM 网关与 API 限流后复测：`pytest -q` 为 **`210 passed in 48.21s`**（新增 `test_llm_gateway.py` 7 项、`test_rate_limit.py` 3 项）；`compileall -q app` 通过；`data/logs/mcp_audit.jsonl` 测试副作用已恢复。未使用真实外部模型 API Key 做在线联调。
- 2026-12-24 Agent 动态 Skill 自动路由后复测：`pytest -q` 为 **`200 passed in 49.75s`**（`test_dynamic_skill.py` 由 5 项增至 7 项，新增未点名自动路由与非法选择回退 NEWS 用例）；`compileall -q app` 通过；`data/logs/mcp_audit.jsonl` 测试副作用已恢复。未做真实 Ollama 路由与浏览器复测。
- 2026-12-24 会话归档交互修复后复测：前端 `npm run build` 通过（`ChatView` 重新构建）；后端无改动，沿用 198 项测试口径。未做真实浏览器连续归档点击复测。
- 2026-12-23 动态接入 Skill 后复测：`pytest -q` 为 **`198 passed in 45.92s`**（新增 `test_dynamic_skill.py` 5 项，覆盖热安装/升级重载/卸载、ZIP 路径穿越与类型校验、版本冲突与内置包保护、角色权限与 MCP 动态联动、Agent 点名路由与管理接口鉴权）；`compileall -q app` 通过；前端 `npm run build` 通过（新增 `SkillsView` 页面与管理员入口）；`data/logs/mcp_audit.jsonl` 测试副作用已恢复。未做真实浏览器上传与真实 Ollama 多步对话复测。
- 2026-12-22 Token 账本与额度控制后复测：`pytest -q` 为 **`193 passed in 42.26s`**（新增 `test_token_ledger.py` 9 项）；`compileall -q app` 通过；前端 `npm run build` 通过（新增 `AccountView` 页面与聊天/订阅页导航入口）；`data/logs/mcp_audit.jsonl` 测试副作用已恢复。验证均为离线替身与临时 SQLite，未在真实 Ollama/浏览器/开发库上执行充值或扣费验收。
- 2026-12-22 智能体订阅调度时间修复后复测：`pytest -q` 为 **`184 passed in 33.88s`**（新增 `test_schedule_parser.py` 16 项与 Agent Runtime 调度纠偏 2 项，Agent 专项 19 项）；`compileall -q app` 通过；前端 `npm run build` 通过；开发库已注册 `subscription_manage 1.3.0`，当前订阅为 id=3“小米公司信息追踪”（`interval/1d`）与 id=4“新能源汽车行业动态订阅”（`cron/0 9 * * *`，用户手动修正），均属于 user_id=2；本机 Ollama `127.0.0.1:11434` 拒绝连接，真实模型复测未执行。
- 2026-12-21 订阅删除功能复测：`pytest -q` 为 **`166 passed in 30.71s`**（新增 REST 级联删除断言、P1 Skill 删除确认/越权/级联清理 1 项、Agent Runtime 删除确认门 1 项；P1 专项 13 项、Agent 专项 17 项）；`compileall -q app` 通过；前端 `npm run build` 通过；`data/logs/mcp_audit.jsonl` 已恢复。开发库启动后已注册 `subscription_manage 1.2.0`，现有订阅为 id=1/2/3（user_id=2）。
- 2026-12-21 智能体格式异常修复后复测：`pytest -q` 为 **`164 passed in 26.71s`**（Agent Runtime 专项 16 项，新增裸 action 示例反推与无工具调用禁称已创建 2 项用例）；`compileall -q app` 通过；真实 Ollama（`qwen3.5:9b`，完整 SKILL.md 注入）单次调用返回的裸 `{"action":"create",...}` 经 `_call_llm_json` 正确解析为 `subscription_manage` 工具调用；`data/logs/mcp_audit.jsonl` 已恢复。未做重启后浏览器端到端点击复测。
- 2026-12-21 智能体实测修复后复测：`pytest -q` 为 **`162 passed in 31.77s`**（Agent Runtime 专项由 12 项增至 14 项：新增可选 `null` 清理并进入待确认预览、写操作无效后禁止声称成功，调整工具超时用例期望为 `FAILED`）；`compileall -q app` 通过；`data/logs/mcp_audit.jsonl` 已恢复。未执行真实重启后的浏览器端到端复测。
- 2026-12-20 Skill 适配器迁入包目录：`app/skills/*.py` → `packages/<skill_id>/scripts/adapter.py`，`entry` 改为 `app.skills.packages.<skill_id>.scripts.adapter:run`，4 个内置 Skill 版本统一升至 `1.1.0`；全量 `160 passed in 31.74s`，`compileall` 通过。

- 订阅专项：`8 passed`；后端全量：`115 passed in 18.07s`；
- 后端：`compileall` 语法检查通过；前端：`npm run build` 生产构建通过（订阅前端页追加后再次通过）；
- 测试使用离线搜索、模型和飞书替身，覆盖增量过滤、成功游标、无增量、失败重投、调度计算与轮询、摘要 Prompt、中断恢复、Webhook 校验/签名、接口脱敏和用户隔离；
- 本轮（后端 MVP 交接）未执行真实订阅调度、真实搜索/Ollama 或真实飞书发送；当时未提供真实 Webhook；
- 前端没有独立单元测试脚本；本轮后端交接未执行浏览器端到端测试。2026-12-19 追加的订阅前端页已用本机 Edge 无头浏览器完成冒烟测试（使用虚拟 Webhook，见第 15 节）。
- 2026-12-20 只读复核：本地再次执行 `pytest -q` 为 `117 passed`（12-19 记录的 115 为历史数字）；工作树干净（HEAD `fbfde00`）。但开发库知识库数据与文档口径不一致、定时调度无真实运行记录，详见第 16.1 节核查表。
- 2026-12-20 实施后复测（修正版）：种子文档清理并加入固定站点降级后 `pytest -q` 为 `131 passed`（工作流专项 12 项、订阅专项 8 项、种子移除 1 项、固定站点检索 7 项、编排降级新增 6 项；耗时约 19 秒）；清理后 SQLite `documents=35`/`chunks=85`、Chroma 85 向量与切片 `vector_id` 一一对应，向量检索冒烟（“京东卖什么比较好”“人工智能融资 新闻”）各返回 3 条搜索入库片段。在线冒烟 `search_fixed_sites("人工智能 融资 最新消息", per_source=1, max_pages=1)`：钛媒体 RSS 命中 1 篇候选（来源“钛媒体（站内检索）”，未写入开发库），中国新闻网滚动列表可访问（20 条候选、尝试 4 篇）但该查询无匹配。本轮未重跑真实百度/360 整链、Ollama 流式回答与飞书投递。
- 2026-12-20 并发加固后复测：`pytest -q` 为 `135 passed`（约 20 秒；订阅专项 12 项、工作流专项 12 项，其余同上）；开发库迁移校验通过（`subscription_runs.active_key` 列与 `ux_subscription_runs_active_key` 唯一索引存在，3 条既有运行 `active_key` 为 NULL、无活动占坑）；知识库现状以 13:33 CST 快照为 46 篇 / 125 切片（Chroma 125 向量，`source in ('中国新闻网','钛媒体')` 为 0）。
- 2026-12-20 P1 实施后复测：`pytest -q` 为 **`146 passed in 25.98s`**（P1 专项 12 项；订阅专项 12 项、工作流专项 12 项；`test_skill_registry.py`/`test_skill_api.py` 已去除 `cs_faq` 并覆盖新权限与 MCP 过滤）；`compileall` 通过；开发库迁移校验 `subscriptions.request_key` 列与 `ux_subscriptions_user_request_key` 唯一索引就绪，`skills` 表正好 4 个内置 Skill、无 `cs_faq`；知识库校验 `documents=49`、`chunks=137`，种子来源 0 条；本轮未发送真实飞书消息、未调用真实搜索/Ollama。
- 2026-12-20 P2 实施后复测：`pytest -q` 为 **`158 passed in 29.23s`**（新增 Agent Runtime 专项 12 项；其余 P1/订阅/工作流各 12 项不变）；`compileall -q app` 退出码 0；前端 `npm run build` 通过（`ChatView` 新增智能体开关、步骤时间线与确认卡片）；`agent_runs` 由 `create_all` 自动建表，不修改旧表。未做真实 Ollama 智能体对话与浏览器端到端验收。
- 2026-12-20 Skill 包规范对齐后复测：`pytest -q` 为 **`160 passed in 32.28s`**（新增/更新 Skill 包布局与非法包拒绝用例 2 项，Agent 专项断言系统 Prompt 含 `SKILL.md` 正文）；`compileall -q app` 退出码 0；前端无改动，沿用此前通过的 `npm run build`。`data/logs/mcp_audit.jsonl` 已恢复，未提交 Git。

完整实现、接口示例、配置和接手验收步骤见第 14 节。第 9～13 节是历史阶段记录，其中的旧测试数量和“下一步”不能替代本节当前状态。

## 2. 当前功能进度

以下状态依据代码、项目文档和本次测试整理；“已完成”表示已有最小实现，不等于全部达到最终验收标准。

| 模块 | 当前状态 | 交接说明 |
|---|---|---|
| 种子数据 | 已从知识库移除（2026-12-20） | 中国新闻网 100 篇、钛媒体 100 篇的历史种子批次（2026-12-16）已退出知识库；2026-12-18 覆盖后剩余的 10 篇种子文档（47 个切片/向量）已于 2026-12-20 删除；`data/raw/news/` 快照与 `data/raw/real_news.jsonl` 仅作历史存档，不参与检索。详见第 17 节 |
| 数据处理与 RAG | 最小闭环可用（2026-12-20 已清理种子数据） | 清洗、内容哈希去重、400 字切片、80 字重叠、BGE-M3、Chroma 链路可用；2026-12-20 清理并固定站点降级后快照为 **35 篇搜索入库文档 / 85 个切片**（文档 id 11–45），随后随真实对话与测试运行自然增长，本轮 P1 校验为 **49 篇 / 137 个切片**（无种子来源，以实际查询为准）；`python -m app.rag.collectors --remove-seed` 可幂等清理残留种子文档。详见第 17 节 |
| 检索与引用 | 已完成第一版 | 相似度阈值、候选池、同文档/同链接去重；只展示回答正文实际引用的来源 |
| 检索决策 | 已完成第一版（含固定站点降级） | 非商品问题强命中才直接回答；商品问题强制重新检索；平台空结果回退通用搜索；**百度、360 与平台检索均无可用结果（搜索为空、全部引擎失败或抓取后无可入库片段）时，非商品问题降级到中国新闻网、钛媒体固定站点公开列表 / RSS / 栏目页按关键词查找文章并入库回查（`fixed_site_search`，来源“中国新闻网（站内检索）”/“钛媒体（站内检索）”）；两个固定站点也无匹配或搜索被禁用时回答“检索暂时失败”；商品/价格问题不走固定站点降级，订阅增量检索不降级；不复用低置信度本地旧片段**（第 17.2 节） |
| 通用搜索 | 已缩减为纯爬虫 | 只保留百度/360 搜索引擎爬虫，百度优先、360 兜底；无搜索 API 或元搜索提供方 |
| 网页抓取 | 已完成第一版 | 普通 HTTP、公开地址检查、robots、正文抽取、原始快照；可回退无头浏览器与达标搜索摘要 |
| 电商平台适配 | 已完成公开搜索版 | 京东、淘宝/天猫、拼多多选择与商品 URL 过滤；不等于官方实时商品数据接口 |
| 认证与会话 | 已完成第一版并支持归档查看/恢复（2026-12-24） | JWT 注册、登录、me；会话列表（默认 `ACTIVE`，支持 `include_archived=true` 与 `status=ACTIVE|ARCHIVED` 筛选）、新建、详情、重命名、归档、恢复（`POST /sessions/{id}/restore`，幂等、`updated_at` 不变）、消息分页；按用户隔离；归档会话可只读查看但不能继续对话；注册时同事务创建 Token 账户并发放初始额度（`INITIAL_TOKEN_GRANT` 默认 100000）；前端聊天页侧栏提供“最近会话/已归档”Tab、归档只读提示与恢复按钮 |
| 对话 | 最小链路已完成 | `/api/v1/chat/stream` 流式输出，最近 6 条基础历史进入模型，检索与工具摘要写入消息 `tool_calls`；进入检索/创建消息前按当前模型倍率预扣 Token，余额不足返回 429/42902 且不落消息；正常结束按实际 prompt/completion usage 与模型倍率结算，失败/取消无 usage 时回滚预扣（第 27、33 节） |
| MCP | 最小版本已完成 | 同进程 `/mcp`；API Key、限流、审计；`skill_list`、`skill_invoke` 动态 Skill 入口；`skill_list` 只返回 `data_scope != "self"` 且 `SERVICE` 有权限的 Skill（当前 `news_search`、`subscription_search`），不暴露订阅管理与消息推送 |
| 前端 | 登录、聊天、订阅、账户、Skill 与工作流管理页已完成 | Vue 3 + Vite；聊天页默认保持原 SSE，可开启“智能体模式”调用 `/api/v1/agent/run` 并展示步骤时间线与待确认卡片；订阅页支持创建、编辑、启停、立即执行、删除与失败重投；`/account`“账户与额度”页展示余额/冻结/流水，ADMIN 账号额外显示模拟充值、账户列表、用户流水、对账与“模型计费配置”面板（当前生效模型、增删改输入/输出倍率与启停）；`/skills`“Skill 管理”页仅 ADMIN 可见；`/workflows`“工作流管理”页仅 ADMIN 可见（总览、全部工作流含停用、节点编排、版本历史回滚、全局执行记录过滤分页与运行状态弹窗）；生产构建通过 |
| 论文准备 | 目录与文献工作稿已完成 | 48 条参考文献已逐条核验；`docs/thesis-outline.md` 已更新至 v1.8（2026-12-20，补充 P1 两个新 Skill 与 `cs_faq` 删除；知识库仅搜索入库、通用搜索无可用结果时降级到中国新闻网/钛媒体固定站点并入库）；`毕业论文.docx` 仍是 48KB、v1.1（2026-12-17）目录与参考文献工作稿，落后于 docs v1.8，正文与实验结果仍需继续完成 |
| Skill Registry | 第一版已完成（2026-12-23 动态接入与数据库化角色权限） | `packages/<skill_id>/{SKILL.md,manifest.json,scripts/adapter.py}`（frontmatter 与 manifest 校验一致、入口必须位于本包 `scripts/`，正文作为 `instructions` 注入 Agent Prompt；内置 Skill 版本 `1.1.0`）、版本/回滚、按角色权限、启停、Schema、超时、审计；**动态接入**：ADMIN 可上传 ZIP 在线安装/升级/卸载，源码级热加载适配器即时生效，ZIP 校验路径穿越/加密/类型/体积/数量；`skill_role_policies` 支持动态覆盖 USER/SERVICE 权限并立即驱动调用、Agent 与 MCP。详见第 21、22、28 节 |
| 商业 Skill | 已实现 `news_search 1.1.0`、`subscription_search 1.2.0`、`subscription_manage 1.3.0`、`notification_push 1.1.0`、`product_cs 1.0.0` | 共 5 个业务 Skill；历史骨架 `cs_faq` 已删除（代码、manifest、测试与开发库记录）。`subscription_search` 负责订阅增量证据采集（搜索/抓取入库/回查后按已推送游标与时效过滤，最多 3 条）；`subscription_manage`/`notification_push` 为 `data_scope=self`、`confirm` 确认门、不接收 Webhook/密钥、REST 可调用但 MCP 不暴露；`subscription_manage 1.3.0` 明确固定时刻必须用 Cron，并由 Runtime 对“每天早上 9 点”等中文时刻做确定性纠偏；`subscription_manage 1.2.0` 的 `delete` 动作确认后彻底删除订阅及其运行/投递记录；`product_cs 1.0.0` 为通用商品客户服务（权限 `product:search`、`public`），动态识别型号/链接并按需公开检索，信息或证据不足时拒答，不写长期知识库（第 36 节）。核心 `competitor_search`、`channel_search` 尚未实现（设计见第 16.3 节） |
| 商品客户服务 | `product_cs 1.0.0` 已实现（离线 + 在线单次验证） | 不绑定具体商品、不要求全量入库：从问题提取品牌/型号/商品链接/SKU；信息不足返回 `NEED_MORE_INFO`；按需公开搜索与京东等平台域名限定检索，抓取公开页面或搜索摘要兜底，只保留包含该型号/SKU 的证据；证据不足返回 `INSUFFICIENT_EVIDENCE`。Agent 对商品使用/故障问法规则路由到该 Skill，证据映射为参考资料，拒答采用确定性文案兜底。未调用京东官方接口、未绕过登录/验证码，不采集订单个人信息；评论/问答仅作补充（第 36 节） |
| Agent 多步工具循环 | 已实现 P2（2026-12-20，2026-12-21/22 修复实测问题，2026-12-23 增加动态 Skill 点名路由，2026-12-24 增加动态 Skill 自动路由，离线验证） | `app/agent/intent.py` + `runtime.py`：规则路由（SUBSCRIPTION / UNSUPPORTED / SKILL / NEWS），最多 6 轮工具循环与 120 秒总超时；写操作首次强制 `confirm=false` 进入 `WAITING_CONFIRMATION`，用户确认后 `confirm=true` 重放；`agent_runs` 持久化步骤与待确认项；`/api/v1/agent/run`、`/api/v1/agent-runs*`；NEWS 委托 `business_news`，UNSUPPORTED 固定回答；用户明确点名动态安装 Skill 的 `skill_id` 或名称时进入通用工具循环（`SKILL` 意图，工具清单按授权动态加载）；**2026-12-24 起未点名且存在已授权动态 Skill 时，先由轻量 LLM 路由从候选中自动选择 0～3 个 Skill，命中进入 `SKILL` 循环、未命中/非法/失败回退 `business_news`，路由调用计入 Token 用量，结果写入 `state.route`**；原 `/chat/stream` 保持原行为（SSE `run_id=null`），前端新增默认关闭的智能体模式开关。2026-12-21 修复可选参数 `null` 校验失败、写操作失败后编造成功与 SKILL.md 裸 action 示例导致的格式异常；2026-12-22 在订阅 create/update 前把“每天早上 9 点”等中文固定时刻确定性纠偏为 Cron（第 26 节），详见第 20、23、24、26、28、30 节 |
| 工作流引擎 | 第一版已完成并增加记忆节点与管理员管理接口 | 定义/版本、持久化、条件分支、重试、失败与人工等待状态、运行记录、`memory`；2026-12-25 新增 ADMIN 工作流列表/详情/启停/版本回滚/全局运行记录接口与 `/workflows` 页面，版本回滚重启同步保留；人工恢复和取消接口待做 |
| 商业资讯工作流 | `1.1.0` 用户确认验收通过 | `business_news` 固定 `ingest=true`，搜索、入库、回查、证据分支、引用回答、相关性追问和成功消息落库；在线验收依据用户反馈，快照待归档 |
| 竞品工作流 | MVP 实施设计已细化，代码未实现 | 下一条为 `competitor_analysis`；2～4 实体、默认 3 维度、最多 12 次搜索、证据矩阵和专用 Prompt；当前工作流总数已达到 2 条（`business_news` + `subscription_digest`），但竞品分析本身仍未实现 |
| 渠道工作流 | 初步设计，代码未实现 | 竞品完成后扩展 `channel_analysis` |
| 订阅摘要工作流 | `1.1.0` 已实现（离线验证） | `subscription_search` → `has_new_evidence` → `subscription_digest_v1` / `no_change`；无新增证据时 `NO_CHANGE`，不调用模型、不推送；成功推进已推送文档游标。实际文件与库中为 `1.1.0`，比 12-19 交接文本所写 `1.0.0` 多出 `lookback_days` 时效过滤（库内 `workflow_runs` 同时有 1.0.0 与 1.1.0 历史记录） |
| 商业订阅与定时调度 | 后端 MVP 已实现（离线验证；用户口头确认真实验收） | 订阅 CRUD、启停、彻底删除（级联清理运行/投递记录，执行中拒绝）、interval/cron、时区、手动执行、15 秒数据库轮询、运行与投递记录、增量游标、失败重投、`active_key` 并发占坑与 `subscriptions.request_key` 幂等迁移；当前单实例、仅 `NEWS` 主题。库内历史运行均为 `MANUAL`，尚无 `SCHEDULED` 真实记录；当前开发库订阅为 id=3“小米公司信息追踪”（`interval/1d`）与 id=4“新能源汽车行业动态订阅”（`cron/0 9 * * *`，用户手动修正），均属于 user_id=2。`subscription_manage`/`notification_push` 已封装为 Skill 并经 P2 Agent 智能体模式接入对话；前端支持停用与彻底删除 |
| 第三方消息推送 | 飞书适配器已实现（离线验证；用户口头确认真实验收） | 飞书自定义机器人 Webhook、纯文本、签名校验、Fernet 加密与掩码、投递失败重试、`claim_delivery` CAS、测试消息固定模板 + 60 秒冷却；库内存在 1 条 2026-12-19 19:13 CST 手动投递 `SUCCEEDED` 记录（`attempt_count=3`、`response_summary=success`、目标掩码 `****oken`）；脱敏证据待归档；钉钉/企业微信未实现 |
| 传统售后客服 | 订单/工单/人工转接仍移出本期核心范围 | 历史实验骨架 `cs_faq` 已于 2026-12-20 删除；FAQ、订单、工单和转人工不再作为本期必做内容。2026-12-26 新增的 `product_cs` 仅处理“具体商品怎么用/故障”的公开资料问答，不等同于订单售后与工单系统 |
| 混合检索 | 尚未实现 | BM25、向量、RRF 对比是实验必做；重排可降级 |
| 额度与 Redis | Token 账本、模型差异化计价与 API 级内存限流已实现；Redis 预扣/多实例限流尚未实现 | 已实现 `token_accounts`、`token_ledger`、`token_holds`、`model_configs` 四张表与 `services/token_ledger.py`、`services/model_configs.py`：条件 UPDATE 原子预扣、按实际 usage 与模型倍率结算（多退少补）、失败/取消整笔回滚、管理员模拟充值幂等、对账；新用户初始赠送 100000 Token，单次 LLM 调用预扣按当前模型倍率加权 `llm_num_ctx + llm_max_tokens` 向上取整，未配置模型回退 1:1；已接入聊天 SSE、工作流 LLM 节点、Agent 工具循环与自动路由；新增 `/account/balance` 等 6 个接口、ADMIN `/admin/models` 4 个配置接口与前端账户页。2026-12-24 新增 `app/core/rate_limit.py` 进程内滑动窗口限流，聊天/工作流/Agent/立即执行订阅共用 `llm` 桶（默认 60 次/60 秒），超限返回 429/42901 + `Retry-After`（第 31 节）。Redis Lua 预扣、多实例共享限流与 MySQL 迁移压测仍待做 |
| 模型网关 | 已支持本地 Ollama 与外部 OpenAI 兼容模型切换及模型差异化计价（2026-12-24/25，离线验证） | `LLMGateway` 支持 `LLM_PROVIDER=auto/ollama/external`，`auto` 仅在配置 `EXTERNAL_LLM_BASE_URL` 与 `EXTERNAL_LLM_MODEL` 时启用外部模型；外部 `/chat/completions` 支持非流式与 SSE 流式、Bearer API Key、`stream_options.include_usage`、超时与错误映射，usage 缺失时按字符估算；流式/非流式 usage 走 Token 账本并按当前模型输入/输出倍率结算。`model_configs` 可按 `(provider, model_name)` 配置输入/输出倍率并启停；未配置/停用回退 1:1。当前模型提供方与模型名仍由 `LLM_PROVIDER`/外部配置/`OLLAMA_MODEL` 决定，配置表只控制计价与启停，不保存 API Key，也不自动切换运行时默认模型。未做真实外部 API 联调 |
| 管理后台 | 管理后台最小功能已实现（2026-12-25 补齐工作流管理页） | 前端账户页内置 ADMIN 面板：模拟充值、账户列表、用户流水、单用户对账、模型计费配置（当前生效模型提示、配置列表、新增/编辑/删除、启用状态）；`/skills`“Skill 管理”页（仅 ADMIN 可见入口）：上传 ZIP 安装/升级、包列表、启停、卸载、USER/SERVICE 权限勾选保存；`/workflows`“工作流管理”页（仅 ADMIN 可见入口）：全部工作流（含停用）、当前定义与节点编排、版本历史回滚、启停、全局执行记录状态过滤/分页与完整运行状态弹窗；评测管理页尚未实现 |
| 正式评测 | 尚未开始建集 | 需要 150～200 题及 E1～E6 实验记录；当前示例数据只是离线 fixture |
| 最终部署 | 未完成新机器验收 | 当前开发环境不依赖 MySQL/Redis/Docker；最终仍需按范围文档验证 |

## 3. 百度搜索问题与当前方案

### 3.1 原问题

原 `CrawlSearchProvider` 只支持 `so360`，传入 `baidu` 会直接报“不支持”。百度结果页还存在两个特殊点：

1. 标题链接通常是 `www.baidu.com/link?...`，需要跟随 302 才能取得真实文章 URL；
2. 非标准 `rn` 数量参数可能让页面只返回百科或聚合卡片，因此当前只传 `wd`，在本地按 `limit` 截取结果。

### 3.2 已实现方案

`backend/app/search/baidu.py` 现在实现 `BaiduCrawlProvider`，不再包含百度官方 API 代码。处理流程为：

```text
GET https://www.baidu.com/s?wd=<查询词>
  → 解析 div.result
  → 提取标题、摘要、来源、相对发布时间
  → 对百度 /link 最多跟随 3 次跳转
  → 校验最终 HTTP(S) 公开地址并去重
  → 返回 SearchResult(engine=baidu)
```

默认 `SEARCH_ENGINES=baidu,so360`，现有 `search_web` 会逐个引擎调用：百度失败时记录错误并继续 360；两个引擎都有结果时按名次交错合并并按链接去重。平台过滤、网页抓取、入库、回查和 MCP 继续复用原流程。

已覆盖的离线场景：

- HTML 标题、摘要、来源和相对时间解析；
- 百度跳转链与最大跳转次数；
- 重复 URL 过滤；
- 无客户端时只保留直接公开 URL；
- 安全验证与 HTTP 错误；
- `CrawlSearchProvider` 百度分发；
- 百度失败后 360 返回结果；
- `SEARCH_PROVIDER=baidu` 也映射到爬虫提供方。

### 3.3 当前配置与验证

`backend/.env` 和 `backend/.env.example` 均为：

```dotenv
SEARCH_ENABLED=true
SEARCH_PROVIDER=crawl
SEARCH_ENGINES=baidu,so360
COMMERCE_SEARCH_ENGINES=baidu,so360
```

修改配置后重启后端。在 `backend` 目录单独验证百度：

```powershell
.\.venv\Scripts\python.exe -m app.search.service "人工智能 融资" --engines baidu --per-engine 3
```

2026-12-19 较早实测返回 3 条结果，示例真实目标包括 `https://m.gasgoo.com/news/70481487.html` 和百家号文章 URL；返回字段包含 `engine=baidu`、摘要、来源和 `published_hint`。本次搜索层缩减后以 `--per-engine 2` 低频复测一次，百度返回安全验证/访问限制，未连续重试或绕过验证。因此此前成功只证明爬虫曾真实可用，本次在线复测未通过；离线解析、失败回退和全量回归均已通过。

### 3.4 只使用 360

```dotenv
SEARCH_PROVIDER=crawl
SEARCH_ENGINES=so360
COMMERCE_SEARCH_ENGINES=so360
```

修改后重启后端。无需配置任何百度搜索 Key。

### 3.5 风险与未完成的验收

- 百度 `robots.txt` 禁止通用爬虫。当前实现是按用户选择加入的**实验性例外**，不代表该限制消失；正式部署和论文实验前必须重新评估站点条款与合规要求。
- 百度 HTML 结构可能随时变化，安全验证、访问控制和链接跳转都可能导致空结果；不绕过验证码、登录或访问控制。
- 百度结果解析需要额外请求跳转链接，数量越多延迟越高；当前复用 `SEARCH_FETCH_DELAY_SECONDS` 控制跳转请求频率。
- 文章正文抓取仍执行原有 robots、公开地址和内容检查；搜索成功不等于正文一定能入库。
- 已验证“真实百度搜索返回结果”，尚未完成一次“百度 → 正文抓取 → 入库 → 回查”的端到端在线验收。
- 搜索引擎 HTML 结构和访问策略不受项目控制，纯爬虫方案没有可用性 SLA；应保留失败可见性和低频复测，不为追求成功率绕过验证码或访问控制。

## 4. 搜索层缩减改动清单（此前阶段）

### 已删除的实现、测试与部署文件

- `backend/app/search/serpapi.py`：第三方搜索 API 提供方；
- `backend/app/search/searxng.py`：自建元搜索提供方；
- `backend/tests/test_searxng_provider.py`：对应提供方测试；
- `docs/searxng.md`：独立部署与切换说明；
- `deploy/searxng/settings.yml`：部署样例；空目录已一并移除。

### 保留并调整的代码与测试

- `backend/app/search/baidu.py`、`crawl_search.py`：保留百度/360 HTML 爬虫与引擎分发，不改动解析和访问控制逻辑；
- `backend/app/search/service.py`：提供方仅接受爬虫及其兼容别名，保留多引擎失败继续、交错合并和 URL 去重；
- `backend/app/search/__init__.py`：只导出公共搜索类型、百度爬虫和 360 爬虫；
- `backend/app/core/config.py`、`backend/.env`、`backend/.env.example`：删除废弃提供方的 URL、Key 配置，保留 `crawl + baidu,so360`；
- `backend/app/rag/orchestrator.py`、`backend/app/mcp_server/server.py`：更新搜索能力说明，业务 REST 接口与 MCP 服务保持原样；
- `backend/tests/test_search_service.py`：删除第三方搜索 API 测试，保留多引擎合并去重、单引擎失败继续、全部失败和未配置分支；
- `backend/tests/test_crawl_search.py`：仅验证爬虫提供方和未知提供方报错；
- `backend/tests/test_search_orchestrator.py`：未配置场景改为通用搜索错误，不再依赖特定搜索 Key；
- `backend/tests/test_baidu_provider.py`：百度 HTML、跳转、异常和 360 回退测试全部保留。

### 更新文档

- `README.md`、`backend/README.md`：当前搜索能力、配置、测试数量和风险；
- `docs/scope.md`：新增搜索层缩减记录，明确取代历史可选提供方；
- `docs/architecture.md`、`docs/architecture-v2.html`、`docs/api.md`：架构、流程与 MCP 参数改为仅百度/360 爬虫；
- `docs/experiments.md`：E6 改为仅百度、仅 360 和百度优先 360 兜底对照；
- `docs/thesis-outline.md`、`data/README.md`：同步论文技术路线和搜索快照说明；
- `docs/README.md`：移除已删除部署文档的索引；
- `docs/handoff.md`：本交接文档。

当前目录已初始化 Git 仓库，已有本地提交；本阶段订阅实现和文档修改仍在工作树中，尚未提交。接手后请先检查 `git status`，不要丢弃未提交变更。

## 5. 启动与测试

### 5.1 后端

```powershell
cd backend
# 首次或换机器时：
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env

# 准备 Ollama 模型：
ollama list
ollama pull qwen3.5:9b

# 启动：
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

健康检查：`http://127.0.0.1:8000/health`；Swagger：`http://127.0.0.1:8000/docs`。必须使用项目 `.venv` 的解释器，避免全局 Python 缺少 Chroma 等依赖。

### 5.2 前端

后端保持运行，另开终端：

```powershell
cd frontend
npm install
npm run dev
```

演示账号为 `demo / demo-password`，首次登录会自动注册；也可以注册新账号。

### 5.3 验证命令

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q app tests

cd ..\frontend
npm run build
```

本次结果：后端 115 项通过，语法检查通过，前端构建通过；其中商业资讯工作流专项 12 项、订阅专项 8 项通过。2026-12-20 只读复核时再次执行 `pytest -q` 为 `117 passed`（工作流专项仍 12 项、订阅专项 8 项），本轮未重新执行 `compileall` 与前端构建（未改代码）。前端 `package.json` 当前只有 `dev`、`build`、`preview`，没有单元测试命令。工作流测试可用 `.\.venv\Scripts\python.exe -m pytest -q tests/test_business_workflow.py` 单独运行，订阅专项可用 `.\\.venv\\Scripts\\python.exe -m pytest -q tests/test_subscriptions.py` 单独运行；这些测试不访问真实搜索引擎、Ollama 或飞书。

## 6. 已知风险与注意事项

1. 百度和 360 连续访问都可能出现访问异常或验证码，应降低频率、冷却后复测，不做绕过。
2. 百度爬虫是 robots 规则下的实验性例外，正式使用须单独评估；不能把一次成功当作长期稳定保证。
3. 京东桌面页可能跳频控页，淘宝/天猫商品页可能跳登录页；京东移动页曾可通过无头浏览器取得正文，但不保证持续有效。
4. 拼多多在公开索引中通常没有商品详情结果；实时价格、SKU、库存和销量需要官方授权接口。
5. 搜索摘要只是受限证据，来源必须保留“（搜索摘要）”，不能冒充完整正文。
6. 搜索失败必须显示“检索暂时失败”，不能误报成“没有资料”或伪造引用。
7. 重跑种子采集前先停止后端，避免多进程同时写嵌入式 Chroma；`--replace` 会清理知识库 documents、chunks 和向量。
8. `JWT_SECRET`、`MCP_API_KEY` 等开发占位值部署前必须更换；不要提交 `.env`。
9. Skill Registry 与商业资讯工作流已有第一版，但当前聊天仍走原 RAG 编排；完整 Agent 多步循环尚未实现，不能把独立 Skill/工作流调用当作聊天已自动接入。
10. `business_news` 是独立非流式接口；传入本人 ACTIVE `conversation_id` 时读取最近 6 条历史并在成功后写入本轮消息，不传时无状态运行，不自动创建会话。人工节点能进入等待状态，但恢复和取消接口尚未提供。
11. 当前相关性是明确指代、纯省略与词面 Dice 阈值组成的轻量规则，不是语义模型；复杂跨轮指代仍可能误判，应通过后续评测集验证。12 项工作流专项测试均为离线替身测试；商业资讯在线验收已由用户确认通过，但运行快照未归档。
12. 历史实验骨架 `cs_faq` 的适配器、manifest、测试与开发库记录已于 2026-12-20 删除（见第 19 节）。根据指导老师口径，传统 FAQ、订单、工单不再属于本期核心范围，不能把旧的“客服暂缓”记录继续当作当前需求。
13. 当前超时控制针对只读搜索/检索 Skill；线程超时后无法强制终止。订阅运行已使用 `subscription_id + scheduled_at` 唯一键与 `active_key` 活动运行唯一占坑，投递使用独立幂等键与 `claim_delivery` CAS，但跨进程并发保护仍依赖单后端实例，不能把超时直接当作未执行，也不能声称端到端 exactly-once。
14. 竞品、渠道仍只有设计文档；订阅、调度和飞书投递已实现后端 MVP（见第 14 节）及 P1 Skill 封装（第 19 节），用户已口头确认真实验收，但脱敏 `SCHEDULED`/重启恢复证据与竞品/渠道订阅尚未完成；订阅前端页已实现（见第 15 节）；第三方 Webhook 是消息投递接口，不是搜索 API。
15. 订阅调度仅支持单后端实例。单进程内并发已由 `subscription_runs.active_key` 唯一索引与 `claim_delivery` 投递 CAS 防重（2026-12-20，第 18 节），但仍没有跨进程数据库租约或分布式投递锁；多后端进程会各跑一个调度器，因此部署必须保持单进程，不能把单进程并发约束当作多实例协调。
16. `DELIVERY_ENCRYPTION_KEY` 为空时由 `JWT_SECRET` 派生 Fernet 密钥；修改 `JWT_SECRET` 会导致既有 Webhook 密文无法解密。正式环境应显式配置独立密钥并备份。

## 7. 建议的接手顺序

> 以下顺序已由 2026-12-20 第 16 节更新；详细接口、文件与验收用例以第 16 节为准。

1. **P0 收口（12/20–12/23）**：知识库清理、固定站点降级与文档统一已于 12-20 完成（已删除固定来源种子文档，知识库只保留搜索/固定站点入库文档，见第 17 节）；并发加固已于 12-20 完成（`active_key` 活动运行占坑 + `claim_delivery` 投递 CAS + schema 迁移，见第 18 节）；用户已口头确认订阅真实验收，剩余：归档脱敏证据——`SCHEDULED` 定时触发、`next_run_at` 推进/不重复、重启中断恢复、失败只重投（见 16.2.2）；
2. **P1 Skill 封装（12/24–1/10）——已于 12-20 提前完成，见第 19 节**：`subscription_manage 1.0.0`、`notification_push 1.0.0`、按角色授权、MCP `skill_list` 过滤 self 类 Skill、`subscriptions.request_key` 幂等迁移、`cs_faq` 删除与 12 项离线测试均已完成（全量 `146 passed`）；剩余仅需重启本机后端使新 Skill/迁移代码生效并做一次 REST 冒烟；
3. **P2 Agent 多步工具循环（1/11–1/25）——已于 12-20 完成，见第 20 节**：规则意图路由、`/api/v1/agent/run`、`agent_runs` 持久化、写操作确认门、前端“智能体模式”与 12 项离线测试已完成（全量 `158 passed`）；`business_news` 作为资讯意图路由目标复用，原 `/chat/stream` 保持不变；剩余本机重启后端后做一次真实 Ollama 智能体对话冒烟与浏览器端到端演示；
4. **范围关卡风险确认**：竞品/渠道按指导老师最新口径暂缓，但 `docs/scope.md` 1/31 关卡仍写“≥3 个商业 Skill、≥2 条分析工作流”。需与老师确认暂缓是否覆盖该关卡：若仍要求，立即按第 13 节与 `docs/architecture.md` 5.3.1 实施 `competitor_search` + `competitor_analysis`；若维持暂缓，在论文相关章节与“未来工作”记录范围调整；
5. **P3 评测与平台（1/26–2/20）**：按 16.5 建立 150–200 题评测集与 E1/E2/E3/E6/E7 实验、混合检索（BM25/RRF，重排可选）、Token 账本与 Redis、MySQL 迁移验证、管理后台（时间不足可砍）；12-31 前同步刷新 Word 论文工作稿；
6. 按 2027-02-28 功能冻结约束控制范围；所有未在真实环境验证的能力不得写成已验收。

## 8. 交接验收清单

- [ ] 新机器按文档启动后端，`/health` 返回正常；
- [x] 2026-12-20 只读复核：`pytest -q` 为 `117 passed`（工作流专项 12、订阅专项 8），git 工作树干净；当时未改业务代码、未发送第三方消息；
- [x] 2026-12-20 知识库口径调整（用户决策）：删除 10 篇中国新闻网/钛媒体种子文档及其 47 个切片/向量，只保留搜索入库文档；`documents=35` / `chunks=85` / Chroma 向量 85 与切片 `vector_id` 一一对应、无种子元数据残留；README、backend/README、data/README、architecture、experiments、scope、thesis-outline、api、handoff 已统一口径（第 17 节）；
- [x] 2026-12-20 固定站点降级（用户澄清口径）：检索链路为本地知识库 → 百度优先、360 兜底的通用搜索（百度/360 结果按名次交错合并）→ 百度、360 与平台检索均无可用结果（为空、全部引擎失败或抓取后无可入库片段）时，非商品问题到中国新闻网、钛媒体固定站点公开列表 / RSS / 栏目页按关键词匹配文章并入库回查（`fixed_site_search`，来源“中国新闻网（站内检索）”/“钛媒体（站内检索）”）；两个固定站点也无匹配或搜索被禁用时回答“检索暂时失败”；商品/价格问题不走固定站点降级，订阅增量检索不降级；上一轮误加的本地知识库低置信度片段兜底（`kb_fallback`）已撤回；后端 `pytest -q` 为 `131 passed`（工作流专项 12、订阅专项 8、种子移除 1、固定站点检索 7、编排降级 6）；钛媒体 RSS 在线冒烟命中 1 篇候选（未写库）；未重跑真实百度/360 整链、Ollama/飞书（第 17 节）；
- [ ] P0：真实飞书手动投递证据已确认并脱敏归档（库内 `deliveries.id=1` 记录待确认），且存在至少 1 条 `trigger_type=SCHEDULED` 的到期自动运行记录，`next_run_at` 正确推进、不重复触发（16.2.2）；
- [ ] P0：进程重启后 `RUNNING` / `SENDING` 中断恢复符合预期并已人工核对；失败投递重试不新增 `workflow_run`（16.2.2）；
- [x] P0：`subscription_runs` 活动运行唯一占坑（`active_key` + `ux_subscription_runs_active_key`）、`deliveries` 投递 CAS（`claim_delivery`）与 `ensure_runtime_schema` 轻量迁移已于 12-20 实现；离线测试覆盖并发手动执行（仅 1 个成功、另 409）、并发重试（仅发送 1 次、`attempt_count` 只加 1）、`claim_delivery` 对 `SUCCEEDED/SENDING` 返回语义、终态清空后可再次执行；全量 `pytest -q` 为 `135 passed`，订阅专项 12 项（第 18 节）；尚未在真实多请求并发与重启场景下人工复验；
- [x] P1：`subscription_manage 1.0.0`、`notification_push 1.0.0` 已注册并可由 USER 经 REST 调用（尚待 P2 接入 Agent 对话）；只操作本人已保存目标、不接收 Webhook/密钥参数、输出与审计不含密文；MCP `skill_list` 不列出 self 类 Skill 且 `skill_invoke` 拒绝调用；`cs_faq` 已删除；`subscriptions.request_key` 幂等迁移就绪；离线测试 12 项通过，全量 `146 passed`（第 19 节）；
- [x] P2：`POST /api/v1/agent/run` 支持规则意图路由、最多 6 轮工具循环、重复调用去重、写操作确认门、`agent_runs` 按用户隔离、成功/待确认运行写入会话消息；新增 12 项离线测试与前端“智能体模式”开关、步骤时间线、确认卡片，`compileall` 与 `npm run build` 通过（第 20 节）；
- [ ] P3：150–200 题评测集与 E1/E2/E3/E6/E7 结果目录可复现；Token 账本/Redis/MySQL 若未完成则记录为未来工作（16.5）；
- [ ] Ollama 模型和 BGE-M3 本地缓存可用；
- [x] 后端 115 项测试通过，语法检查与前端构建通过（2026-12-19 本地复跑）；其中订阅专项 8 项通过，均为离线测试；订阅前端页已完成构建与浏览器冒烟测试（见第 15 节）；
- [ ] 订阅摘要推送后端 MVP 通过真实飞书在线验收：订阅创建/掩码、立即执行、`NO_CHANGE`、投递失败重试、15 秒调度和重启恢复均有记录；
- [ ] 登录、新建会话、流式问答和来源展示可用；
- [ ] USER 可查看并调用 `news_search`、`subscription_search`、`subscription_manage`、`notification_push`（`cs_faq` 已删除），ADMIN 可注册、启停、回滚版本并查看调用审计；
- [ ] `competitor_search` 已注册并可由 REST/MCP 调用；两个实体默认三维度搜索不超过 6 次，超过 12 次预算在搜索前拒绝；
- [ ] 实体不足时不搜索、不调用模型；证据归属通过实体/维度校验，交叉报道不会错配公司；
- [ ] 竞品报告按实体和维度生成实际引用，部分缺失明确区分 `MISSING`、`SEARCH_FAILED` 和 `DATE_UNKNOWN`，不生成无依据结论；
- [ ] `competitor_analysis` 的运行矩阵、引用、消息落库和用户隔离通过离线测试，并完成一次真实搜索 + Ollama 在线验收；
- [ ] 创建订阅后可立即执行，进程重启后调度配置仍在，到点运行不重复；
- [ ] 至少一种第三方平台收到真实分析报告，推送失败只重试投递且不泄露 Webhook/密钥；
- [ ] 停用 Skill 后重启后端仍保持停用，重新启用后恢复；
- [ ] MCP 工具列表、鉴权、知识库检索、Web 搜索、`skill_list` 和 `skill_invoke` 可用；
- [ ] `GET /api/v1/workflows` 可见 `business_news 1.1.0` 与 `subscription_digest 1.1.0`；
- [ ] 同一会话中，“这家公司……”和“宁德时代呢”能携带历史并使用拼接检索词；切换到“请介绍一下百度”时只检索新问题且模型不接收旧历史；
- [ ] 成功工作流运行后，既有会话增加本轮 user/assistant 消息并关联 `run_id`；失败、人工等待、归档或越权会话不产生异常写入；
- [ ] 无搜索 API Key 时，百度爬虫返回原网页结果；百度失败后 360 能继续返回结果；
- [x] `business_news` 真实搜索、正文抓取入库、回查和 Ollama 引用回答已由用户确认验收无问题（2026-12-19；`run_id` 与验证快照待补充归档）；
- [ ] 无证据运行不调用模型，返回明确说明；失败运行保留节点错误，运行记录不能跨普通用户读取；
- [ ] 只配置 `crawl + so360` 时原有 SSE 链路仍可用；
- [ ] 所有真实密钥仅保留在接收人的安全环境，不进入交接文档或版本库。


## 9. Skill Registry 阶段交接（历史记录；新业务口径见第 11 节）

### 9.1 本阶段完成内容

- 数据表：新增 `skills`、`skill_versions`、`tool_calls`，开发环境启动时由 `init_db()` 幂等创建；保留当前版本指针与完整历史 manifest。
- 注册执行器：`backend/app/skills/registry.py` 提供注册、列表、详情、启停、版本切换、Schema 校验、权限、超时、执行与审计。
- （历史记录）该阶段内置 Skill：`news_search` 复用纯百度/360 搜索和可选抓取入库；`cs_faq` 只检索客服/FAQ 分类文档（`cs_faq` 已于 2026-12-20 删除，见第 19 节）。
- REST：`backend/app/api/skills.py` 挂载 `/api/v1/skills`，USER 可查看和调用启用项，ADMIN 管理注册、启停、版本与审计。
- MCP：新增 `skill_list`、`skill_invoke`，与 REST 共用 Registry；已有知识库和搜索工具保持不变。
- 动态加载：`backend/app/skills/manifests/*.json` 在启动时登记；只允许加载已部署的 `app.skills.<module>:<function>`，API 不上传代码。
- 状态保护：重启加载内置 manifest 不会把管理员停用的 Skill 重新启用；版本回滚只改变当前版本指针，不删除历史。
- 测试：新增 `test_skill_registry.py`、`test_skill_api.py` 共 13 项，覆盖成功、失败、超时、权限、版本、重启状态、REST 和 MCP；该 Skill 阶段全量 95 项通过，后续 101 项阶段结果见第 10 节，当前 107 项结果见第 12 节。

### 9.2 常用验收入口

启动后端后，先登录获取 JWT，然后访问：

```text
GET  /api/v1/skills
GET  /api/v1/skills/news_search
POST /api/v1/skills/news_search/invoke
POST /api/v1/skills/subscription_search/invoke
# 2026-12-20 更新：cs_faq 已删除；当前另有 subscription_manage / notification_push，见第 19 节
```

调用请求体示例：

```json
{
  "arguments": {
    "query": "最近人工智能行业融资事件",
    "limit": 3,
    "ingest": false
  }
}
```

`news_search` 默认 `ingest=false`，只搜索、不写入知识库；需要验证完整链路时改为 `true`。真实搜索可能遇到验证码或访问异常，离线单元测试不会访问搜索引擎。

管理员接口：

```text
POST /api/v1/skills/{skill_id}/disable
POST /api/v1/skills/{skill_id}/enable
GET  /api/v1/skills/{skill_id}/versions
POST /api/v1/skills/{skill_id}/versions/{version}/activate
GET  /api/v1/skills/{skill_id}/calls
POST /api/v1/skills
```

当前数据库没有预置管理员账号；验收管理接口时，应在安全开发环境中把测试用户角色设为 `ADMIN` 后重新签发 Token，不要把管理员凭据写入文档或前端。

### 9.3 新增 Skill 的接手步骤

1. 在 `backend/app/skills/` 增加适配器，统一实现 `run(arguments, context) -> dict`；用户身份只从 `SkillContext` 获取。
2. 在 `backend/app/skills/packages/<skill_id>/` 新建 `SKILL.md`（frontmatter 含 `name`/`description`）与 `manifest.json`，填写版本、入口、输入输出 Schema、权限、数据范围、超时和示例；启动校验两者一致。
3. 为适配器、Registry 分支和 REST/MCP 路径增加离线测试；写操作另测幂等、越权和超时后的状态回查。
4. 重启后端完成健康检查，通过 `/api/v1/skills` 或 MCP `skill_list` 确认新 Skill 已登记。
5. 新版本必须递增 `major.minor.patch`；同版本内容不同会返回 409，回滚使用 `activate`，不要直接改历史记录。

### 9.4 本阶段边界

- 该历史阶段只有 `news_search` 与 `cs_faq` 两个 Skill；按最新业务口径，核心只保留 `news_search`，新增竞品/渠道 Skill 见第 11 节。
- FAQ 专用语料和 mock 订单不再属于本期核心数据；`cs_faq` 当时暂留作历史骨架，已于 2026-12-20 删除（第 19 节）。
- 聊天仍走原 RAG 编排，没有完整 Agent 多步工具循环；该 Skill 阶段尚未实现工作流，后续商业资讯工作流见第 10 节。
- （历史记录）该阶段默认 USER/SERVICE 仅授予 `news:search`、`cs:faq:read`；2026-12-20 已改为按角色授权（USER：`news:search/subscription:manage/notification:push`；SERVICE：`news:search`；ADMIN 全部），见第 19 节。
- MCP 外部客户端对新增两个通用工具的在线调用尚未单独验收；当前验证为 FastMCP 工具清单与 Registry 离线测试。

## 10. 商业资讯工作流阶段交接（2026-12-19 追加）

### 10.1 流程设计与入库策略

正式定义位于 `backend/app/workflows/definitions/business_news.json`：

```text
start
→ retrieve（news_search，limit=3，ingest=true，max_retries=0）
→ has_evidence（nodes.retrieve.result.count > 0）
→ answer（非流式 LLM + rag_answer_v1 + 实际引用过滤）
→ end

无证据：has_evidence → no_evidence → SUCCEEDED，不调用模型。
```

这里明确使用 `ingest=true`，因为毕业设计的商业资讯流程需要把新获取的正文清洗、去重、入库，再基于本次证据回答。单独调用 `news_search` 时默认 `ingest=false`，用于只搜索预览，避免一次工具试用就修改知识库；两个默认值服务的场景不同，并不矛盾。抓取失败时仍遵循原搜索链路的浏览器/摘要回退和失败可见性规则，不伪造正文或引用。

### 10.2 本阶段文件清单

- `backend/app/db/models.py`：新增 `Workflow`、`WorkflowVersion`、`WorkflowRun`；`ToolCall.run_id` 关联运行记录。
- `backend/app/skills/base.py`、`registry.py`：`SkillContext` 与调用审计传递 `run_id`。
- `backend/app/workflows/definition.py`：Pydantic 定义契约，以及连通性、循环和节点引用校验。
- `backend/app/workflows/registry.py`：启动注册、版本状态、定义与运行记录查询。
- `backend/app/workflows/engine.py`：六类节点执行、参数渲染、条件分支、逐节点保存、重试、失败和人工等待状态。
- `backend/app/workflows/definitions/business_news.json`：正式商业资讯流程。
- `backend/app/api/workflows.py`：列表、详情、注册、校验、运行和运行历史 REST 接口。
- `backend/app/services/llm_gateway.py`：新增非流式 `complete_chat()`；原 `stream_chat()` 未改。
- `backend/app/main.py`：启动注册工作流并挂载路由，版本更新为 `0.6.0`。
- `backend/tests/test_business_workflow.py`：新增 6 项离线测试。

### 10.3 运行与回查

启动后端并登录后，调用：

```http
POST /api/v1/workflows/business_news/run
Authorization: Bearer <JWT>
Content-Type: application/json

{"message":"最近人工智能融资事件","conversation_id":null}
```

统一响应的 `data` 是一次完整运行记录：

- `run_id`、`workflow_id`、`workflow_version`、`status`、`trace_id`：运行标识与版本；
- `state.current_node`、`state.nodes`：当前节点与各节点输出、状态、尝试次数、错误；
- `state.answer`、`state.citations`：最终回答及正文实际引用的来源；
- `state.usage`、`state.errors`：模型 Token 用量和节点失败信息；
- `started_at`、`finished_at`：开始与结束时间。

回查接口：

```text
GET /api/v1/workflow-runs/{run_id}
GET /api/v1/workflow-runs?conversation_id=<会话ID>&limit=50
```

普通 USER 只能读取自己的运行记录，ADMIN 可按 ID 查看。传入 `conversation_id` 时会校验会话归属，但该字段只用于关联记录，不会自动创建会话或聊天消息。

### 10.4 已验证与未验证边界

已通过：

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_business_workflow.py
# 6 passed

.\.venv\Scripts\python.exe -m pytest -q
# 101 passed

.\.venv\Scripts\python.exe -m compileall -q app tests

cd ..\frontend
npm run build
```

6 项工作流测试使用离线搜索和模型替身，覆盖带引用成功回答、无证据分支、失败持久化、配置重试、循环定义拒绝、运行记录用户隔离和 REST 运行入口；全量回归和前端构建也已通过。未执行真实百度/360 + 正文入库 + Ollama 的在线端到端验收，因此接手后的第一项验收应保存一次真实 `run_id` 和结果，不应把离线通过写成在线通过。

原 `/chat/stream` 继续使用 `retrieve_with_fallback`，没有自动路由到 Registry/Workflow，原 SSE `run_id` 仍为 `null`；完整 Agent 多步工具循环尚未实现。人工节点当前只支持进入并持久化 `WAITING_HUMAN`，恢复和取消接口待补。商业资讯日报/专题追踪未实现；本节写作时的“客户服务暂缓”已被指导老师最新业务澄清取代，当前竞品、渠道和订阅设计见第 11 节。

## 11. 指导老师业务澄清与订阅推送设计交接（2026-12-19 追加）

### 11.1 老师所说“客户服务”的实际含义

本项目保留任务书原名称，但“客户服务”不是“回答买家问题的售后客服”，而是“为企业用户提供持续商业信息服务”。可理解为轻量级商业情报/市场情报助手：

| 能力 | 用户问题或配置示例 | 系统输出 |
|---|---|---|
| 商业信息 | 最近人工智能行业有哪些融资和新品动态？ | 带时间、来源和引用的资讯摘要 |
| 竞品分析 | 对比企业 A、B 最近一个月的产品、融资和渠道动作 | 分实体证据矩阵、对比报告、缺失信息与推断说明 |
| 渠道分析 | 京东与内容电商渠道的规则、用户触达和内容形式有何差异？ | 分渠道公开证据与对比报告 |
| 商业订阅 | 每周一 9 点跟踪这两家竞品 | 持久化订阅、定时运行、增量去重和运行历史 |
| 第三方推送 | 把报告发到我的飞书/钉钉/企业微信 | 文本摘要、来源链接、生成时间、run_id 和投递状态 |

因此，传统 `cs_faq`、`order_query`、`ticket_create` 不再是核心路线。已有 `cs_faq` 当时只是历史代码骨架，本期不再补 FAQ、订单或工单数据；该骨架已于 2026-12-20 删除（第 19 节）。

### 11.2 Skill 与工作流怎样拆分

- `news_search`：已有，负责通用商业资讯检索和可选入库。
- `competitor_search`：待实现，按竞品实体、时间范围、维度检索公开证据；不直接生成最终报告。
- `channel_search`：待实现，按渠道和分析维度检索公开规则、费用、触达和趋势证据。
- `competitor_analysis`：待实现的第二条核心工作流，完成实体确认、分实体检索、去重、证据矩阵、对比回答和引用。
- `channel_analysis`：目标工作流，复用渠道检索和 RAG，生成分渠道报告。
- `subscription_manage`：待实现，管理属于当前用户的订阅和投递目标。
- `notification_push`：待实现，只向已保存目标投递报告，必须幂等。
- `subscription_digest`：目标工作流，组合订阅、增量检索、资讯/竞品/渠道分析和投递。

这种拆分让“搜索能力”可以复用，让“分析报告”可追踪，也让订阅只是重复触发已有工作流，而不是再写一套独立分析逻辑。

### 11.3 订阅和第三方推送的实现方案

```text
用户创建订阅并确认接收地址
→ 保存主题/竞品/渠道、分析维度、cron/间隔、时区和投递目标
→ APScheduler 单实例触发，数据库保存订阅和运行记录
→ subscription_id + scheduled_at 防止重复调度
→ 调用 business_news / competitor_analysis / channel_analysis
→ 依据上次成功游标过滤已推送资料
→ 生成带引用的纯文本摘要
→ 通过 NotificationChannel 适配器推送
→ deliveries 保存成功/失败、重试次数和响应摘要
→ 全部成功后推进增量游标
```

MVP 不要求三个平台全部完成，只要求飞书、钉钉、企业微信之一真实收到测试消息和一次分析报告。统一 `NotificationChannel.send()` 接口保留其余平台扩展。推送内容先使用纯文本，富文本卡片是加分项。

调度需要支持订阅 CRUD、启停、立即执行、下次运行时间、失败重试、重启恢复和单订阅不并发。分析成功但推送失败时只重试投递；不能重新搜索、重新生成或向用户重复发送。Webhook 和签名密钥必须加密或服务端安全保存，前端和日志只显示掩码。

第三方 Webhook 用于消息投递，与“搜索只用百度/360 爬虫、不用搜索 API”的既有决策不冲突。本次没有创建任何真实定时任务，也没有向任何第三方平台发送消息。

### 11.4 本次文档变更范围

- `docs/scope.md`：重写业务目标、MVP、Skill/工作流、订阅、通知、约束和验收关卡；追加指导老师澄清记录。
- `docs/architecture.md`：新增竞品/渠道流程、订阅调度、增量游标、投递幂等和第三方适配设计。
- `docs/architecture-v2.html`：同步可视化架构中的业务工具、订阅和投递职责。
- `docs/api.md`：新增订阅、立即执行、运行历史、投递查询和失败重试接口目标；保留旧枚举的兼容说明。
- `docs/er.md`：以 `subscriptions`、`subscription_runs`、`deliveries` 替代核心设计中的订单/工单表，增加唯一键与索引。
- `docs/experiments.md`：新增竞品/渠道与 E7 调度投递实验、增量去重和重复推送指标。
- `docs/thesis-outline.md`：同步目录、写作要点、实验和未来工作。
- `backend/app/eval/datasets/README.md`：评测集规划改为商业资讯、竞品、渠道和订阅任务，明确尚未建立。
- `README.md`、`backend/README.md`、`docs/README.md`：同步当前业务口径和实现边界。

### 11.5 当前状态与禁止误报

本次只修改文档，没有修改 Python/Vue 代码、数据库模型或真实配置，没有重跑测试；现有代码最近一次结果仍为后端 101 项测试、语法检查和前端构建通过。竞品、渠道、订阅、调度、第三方推送及相关接口/表均为**设计目标、尚未实现**。接手人应先做 `business_news` 在线验收，再按第 7 节顺序开发，不得把本次文档更新描述成新功能已经上线。


## 12. 商业资讯工作流短期记忆与相关性追问交接（2026-12-19 追加）

### 12.1 原会话记忆与本次边界

原 SSE `POST /api/v1/chat/stream` 在传入既有 `conversation_id` 时，已经会读取当前用户会话最近 6 条非空 user/assistant 消息，逆序恢复为时间正序后放入 RAG Prompt，每条历史最多 1500 字；但外部检索仍只使用当前 `question`，没有追问检索背景。本次没有修改这条已验收链路，也没有修改百度/360 搜索核心代码。

独立 `business_news` 工作流此前只处理单条 `message`，`conversation_id` 仅关联 `workflow_runs`，既不读取历史，也不写入会话消息。本次将工作流升级为 `1.1.0`，补齐短期记忆、相关性追问和成功消息持久化；原 SSE 与独立工作流仍是两个入口，不表示聊天已自动路由到 Workflow。

### 12.2 当前流程与相关性规则

当前正式定义：`backend/app/workflows/definitions/business_news.json`。

```text
start
→ memory
→ retrieve（news_search，limit=3，ingest=true，max_retries=0）
→ has_evidence
→ answer（有证据，非流式 LLM，携带本次相关历史）
→ end

无证据：has_evidence → no_evidence，不调用回答模型。
```

`memory` 的规则如下：

1. 只有传入 `conversation_id` 才读取历史，且必须属于当前用户；默认取最近 6 条非空 user/assistant 消息，按时间正序排列，每条最多 1500 字。
2. “这家公司、该公司、上述、前者、它们”等明确指代，以及“继续、详细说说、还有呢、怎么样”等纯省略问题，视为依赖上一轮上下文。
3. 其他候选追问先去掉“请介绍一下、请告诉我、请分析一下”等通用提问前缀，再与上一轮用户问题计算字符二元组 Dice 系数；分数不低于 0.35，并且长度较短或带“呢、那、怎么样”等追问语气时，才视为相关追问。通用句式相同但实体不同，不会仅因句式相似而拼接历史。
4. 相关追问的实际检索词为“上一轮用户问题 + 当前追问”，最长 500 字；模型收到当前原问题和本次相关历史。独立完整问题即使与历史同主题，也不强行改写检索词。
5. 无关新问题保持原始检索词，本次回答模型的历史为空；`state.nodes.memory.history` 仅作为运行审计保留加载窗口，不会传给模型。
6. 当前是可解释的轻量规则，不额外调用 LLM，也不是语义相关性模型。复杂隐喻、多轮实体切换和无明示指代仍需要后续真实评测，必要时再引入受控的查询改写节点。

`state.nodes.memory` 中关键字段：

| 字段 | 含义 |
|---|---|
| `loaded_history_count` | 实际加载的最近消息条数，最多 6 |
| `history_count` | 本次判断为相关并交给模型的历史条数 |
| `history` / `model_history` | 审计用加载窗口 / 实际交给模型的历史 |
| `search_query` | 实际交给 `news_search` 的检索词 |
| `context_used` | 是否启用追问上下文 |
| `relevance_score` / `relevance_reason` | 相关性分数及 `reference`、`lexical`、`independent_question` 等原因 |

### 12.3 会话消息持久化规则

工作流定义新增 `persist_conversation=true`：

- 传入本人 ACTIVE 会话且运行成功时，将本轮 user/assistant 两条消息写入既有会话；无证据固定回答也是成功完成，应正常保存。
- 助手消息保存实际引用、模型用量、`trace_id`，并在 `tool_calls` 摘要中记录 `workflow_id`、`run_id`、实际检索词和采用的历史条数。
- 成功返回的 `state.conversation_messages` 包含 `user_message_id` 和 `assistant_message_id`；会话 `updated_at` 同步更新，原 `workflow_id` 为空时补为 `business_news`。
- 不传 `conversation_id` 时仍可运行，但不读取历史、不创建会话、不写消息。
- 失败、消息持久化异常或 `WAITING_HUMAN` 不写入半截问答。持久化异常会把运行状态改为 `FAILED`，并在 `state.errors` 记录 `conversation_persist`，不会假报成功。
- 会话不存在或不属于当前用户返回 404/40401；归档会话返回 409/40901，运行尚未创建。

带会话的追问示例：

```http
POST /api/v1/workflows/business_news/run
Authorization: Bearer <JWT>
Content-Type: application/json

{"message":"这家公司最近有哪些融资动态？","conversation_id":12}
```

如果上一轮用户问题是“介绍一下宁德时代”，本次实际检索词应为：

```text
介绍一下宁德时代 这家公司最近有哪些融资动态？
```

同一会话改用无关新问题：

```json
{"message":"请介绍一下百度","conversation_id":12}
```

实际检索词必须仍为“请介绍一下百度”，`context_used=false`、`history_count=0`，模型消息只包含 system 和当前 user，不包含宁德时代旧问答。

### 12.4 本次代码与测试文件

- `backend/app/workflows/memory.py`：新增短期历史加载、相关性判断、追问检索背景和会话消息持久化。
- `backend/app/workflows/definition.py`：新增 `memory` 节点、`max_messages` 和 `persist_conversation` 定义契约及校验。
- `backend/app/workflows/engine.py`：接入记忆节点、相关历史 Prompt、会话状态校验和成功消息落库；持久化失败以 `FAILED` 保存。
- `backend/app/workflows/definitions/business_news.json`：版本升级为 `1.1.0`，插入 `memory`，检索参数改用 `${nodes.memory.search_query}`。
- `backend/tests/test_business_workflow.py`：按节点 ID 修改测试定义，新增相关追问、无关话题切换、通用句式新实体、历史窗口、消息落库、归档与越权会话测试。
- `README.md`、`backend/README.md`、`docs/api.md`、`docs/architecture.md`、`docs/scope.md`、`docs/thesis-outline.md`、`docs/handoff.md`：同步当前接口、实现边界、论文写作要点与验收清单。

旧 `1.0.0` 版本记录由既有版本注册机制弃用，启动时注册 `1.1.0`；没有新增数据库表或修改 360 搜索、原 SSE、前端业务代码。

### 12.5 本次实际验证

在 `backend` 目录使用项目虚拟环境执行：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_business_workflow.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q app tests
```

实际结果：

```text
12 passed（商业资讯工作流专项）
107 passed（后端全量）
compileall 通过
```

在 `frontend` 目录执行 `npm run build`，Vite 生产构建通过。测试中的搜索与模型均为离线替身，未访问真实百度、360 或 Ollama；因此只能声称相关追问、话题隔离、持久化和回归测试通过，不能声称真实在线端到端验收已经完成。

### 12.6 接手后的下一步

先做一次 `business_news 1.1.0` 的真实在线验收：创建会话，先问完整公司问题，再问“这家公司最近有哪些融资动态？”，随后切换到无关公司问题。保存三次 `run_id`、记忆节点状态、实际检索词、引用、消息记录和错误信息，确认相关追问、话题隔离、搜索入库、Ollama 回答和消息落库同时成立。搜索遇到验证码或访问异常时应冷却后低频复测，不绕过风控；在线验收完成后再推进 `competitor_search` 与 `competitor_analysis`。


## 13. 商业资讯验收确认与竞品分析 MVP 设计交接（2026-12-19 追加）

### 13.1 当前结论

用户已确认 `business_news 1.1.0` 在线验收无问题，因此项目主线从商业资讯转入竞品分析。该验收结论依据用户反馈记录；本次未收到对应的 `run_id`、检索词、引用和消息快照，接手人可在后续补归档，不应把这段记录描述为本代理重新执行了在线测试。

本轮只细化 `competitor_search` 和 `competitor_analysis` 的设计并更新文档，没有新增或修改 Python/Vue 业务代码，没有注册新 Skill/工作流，也没有重跑测试。最近有效回归结果仍为后端 107 项、工作流专项 12 项、`compileall` 和前端构建通过。

### 13.2 竞品 MVP 做什么、不做什么

第一版用户示例：

```text
对比宁德时代和比亚迪最近一个月的产品、融资和渠道动作
```

系统应输出：

1. 对比实体、时间范围和分析维度；
2. 按实体和维度组织的对比表，关键事实带实际引用；
3. 有证据支持的相同点和不同点；
4. 每个缺失单元格及搜索异常；
5. 可回查的 `run_id`、证据矩阵和会话消息。

MVP 明确不做：

- 不根据一家企业自动猜测竞争对手，必须由问题或显式参数给出 2～4 个企业；
- 不处理复杂集团、品牌、产品型号的自动实体对齐；
- 不使用搜索 API、SearXNG 或并发高频抓取；
- 不在证据缺失时编造“没有融资／没有渠道动作”等否定事实；
- 不自动评选“全面领先者”或生成缺乏证据的投资建议；
- 不新增竞品专用数据库表，不在本轮建设前端矩阵页面。

### 13.3 已确定的输入契约与搜索预算

`competitor_search` 必填 `query`，直接调用时可选 `competitors` 显式覆盖实体解析；其他参数：

| 参数 | 默认值 | 限制 |
|---|---|---|
| `competitors` | 从 query 确定性提取 | 2～4 个，去重并保持顺序 |
| `dimensions` | `product, financing, channel` | 可含 `pricing, market` |
| `time_range` | `month` | `week/month/quarter/year/all` |
| `limit` | 2 | 每次查询 1～3 个候选 |
| `ingest` | false | 直接调用仅预览；工作流固定 true |

不足两个实体时返回 `NEED_ENTITIES` 且搜索数为 0。默认两个实体×三个维度共 6 次搜索；最大 12 次，实体数×维度数超过 12 时返回 `QUERY_BUDGET_EXCEEDED`，不得静默减少维度。Skill 超时设计为 180 秒。

每个“实体×维度”最多保留一条证据，默认报告最多 6 条、预算上限时最多 12 条。搜索顺序执行，复用百度优先、360 兜底、robots、频控识别、正文抓取、去重入库和回查。单格失败不阻断其他格，但全局异常仍进入工作流失败状态。

时间范围同时进入查询和证据检查：已知发布时间可过滤；未知日期标为 `DATE_UNKNOWN`，不计入严格时间窗口覆盖。实体门要求标题/正文命中实体或已配置别名，维度门要求命中该维度关键词，防止交叉报道错配。

### 13.4 工作流、矩阵与报告契约

```text
start → memory → retrieve → has_entities → has_evidence → answer → end
                              │                │
                              │                └→ no_evidence
                              └→ need_entities
```

`retrieve` 调用 `competitor_search(ingest=true)`；`has_entities` 判断 `entity_count >= 2`，`has_evidence` 判断 `count > 0`。批处理放在 Skill 内，不增加循环或并行节点。

每个矩阵单元格至少包含：

```json
{
  "entity": "宁德时代",
  "dimension": "financing",
  "status": "COVERED",
  "evidence_count": 1,
  "chunk_ids": [301],
  "citation_indexes": [1],
  "search_query": "宁德时代 融资 最近一个月",
  "missing_reason": null
}
```

状态使用 `COVERED`、`MISSING`、`SEARCH_FAILED`、`DATE_UNKNOWN`。`MISSING` 是搜索完成但无合格证据，`SEARCH_FAILED` 是搜索/抓取失败，两者含义不同。证据按实体输入顺序和维度配置顺序稳定编号。

执行器按 `prompt_id` 分派：保留原 `rag_answer_v1`，新增 `competitor_analysis_v1`，将矩阵和扁平证据一起交给本地模型。报告固定为“分析范围 → 对比表 → 有证据的关键异同 → 缺失与检索异常”。有任意合格证据可生成部分报告，但必须暴露所有空格；引用仍经 `select_used_citations()` 过滤。

`persist_conversation=true`，会话读取、相关追问、无关话题隔离、成功消息落库、归档和越权行为与商业资讯工作流一致。矩阵保存在 `workflow_runs.state.nodes.retrieve.result`，文档复用 `documents/chunks`，MVP 不加表。

### 13.5 实施文件顺序

1. 新建 `backend/app/skills/competitor_search.py`：实体/维度/时间解析、预算校验、顺序检索、归属过滤、矩阵构造和错误隔离。
2. 新建 `backend/app/skills/manifests/competitor_search.json`：按 `docs/api.md` 契约配置 Schema、权限和 180 秒超时；启动自动注册，无需修改搜索核心。
3. 修改 `backend/app/rag/prompt.py`：新增 `build_competitor_analysis_messages()`，约束矩阵表达、缺失和推断边界。
4. 修改 `backend/app/workflows/engine.py`：仅增加 `prompt_id=competitor_analysis_v1` 的 Prompt 分派，保持 `rag_answer_v1` 与商业资讯流程不变。
5. 新建 `backend/app/workflows/definitions/competitor_analysis.json`：按第 13.4 节配置两个条件分支和持久化。
6. 新建 `backend/tests/test_competitor_search.py`、`backend/tests/test_competitor_workflow.py`，全部先用离线搜索与模型替身；最后再做真实在线验收。

### 13.6 离线测试与在线验收清单

离线测试至少覆盖：

- 显式实体、自然语言实体、重复实体、实体不足和超过 4 个实体；
- 默认三维度、可选维度、非法维度、搜索预算与超预算零调用；
- `ingest=false` 不写库、`ingest=true` 复用抓取入库回查；
- 实体门、维度门、跨实体错配、全局去重和稳定引用顺序；
- 单格无证据、单格搜索失败、未知日期、全部无证据和部分证据；
- 工作流实体不足/无证据不调用模型，部分报告明确缺失且引用真实；
- 追问继承实体、无关话题不继承历史、消息落库、归档和越权会话。

真实在线验收建议使用两个明确实体和默认三维度：确认搜索调用不超过 6 次，保存 `run_id`、每格查询、矩阵、入库数量、引用、最终报告和会话消息；再制造一个无证据维度，确认报告标缺失而非编造。遇到验证码或频控时冷却后低频复测，不绕过限制。

本轮设计详情位于 `docs/architecture.md` 第 5.3.1 节，接口契约位于 `docs/api.md` 第 2.5～2.6 节，评测设计位于 `docs/experiments.md` 的竞品 `gold_cells`、单元格指标和 E8。下一步可以按第 13.5 节直接开始实现，不需要再次确定技术路线。

## 14. 订阅摘要推送后端 MVP 实现交接（2026-12-19 追加）

> 2026-12-20 复核注：本节正文中的 `subscription_digest 1.0.0`、`subscription_search 1.0.0` 及“全量 115 项”为当时记录；当前磁盘文件与数据库实际版本为 `subscription_digest 1.1.0`（检索参数增加 `lookback_days` 时效过滤）、`subscription_search 1.0.1`，最新全量测试为 **`158 passed`**（同日 P1、P2 完成并删除 `cs_faq` 后；此前依次为 146、135、131、117、115）。其余内容、风险与验收入口仍然有效；补充核查与后续设计见第 16 节，12-20 知识库清理与固定站点降级实施见第 17 节，并发加固见第 18 节，P1 Skill 封装与 `cs_faq` 删除见第 19 节，P2 Agent Runtime 见第 20 节。

### 14.1 完成范围与边界

本轮已实现商业订阅摘要推送的后端 MVP，用户侧链路为：创建订阅 → interval/cron 计算 `next_run_at` → 手动或 15 秒数据库轮询触发 → 创建 `subscription_run` 并运行 `subscription_digest 1.0.0` → 按上次成功运行游标排除已推送文档 → 有增量时生成带引用摘要并投递飞书机器人 → 成功投递后推进游标；无增量时为 `NO_CHANGE`，不调用模型、不推送；投递失败为 `DELIVERY_FAILED`，只通过重试接口重投，不重新搜索或生成。

本轮明确完成：

- `subscription_search 1.0.0` Skill：百度优先、360 兜底的搜索抓取入库，按 `exclude_document_ids` 排除已推送文档，单次最多返回 3 条增量结果。
- `subscription_digest 1.0.0` 工作流：`start → retrieve → has_new_evidence → answer / no_change`；无新增证据时不调用模型。
- 三张持久化表：`subscriptions`、`subscription_runs`、`deliveries`。
- 订阅 CRUD、启停、interval/cron、时区、立即执行、运行历史、投递记录、失败重投；飞书自定义机器人 Webhook、可选签名、Fernet 加密与脱敏。
- 8 项订阅专项离线测试、全量 115 项后端测试通过、`compileall` 通过、前端生产构建通过。

尚未完成（不得在论文或汇报中写成已验收）：

- 真实飞书机器人在线投递验收、真实 15 秒调度与真实重启恢复验收；
- `subscription_manage`、`notification_push` Skill 封装和 MCP 暴露；
- `competitor_search`、`channel_search`、`competitor_analysis`、`channel_analysis`（当前仅保留设计）；
- Agent 多步工具循环、MySQL/Redis、额度与账本、管理后台。

订阅前端页面及登录/聊天/订阅的可演示闭环已在 2026-12-19 追加实现（见第 15 节）。

当前仅支持 `topic_type=NEWS`、`delivery_channel=feishu`，且调度器只允许单后端实例运行。

> 历史说明：第 9～13 节中出现的“订阅/调度/推送未实现”“107 项测试”等表述均属对应阶段的记录；与本文件当前摘要、当前验证结果或本节冲突时，以顶部摘要、测试结果和本节为准。

### 14.2 实现文件清单

- `backend/app/api/subscriptions.py`：订阅、运行、投递 REST 接口。
- `backend/app/services/subscriptions.py`：调度时间计算、订阅创建与脱敏、执行、投递、游标推进、中断恢复。
- `backend/app/scheduler.py`：模块级 APScheduler 15 秒数据库轮询；启动时调用中断恢复，FastAPI lifespan 中启动/停止。
- `backend/app/services/notifications.py`：飞书 Webhook 校验、掩码、签名、纯文本发送。
- `backend/app/services/secret_box.py`：Fernet 加解密 Webhook 与签名密钥。
- `backend/app/skills/subscription_search.py` 与 `backend/app/skills/manifests/subscription_search.json`：订阅增量检索 Skill 及清单。
- `backend/app/workflows/definitions/subscription_digest.json`：订阅摘要工作流。
- `backend/app/db/models.py`：`Subscription`、`SubscriptionRun`、`Delivery`；`backend/app/main.py` 注册路由与调度器；`backend/app/core/config.py` 与 `backend/.env.example` 增加调度/投递配置。
- `backend/tests/test_subscriptions.py`：订阅专项测试。

### 14.3 数据模型

- `subscriptions`：`id`、`user_id`、`name`、`topic_type`（当前固定 `NEWS`）、`query_config`（JSON，当前只有 `query`）、`schedule_type`、`schedule_expr`、`timezone`、`delivery_channel`（当前仅 `feishu`）、`delivery_config_ciphertext`、`enabled`、`next_run_at`、`last_success_at`、时间戳。Webhook 与可选签名密钥加密后只保存在密文字段。
- `subscription_runs`：`id`、`subscription_id`、`workflow_run_id`、`scheduled_at`、`trigger_type`（`MANUAL` / `SCHEDULED`）、`status`、`cursor_json`、`error`、`started_at`、`finished_at`、`created_at`；唯一约束 `(subscription_id, scheduled_at)`。`cursor_json` 的 `seen_document_ids` 是已成功推送游标，`document_ids` 是本次运行的新增文档 ID。
- `deliveries`：`id`、`subscription_id`、`subscription_run_id`、`channel`、`target_masked`、`payload_json`、`status`、`idempotency_key`（唯一）、`attempt_count`、`response_summary`、`delivered_at`、时间戳。`payload_json` 保存报告文本、引用和文档 ID。

运行状态：`RUNNING`、`SUCCEEDED`、`NO_CHANGE`、`FAILED`、`DELIVERY_FAILED`；投递状态：`PENDING`、`SENDING`、`SUCCEEDED`、`FAILED`。当前开发环境使用 SQLite，模型定义兼容后续 MySQL 迁移；MySQL 迁移尚未验收。

### 14.4 API 行为

接口前缀为 `/api/v1`，全部需要 JWT，并按当前用户隔离；详细字段见 `docs/api.md` 第 2.7 节。主要入口：

- `POST /subscriptions`、`GET /subscriptions`、`GET/PATCH/DELETE /subscriptions/{id}`；
- `POST /subscriptions/{id}/run`（同步执行）；
- `GET /subscription-runs?subscription_id=&limit=`、`GET /subscription-runs/{run_id}`；
- `GET /deliveries?subscription_id=&limit=`、`POST /deliveries/{delivery_id}/retry`。

创建请求实际字段为：`name`、`query`、`schedule_type`、`schedule_expr`、`timezone`、`delivery_channel`、`delivery: {webhook, secret?}`、`enabled`。没有 `topic_type`/`query_config` 入参，也没有钉钉、企业微信或竞品字段。`DELETE` 只停用订阅并把 `next_run_at` 置空，不删除历史运行/投递。修改投递渠道时必须同时提交 `delivery`。

校验规则：interval 支持秒数及 `30m`/`1h`/`1d` 等格式，范围 60 秒～31 天；cron 为五字段表达式；时区必须有效；Webhook 仅接受 `https://open.feishu.cn/open-apis/bot/v2/hook/<token>`；签名密钥最长 256 字符。响应中的投递目标只返回末 4 位掩码，Webhook 密文不会出现在接口中。

### 14.5 调度与执行

1. 应用启动时 `start_scheduler()` 先调用 `recover_interrupted_runs()`：把进程异常中断遗留的 `SENDING` 投递标为 `FAILED`、对应运行标为 `DELIVERY_FAILED`，并把中断的 `RUNNING` 运行标为 `FAILED`；崩溃时第三方是否已收到无法确认，必须先人工核对再重试。
2. 当 `SCHEDULER_ENABLED=true` 时，`AsyncIOScheduler` 每 `SCHEDULER_POLL_SECONDS`（默认 15 秒）运行 `poll_due_subscriptions`，按数据库 `next_run_at` 扫描到期且启用的订阅，并对每个订阅在工作线程中调用 `execute_subscription`；任务设置 `max_instances=1`、`coalesce=True`。
3. 定时执行会先检查是否已有 `RUNNING` 运行或 `DELIVERY_FAILED` 运行，再在同一事务中创建 `SubscriptionRun` 并推进下一次 `next_run_at`；`subscription_runs.active_key` 唯一索引兜底并发执行，冲突时回滚并抛出 409/40902（不推进 `next_run_at`，下个轮询周期重试）。手动执行不改 `next_run_at`。
4. 每次执行会创建 `SubscriptionRun` 和 `subscription_digest` 工作流运行，读取最近一次 `SUCCEEDED`/`NO_CHANGE` 的 `seen_document_ids`，调用 `subscription_search` 搜索、抓取、入库增量；无增量返回 `NO_CHANGE`。有增量时生成摘要并创建 `deliveries`，投递成功后才把本次 `document_ids` 合并进游标（最多保留 500 个）并更新 `last_success_at`。
5. 投递 ID 幂等键为 `subscription-run:<run_id>:digest`；一个运行只有一条投递记录，重试投递不会重复调用工作流。发送前通过 `claim_delivery` 原子抢占（仅 `PENDING/FAILED → SENDING`，同时 `attempt_count+1`）；另一并发请求得到 `SENDING` 时返回 409/40903“投递正在发送中”，已 `SUCCEEDED` 时幂等返回既有运行结果。当前没有自动退避重试，失败后由用户调用 `/deliveries/{id}/retry`。

### 14.6 飞书与加密

- `notifications.py` 只实现飞书自定义机器人 Webhook，消息为纯文本（最多 15,000 字），可选 `timestamp`/`sign` 签名；请求超时由 `DELIVERY_TIMEOUT_SECONDS` 控制（默认 20 秒）。
- `secret_box.py` 使用 Fernet 加密完整投递配置（Webhook 与签名密钥）。配置 `DELIVERY_ENCRYPTION_KEY` 时直接作为 Fernet 密钥；为空时由 `sha256("delivery:" + JWT_SECRET)` 派生。修改 `JWT_SECRET` 会导致既有密文无法解密，因此正式环境必须显式设置并备份独立密钥。
- 响应只返回 `https://open.feishu.cn/.../****末4位`；日志与文档不得记录完整 Webhook 或签名密钥。

### 14.7 接手后的真实验收入口

当前 `backend/.env` 的本地测试环境没有真实飞书 Webhook；**不要**把 Webhook、签名密钥或 `.env` 提交到仓库。接手人可按以下步骤做真实验收，并保存脱敏后的运行/投递 ID：

1. 在 `backend` 目录启动后端：`.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`。
2. 确认 `SCHEDULER_ENABLED=true`、`SCHEDULER_POLL_SECONDS=15`；设置 `DELIVERY_ENCRYPTION_KEY`（可用 Python 生成 Fernet key：`from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())`），启动后不要更换该密钥。
3. 登录获取 JWT，向 `POST /api/v1/subscriptions` 创建一条 `NEWS` 订阅；请求体使用 `query`、`schedule_type`、`schedule_expr`、`timezone`、`delivery_channel=feishu`、`delivery.webhook` 等实际字段（示例见 `docs/api.md` 2.7）。
4. 先调用 `POST /api/v1/subscriptions/{id}/run` 手动执行，记录返回的 `subscription_run_id`、`workflow_run_id`、`status`、`delivery` 和 `report`；用 `GET /api/v1/deliveries?subscription_id=...` 检查投递状态与掩码。
5. 在真实飞书群确认收到一次摘要；再制造一次投递失败（例如临时使用无效但格式合法的 Webhook，或按团队安全方式模拟发送失败），确认只重试投递、不重新搜索或生成，并确认重试不会重复执行分析。
6. 设置 60 秒 interval 订阅，等待至少一个调度周期，确认 `next_run_at` 更新、生成/无增量行为正确；重启后端，确认 `RUNNING`/`SENDING` 中断恢复符合预期；被中断的 `SENDING` 必须先人工核对飞书是否已收到再重试。
7. 用 `GET /api/v1/subscriptions`、`/subscription-runs`、`/deliveries` 复核用户隔离与密钥脱敏；截图和交接记录不得包含完整 Webhook/密钥。

离线回归命令（不需要真实飞书/搜索/Ollama）：

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_subscriptions.py
.\.venv\Scripts\python.exe -m pytest -q
```

### 14.8 已知风险与下一步

- 调度器是进程内单实例：多个后端进程会各自启动一个调度器。单进程内的并发手动/定时执行已由 `subscription_runs.active_key` 唯一索引约束，并发重试已由 `claim_delivery` CAS 防重；但仍没有跨进程租约或分布式锁，部署必须保持单后端实例。
- `SENDING` 阶段崩溃时不能确认消息是否到达；当前只能把状态标为失败并人工核对，不能承诺端到端 exactly-once。
- `DELIVERY_ENCRYPTION_KEY` 空值时由 `JWT_SECRET` 派生，修改 JWT 密钥会使已保存 Webhook 无法解密；正式环境应强制显式配置。
- 当前仅 `NEWS` 主题、仅飞书；用户已口头确认真实飞书/调度验收，脱敏 `SCHEDULED`/重启恢复证据待归档；`subscription_manage`/`notification_push` Skill 已于 2026-12-20 封装完成（第 19 节）；订阅前端页已实现（见第 15 节）。
- 下一步按第 7 节顺序：归档真实飞书与调度脱敏证据 → 本机重启后端后做 P2 智能体模式真实 Ollama 对话与浏览器冒烟 → P3 评测集/账本/Redis；竞品/渠道分析当前仅保留设计，待指导老师重新要求后按第 13 节实施。

## 15. 订阅前端页面（2026-12-19 追加）

- 实现文件：`frontend/src/views/SubscriptionsView.vue`、`frontend/src/api/subscriptions.js`、`frontend/src/router/index.js`（新增 `/subscriptions` 路由）、`frontend/src/views/ChatView.vue`（侧栏“订阅推送”入口）。
- 页面能力：登录与路由守卫；订阅卡片和概览、空状态；新建/编辑弹窗（名称、查询词、固定间隔/Cron、时区、Webhook 与可选签名密钥密码输入、启用开关、示例填充、前端校验）；“立即执行”确认后调用真实 REST；启用/停用；运行记录和投递记录；`FAILED` 投递重试；401 登出；移动端适配；操作中的加载与错误提示。
- 安全行为：编辑时不回显 Webhook，只显示后端返回的掩码；Webhook 留空表示保持原加密配置；创建/编辑由后端持久化并加密，前端不保存明文；页面不提供删除订阅，停用保留历史。
- 验证（2026-12-19）：`npm run build` 通过（Vite 8.4.4，68 modules，约 674ms）；使用本机 Edge 无头浏览器和演示账号完成冒烟测试：登录、新建（禁用）、编辑、缺少 Webhook 的前端校验、立即执行确认取消、启用/停用；无 console/page error。冒烟测试使用虚拟 Webhook，未发送真实飞书消息；测试订阅已从数据库删除，未改动库中已有的“AI 商业资讯日报”订阅。
- 运行方式：后端 `http://127.0.0.1:8000`；前端在 `frontend` 目录执行 `npm run dev` 后访问 `http://127.0.0.1:5173/`，点击侧栏“订阅推送”。真实飞书投递、真实 15 秒调度与重启恢复仍需按第 14.7 节验收，不得用本页的离线冒烟测试替代真实投递验收。

## 16. 项目核查、查漏补缺与下一阶段设计（2026-12-20 追加）

> 本轮性质：**只读核查 + 文档更新**。未修改任何 Python/Vue 代码、`.env`、数据库记录，未发送第三方消息，未调用真实搜索引擎或 Ollama；12-19 实现的运行状态保持不变。以下“设计”均为待实施目标，不得写成已完成。

### 16.1 核查结论：文档描述 vs 实际情况

核查对象：`git HEAD fbfde00`（工作树干净）、`backend/` 与 `frontend/` 源码、`data/agent.db`（SQLite）、`data/chroma/chroma.sqlite3`、`data/raw/`、`backend/.env`（脱敏读取）、`docs/` 全部文档。本地复测 `backend\.venv\Scripts\python.exe -m pytest -q` → `117 passed`（`pytest --collect-only` 收集 117 项；商业资讯工作流专项 12 项、订阅专项 8 项）。

| # | 检查项 | 交接文档原描述 | 实际核查结果 | 结论 / 动作 |
|---|---|---|---|---|
| 1 | 后端测试基线 | 115 passed（12-19） | 12-20 只读复核 `117 passed`；第二轮清理种子并固定站点降级后 `131 passed`；P0 并发加固后 `135 passed`；**P1 完成并删除 `cs_faq` 后 `146 passed`（工作流 12、订阅 12、P1 Skill 12、种子移除 1、固定站点检索 7、编排降级 6）** | 以 `146 passed` 为当前基线；135、131、117、115 为 12-20 当日依次记录的历史基线 |
| 2 | **知识库数据** | 200 篇种子文档、1803 切片（README、data/README、experiments、architecture、handoff 均如此写） | 2026-12-20 只读核查时 `data/agent.db`：`documents=45`、`chunks=132`，种子 10 篇（中国新闻网 5 篇 id 1–5 + 钛媒体 5 篇 id 6–10）；**12-20 第二轮已按用户决定移除这 10 篇种子文档及其 47 个切片/向量，现为 `documents=35`、`chunks=85`，Chroma 向量 85 且与切片 `vector_id` 一一对应，无种子元数据残留**。`data/raw/real_news.jsonl` 仍为 10 行历史存档；`data/raw/news/` 快照（chinanews 105 个、tmtpost 82 个）保留作历史材料，不参与检索 | **已处理（口径调整，不恢复 200 篇种子库）**：知识库只保留搜索入库资料；后续文档不得再写“200 篇 / 1803 切片已入库”。执行与校验见第 17 节，原 16.2.1 恢复方案已作废 |
| 3 | 订阅真实投递 | 12-19 交接：“未执行真实飞书发送；当时未提供真实 Webhook” | `deliveries.id=1`：`SUCCEEDED`、`attempt_count=3`、`response_summary=success`、`delivered_at=2026-12-19 11:13:34 UTC`（19:13 CST）、`target_masked=https://open.feishu.cn/.../****oken`；对应 `subscription_runs.id=1`（`MANUAL`）→`workflow_runs.id=1`（`subscription_digest 1.0.0`），`payload_json.text` 566 字、3 条引用、`document_ids=[37,38,39]`。订阅 1“AI 商业资讯日报”由 demo 用户创建，`last_success_at` 同期更新 | 存在一次**手动执行并由飞书接口返回 success** 的库内记录（`send_feishu` 只向 `open.feishu.cn` 发送，故大概率是真实机器人）。但缺脱敏截图/群消息记录，且文档仍写未验收——需本人确认后按 16.2.2 归档；确认前只能表述为“库内记录显示一次手动投递成功，待确认归档” |
| 4 | 定时调度 / 重启恢复 | 未验收 | `subscription_runs` 3 条全部 `trigger_type=MANUAL`（1 SUCCEEDED、2 NO_CHANGE）；无 `SCHEDULED` 记录；`deliveries` 仅 1 条 | 15 秒轮询真实到点触发、重启恢复均仍为 0 真实证据。两条 demo 订阅 `next_run_at` 为 2026-12-20 19:13:18 / 19:47:26（CST，库内 UTC 11:13 / 11:47），后端启用调度运行后即可观察（见 16.2.2） |
| 5 | Skill / 工作流版本 | `subscription_search 1.0.0`、`subscription_digest 1.0.0` | 磁盘清单与数据库：`subscription_search 1.0.1`、`subscription_digest 1.1.0`、`business_news 1.1.0`、`news_search 1.0.0`；**P1 后新增 `subscription_manage 1.0.0`、`notification_push 1.0.0`，`cs_faq 1.0.0` 与其适配器/manifest 已删除** | 文档漂移已更正；当前内置 4 个 Skill，以 1.1.0 / 1.0.1 / 1.0.0 为准 |
| 6 | 订阅/推送 Skill 与权限 | `subscription_manage`、`notification_push` 未实现 | 核查时未实现；**P1 已实现（第 19 节）**：`ROLE_PERMISSIONS` 按角色授权（USER：`news:search/subscription:manage/notification:push`；SERVICE：`news:search`；ADMIN 全部），`is_mcp_callable` + MCP `skill_list` 过滤 `data_scope=self` 与无权限项；两个 Skill 已注册、REST 可由 USER 调用，MCP `skill_invoke` 返回 40302 | 已按 16.3 完成；Agent 工具循环接入仍属 P2 |
| 7 | Agent 运行时 / 聊天接入 | 有查询路由与工具摘要，非完整 Runtime；SSE `run_id=null` | 一致：`app/agent/` 仅 `query_router.py`（旧六类意图，仍含“客服”），无工具循环、无 `/api/v1/agent/*`、无 `agent_runs` 表；`/chat/stream` 仍是固定 RAG 编排，`run_id` 为 `null`；`/workflows/{id}/run` 为独立非流式接口，前端未接入 | P2 设计见 16.4 |
| 8 | 并发与幂等 | 单实例；无租约/投递锁；可能重复分析或重复发送 | 核查时为一致：`execute_subscription` 先查 `RUNNING`/`DELIVERY_FAILED` 再插入，非原子；`deliver_delivery` 先读状态再改 `SENDING`，无 CAS；调度器单进程 `AsyncIOScheduler` | **2026-12-20 已加固（第 18 节）**：`subscription_runs.active_key` 唯一索引 + `claim_delivery` CAS + `ensure_runtime_schema` 迁移已实现，订阅专项 12 项通过（含并发手动执行、并发重试）；仍保持单后端实例，无跨进程租约与自动退避重试 |
| 9 | 评测 / 实验 / 平台 | 评测集未建；E1–E7 未执行；无账本/Redis、管理后台、MySQL 验证 | 一致：`backend/app/eval/datasets/` 仅 `sample_docs.jsonl` 虚构样例与 README；无 BM25/RRF/rerank、无账本表与账户接口、无 Redis 限流、无 admin 路由（`api/` 无 `account.py`/`admin.py`）；`frontend` 仅登录、聊天、订阅三页 | P3 见 16.5 |
| 10 | 文档与论文一致性 | README 引用原始材料；thesis-outline 称论文 docx 为空文件 | 只读核查发现：① README 链接已删除/改名的 `落地顺序.txt`、`开发顺序.txt`、`毕业论文-目录与参考文献-核验版.docx`；② `docs/thesis-outline.md` 第 7 行称 `毕业论文.docx` 为 0 字节空文件（实际 48641 字节、v1.1 12-17 工作稿）；③ `data/README.md`、`docs/experiments.md` §1.1、`docs/architecture.md` §9 写 200 篇/1803 切片；④ handoff 旧文本写 `subscription_digest 1.0.0` / `subscription_search 1.0.0` | **2026-12-20 第二轮已统一修复**：README 失效链接已替换为 `毕业论文.docx`，thesis-outline 升至 v1.7 并订正 docx 说明与口径，data/README、experiments、architecture、scope、api、architecture-v2.html 均已更新为“仅搜索入库知识库 + 中国新闻网/钛媒体固定站点降级”；`毕业论文.docx` 本身仍为 12-17 v1.1，需在 12-31 关卡前按 v1.7 目录重新生成 |
| 11 | **范围关卡风险** | `docs/scope.md` 1/31 关卡：≥3 个商业 Skill、≥2 条分析工作流 | 当前业务 Skill 4 个：`news_search`、`subscription_search`、`subscription_manage`、`notification_push`（`cs_faq` 已删除）；工作流 2 条：`business_news`、`subscription_digest`（后者为订阅摘要，不是竞品/渠道分析工作流）；竞品/渠道按指导老师最新口径暂缓，仅有设计 | **⚠️ 需与指导老师确认**：Skill 数量已达到 ≥3；若暂缓覆盖分析工作流要求，在论文记录范围调整；若仍要求 ≥2 条分析工作流，应立刻按 §13 与 `architecture.md` 5.3.1 启动 `competitor_search` + `competitor_analysis`（设计已细化，预留 5–7 天）；不要默认“暂缓 = 已满足” |

#### 16.1.1 文档查漏清单（2026-12-20 第二轮已全部同步，仅余论文 Word 刷新与可选清理）

- `README.md`：已移除 3 个失效链接（`落地顺序.txt`、`开发顺序.txt`、`毕业论文-目录与参考文献-核验版.docx` → `毕业论文.docx`）；已改为“仅搜索入库知识库（35 篇 / 85 切片）+ 百度/360 无可用结果时降级到中国新闻网/钛媒体固定站点查找并入库”口径；测试数已更新为 131。
- `docs/thesis-outline.md`：已删除“毕业论文.docx 为 0 字节空文件”的过时说明，更新为 v1.7（2026-12-20），写明当前为 48KB、v1.1（12-17）工作稿，待按 v1.7 目录刷新；4.2/4.3/4.5/6.2 与写作节奏中的知识库、固定站点降级、版本口径已更新。
- `data/README.md`、`docs/experiments.md`（升至 v1.8，新增 §1.7）、`docs/architecture.md`（§5.5、§9）、`docs/scope.md`（升至 v1.10，新增 2026-12-20 修正变更记录）、`docs/api.md`（升至 v1.8）、`docs/architecture-v2.html`：均已同步为“35 篇搜索入库文档 / 85 个切片，种子批次已移除，百度/360 与平台检索无可用结果时降级到中国新闻网/钛媒体固定站点并入库”。
- 仍待完成：`毕业论文.docx` 按 v1.7 目录重新生成（12-31 关卡前）；可选清理 `data/logs/mcp_audit.jsonl` 被 Git 跟踪（后续建议加入 `.gitignore` 仅保留样例）。

### 16.2 P0：先收口（建议 12/20–12/23）

#### 16.2.1 知识库恢复与口径统一

> **2026-12-20 更新（已执行，取代本节原恢复方案）**：用户决定不恢复 200 篇种子库，改为删除固定来源种子文档、只保留搜索入库知识库。实际动作：`python -m app.rag.collectors --remove-seed` 删除 10 篇种子文档 / 47 个切片向量，现为 35 篇 / 85 切片，所有文档口径已同步。详见第 17 节。以下为当时保留的方案记录，不再执行。

先停后端（避免多进程写嵌入式 Chroma），备份 `data/agent.db` 与 `data/chroma/`，再二选一：

- **方案 A（推荐，联网重爬）**：在 `backend` 目录执行
  ```powershell
  .\.venv\Scripts\python.exe -m app.rag.collectors --limit-per-source 100 --replace
  ```
  完成后校验：`documents≈200`、`chunks≈1803`、Chroma 集合向量数一致；`real_news.jsonl` 约 200 行；随后运行 `pytest -q` 与一次知识库检索冒烟。注意 `--replace` 会同时清掉现有 35 篇搜索入库文档，这是预期行为。
- **方案 B（离线兜底，需小改代码）**：给 `collectors.py` 增加 `--from-snapshots` 参数：只读 `data/raw/news/{chinanews,tmtpost}` 现有 187 个快照，复用 `parse_chinanews_article` / `parse_tmtpost_article`（含 RSS 的 `parse_tmtpost_feed`），按文件名/内容还原 URL 后复用 `write_jsonl` 与 `ingest_path`。只改采集 CLI，不触碰检索与搜索链路；离线可取回约 180+ 篇。
- **方案 C（降级）**：若时间不允许恢复，则接受较小种子库，但必须把 README/data README/scope/experiments/architecture/handoff 中“200 篇/1803 切片”全部改为实际数量，并在论文实验章节说明数据版本。评测与 E1/E2 仍需要稳定语料，建议优先 A/B。
- 验收：重启后端后 `GET /health` 正常，`kb_stats`（MCP）或 SQL 计数与文档一致；把手动恢复命令、日期、最终计数写入本节与 `docs/experiments.md` §1.1。

#### 16.2.2 订阅真实闭环验收（补齐 E7 真实证据）

按顺序执行并保存**脱敏**证据（只记录 ID、状态、时间、掩码，不记录 Webhook/签名密钥）：

1. **确认真实飞书手动投递**：核对 `deliveries.id=1` 是否确实在飞书群收到（`2026-12-19 19:13 CST`，报告标题“【订阅摘要】AI 商业资讯日报”，3 条引用）。确认后在下方记录表补一行，并注明“本次为 12-19 既有记录，非 12-20 重发”；若确认不是真实发送，则用真实机器人重新执行第 2 步。投递前两次失败（`attempt_count=3`）原因未知，可查看 `deliveries.updated_at` 与 `response_summary` 仅有最后一次成功摘要，属正常设计。
2. **手动执行 + 真实投递**：`POST /api/v1/subscriptions/{id}/run`（建议用带明确新主题的测试订阅或在飞书群可见的订阅），确认群内收到报告；用 `GET /api/v1/subscription-runs/{id}`、`GET /api/v1/deliveries?subscription_id=` 复核 `SUCCEEDED`、掩码、`attempt_count`。
3. **真实定时触发**：确认 `.env` 中 `SCHEDULER_ENABLED=true`、`SCHEDULER_POLL_SECONDS=15`，启动后端。两条 demo 订阅将在 `next_run_at`（2026-12-20 19:13 / 19:47 CST）到期，预期生成 `trigger_type=SCHEDULED` 的运行：有新增合格证据 → 生成摘要并投递（真实消息）或失败可重试；无新增 → `NO_CHANGE` 且无投递。核对 `next_run_at` 已推进到下一个周期、同一 `scheduled_at` 不重复。如需更快验证，可新建一条 60 秒 `interval` 的测试订阅（验收后停用），但不要删 demo 用户的既有订阅。
4. **重启恢复**：在运行或 `SENDING` 阶段结束进程（或按 `tests/test_subscriptions.py::test_recovery_marks_interrupted_analysis_and_delivery` 的方式构造中断记录后重启），确认 `RUNNING → FAILED`、`SENDING → FAILED + DELIVERY_FAILED` 且 `response_summary` 提示“投递结果未确认，请人工核对后重试”。注意：这只证明“状态被标记为可重试失败”，不能证明消息未发送。
5. **失败只重投**：按第 14.7 节第 5 步制造一次投递失败（合法格式但无效 token 的 Webhook），确认运行进入 `DELIVERY_FAILED` 且 `workflow_run_id` 不新增；再重试投递（若无法恢复为正确 token，可用离线替身验证），确认 `attempt_count` 递增、摘要文本未变、不重新搜索/生成。
6. **归档表**（写入本节即可）：

   ```text
   | 场景 | subscription_id | subscription_run_id | workflow_run_id | delivery_id | trigger_type | status | attempt_count | target_masked | 时间(CST) | 备注 |
   ```

7. 完成前保持现有表述边界：在表为空时，不能写“真实定时调度/重启恢复已验收”。

#### 16.2.3 并发与幂等加固（小改动，先于两个新 Skill）——已于 2026-12-20 实施，见第 18 节

> **实施状态**：本节 1–4 项全部完成（`135 passed`）；以下保留原设计便于对照，实际实现细节、迁移校验与测试覆盖见第 18 节。仍未做：多进程/MySQL 实际并发验证、自动退避重试、跨进程租约。

目标：在不引入分布式调度的前提下，消除“并发手动执行重复分析”和“并发重试重复发送”。全部离线可测。

1. **活动运行唯一占坑**：`subscription_runs` 新增可空列 `active_key VARCHAR(64)`：创建 `RUNNING` 运行时写入 `str(subscription_id)`，运行进入终态（`SUCCEEDED`/`NO_CHANGE`/`FAILED`/`DELIVERY_FAILED`）时置 `NULL`；加唯一索引 `ux_subscription_runs_active_key`。`execute_subscription` 插入时捕获 `IntegrityError` → 回滚并返回 409/40902“订阅已有运行中的任务”。SQLite 与 MySQL 均支持“多个 NULL + 唯一值”语义，可移植。
2. **投递 CAS**：从 `deliver_delivery` 抽出 `claim_delivery(delivery_id) -> str`，用一条原子更新抢占：
   ```sql
   UPDATE deliveries
      SET status='SENDING', attempt_count = attempt_count + 1, updated_at = :now
    WHERE id = :id AND status IN ('PENDING', 'FAILED')
   ```
   - `rowcount == 1` → 取得发送权，读取密文配置后发送；
   - `rowcount == 0` → 重读状态：`SUCCEEDED` → 幂等返回既有运行结果（不重发）；`SENDING` → 返回 409/40903“投递正在发送中”；`PENDING` → 极少数竞争窗口，返回 409 让调用方稍后重试。
   - `execute_subscription`、`deliver_delivery`（重试接口）与 P1 的 `notification_push` 共用该函数；发送成功/失败后的状态写回保持不变。
3. **轻量 schema 迁移**：`init_db()` 目前只 `create_all`，不会给既有表加列/索引。新增 `backend/app/db/migrations.py` 的 `ensure_runtime_schema(engine)`：用 `inspect(engine)` 检查列/索引是否存在，幂等执行 `ALTER TABLE ... ADD COLUMN`、`CREATE UNIQUE INDEX IF NOT EXISTS`（以及 P1 需要的 `subscriptions.request_key`）；在 `init_db()` 末尾调用。不引入 Alembic。
4. **测试**：在 `tests/test_subscriptions.py` 增加 4 项离线用例——并发两次手动执行仅一次成功、另一次 409 且只生成 1 个 `workflow_run`；并发两次重试仅发送 1 次（`attempt_count` 只加 1）；`claim_delivery` 对 `SUCCEEDED/SENDING` 的返回语义；运行结束后 `active_key` 清空可再次执行。

### 16.3 P1：`subscription_manage` 与 `notification_push` Skill（建议 12/24–1/10）

> **实施状态（2026-12-20）**：本节已按设计完成，实际落地见第 19 节。与设计的差异：`subscription_manage create` 的 `copy_delivery_from_subscription_id` 为可选（省略时自动选当前用户最近可用投递配置；无可用目标返回 `NEED_DELIVERY_TARGET`）；`subscription_manage` 输出增加 `subscriptions` 数组以支持 `list`；`notification_push` 输出状态增加 `INVALID`；`test_delivery` 使用 `trigger_type=TEST` 合成运行并过滤出订阅运行列表；未单独抽出 `send_delivery_record`，改为 `deliver_test_delivery` 与 `deliver_delivery` 共用 `claim_delivery`。以下保留原设计便于对照。

#### 16.3.1 权限模型与暴露边界

- `backend/app/skills/registry.py` 把硬编码的 `_DEFAULT_PERMISSIONS` 改为按角色授权：
  - `USER`：`news:search`、`cs:faq:read`（历史）、`subscription:manage`、`notification:push`；
  - `SERVICE`（MCP 调用）：仅 `news:search`、`cs:faq:read`，**不授予**订阅/推送权限；
  - `ADMIN`：全部（现有逻辑）。
- 两个新 Skill 均声明 `data_scope: "self"`、`permissions` 分别为 `["subscription:manage"]`、`["notification:push"]`、`timeout_seconds: 30`。现有 `_check_permissions` 对 `data_scope=self` 且 `user_id is None` 已返回 40302，因此 MCP `skill_invoke` 天然拒绝；同时修改 MCP 的 `skill_list`：只返回 `data_scope != "self"` 的 Skill（或在结果中标注 `mcp_callable=false`），不把必然 403 的工具暴露给外部客户端。MVP **不通过 MCP 暴露**订阅管理与消息推送。
- 安全红线（写入两个 manifest 的 `description`，并在测试中断言）：Skill 入参永远不包含 `webhook`/`secret`；返回值、`tool_calls` 审计、日志均不得出现密文或完整地址；只能操作 `context.user_id` 名下的订阅与投递记录；不能指定任意接收人或任意文本内容。

#### 16.3.2 `subscription_manage 1.0.0`

- 文件：`backend/app/skills/subscription_manage.py`、`backend/app/skills/manifests/subscription_manage.json`（`entry: app.skills.subscription_manage:run`）。
- `input_schema`（`additionalProperties: false`）：
  ```json
  {
    "action": {"enum": ["list", "get", "create", "update", "set_enabled", "disable"]},
    "subscription_id": {"type": "integer", "minimum": 1},
    "name": {"type": "string", "minLength": 1, "maxLength": 128},
    "query": {"type": "string", "minLength": 2, "maxLength": 500},
    "schedule_type": {"enum": ["interval", "cron"]},
    "schedule_expr": {"type": "string", "minLength": 1, "maxLength": 128},
    "timezone": {"type": "string", "maxLength": 64},
    "lookback_days": {"type": "integer", "minimum": 1, "maximum": 365},
    "enabled": {"type": "boolean"},
    "copy_delivery_from_subscription_id": {"type": "integer", "minimum": 1},
    "request_key": {"type": "string", "minLength": 8, "maxLength": 64},
    "confirm": {"type": "boolean", "default": false}
  }
  ```
  必填仅 `action`；各动作的字段必填关系（如 `get/update/set_enabled/disable` 需 `subscription_id`，`create` 需 `name/query/schedule_type/schedule_expr/copy_delivery_from_subscription_id`，`set_enabled` 需 `enabled`）用 JSON Schema 的 `allOf + if/then` 表达，或在适配器入口做显式校验并返回 `INVALID`。
- `output_schema`：`{"status": "OK|NEED_CONFIRMATION|NEED_DELIVERY_TARGET|NOT_FOUND|INVALID", "message": string, "subscription": object|null, "preview": object|null}`，`additionalProperties: false`。
- 动作语义：
  - `list` / `get`：复用 `subscription_dict`（投递目标只含掩码、`next_run_at`、`last_success_at` 等）；只返回当前用户。
  - `create`：**不接收 Webhook**。投递配置从 `copy_delivery_from_subscription_id` 指定、且必须属于当前用户的既有订阅复制密文、渠道与掩码；校验逻辑（名称、主题、interval/cron、时区、`lookback_days`、`compute_next_run`）复用 `services/subscriptions.py`。若当前用户没有任何可用投递目标 → 不落库，返回 `status="NEED_DELIVERY_TARGET"`，提示先在“订阅推送”页配置 Webhook。`request_key` 写入新列 `subscriptions.request_key`（nullable，`UniqueConstraint(user_id, request_key)`）：同用户重复 `request_key` 返回既有订阅，实现超时/重试幂等。
  - `update`：仅允许改 `name/query/schedule_type/schedule_expr/timezone/lookback_days/enabled`；调度字段或启用状态变化时按 REST PATCH 同一规则重算 `next_run_at`。**不允许修改投递目标**（换 Webhook 仍走前端/REST 加密输入）。
  - `set_enabled` / `disable`：语义同 REST；停用清空 `next_run_at`，不删除历史运行与投递。
  - 写动作（`create/update/set_enabled/disable`）受确认门约束：`confirm != true` 时只做校验并返回 `status="NEED_CONFIRMATION"` 与 `preview`（动作、字段差异、下次运行时间，绝不含密文），不写库；`confirm=true` 才执行。
- 审计：`invoke_skill` 已把 `arguments`、`result` 写入 `tool_calls`；适配器本身不得把密文放入任何返回值。输入 Schema 不含 webhook 字段，因此审计天然安全。

#### 16.3.3 `notification_push 1.0.0`

- 文件：`backend/app/skills/notification_push.py`、`backend/app/skills/manifests/notification_push.json`（`entry: app.skills.notification_push:run`）。
- `input_schema`：`action: enum["send_test", "retry_delivery", "get_delivery"]`、`subscription_id`（`send_test` 必填）、`delivery_id`（`retry_delivery/get_delivery` 必填）、`request_key`（`send_test` 必填，8–64 字符，由调用方生成）、`confirm: boolean default false`；`additionalProperties: false`。**没有** `webhook`、`text`、`channel`、`recipient` 等字段。
- 动作语义：
  - `send_test`：只发送固定模板——“【订阅测试】<订阅名>\n发送时间：<ISO 时间>\n这是一条连通性测试消息，不含分析内容。”；服务端解密本人订阅的投递配置，创建 `Delivery`（`idempotency_key = "subscription-test:<subscription_id>:<request_key>"`，`payload_json={"text": 模板, "document_ids": []}`）并走 `claim_delivery` 发送。幂等：同 `idempotency_key` 已存在时按当前状态返回（`SUCCEEDED` 不重发）；冷却：同订阅 60 秒内已有测试投递 → `status="RATE_LIMITED"`；写动作同样受 `confirm` 约束。
  - `retry_delivery`：仅当 `delivery.status == "FAILED"` 且所属运行 `DELIVERY_FAILED` 时复用 `deliver_delivery`（内部 `claim_delivery`）重投已保存的摘要文本；`SUCCEEDED` → `status="ALREADY_DELIVERED"`，不重发；`SENDING` → `status="IN_PROGRESS"`；`attempt_count >= 10` → `status="ATTEMPT_LIMIT"`（需人工检查配置）。`confirm` 门同上。
  - `get_delivery`：只读，返回 `delivery_dict`（状态、尝试次数、脱敏目标、响应摘要、时间），属于他人 → `NOT_FOUND`。
- `output_schema`：`{"status": "OK|NEED_CONFIRMATION|ALREADY_DELIVERED|IN_PROGRESS|ATTEMPT_LIMIT|RATE_LIMITED|NOT_FOUND", "message": string, "delivery": object|null, "preview": object|null}`。
- 实现要点：把 P0 的 `claim_delivery` 与 `deliver_delivery` 复用为唯一发送路径；`send_test` 与 `execute_subscription` 都调用同一核心，避免两套发送逻辑。注意现有 `deliver_delivery` 对 `run.status == "SUCCEEDED"` 会报 409，`send_test` 没有对应 `SubscriptionRun`，实现时需让 `deliver_delivery` 兼容“无运行记录的测试投递”（或抽出更底层的 `send_delivery_record(delivery_id, run_id=None)`），并在测试中固定该行为。

#### 16.3.4 测试与验收（新增 `backend/tests/test_subscription_skills.py`，全离线）

至少覆盖：

1. `subscription_manage list/get` 只返回本人订阅，投递目标为掩码；
2. `create` 使用本人既有订阅复制密文成功，`next_run_at`、`lookback_days` 正确；返回与审计不含 Webhook/secret；
3. 当前用户没有投递目标时 `create` 返回 `NEED_DELIVERY_TARGET` 且不落库；
4. `copy_delivery_from_subscription_id` 指向他人订阅 → `NOT_FOUND`/拒绝；
5. 同 `request_key` 重复 `create` 返回同一订阅，不产生第二条记录；
6. `update` 修改周期/时区重算 `next_run_at`；`disable` 清空 `next_run_at` 且保留历史；
7. `confirm=false` 的写动作返回 `NEED_CONFIRMATION` 且数据库无变化；
8. `notification_push send_test` 首次发送成功，重复 `request_key` 不重发，60 秒冷却返回 `RATE_LIMITED`；
9. `retry_delivery` 仅对 `FAILED` 生效，`SUCCEEDED` 返回 `ALREADY_DELIVERED` 且 `send_feishu` 调用次数不增加；
10. 并发两次 `retry_delivery` 仅发送一次（依赖 P0 CAS）；
11. MCP `skill_list` 不包含 `data_scope=self` 的 Skill，`skill_invoke("subscription_manage", ...)` 返回错误；
12. REST `POST /api/v1/skills/subscription_manage/invoke` 以 USER JWT 调用成功；`SkillContext(user_id=None)` 或越权用户被拒绝。

完成后同步更新 `docs/api.md` §2.5（两个 manifest 与调用示例）、`docs/architecture.md` §5.2/5.4、`docs/scope.md` §8 与 `README.md`。

### 16.4 P2：Agent 多步工具循环 MVP（建议 1/11–1/25）

#### 16.4.1 定位与边界

- 定位：按 `docs/architecture.md` §5.1 实现自研轻量 Runtime，补齐“意图路由 → 调用工具 → 观察 → 再决策 → 终止”的闭环；不引入 LangGraph 等重框架，不替换已验收的 `/chat/stream`（SSE）。
- MVP 工具集：`subscription_manage`、`notification_push`、`news_search`（只读预览 `ingest=false` 或由工作流调用）。竞品/渠道未实现，意图命中时返回固定说明“该分析类型暂未开放”，不伪造能力。
- 已验收的 `business_news` 工作流**作为路由目标复用**而不是包装成工具：资讯类意图直接调用 `run_workflow("business_news", ...)` 并透传 `conversation_id`，返回其 `run_id`、回答、引用；避免重复实现检索/记忆/落库逻辑。
- 前端保持 `/chat/stream` 默认路径不变；新增“智能体模式”开关调用新接口。

#### 16.4.2 规则意图路由（`backend/app/agent/intent.py`）

可解释、无额外模型调用，与 `memory.py`/`query_router.py` 同一风格：

| 意图 | 判定（示例规则） | 路由 |
|---|---|---|
| `SUBSCRIPTION` | 命中“订阅 / 定时 / 每天 / 每周 / 每月 / 提醒我 / 推送 / 发到飞书 / 暂停推送 / 取消订阅”等，且非竞品/渠道对比问句 | 进入工具循环（`subscription_manage`、`notification_push`） |
| `UNSUPPORTED` | 明确“竞品对比 / 渠道对比 / 对比 A 和 B 的产品融资渠道”等（且无订阅词） | 固定回答：竞品/渠道分析尚未开放 |
| `NEWS` | 其余默认 | 调用 `business_news` 工作流（包括追问、话题切换由工作流 `memory` 节点处理） |

规则集合写成常量并配单测；无法判定时默认 `NEWS`，不猜测订阅意图。

#### 16.4.3 工具循环（`backend/app/agent/runtime.py`）

```text
run_agent(message, user, conversation_id=None, trace_id=None, confirm=False)
  1. 归属校验：conversation_id 存在时必须属于 user 且 ACTIVE（与 run_workflow 一致）
  2. intent = detect_intent(message)
     - NEWS → run_workflow("business_news", message, user.id, role, conversation_id, trace_id)；
              读取返回 run_id 并创建/更新 agent_run 为 SUCCEEDED（intent=NEWS, delegated_workflow_run_id）
              业务消息落库由 business_news 的 persist_conversation 完成，不重复写入
     - UNSUPPORTED → 固定回答，直接结束
     - SUBSCRIPTION → 进入循环
  3. 工具清单：读取启用且当前用户可用的 Skill（data_scope=self 且有 user_id；当前内置 `subscription_manage`、`notification_push`、`news_search`、`subscription_search`，`cs_faq` 已删除；MCP 调用另受 `SERVICE` 权限限制），
     把 skill_id、description、input_schema 序列化进 system Prompt
  4. messages = [system(工具清单 + 输出协议), 最近 6 条历史, user(message)]
     for round in 1..6:
       completion = LLMGateway().complete_chat(messages)
       raw = parse_json(completion.content)；解析失败 → 追加纠错提示重试 1 次，再失败 → 降级结束
       if action == "final_answer": 记录 answer，结束
       tool, args = action.tool, action.arguments
       若 tool 不在可用清单 → 观察结果 = TOOL_NOT_AVAILABLE，不执行
       canonical = json.dumps(args, sort_keys=True, ensure_ascii=False)
       若 (tool, canonical) 已在本运行调用过 → 观察结果 = DUPLICATE_CALL，不执行
       若是写动作且 confirm 门未满足（见下） → 以 confirm=false 调用或本地生成预览，返回 NEED_CONFIRMATION
       result = invoke_skill(tool, args, SkillContext(user_id=user.id, role=user.role,
                                                      run_id=agent_run_id, trace_id=trace_id))
       观察结果 = 截断(json.dumps(result.result/error, ensure_ascii=False), 4000)
       messages += [assistant(raw), user("【工具结果】" + 观察结果)]
       steps.append({round, tool, args, status, latency_ms, result_summary})
     超过 6 轮 → status=MAX_ROUNDS：输出已完成步骤摘要 + 明确说明未完成，不继续循环
```

护栏（逐条写入测试）：

- 最大 6 轮（`docs/architecture.md` §5.1），单工具超时沿用 manifest（30 秒），整体运行超过 120 秒终止并降级；
- 同一 `(tool, 规范化参数)` 不重复执行；参数先经 Skill Registry 的 JSON Schema 校验，失败记为 `INVALID_ARGUMENTS` 并把错误反馈给模型（最多重试 1 次同工具）；
- 工具结果作为不可信数据放入 `user` 角色的【工具结果】段，不拼进 system；不向模型暴露 Webhook/签名密钥/密文；Skill 返回内容先截断再入上下文；
- 所有工具调用经 `invoke_skill` 写 `tool_calls`（`run_id = agent_run_id`），可审计；
- 模型异常/超时按 `LLMServiceError` 处理为 `FAILED` 并返回明确说明。

**写操作确认门**：`subscription_manage` 与 `notification_push` 的写动作在 manifest 中带 `confirm` 参数并由适配器保证“`confirm != true` 只预览不落库”。Runtime 额外强制：

1. 任何写工具首次调用一律以 `confirm=false` 执行（即使模型自行填了 `true`，Runtime 重写为 `false`），得到 `NEED_CONFIRMATION` + `preview`；
2. 将该 `preview` 作为助手消息呈现给用户，运行状态 `WAITING_CONFIRMATION`，`state.pending = {tool, arguments(脱敏), preview}`；
3. 仅当**用户下一条消息**明确表示同意（如“确认 / 好的 / 可以 / 执行 / 是的”，且不包含“不要/取消/算了”等否定词）且意图仍为 `SUBSCRIPTION` 时，Runtime 用 `confirm=true` 重放 `pending` 中的同一 `tool + arguments`；参数有任何变化都重新预览；
4. 用户拒绝或提出新要求 → 清空 `pending`，重新进入循环。

#### 16.4.4 持久化、接口与前端

- 新表 `agent_runs`（`create_all` 自动创建，不改旧表）：`id`、`user_id`(FK, index)、`conversation_id`(nullable, FK)、`status`(`RUNNING|SUCCEEDED|WAITING_CONFIRMATION|MAX_ROUNDS|FAILED`)、`intent`、`state`(JSON：`steps`、`pending`、`answer`、`citations`、`usage`、`delegated_workflow_run_id`、`errors`)、`trace_id`、`started_at`、`finished_at`。若要给 `business_news` 委托也建记录，可只存 `intent=NEWS` 的摘要并引用其 `run_id`。
- `backend/app/api/agent.py`（`main.py` 挂载）：
  - `POST /api/v1/agent/run`，body `{"message": str(1..4000), "conversation_id": int|null, "confirm": bool=false}` → 同步返回完整运行记录（风格同 workflow run）；
  - `GET /api/v1/agent-runs/{run_id}`、`GET /api/v1/agent-runs?conversation_id=&limit=`，普通用户只能读自己的记录（ADMIN 可按 ID 读）。
- 会话落库：`SUCCEEDED` / `WAITING_CONFIRMATION` 时写入本轮 user/assistant 消息，助手消息 `tool_calls` 记录 `agent_run_id`、`intent`、`steps` 摘要（工具、状态、耗时）、关联 `workflow_run_id` 或 `subscription_id`；模型用量写入 `prompt_tokens/completion_tokens`；失败不写半截消息（NEWS 委托由工作流自身写入，Runtime 不重复写）。
- 前端（`ChatView.vue` + 新 `api/agent.js`）：聊天输入区增加“智能体模式”开关（默认关闭）。开启后调用 `/agent/run`，气泡展示步骤时间线（工具名、状态、耗时）、待确认卡片（“确认执行 / 取消”）与最终回答/引用；确认按钮发送一条“确认”或“取消”作为下一条 user 消息（与后端确认门一致）。关闭时保持现有 SSE 行为不变。
- 测试（新增 `backend/tests/test_agent_runtime.py`，约 12 项离线用例，LLM 用替身按序返回 JSON）：
  1. 规则路由：订阅语句 → `SUBSCRIPTION`；竞品对比 → `UNSUPPORTED` 且不调用任何工具/模型；其余 → `NEWS`；
  2. `NEWS` 意图委托 `business_news` 并返回其 `run_id`、不重复写会话消息；
  3. 多步：`list` → 生成 `create` 预览（`NEED_CONFIRMATION`）→ WAITING_CONFIRMATION，库内无新订阅；
  4. 下一条“确认”→ 以 `confirm=true` 重放并创建成功，`subscription_id` 落在 `state.steps`；
  5. 用户说“取消/算了”→ 不执行写操作；
  6. 模型自填 `confirm=true` 被 Runtime 强制改回 `false`；
  7. 重复 `(tool, args)` 第二次不执行（`DUPLICATE_CALL`）；
  8. 坏 JSON 重试 1 次成功；连续坏 JSON 降级结束且不崩溃；
  9. 超过 6 轮 → `MAX_ROUNDS`，记录 6 个步骤与明确说明；
  10. 工具抛异常/超时 → 观察结果反馈模型，最终可结束或 `FAILED`，运行记录保留错误；
  11. `agent_runs` 用户隔离：他人读取 404；
  12. 归档/越权 `conversation_id` 返回 409/404，不产生运行记录。

#### 16.4.5 可并行的小补齐（不阻塞主线）

- 工作流 `human` 节点恢复/取消接口（`POST /api/v1/workflow-runs/{id}/resume|cancel`）仍未实现；若 P2 确认门走 `agent_runs`，工作流部分可只补 `cancel` 与最小恢复（推进到 `next` 节点）作为加分项，优先级低于 16.3/16.4 主线。
- `query_router.py` 仍保留历史“客服”分类，仅影响旧 SSE 的检索词增强，不在本轮改造范围。

### 16.5 P3：评测集、检索实验与平台（建议 1/26–2/20，2/28 冻结前完成核心）

1. **评测集（150–200 题）**：因竞品/渠道暂缓，重新分配比例并在 `docs/experiments.md` 记录变更原因——商业资讯约 45%（约 80 题，含多轮追问与话题切换）、拒答/不可回答约 15%（约 25 题）、订阅与推送任务约 20%（约 35 题，覆盖创建/更新/取消/定时/失败重投/越权）、Agent 多工具任务约 20%（约 35 题，覆盖路由、确认门、重复调用、轮数上限）。文件放在 `backend/app/eval/datasets/`：`business_qa_v1.jsonl`、`subscription_tasks_v1.jsonl`、`agent_tasks_v1.jsonl`；保留约 20% 最终抽查集不参与调参。每题人工复查，基于恢复后的真实语料编写。
2. **实验脚本与结果**：`backend/app/eval/results/YYYYMMDD_<exp>/`（`config.json`、`raw.jsonl`、`summary.csv`、`notes.md`）。必做：E1（BM25 / 向量 / RRF 混合；重排可降级，用纯 Python BM25 + jieba 或字符 n-gram，避免引入重型依赖）、E2（纯 LLM vs RAG vs 混合）、E3（直接 LLM vs 工作流 vs Agent 工具循环；含动态 Skill 接入演示耗时）、E6（仅知识库 vs 知识库 + 百度/360 兜底，分引擎对照）、E7（≥20 个调度/投递任务：正常/错过/重启/搜索失败/投递失败/重复重试，至少 1 个真实平台）。E8 仅在竞品恢复后执行。
3. **额度与平台**：Token 账本表（余额、流水、预扣/结算/回滚、幂等键）+ `/api/v1/account/*`、`/api/v1/admin/recharge`；Redis 限流 429（无 Docker 时用 SQLite 令牌桶降级并注明）；MySQL 8 + Redis 切换与 `docker-compose.yml` 验证；管理后台最小页面（Skill / 工作流 / 账本 / 调用审计），时间不足按 scope 规定砍掉，但账本一致性（E4）属于必做。
4. **论文**：按 `docs/thesis-outline.md` v1.5 重新生成 Word 工作稿（当前 `毕业论文.docx` 为 12-17 v1.1），2/28 前完成第 1–3 章初稿；把竞品/渠道暂缓的范围调整、数据恢复记录写入相应章节与“未来工作”。

### 16.6 时间表与关卡对照

| 日期 | 必须交付 | 对应章节 |
|---|---|---|
| 12-23 | 知识库清理、固定站点降级与文档统一已于 12-20 提前完成（第 17 节）；并发加固（`active_key` + 投递 CAS + schema 迁移）与 P1 两个 Skill/`cs_faq` 删除已于 12-20 完成（第 18、19 节，全量 146 passed）；用户口头确认真实订阅验收，补归档脱敏 `SCHEDULED` 运行、重启恢复、失败重投证据 | 16.2、17、18、19 |
| 12-31（关卡） | 数据可检索（仅搜索入库知识库，随搜索、固定站点降级与真实对话增长；本轮校验 49 篇 / 137 切片）、48 条已核验文献、论文目录 v1.8；刷新 `毕业论文.docx`；文档口径已同步（第 17、18、19 节） | §6、16.1.1、17、18、19 |
| 01-10 | （已于 12-20 提前完成）`subscription_manage 1.0.0`、`notification_push 1.0.0` 注册与离线测试通过；权限分层与 MCP 过滤生效；文档同步 | 16.3、19 |
| 01-25 | （已于 12-20 提前完成）Agent Runtime、`/api/v1/agent/run`、`agent_runs`、确认门、前端智能体开关与 12 项离线测试（全量 158 passed，见第 20 节）；剩余本机真实 Ollama 智能体对话冒烟与 MCP 外部客户端复验一次 | 16.4、20 |
| 01-31（关卡） | 商业 Skill：`news_search`、`subscription_search`、`subscription_manage`、`notification_push`（4 个业务 Skill，`cs_faq` 已删除）；2 条工作流已运行；第三方手动订阅闭环已真实跑通；与指导老师确认竞品/渠道暂缓与关卡口径（若恢复要求，立即按 §13 启动） | §6、16.1 第 11 项、19 |
| 02-10 | 150–200 题评测集完成；E1/E2/E3/E6/E7 离线矩阵与真实小样结果入库 | 16.5 |
| 02-20 | Token 账本/限流/MySQL 验证完成（管理后台视时间取舍）；第 1–3 章初稿 | 16.5 |
| 02-28（冻结） | 功能冻结；未完成功能转“未来工作”；不新增功能 | §6 |
| 03-31 | 实验完成、第 4–5 章初稿、演示视频 | §6 |

### 16.7 不变约束（下一阶段同样适用）

- 2026-12-20 第二轮已修改后端代码、测试与开发库（仅移除 10 篇种子文档及其切片/向量，未触碰用户、会话、订阅、运行与投递记录）；后续实施前请先 `git status` 确认，不要覆盖未提交变更。
- 搜索仍只用百度/360 爬虫（百度优先、360 兜底），不引入搜索 API/元搜索，不绕过验证码、登录、robots 与平台风控。
- 不把竞品/渠道设计写成已实现；不宣称端到端严格 exactly-once；单后端实例运行调度器，单进程并发保护依赖第 18 节已实现的数据库唯一约束与投递 CAS，而非多实例协调。
- Webhook 与签名密钥永远不进入 Skill 入参、模型上下文、接口响应、审计摘要、日志或交接文档；`DELIVERY_ENCRYPTION_KEY` 变更前必须备份，修改后既有密文不可解密。

## 17. 2026-12-20 第二轮实施：知识库清理 + 中国新闻网/钛媒体固定站点降级（已实施，含同日修正）

> 口径说明：本轮先完成“删除固定来源种子文档、只保留搜索入库知识库”；降级逻辑最初被误实现为“搜索失败回退本地知识库低置信度片段（`kb_fallback`）”，经用户澄清后已撤回，并按用户确认的链路重新实现：**本地知识库未命中/置信度不足 → 百度优先、360 兜底的通用搜索（搜索后入库回查）→ 两个搜索与平台检索都没有可用结果时，到中国新闻网、钛媒体固定站点查找文章并入库回查**。固定站点降级是“现场检索两个站点的公开内容并按需入库”，不是恢复 200 篇历史种子库。本轮已修改代码、测试、开发库与文档；未提交 Git，未重跑真实百度/360 整链、Ollama 流式回答与飞书投递。

### 17.1 决策与结果

- 知识库清理：不恢复 200 篇种子库，删除知识库中固定来源种子文档，只保留通用搜索历次入库的文档（35 篇 / 85 切片）。
- 执行前（仅作备份）：`data/agent.db` 5,586,944 字节，`documents=45`、`chunks=132`，Chroma 132 向量；其中种子 10 篇（中国新闻网 id 1–5、钛媒体 id 6–10）占 47 个切片/向量，搜索入库 35 篇（id 11–45）占 85 个切片。
- 执行命令（`backend` 目录）：`.\.venv\Scripts\python.exe -m app.rag.collectors --remove-seed` → 输出 `documents=10, chunks=47, vectors=47`。
- 执行后校验：SQLite `documents=35`、`chunks=85`，文档 id 11–45；`source in ('中国新闻网','钛媒体')` 文档数 0；无孤儿切片；Chroma 集合 `business_knowledge` count=85，集合全部向量 ID 与 `chunks.vector_id` 差集为空，元数据中种子来源 0 条；`chroma.sqlite3` 的 `embeddings` 表 85 行。配置变更前已把原 `data/agent.db` 与 `data/chroma/` 备份到系统临时目录 `%TEMP%\agent_kb_backup_20261220\`（仅回滚用，不属于交付物）。
- 原始种子材料：`data/raw/news/chinanews`（105 个文件）、`data/raw/news/tmtpost`（82 个文件）、`data/raw/real_news.jsonl`（10 行）保留在磁盘上作为历史存档与论文复现材料，不参与检索；`data/` 下 `raw/`、`chroma/`、`*.db` 均被 `.gitignore` 忽略。
- 检索降级链路（最终口径）：`本地知识库向量检索（最高分 ≥ 0.66 直接回答）→ 不足/未命中则查询分类 → 百度/360 通用搜索（平台类先平台限定，平台为空回退通用搜索）→ 抓取公开网页、清洗入库、限定新文档回查 → 仍无可用结果（搜索为空、全部引擎失败或抓取后无可入库片段）时，非商品问题到中国新闻网、钛媒体固定站点按关键词查找文章、入库、限定新文档回查 → 两个固定站点也无匹配或搜索被禁用时返回 mode=none，回答“检索暂时失败”`。
- 不降级边界：商品/价格类问题（`QueryCategory.PRODUCT_PRICE`）不走固定站点降级（记录 `fixed_site_search: skipped`）；`SEARCH_ENABLED=false` 时整体不联网（记录 disabled）；`subscription_search` / `subscription_digest` 仍只使用时效窗口内新增证据，不走固定站点降级（无新增即 `NO_CHANGE`）；本地知识库低置信度旧片段不再作为兜底（已撤回 `kb_fallback`）。

### 17.2 代码与行为变更

| 文件 | 变更 |
|---|---|
| `backend/app/rag/collectors.py` | 模块说明改为“历史种子采集器/站点适配器”；新增 `SEED_SOURCES=("中国新闻网","钛媒体")` 与 `remove_seed_documents()`（只删 `source` 精确等于 `SEED_SOURCES` 的文档、切片、Chroma 向量，返回 `{documents, chunks, vectors}`，幂等）；CLI 新增 `--remove-seed`（不联网，直接清理后退出）；保留历史 `--limit-per-source/--replace` 仅供论文复现。`source` 为“中国新闻网（站内检索）”/“钛媒体（站内检索）”的降级入库文档不会被删除 |
| `backend/app/rag/fixed_sites.py`（新增） | 固定来源站点检索：`jieba` 抽取查询关键词并过滤疑问词、意图词、泛化词（如 最近/最新/哪些/重要/行业/公司/最新消息）；`required_keyword_matches = max(1, ceil(关键词数×0.6))`；中国新闻网走滚动新闻列表（`scroll-news/news{page}.html`，默认 2 页）按候选标题匹配取前若干抓正文；钛媒体先读 RSS 全文匹配，再补充首页/`/new` 等栏目页候选；标题+正文至少命中阈值才算相关，默认每站最多入库 2 篇、超时 12 秒、请求间隔 0.2 秒；命中文章 `source` 改为“中国新闻网（站内检索）”/“钛媒体（站内检索）”；`tool_calls` 记录 `fixed_site_search`（`source`、`status=ok|empty|error`、`keywords`、`candidates`、`checked`、`documents`）；单站点异常写入 `errors` 不影响另一个站点；不访问钛媒体 `/search` 等 robots 禁止路径，不绕过登录、验证码或频控 |
| `backend/app/rag/orchestrator.py` | `SearchOutcome.mode` 保持 `"kb" / "web" / "none"`，未新增 `kb_fallback`；`retrieve_with_fallback` 恢复原始决策（强命中直接回答，否则调用 `search_and_ingest`，不再回退本地低置信度片段）。`search_and_ingest` 调整：百度/360 与平台检索的 `SearchError` 不再提前返回，而是记录错误与 `tool_calls` 后继续；当搜索为空、全部引擎失败或抓取/入库后没有片段，且 `fixed_site_fallback_enabled=true`、非商品类问题时调用 `_fixed_site_fallback()`：先用 `search_fixed_sites(query)` 发现文章，再由 `_ingest_fixed_site_documents()` 入库（按 URL 复用已有文档、按内容哈希去重、记 `web_fetch(status=ingested|duplicate|reused)`），最后 `retrieve(document_ids=..., min_score=0.0)` 回查并记 `kb_refresh(site_fallback=true)`；成功时返回 `mode="web"`；关闭开关记 `fixed_site_search: disabled`；商品类记 `skipped`；`search_web` 的 `SearchNotConfigured` 仍提前返回 |
| `backend/app/core/config.py` | 新增 `FIXED_SITE_FALLBACK_ENABLED=true`、`FIXED_SITE_RESULTS_PER_SOURCE=2`、`FIXED_SITE_LIST_PAGES=2`、`FIXED_SITE_TIMEOUT_SECONDS=12` |
| `backend/app/rag/prompt.py` | 已撤回 `kb_fallback` 参数与【降级说明】；仅保留原【检索情况】失败说明（搜索失败且已有资料时只使用现有资料回答；资料为空时说明“检索暂时失败”） |
| `backend/app/api/chat.py`、`backend/app/workflows/engine.py`、`backend/app/skills/news_search.py` | 已撤回上一轮的临时改动，恢复为原始调用；`news_search(ingest=true)` 与 `business_news` 通过 `search_and_ingest` 自动获得固定站点降级（返回 `mode="web"`，引用来自刚入库的固定站点文章） |

说明：
- 关于“百度优先、360 兜底”：当前 `app/search/service.py::search_web` 会按 `SEARCH_ENGINES`/`COMMERCE_SEARCH_ENGINES=baidu,so360` 顺序逐个调用引擎；百度失败/无结果时继续 360，两边都有结果时按名次交错合并并按链接去重。若两个引擎都失败，会汇总抛出 `SearchError`，由编排层捕获并转入固定站点降级。若后续需要严格的“百度有结果就不调用 360”节省请求，可单独修改 `search_web`（会改变既有交错合并测试与文档口径，本轮未改）。
- `search_fixed_sites(query)` 接收原始用户问题（不使用扩展后的 `plan.search_query`），避免“公司 简介”等扩展词干扰关键词匹配；命中文章 `category` 由入库时传入 `plan.document_category`。

### 17.3 测试与验证

- 新增/更新测试（较 117 基线新增 14 项）：
  - `backend/tests/test_fixed_sites.py`（新增 7 项）：关键词抽取过滤意图词/保留实体与产品词；相关性阈值（1→1、2→2、3→2、4→3）；中国新闻网列表按关键词命中并入库候选（来源“中国新闻网（站内检索）”）；钛媒体 RSS 关键词命中（来源“钛媒体（站内检索）”）；单站点异常不影响另一个站点；无关键词时跳过。
  - `backend/tests/test_search_orchestrator.py`（新增 6 项）：百度/360 搜索为空时降级固定站点并入库回查（`mode=web`、`retrieved document_ids=[88]`、工具链 `query_router→web_search→fixed_site_search→web_fetch→kb_refresh`）；全部引擎失败（`SearchError`）时降级并保留错误；搜索结果抓取失败无可入库片段时降级；`fixed_site_fallback_enabled=false` 时跳过；商品/价格查询跳过固定站点（`fixed_site_search: skipped`）；本地知识库低置信度片段不再复用（`mode=none`、无 `kb_fallback`）。
  - `backend/tests/test_kb_seed_removal.py`（1 项）：`remove_seed_documents` 只删来源恰为“中国新闻网”/“钛媒体”的种子文档与向量，保留搜索入库文档与“中国新闻网（站内检索）”文档，重复执行幂等。
  - `test_rag_prompt.py`、`test_business_workflow.py`、`news_search.py` 等已恢复原状，工作流专项回到 12 项、订阅专项 8 项。
- 结果：`pytest -q` → **`131 passed`**（2026-12-20，约 19 秒，原先 117）。
- 知识库校验：见 17.1；清理后向量检索冒烟：“京东卖什么比较好”命中 3 条（文档 15/14/13，score 0.751/0.684/0.677），“人工智能融资 新闻”命中 3 条（文档 38/45/37，score 0.687/0.665/0.640）。
- 固定站点在线冒烟（仅调用 `search_fixed_sites`，不写库）：查询“人工智能 融资 最新消息”，`keywords=('人工智能','融资')`；中国新闻网滚动列表可访问（20 条候选，尝试 4 篇，无匹配，`status=empty`）；钛媒体 RSS 命中 1 篇候选（`source=钛媒体（站内检索）`，正文 10166 字，`status=ok`），`errors=[]`。
- 未执行：真实 `chat/stream` 或工作流端到端触发固定站点降级（可在启动后端后，用百度/360 均无结果的非商品问题或临时关闭搜索开关验证）、Ollama 流式回答、飞书投递。

### 17.4 文档统一清单（本轮已完成）

- `README.md`：替换 3 个失效链接（`落地顺序.txt`、`开发顺序.txt`、`毕业论文-目录与参考文献-核验版.docx` → `毕业论文.docx`）；知识库状态、检索决策、搜索与数据源、下一步改为“仅搜索入库（35 篇 / 85 切片）+ 百度/360 无可用结果时降级到中国新闻网/钛媒体固定站点查找并入库”；测试数 131。
- `backend/README.md`：顶部状态、检索步骤（新增固定站点降级段）、环境变量（`FIXED_SITE_*`）、测试章节（131 项、工作流 12 项）、“当前已接入/外部服务”更新；知识库章节说明 `--remove-seed` 不删“（站内检索）”文档。
- `data/README.md`：召回链路、固定站点降级来源标注、清理命令作用范围更新。
- `docs/architecture.md`：§5.5 数据流程/检索决策/固定站点降级条款与 §9 实现快照更新（`fixed_sites.py`、`fixed_site_search`、131 项测试、固定站点在线冒烟）；§9 同步 `subscription_digest 1.1.0`。
- `docs/experiments.md`：升至 v1.8；§1.1/§1.2/§1.5 回退口径更新；§1.7 重写为“知识库清理与固定站点降级（2026-12-20，同日修正口径）”，含实现参数、边界、131 项测试与冒烟结果。
- `docs/scope.md`：升至 v1.10；§2 数据采集验收改为固定站点降级；§8 新增“2026-12-20（修正）固定站点降级链路”，原 12-20 节标注 kb_fallback 部分已被取代并保留历史记录。
- `docs/thesis-outline.md`：升至 v1.7（2026-12-20）；4.2 补充固定站点降级实现与来源标注，4.3 替换为固定站点降级描述，4.5 说明订阅不降级到旧知识库或固定站点；订正 `毕业论文.docx` 非空说明。
- `docs/api.md`：升至 v1.8；实现状态与 `/chat/stream` 检索说明改为固定站点降级语义、`fixed_site_search` 工具记录与 `mode=none` 的失败说明。
- `docs/architecture-v2.html`：数据流水线标题/步骤/提示移除“种子采集”，提示改为“百度/360 与平台检索无可用结果时降级到中国新闻网/钛媒体固定站点查找并入库”。
- `docs/handoff.md`：本文件（头部、§1、§2、§7、§8、§14 注、§16.1/16.1.1/16.2.1/16.6/16.7 同步 + 本章重写）。

### 17.5 未完成与边界

- 本轮未提交 Git（改动留在工作树，需用户确认后提交）；未修改 `.env`、前端、订阅/通知业务代码与既有用户/会话/订阅/运行/投递记录；开发库知识库仍为清理后的 35 篇 / 85 切片（在线冒烟未写库）。
- 未重跑真实百度/360 整链、Ollama 流式回答与飞书投递；固定站点降级只在 `search_fixed_sites` 层做了一次在线冒烟，整链（搜索为空 → 固定站点 → 入库 → 回查 → 模型回答）需在下一轮启动后端后做人工验收；验收时注意新入库的“（站内检索）”文档会真实写入开发库。
- 原 16.2.2（订阅真实闭环验收）、16.2.3（并发幂等加固）、16.3/16.4/16.5（两个 Skill、Agent Runtime、评测与平台）仍按计划待做；第 16 节其余设计不受本轮影响。
- 知识库当前仅 35 篇搜索入库文档、主题分布取决于历史搜索查询，规模偏小；12-31 关卡前可通过真实提问/订阅运行与固定站点降级自然增长，或按论文需要另行执行受控搜索入库（不得再用固定来源种子批量写入）。
- 固定站点降级基于标题/正文关键词匹配与站点最新内容，存在时效与覆盖限制（例如中国新闻网滚动列表仅覆盖近期财经资讯、钛媒体 RSS 仅约最近数十篇）；论文实验应记录触发次数、命中率与延迟，不把它表述为完整站内搜索 API。
- `毕业论文.docx`（12-17 v1.1）尚未按 `docs/thesis-outline.md` v1.7 刷新；`data/logs/mcp_audit.jsonl` 仍被 Git 跟踪（可选清理）。

## 18. 2026-12-20 P0 实施：订阅并发与幂等加固（已实施）

> 性质：按 16.2.3 设计完成本地代码、迁移、离线测试与文档同步；未提交 Git，未发送真实飞书消息，未重跑真实搜索/Ollama，未做 MySQL/多进程压测。受影响的数据库表只在开发库 `data/agent.db` 做幂等补列/索引（执行前已备份 `data/agent.db` 与 `data/chroma/` 到 `%TEMP%\agent_kb_backup_20261220_133150`）。

### 18.1 目标与结果

- 目标：在不引入分布式调度的前提下，消除单进程内“并发手动/定时执行重复分析”和“并发重试重复发送”。
- 结果：
  1. `subscription_runs` 新增可空列 `active_key VARCHAR(64)` 与唯一索引 `ux_subscription_runs_active_key`；`RUNNING` 运行写入 `str(subscription_id)`，进入 `SUCCEEDED`/`NO_CHANGE`/`FAILED`/`DELIVERY_FAILED` 时清空。
  2. `deliver_delivery` 发送前通过 `claim_delivery` 原子 CAS 抢占投递权，`PENDING/FAILED → SENDING` 且 `attempt_count+1` 在同一条 `UPDATE ... WHERE status IN (...)` 完成；并发重试只发送一次。
  3. 新增 `ensure_runtime_schema(engine)` 轻量迁移（不引入 Alembic），`init_db()` 末尾调用，兼容 SQLite 与 MySQL 的幂等补列/建索引。
  4. 订阅专项测试 8 → 12 项，后端全量 **`135 passed`**（2026-12-20，约 20 秒）。

### 18.2 代码与行为变更

| 文件 | 变更 |
|---|---|
| `backend/app/db/models.py` | `SubscriptionRun` 增加 `active_key: str \| None`（`String(64)`）；`__table_args__` 增加 `Index("ux_subscription_runs_active_key", "active_key", unique=True)`，保留 `UniqueConstraint("subscription_id", "scheduled_at")` |
| `backend/app/db/migrations.py`（新增） | `ensure_runtime_schema(engine)`：`inspect(engine)` 检查 `subscription_runs.active_key` 列与 `ux_subscription_runs_active_key` 索引，缺失时执行 `ALTER TABLE ... ADD COLUMN active_key VARCHAR(64) NULL` 与唯一索引 DDL（SQLite 用 `CREATE UNIQUE INDEX IF NOT EXISTS`，其他方言用普通 `CREATE UNIQUE INDEX`）；幂等，表不存在时直接返回。P1 需要的 `subscriptions.request_key` 尚未加入，留到 P1 再扩展 |
| `backend/app/db/session.py` | `init_db()` 在 `Base.metadata.create_all()` 后调用 `ensure_runtime_schema(engine)` |
| `backend/app/services/subscriptions.py` | ① `execute_subscription`：保留 `RUNNING`/`DELIVERY_FAILED` 预检查；先检查再在同一事务中插入带 `active_key=str(subscription_id)` 的 `RUNNING` 运行并推进定时执行的 `next_run_at`；捕获 `IntegrityError` → 回滚 → `AppError(409, 40902, "订阅已有运行中的任务或该时段已执行")`，此时不推进 `next_run_at`，下个轮询周期重试；分析失败、`NO_CHANGE`、投递失败、投递成功与中断恢复路径均清空 `active_key`。② 新增 `claim_delivery(delivery_id, *, now=None) -> str`：一条 `UPDATE deliveries SET status='SENDING', attempt_count=attempt_count+1, updated_at=... WHERE id=:id AND status IN ('PENDING','FAILED')`；`rowcount==1` 返回 `"CLAIMED"`，否则重读返回 `"SUCCEEDED"`/`"SENDING"`/`"FAILED"`/`"PENDING"`/`"NOT_FOUND"`。③ `deliver_delivery`：先做存在性/归属/已成功/运行已完成检查，再调用 `claim_delivery`；`SUCCEEDED` 幂等返回 `run_dict`，`SENDING` 返回 409/40903“投递正在发送中”，其他未抢占状态返回 409/40903“投递状态正在变化，请稍后重试”；`CLAIMED` 后才解密配置并发送；解密失败也计入本次尝试并标记 `FAILED` + 运行 `DELIVERY_FAILED` + 清空 `active_key`。④ `recover_interrupted_runs` 在将 `SENDING→FAILED`、`RUNNING→FAILED` 时清空 `active_key` |
| `backend/tests/test_subscriptions.py` | 订阅专项由 8 项增至 12 项：新增并发手动执行、`active_key` 唯一约束与终态清空后可再次执行、并发投递重试、`claim_delivery` 返回语义 4 项；中断恢复用例改为断言 `active_key` 被清空（兼容迁移前 `active_key=NULL` 的遗留 `RUNNING` 行） |

### 18.3 测试与验证

- `backend` 目录运行 `pytest -q` → **`135 passed in 20.41s`**（原 131 项 + 新增 4 项；订阅专项 12 项、工作流专项 12 项不变）。
- 新增用例明细（`backend/tests/test_subscriptions.py`）：
  1. `test_concurrent_manual_runs_only_one_creates_workflow`：线程 A 进入慢工作流并持有 `RUNNING` 占坑，线程 B 手动执行得到 409/40902；只调用 1 次 `run_workflow`、只生成 1 条 `SubscriptionRun`，结束后 `active_key=None`。
  2. `test_active_key_unique_constraint_and_cleared_allows_next_run`：直接插入相同 `active_key` 的两条 `RUNNING` 记录触发 `IntegrityError`（唯一索引生效）；真实执行 `NO_CHANGE` 与工作流异常 `FAILED` 后 `active_key` 均清空，前一次结束后可再次执行。
  3. `test_concurrent_delivery_retry_sends_once`：制造一次投递失败后两个线程并发重试，仅 1 次进入 `send_feishu`，另一请求得到 409/40903；最终 `SUCCEEDED`，`attempt_count=2`（首次失败 1 次 + 重试 1 次）。
  4. `test_claim_delivery_return_semantics`：`PENDING → CLAIMED` 后 `status=SENDING`、`attempt_count=1`；再次抢占返回 `SENDING` 且次数不变；置为 `SUCCEEDED` 后返回 `SUCCEEDED`；不存在的 ID 返回 `NOT_FOUND`。
- 更新用例：`test_recovery_marks_interrupted_analysis_and_delivery` 断言被中断的 `delivery_run` 与 `analysis_run` 均清空 `active_key`。
- 开发库迁移校验：`data/agent.db` 的 `subscription_runs` 已含 `active_key` 列与 `ux_subscription_runs_active_key` 唯一索引；既有 3 条运行（1 `SUCCEEDED`、2 `NO_CHANGE`）`active_key` 均为 `NULL`，`deliveries` 仍为 1 条 `SUCCEEDED`（`attempt_count=3`），未改动历史记录。
- 现状快照（13:33 CST）：因用户本机运行中的后端在 13:12–13:22 CST 进行了真实对话检索，开发库知识库自然增长为 **46 篇 / 125 个切片**（文档 id 11–56，Chroma `embeddings` 表 125 行，`source in ('中国新闻网','钛媒体')` 为 0）；12-20 清理后的 35 篇 / 85 切片为历史快照，后续以实际查询为准。
- 未执行：真实多请求并发压测、MySQL 8 上的迁移与并发验证、真实飞书投递/调度/重启验收、Ollama 流式回答与真实搜索整链。

### 18.4 文档同步

- `backend/README.md`：更新订阅并发/幂等说明（`active_key`、`claim_delivery`、`ensure_runtime_schema`）、订阅专项 12 项与后端全量 135 项。
- `docs/er.md`：调度幂等说明由“仅服务层非原子检查”更新为 `active_key` 唯一索引 + 投递 CAS 已实现，注明仍为单实例、`request_key` 属 P1。
- `docs/architecture.md`：§5.4.2 当前实现更新为数据库占坑 + 投递 CAS，仍无跨进程租约/自动退避重试；§9 验证快照更新 135 项与订阅专项 12 项。
- `docs/api.md`：订阅与投递说明补充并发冲突语义（409/40902、409/40903）。
- `docs/experiments.md`：补记并发加固测试结果（135 项）；`docs/scope.md` 更新当前限制与验证数量；`README.md` 更新测试数与下一步。
- `docs/handoff.md`：本文件（头部、§1、§7、§8、§14.5/14.8、§16.1、§16.2.3、§16.6、§16.7 + 本章）。

### 18.5 未完成与下一步

- 本轮未提交 Git，改动留在工作树；未修改前端、`.env`、订阅/通知业务路由与历史数据。
- 本机正在运行的后端进程是在本轮修改前启动的（约 13:11 CST）；需重启后端后再做真实订阅验收，使新代码（`active_key` 字段映射与 `claim_delivery`）生效；开发库结构已迁移，新旧代码均可读取（`active_key` 可空）。
- P0 剩余（16.2.2）：确认真实飞书 `deliveries.id=1` 是否实际送达并归档；重启后端后等待/构造到期订阅，补齐 `SCHEDULED` 运行、`next_run_at` 推进、重启中断恢复、失败只重投的真实脱敏证据；真实投递前先人工核对，避免重复消息。
- P1（16.3）：实现 `subscription_manage 1.0.0` 与 `notification_push 1.0.0`，复用 `claim_delivery` 作为唯一发送路径；在 `ensure_runtime_schema` 中补充 `subscriptions.request_key` 列与 `(user_id, request_key)` 唯一索引；改造 MCP `skill_list` 不暴露 `data_scope=self` 的 Skill。
- 12-31 关卡前按 `docs/thesis-outline.md` v1.7 刷新 `毕业论文.docx`；与指导老师确认 1/31 关卡口径（竞品/渠道暂缓是否覆盖 ≥3 商业 Skill、≥2 分析工作流）。

## 19. 2026-12-20 P1 实施：订阅/推送 Skill、权限分层与 `cs_faq` 删除（已实施）

> 性质：按 16.3 设计与用户要求完成本地代码、迁移、离线测试与文档同步；未提交 Git，未发送真实飞书消息，未调用真实搜索/Ollama。开发库 `data/agent.db` 已由 `init_db()`/`ensure_runtime_schema` 幂等补列建索引，并清理了 `cs_faq` 的 Skill 记录。本机正在运行的后端进程启动早于本轮改动，需要重启后端才能加载两个新 Skill 与最新路由/权限。

### 19.1 目标与结果

- 目标：① 删除历史实验骨架 `cs_faq` 相关代码与记录；② 完成 P1——`subscription_manage 1.0.0`、`notification_push 1.0.0`、按角色授权、MCP 不暴露 `data_scope=self` Skill、`subscriptions.request_key` 幂等迁移与离线测试；③ 说明 `subscription_search` 的作用。
- 结果：
  1. `cs_faq` 适配器、manifest、测试与开发库记录已删除；`skills` 表当前正好 4 个内置 Skill：`news_search 1.0.0`、`subscription_search 1.0.1`、`subscription_manage 1.0.0`、`notification_push 1.0.0`。
  2. 两个新 Skill 注册成功：均 `data_scope=self`、`confirm` 确认门、只操作本人订阅/投递、入参不含 Webhook/密钥/任意文本或接收人；REST USER JWT 可调用，MCP `skill_list` 不列出、`skill_invoke` 返回 40302。
  3. 权限改为 `ROLE_PERMISSIONS` 按角色授予；`subscriptions.request_key` 列与 `(user_id, request_key)` 唯一索引迁移就绪；开发库校验 `documents=49`、`chunks=137`、种子来源 0 条。
  4. 新增 `backend/tests/test_subscription_skills.py` 12 项；后端全量 **`146 passed in 25.98s`**（原 135 项 - 1 项 `cs_faq` 专属用例 + 12 项 P1 = 146）。

### 19.2 代码与行为变更

| 文件 | 变更 |
|---|---|
| 删除 `backend/app/skills/cs_faq.py`、`backend/app/skills/manifests/cs_faq.json` | 移除历史 FAQ 适配器与清单；`tests/test_skill_registry.py` 删除 `test_faq_skill_limits_document_categories`，列表/MCP/启停用例改用 `news_search`/`subscription_manage`；`tests/test_skill_api.py` 的停用/启用与调用断言改用 `subscription_manage` 并确保 `finally` 恢复启用。开发库清理 `cs_faq` 的 `Skill`、`SkillVersion` 与 `ToolCall` 记录（实际删除时 `tool_calls` 为 0 行） |
| `backend/app/skills/registry.py` | 移除 `_DEFAULT_PERMISSIONS`；新增 `ROLE_PERMISSIONS`：`USER` → `news:search`、`subscription:manage`、`notification:push`；`SERVICE` → `news:search`；`ADMIN` 在 `_check_permissions` 直接放行。新增 `is_mcp_callable(manifest)`：`data_scope=="self"` 返回 False，且 `permissions` 必须被 `SERVICE` 权限覆盖。`_check_permissions` 仍对 `data_scope=self` 且 `context.user_id is None` 返回 403/40302，缺权限返回 403/40303 |
| `backend/app/mcp_server/server.py` | `skill_list()` 改为 `[item for item in list_skills() if is_mcp_callable(item)]`；`skill_invoke` 仍以 `SkillContext(user_id=None, role="SERVICE")` 执行，调用两个 self Skill 返回 40302；`news_search`/`subscription_search` 仍可经 MCP 调用 |
| `backend/app/skills/subscription_manage.py` + `manifests/subscription_manage.json`（新增） | `1.0.0`，`permissions=["subscription:manage"]`，`data_scope="self"`，`timeout_seconds=30`。动作 `list/get/create/update/set_enabled/disable`，输出固定五键 `status/message/subscription/subscriptions/preview`（`additionalProperties=false`）。`create`：校验名称/主题/`lookback_days`/interval 或 cron/时区并计算 `next_run_at`；不接收 Webhook；按 `copy_delivery_from_subscription_id` 复制本人既有订阅的密文（省略时自动选本人最近可用投递配置；无可用目标返回 `NEED_DELIVERY_TARGET` 且不落库；指向他人/不存在返回 `NOT_FOUND`）；`request_key`（8–64）先查同用户同键返回既有订阅，`IntegrityError` 回滚后重查；`preview` 仅含名称/主题/调度/掩码/下次运行时间。`update`：只改 `name/query/schedule_type/schedule_expr/timezone/lookback_days/enabled`，禁止修改投递目标，至少一个可改字段；调度或启停变化时重算 `next_run_at`（停用为 `None`），仅改主题等不重置下次运行。`set_enabled`/`disable`：停用清空 `next_run_at`、保留历史。写动作 `confirm != true` 只返回 `NEED_CONFIRMATION` + `preview`，`confirm=true` 才落库 |
| `backend/app/skills/notification_push.py` + `manifests/notification_push.json`（新增） | `1.0.0`，`permissions=["notification:push"]`，`data_scope="self"`，`timeout_seconds=30`。动作 `send_test/retry_delivery/get_delivery`，入参仅 `action/subscription_id/delivery_id/request_key/confirm`（无 webhook/secret/text/channel/recipient），输出固定四键 `status/message/delivery/preview`，状态枚举 `OK/NEED_CONFIRMATION/ALREADY_DELIVERED/IN_PROGRESS/ATTEMPT_LIMIT/RATE_LIMITED/NOT_FOUND/INVALID`。`send_test` 先校验本人订阅，`confirm=false` 返回预览（含掩码目标、固定模板提示、`request_key`），`confirm=true` 调 `send_test_message`；`retry_delivery` 校验本人投递，`SUCCEEDED→ALREADY_DELIVERED`、`SENDING→IN_PROGRESS`、`attempt_count>=10→ATTEMPT_LIMIT`、非 `FAILED` 或所属运行非 `DELIVERY_FAILED`→`INVALID`；`confirm=true` 后 TEST 运行调用 `deliver_test_delivery`，普通运行调用 `deliver_delivery` 并取返回 `delivery`，捕获 40903 映射 `IN_PROGRESS/ALREADY_DELIVERED`，重发失败映射 `INVALID`；`get_delivery` 只读返回本人 `delivery_dict` |
| `backend/app/services/subscriptions.py` | 新增 `TEST_TRIGGER="TEST"`、`MAX_DELIVERY_ATTEMPTS=10`、`_TEST_RATE_WINDOW_SECONDS=60`；新增 `normalize_subscription_fields`（校验并归一名称/主题/`lookback_days`，供 REST 与 Skill 复用）；`_seen_document_ids` 与 `execute_subscription` 的活动运行/失败投递查询均排除 `trigger_type=TEST`；新增 `_test_message_text`（固定模板“【订阅测试】<订阅名>\\n发送时间：<ISO>\\n这是一条连通性测试消息，不含分析内容。”）、`deliver_test_delivery`（复用 `claim_delivery` 与解密/发送，更新 Delivery 与 TEST run 为 `SUCCEEDED` 或 `FAILED/DELIVERY_FAILED`）、`send_test_message`（幂等键 `subscription-test:<subscription_id>:<request_key>`，同键返回既有投递不重发；同订阅 60 秒内已有测试投递返回 `RATE_LIMITED`；创建 `SubscriptionRun(trigger_type="TEST", status="RUNNING")` + PENDING Delivery，`IntegrityError` 重查既有；发送后返回 `OK/RATE_LIMITED/NOT_FOUND`） |
| `backend/app/api/subscriptions.py` | `list_runs` 与 `get_run` 过滤 `SubscriptionRun.trigger_type != TEST_TRIGGER`，测试消息的合成运行不进入订阅运行历史；普通订阅/投递接口不变 |
| `backend/app/db/models.py`、`backend/app/db/migrations.py` | `Subscription.request_key`（`String(64)`, nullable）与 `Index("ux_subscriptions_user_request_key", "user_id", "request_key", unique=True)`；`ensure_runtime_schema` 幂等补 `subscriptions.request_key` 列与唯一索引（SQLite 用 `CREATE UNIQUE INDEX IF NOT EXISTS`，其他方言普通 CREATE） |
| `backend/tests/test_subscription_skills.py`（新增）、`test_skill_registry.py`、`test_skill_api.py` | P1 专项 12 项全离线；覆盖本人隔离/掩码、create 复制本人加密配置与审计脱敏、无目标 `NEED_DELIVERY_TARGET` 不落库、copy 他人 `NOT_FOUND`、同 `request_key` 幂等只生成一条、update 重算 `next_run_at` 与 disable 清空 `next_run_at` 保留运行历史、写动作确认门无 DB 变化、send_test 首次成功/同键不重发/60 秒冷却、retry 仅 FAILED 生效且 SUCCEEDED 不重发（`send_feishu` 调用次数不增）、并发两次 retry 仅发送一次、MCP `skill_list` 隐藏 self 且 `skill_invoke` 返回 40302、REST USER 调用成功与 `user_id=None`/无权限拒绝。测试用 monkeypatch 替换 `app.services.subscriptions.run_workflow`/`send_feishu`，不访问真实网络 |

### 19.3 `subscription_search` 的作用（用户询问说明）

- 位置：`backend/app/skills/subscription_search.py`，manifest `1.0.1`，权限 `news:search`，`data_scope=public`，`timeout_seconds=120`；由 `subscription_digest 1.1.0` 工作流的 `retrieve` 节点调用。
- 职责：订阅摘要的“证据采集器”。复用 `search_and_ingest(query, max_pages=limit)` 走“本地知识库强命中？→ 否则百度优先/360 兜底通用搜索 → 抓取入库 → 限定新文档回查”；再按 `exclude_document_ids`（上次成功推送游标）排除已推送文档，按 `lookback_days`（默认 7）过滤可确认发布时间且未过期的资料；单轮最多返回 `limit=1~3` 条增量 chunks 与 `document_ids`。
- 不负责：`subscription_search` 不负责调度（`scheduler.py` 轮询）、不生成摘要（`subscription_digest` 的 `answer` 节点/LLM）、不发送消息（`claim_delivery`/`deliver_delivery`/飞书适配器）、不推进游标（只有投递成功后由 `execute_subscription`/`deliver_delivery` 合并 `seen_document_ids`）；`count=0` 时工作流返回 `NO_CHANGE`，不调用模型、不创建投递；它不降级到本地旧知识库或固定站点，避免把旧资料重复推送。`subscription_manage` 管“订阅配置”，`notification_push` 管“测试/重试/查投递”，三者职责不同。
- 新增订阅/推送 Skill 的关系：`subscription_manage` 可作为对话入口创建订阅，`notification_push.send_test` 可验证飞书连通性；真正定时摘要仍由现有调度器 + `subscription_digest` + `subscription_search` 完成（P2 才把两个交互 Skill 接入 Agent 对话）。

### 19.4 测试与开发库校验

- `backend` 目录执行 `.\.venv\Scripts\python.exe -m pytest -q` → **`146 passed in 25.98s`**（2026-12-20）；`compileall -q app` 退出码 0。运行测试会追加 `data/logs/mcp_audit.jsonl`，已在测试后 `git checkout -- data/logs/mcp_audit.jsonl` 恢复。
- 测试基线：之前 135 项；本轮删除 1 项 `cs_faq` 专属用例、新增 12 项 P1 用例，净增 11 → 146。
- 开发库 `data/agent.db` 校验：
  - `subscriptions` 列含 `request_key`；索引 `ux_subscriptions_user_request_key ON subscriptions(user_id, request_key)` 存在；`subscription_runs` 索引 `ux_subscription_runs_active_key` 仍在；
  - `skills` 为 `news_search 1.0.0`、`notification_push 1.0.0`、`subscription_manage 1.0.0`、`subscription_search 1.0.1`，均 `enabled=1`；无 `cs_faq`；
  - `subscription_runs` 仍为 4 条既有 `MANUAL` 记录（id1 `SUCCEEDED`、id2/3/4 `NO_CHANGE`），`deliveries` 仍为 1 条 `SUCCEEDED`（`attempt_count=3`）；无 `SCHEDULED` 记录；
  - `documents=49`、`chunks=137`，`source in ('中国新闻网','钛媒体')` 为 0 条（随真实对话与测试运行自然增长，以实际查询为准）。
- 本轮 `pytest` 会在开发库创建测试用户/订阅/调用审计等 fixture 数据（既有测试套件惯例），未删除历史用户订阅/运行/投递记录。
- 未执行：真实飞书发送、真实百度/360 与 Ollama 调用、前端构建（本轮未改前端）、MySQL 实测。

### 19.5 文档同步

- `README.md`、`backend/README.md`：更新 Skill Registry（4 个内置 Skill、`cs_faq` 已删除、角色权限、`subscription_search` 作用、MCP `skill_list` 过滤、两个新 Skill 语义）、订阅验收口径（用户口头确认真实验收、脱敏证据待归档）、测试数 146 与下一步（P2 + 补证据）。
- `docs/api.md` 升至 v1.10：补充 2.5 节两个新 Skill 的 manifest/动作/状态/示例与 MCP 暴露边界；2.7 节补充 `TEST` 运行过滤、`request_key` 迁移与验收口径；3.2 节更新 `skill_list` 过滤与 4 个 Skill 状态；第 4 节更新实现进度。
- `docs/architecture.md` 升至 v2.9：5.2/5.4/§9 更新 4 个 Skill、权限分层、MCP 过滤、`request_key`、146 项测试与当前验收边界。
- `docs/er.md` 升至 v1.2：`subscriptions.request_key` 字段/唯一索引与一致性规则补充。
- `docs/experiments.md` 升至 v2.0：新增 §1.9 P1 实验记录与验证；`docs/scope.md` 升至 v1.12：删除 `cs_faq` 相关范围表述并新增 P1 变更记录；`docs/thesis-outline.md` 升至 v1.8：4.4/4.5 更新已实现 Skill 与验收口径。
- `docs/handoff.md`：本文件（头部、§1、§2、§6、§7、§8、§9、§11、§14.8、§16.1/16.3/16.6、§18 后续指针 + 本章）。

### 19.6 未完成与下一步

- 本轮未提交 Git（改动留在工作树）；未修改前端与 `.env`。本机正在运行的后端进程早于本轮修改启动，需重启后端使 `subscription_manage`/`notification_push`、权限与迁移代码生效；重启后可做一次 REST 冒烟：`POST /api/v1/skills/subscription_manage/invoke`（`{"arguments":{"action":"list"}}`）与 `POST /api/v1/skills/notification_push/invoke`（`{"arguments":{"action":"get_delivery","delivery_id":1}}`），均为只读、不发送消息。
- P0 收口（16.2.2）：用户已口头确认订阅真实验收，仍建议补记脱敏证据：真实飞书 `deliveries.id=1` 确认、至少 1 条 `trigger_type=SCHEDULED` 到期运行与 `next_run_at` 推进、重启中断恢复、失败只重投不新增 `workflow_run`；表为空前文档不得写“真实定时调度/重启恢复已归档验收”。
- **下一步 P2（16.4）**：实现规则意图路由、`/api/v1/agent/run`、`agent_runs` 持久化、写操作确认门（强制首次 `confirm=false`，用户下一条确认后 `confirm=true` 重放）、前端“智能体模式”；把 `subscription_manage`/`notification_push` 接入对话，资讯意图仍委托 `business_news`；补 `backend/tests/test_agent_runtime.py` 约 12 项离线用例。
- 之后 P3（16.5）：150–200 题评测集与 E1/E2/E3/E6/E7、Token 账本/Redis/MySQL、管理后台；12-31 前按 `docs/thesis-outline.md` 最新版刷新 `毕业论文.docx`；与指导老师确认竞品/渠道暂缓是否覆盖 ≥2 条分析工作流关卡（商业 Skill 数量 4 已满足 ≥3）。

## 20. 2026-12-20 P2 实施：Agent 多步工具循环与前端智能体模式（已实施）

> 性质：按 16.4 设计完成本地代码、新表、接口、前端开关与离线测试；未提交 Git，未调用真实 Ollama/搜索/飞书，未执行浏览器端到端验收。本机正在运行的后端与前端 dev server 若早于本轮启动，需要重启后加载新路由与新页面。

### 20.1 目标与实现范围

- 新增 `backend/app/agent/intent.py`：可解释规则意图路由（不额外调用模型）——
  - 命中订阅/定时/每天/每周/每月/提醒我/推送/发到飞书/暂停推送/取消订阅/测试消息/重试投递/投递记录等 → `SUBSCRIPTION`；
  - 未命中订阅词且命中竞品/渠道/对比产品融资渠道等模式 → `UNSUPPORTED`；
  - 其余默认 `NEWS`。
- 新增 `backend/app/agent/runtime.py`：
  - `NEWS`：委托已验收的 `business_news` 工作流（透传 `conversation_id` 与 `trace_id`），记录 `delegated_workflow_run_id`，答案/引用/用量从工作流结果读取；会话消息由工作流 `persist_conversation` 写入，Agent Runtime 不重复写；工作流失败时 AgentRun 记 `FAILED` 且不写半截消息。
  - `UNSUPPORTED`：固定回答“竞品对比和渠道对比分析暂未开放…”，不调用模型或工具，写入会话。
  - `SUBSCRIPTION`：进入最多 6 轮的工具循环，读取当前用户可用且已启用的 Skill（`ROLE_PERMISSIONS` 校验、`data_scope=self` 需已登录身份；当前 4 个内置 Skill），把 `skill_id`、描述与 `input_schema` 序列化进 system Prompt；LLM 只能返回 `{"action":"tool","tool":...,"arguments":{...}}` 或 `{"action":"final_answer","answer":"..."}`。
  - 护栏：整体 120 秒超时；非法 JSON 追加格式纠正重试 1 次，连续失败降级为 `FAILED`；工具不在清单记 `TOOL_NOT_AVAILABLE`；相同 `(tool, 规范化参数)` 第二次记 `DUPLICATE_CALL` 不执行；参数含 `webhook/secret/token/password` 等敏感键记 `SENSITIVE_ARGUMENT_REJECTED` 且不执行；同一工具参数校验连续失败两次后不再调用；工具异常/超时（504）转为 `ERROR`/`TIMEOUT` 观察反馈模型并记入 `state.errors`；工具结果作为不可信数据放入 `user` 角色的【工具结果】并截断 4000 字；`news_search` 在 Agent 直调时强制 `ingest=false`（只读预览，入库仍由 `business_news` 工作流负责）。
  - 写操作确认门：`subscription_manage` 的 `create/update/set_enabled/disable` 与 `notification_push` 的 `send_test/retry_delivery` 首次调用一律由 Runtime 强制 `confirm=false`（即使模型填 `true`），工具返回 `NEED_CONFIRMATION` + 掩码预览后进入 `WAITING_CONFIRMATION`，`state.pending={tool, arguments(不含 confirm), preview}`；只有会话中最近一条待确认记录且用户下一条消息为明确同意（或显式 `confirm=true`）时，才以 `confirm=true` 重放同一 `tool + arguments`；用户回复“取消/算了/不要…”生成取消运行并清空 pending（不执行写操作）；用户提出新要求则清空旧 pending 重新路由；旧 pending 清空写入旧运行 `state.pending_resolution`，避免后续误重放。
  - 会话：未传 `conversation_id` 时自动创建 `BUSINESS_INFO` 会话，`SUCCEEDED / WAITING_CONFIRMATION / MAX_ROUNDS` 写入本轮 user/assistant 消息；助手消息 `tool_calls` 记录 `tool=agent`、`agent_run_id`、`intent`、`status`、步骤摘要、`workflow_run_id`、`subscription_id`、`delivery_id` 与待确认 `pending`（仅掩码预览）；`FAILED` 不写消息；越权/归档 `conversation_id` 在创建运行记录前返回 404/40401 或 409/40901。
- 持久化：`backend/app/db/models.py` 新增 `AgentRun`（`agent_runs` 表：`id`、`user_id` FK indexed、`conversation_id` nullable FK indexed、`status`、`intent`、`state` JSON、`trace_id`、`started_at`、`finished_at`），由 `create_all` 自动建表，不改旧表与迁移逻辑。
- 接口：新增 `backend/app/api/agent.py` 并在 `main.py` 挂载——
  - `POST /api/v1/agent/run`：body `{"message": str(1..4000), "conversation_id": int|null, "confirm": bool=false}`，同步返回完整运行记录（`run_id`、`conversation_id`、`status`、`intent`、`state`、`trace_id`、`started_at`、`finished_at`）；
  - `GET /api/v1/agent-runs/{run_id}`：本人可读，ADMIN 可按 ID 读；他人或不存在的记录返回 404/40409；
  - `GET /api/v1/agent-runs?conversation_id=&limit=`：当前用户运行列表（倒序）。
- 前端：新增 `frontend/src/api/agent.js`；`ChatView.vue` 输入区新增默认关闭的“智能体模式”开关（关闭时完全保留原 SSE 行为），开启后调用 `/api/v1/agent/run`，助手气泡展示工具步骤时间线（工具名、状态、耗时）、待确认卡片（预览 + “确认执行/取消”按钮，发送下一条用户消息“确认”/“取消”）以及最终回答/引用；`ChatMessage.vue` 支持读取历史消息 `tool_calls` 中的 `agent` 摘要恢复步骤与待确认展示。

### 20.2 与原 16.4 设计的差异

- 16.4.3 写“NEWS 委托不重复写会话消息”，实现时若 `conversation_id` 为空由 Runtime 先创建会话再委托 `business_news`，使工作流能够把本轮消息写入新会话；用户明确传入 `conversation_id` 时沿用。
- 16.4.2 仅列 3 个工具，实现按 16.4.3 工具清单暴露当前 4 个内置 Skill；其中 `news_search` 强制只读（`ingest=false`），`subscription_search` 保留为可用 Skill（只读请求由模型决定）。若后续认为 Agent 不应直接调用增量采集器，可在 `_available_tools` 过滤。
- 16.4.3 写“连续坏 JSON 降级结束”，实现状态为 `FAILED` 并返回明确格式异常说明；`MAX_ROUNDS` 作为独立终态返回已完成步骤摘要，并写入会话（避免前端刷新后丢失降级回答）。
- 16.4.3 写“工具参数校验失败最多重试 1 次同工具”，实现为首次失败后允许一次重试，连续两次无效后再次调用直接记 `INVALID_ARGUMENTS` 不执行。
- 16.4.4 助手消息 `tool_calls` 除 `agent_run_id` 等摘要外还保存待确认 `pending`（仅掩码预览），用于页面刷新后恢复确认卡片；旧 pending 被取消/确认/替代后旧运行 `state.pending` 清空，但历史消息内快照保留且前端仅在最后一条助手消息待确认时展示可点击按钮。
- 新增 `test_get_agent_run_admin_can_read_other_users_run` 等覆盖；`agent_runs` 用户隔离通过 REST 联调验证（他人读取 404/40409）。

### 20.3 验证

- `backend`：`.\.venv\Scripts\python.exe -m compileall -q app` 退出码 0；`.\.venv\Scripts\python.exe -m pytest -q` → **`158 passed in 29.23s`**（原 146 + `tests/test_agent_runtime.py` 12 项）。
- P2 专项 12 项覆盖：意图规则与 UNSUPPORTED 不调用模型/工具；NEWS 委托 `business_news` 且不重复写消息（会话恰好 user/assistant 2 条）；list→create 预览进入 `WAITING_CONFIRMATION` 且库内无新订阅；模型自填 `confirm=true` 被改写为 `false` 且审计记录 `confirm=false`；确认后 `confirm=true` 重放创建成功且 `subscription_id` 落在 `state.steps`；取消不执行写操作并清空旧 pending；重复 `(tool, args)` 第二次记 `DUPLICATE_CALL`；坏 JSON 重试 1 次成功与连续坏 JSON 降级；6 轮上限 `MAX_ROUNDS`；工具超时反馈模型后仍可结束且错误保留；`agent_runs` API 本人可读/他人 404；越权或归档会话在创建运行记录前拒绝；ADMIN 可按 ID 读取。
- 前端：`npm run build` 通过（Vite 生产构建）。
- 未执行：真实 Ollama 智能体多步工具对话、真实浏览器点击确认/取消端到端演示、多步工具真实网络调用；测试中 LLM 全部使用替身，写操作确认/取消/越权/并发等均使用临时测试 SQLite 与本地 Skill 代码。

### 20.4 文档同步

- `README.md`、`backend/README.md`：更新 Agent Runtime/P2 已实现、前端智能体模式、测试数 158 与下一步（补订阅脱敏证据 → P3 评测/账本/Redis）。
- `docs/api.md` 升至 v1.11：新增 2.8 节 Agent 运行时接口（`/agent/run`、`/agent-runs` 示例、状态与确认门），更新实现状态与建议顺序。
- `docs/architecture.md` 升至 v2.10：5.1 Agent Runtime 与 §9 实现快照更新 P2 实现、`agent_runs`、158 项测试与边界。
- `docs/er.md` 升至 v1.3：ER 图与表说明新增 `agent_runs`。
- `docs/experiments.md` 升至 v2.1：新增 §1.10 P2 实验记录。
- `docs/scope.md` 升至 v1.13：新增 P2 变更记录与验证数 158。
- `docs/thesis-outline.md` 升至 v1.9：更新 4.4/4.5 已实现 Agent Runtime、智能体模式、158 项测试与未验收边界。
- `docs/handoff.md`：本文件（头部、§1、§2、§6、§7 检查清单、§14.8、§16.6、§18 后指针 + 本章）。

## 21. Skill 包结构向主流 Agent Skills 规范靠拢（2026-12-20）

### 21.1 变更内容

- 目录调整：`backend/app/skills/manifests/<id>.json` 迁移为 `backend/app/skills/packages/<id>/{SKILL.md,manifest.json}`；`manifest.json` 内容与版本号保持不变（`news_search 1.0.0`、`subscription_search 1.0.1`、`subscription_manage 1.0.0`、`notification_push 1.0.0`）。
- 新增 `backend/app/skills/package.py`：解析 `SKILL.md` 的 YAML frontmatter，校验 `name`（2～64，小写字母/数字/连字符/下划线）、`description`（非空且 ≤1024）、正文非空、可选 `metadata`/`compatibility`/`license`；并校验目录名 = `name` = `manifest.json.skill_id`、`SKILL.md` 与 manifest 的 `description` 完全一致；不合法抛出 `400/40002`。
- `SKILL.md` 为每个 Skill 写明“何时使用 / 动作与参数 / 约束 / 示例”，例如 `subscription_manage` 的写操作确认门、`notification_push` 的 60 秒冷却、`news_search` 的只读限制。
- `backend/app/skills/registry.py`：启动改为扫描 `packages/*/SKILL.md`，维护 `SkillPackage` 缓存；`list_skill_packages()`、`get_skill_instructions(skill_id)` 可供调试；`list_skills()`/`get_skill()` 返回的字典附加 `instructions`（仅来自 `SKILL.md` 正文，不写入数据库 `skill_versions.manifest`，因此不改变已注册版本内容与管理员停用状态）。
- `backend/app/agent/runtime.py`：系统 Prompt 的工具说明新增 `instructions` 字段，使模型在工具循环中能看到 `SKILL.md` 正文；业务路由、权限、确认门、数据库表结构均未改变。
- `backend/app/skills/manifests/` 目录已删除；`backend/app/skills/__init__.py` 文档字符串同步更新。

### 21.2 验证

- 新增/更新 `backend/tests/test_skill_registry.py`：内置 4 个包均具备 `SKILL.md + manifest.json`、frontmatter 与 manifest 一致、正文可从 Registry 读取；缺 `SKILL.md`、`name` 不一致、缺 `description` 均被 `400/40002` 拒绝。
- `backend/tests/test_agent_runtime.py` 断言系统 Prompt 包含 `subscription_manage` 的 `SKILL.md` 正文。
- 后端全量：`python -m compileall -q app` 退出码 0；`pytest -q` → **`160 passed in 32.28s`**（原 158 + 新增/更新 2 项）。
- 前端无改动，沿用此前通过的 `npm run build`。测试后已恢复 `data/logs/mcp_audit.jsonl`；未提交 Git。

### 21.3 文档同步

- `README.md`、`backend/README.md`：Skill Registry 与测试数 160 更新。
- `docs/architecture.md` 升至 v2.11：§5.2 新增包目录说明与校验规则，§9 实现快照与测试数更新。
- `docs/experiments.md` 升至 v2.2：新增 §1.11 Skill 包结构实验记录。
- `docs/scope.md` 升至 v1.14：追加 Skill 包规范对齐变更。
- `docs/thesis-outline.md` 升至 v1.10：4.4 补充 Skill 包结构与主流规范对比口径。
- `docs/handoff.md`：本文件（头部、§1、§2 摘要及本章）。

## 22. Skill 适配器迁入包目录 scripts/adapter.py（2026-12-20）

- 迁移：news_search / subscription_search / subscription_manage / notification_push 的 Python 适配器由 app/skills/*.py 移到 packages/<id>/scripts/adapter.py。
- 契约：manifest.json 的 entry 改为 app.skills.packages.<skill_id>.scripts.adapter:run；4 个内置 Skill 版本统一升至 1.1.0，SKILL.md 的 metadata.version 同步。
- 校验：manifest.py 只接受 app.skills.packages.<module>.scripts.<module>:<func>；package.py 要求 entry 前缀属于当前包 scripts/。
- 兼容性：数据库旧版本记录保留，启动时自动注册 1.1.0 并切换 current_version；管理员停用状态 preserve_state=True 保留。
- 验证：test_skill_registry.py 新增断言（每个包存在 scripts/adapter.py、entry 指向本包）；测试 monkeypatch 路径同步到新模块；全量 160 passed in 31.74s，compileall 通过。

## 23. 2026-12-21 智能体模式实测问题修复（可选参数 null 与假成功回答）

### 23.1 实测问题与根因

- 场景：用户在聊天页开启“智能体模式”，输入“帮我建立一个关于小米公司的消息订阅”。界面显示步骤 1～3 的 `subscription_manage` 均为“参数无效”，模型最终却回答“已为您创建了名为‘小米公司动态追踪’的订阅……”。
- 数据核查：开发库 `data/agent.db` 的 `agent_runs` id=1 状态为 `SUCCEEDED`；前两次 `subscription_manage` 参数中 `copy_delivery_from_subscription_id` 为 `null`、`schedule_type=interval`、`schedule_expr=1d`，两次均 `INVALID_ARGUMENTS`，第三次因连续失败被短路；`subscriptions` 表只有用户的“AI 商业资讯日报”和“京东资讯日报”，不存在“小米公司动态追踪”订阅。
- 根因一：可选字段 `copy_delivery_from_subscription_id` 在 JSON Schema 中类型为 integer，模型把未填写的可选字段传成 `null`，触发参数校验失败。
- 根因二：`final_answer` 分支原先无条件接受模型回答，即使前面写操作全部失败也会记为 `SUCCEEDED`，模型因此编造“已创建”。

### 23.2 修复内容

- `backend/app/agent/runtime.py`
  - 新增 `_strip_optional_nulls(tool_manifest, arguments)`：仅移除 `input_schema.properties` 中非 `required` 字段的 `null` 值；必填字段的 `null` 仍由 Schema 拒绝。在参数检查前执行，保留原始审计与预览参数为清理后的值。
  - 新增 `_final_answer_failure_reason(steps)`：最后一步为 `INVALID_ARGUMENTS / ERROR / TIMEOUT / TOOL_NOT_AVAILABLE / SENSITIVE_ARGUMENT_REJECTED`，或结果为非 OK 的错误，或存在写操作但最后一次写操作既非 `CONFIRMED` 也无 `result_status=OK` 时，拒绝 `final_answer` 的成功声明；运行置为 `FAILED`，回答“本次操作未完成：…没有创建、修改或发送任何订阅/投递记录，请根据提示补充信息后重试。”且不写会话消息。`DUPLICATE_CALL` 不单独判失败（只读查询后的重复调用仍可正常总结）。
  - 系统 Prompt 增加约束：写操作未成功时必须如实说明未完成，不得声称已创建/修改/发送；可选参数不确定时省略，不传 `null`。
  - Skill 参数校验异常时，步骤摘要与 `state.errors` 写入“Skill 输入参数校验失败：字段 …，错误信息 …”，便于前端定位具体字段。
- `backend/app/skills/package.py`：`iter_skill_packages()` 跳过名称以 `__` 或 `.` 开头的目录，避免新增 `__init__.py` 后 `packages/__pycache__` 被当作 Skill 包扫描而触发“缺少 SKILL.md”。
- `backend/tests/test_agent_runtime.py`
  - 调整工具超时后的最终状态期望为 `FAILED`，并断言回答包含“本次操作未完成”。
  - 新增 `test_null_optional_argument_is_dropped_and_preview_waits`：可选字段为 `null` 时能进入 `WAITING_CONFIRMATION`，预览正确，确认后创建成功。
  - 新增 `test_final_answer_cannot_claim_success_after_invalid_write`：连续无效创建后声称成功的 `final_answer` 必须判为 `FAILED`，数据库不新增订阅。

### 23.3 验证与待办

- 验证：`python -m compileall -q app` 通过；`pytest -q` → **`162 passed, 3 warnings in 31.77s`**（Agent Runtime 专项 14 项）；测试副作用 `data/logs/mcp_audit.jsonl` 已恢复。
- 待办：用户重启本机后端后，用原提问复测，确认步骤不再报参数无效、先出现待确认预览卡片、点击“确认”后才真正写入订阅；开发库 `agent_runs` id=1 为旧逻辑遗留的假成功调试记录，可在确认新链路后按需清理。

## 24. 2026-12-21 重启后“模型输出格式异常”修复（SKILL.md 裸 action 示例兼容）

### 24.1 现象与根因

- 用户重启后再次以“帮我建立一个关于小米公司的消息订阅”测试，本次 `agent_runs` id=3 为 `FAILED`、`steps=[]`、`errors=[{"round":1,"error":"连续两次输出非法 JSON，降级结束"}]`，前端显示“模型输出格式异常，已停止本次运行。请稍后重试。”；数据库仍无小米订阅。
- 用真实 Ollama（`qwen3.5:9b`）复现：`_build_system_prompt(tools)` 在加载完整 Skill 包后约 7050 字符（约 2561 prompt tokens），其中注入了各 `SKILL.md` 正文；`subscription_manage/SKILL.md` 的示例直接写成 `{"action":"create",...}`、`{"action":"list"}`，notification_push 同理。模型按示例直接返回裸 arguments 对象（例如 `{"action":"create","name":...}` 或 `{"action":"list"}`），而原 `_parse_action` 只接受 `{"action":"tool","tool":...,"arguments":{...}}` 或 `final_answer`，连续两次解析失败后降级为格式异常。
- 这同样解释了之前运行中工具未真正执行却出现回答的原因：并非 Ollama 服务挂了，也不是 JSON 语法坏了，而是 JSON 结构不符合运行时协议。

### 24.2 修复内容

- `_build_system_prompt` 增加明确说明：各工具 instructions 里的示例只展示 `arguments` 内容，调用时必须按第 1 条包装成 `{"action":"tool","tool":"<skill_id>","arguments":<示例对象>}`，不要直接输出裸参数对象。
- `_parse_action` 现在接受工具清单（`_call_llm_json` 透传 `tools`）：
  - 保持原 `action=tool/tool_call` 与 `final_answer` 协议；
  - 兼容模型照抄 SKILL.md 示例：若顶层 `action` 命中某个工具 `input_schema.properties.action.enum` 且只对应唯一工具（`list/get/create/update/set_enabled/disable` → `subscription_manage`；`send_test/retry_delivery/get_delivery` → `notification_push`），自动映射为该工具调用，整个对象作为 `arguments` 并继续走 Schema 校验、可选 `null` 清理、写操作确认门与敏感参数检查；
  - 兼容缺少 `action` 但含合法 `{tool, arguments}` 的输出（工具须在当前可用清单内）。
- `_final_answer_failure_reason` 增加无写操作保护：若没有任何 `CONFIRMED`/`OK` 的写步骤，而 `final_answer` 含“已创建/创建成功/订阅已生成/已发送/操作已完成”等成功声明，同样拒绝并置为 `FAILED`。这覆盖了 `agent_runs` id=2 中模型未调用任何工具却直接回复“已为您创建”的假成功路径。
- 连续两次无法解析时，`state.errors` 追加 `模型输出无法解析为工具调用或最终回答` 与最多 300 字符的 `raw_output_excerpt`，便于后续定位；最终状态仍为 `FAILED`。
- 新增 `tests/test_agent_runtime.py` 2 项：`test_bare_action_payload_from_skill_example_is_inferred`（裸 `{"action":"create",...}` 能映射 `subscription_manage`、进入 `WAITING_CONFIRMATION` 预览并清理 null）与 `test_final_answer_without_tool_cannot_claim_created`（无任何工具步骤却声称已创建时必须 `FAILED` 且库内不新增订阅）。

### 24.3 验证与待办

- 后端全量：`pytest -q` → **`164 passed in 26.71s`**（Agent Runtime 专项 16 项）；`compileall -q app` 通过；测试副作用 `data/logs/mcp_audit.jsonl` 已恢复。
- 真实 Ollama 冒烟（只调用模型与解析函数，不写库/不发消息）：完整 Skill 包注入下，`_call_llm_json` 将模型输出正确解析为 `('tool', {'tool': 'subscription_manage', 'arguments': {'action': 'create', ...}})`，无 errors。
- 待办：用户再次重启本机后端后用同一提问复测，预期先进入待确认预览（`WAITING_CONFIRMATION`），点击“确认”后才创建订阅；本次仍未执行浏览器端到端点击复测。

## 25. 2026-12-21 订阅彻底删除功能

### 25.1 背景与语义

- 此前订阅只有“停用”（原 `DELETE /subscriptions/{id}` 仅把 `enabled=False`），测试或废弃订阅会不断累积。
- 新增“彻底删除”：删除 `subscriptions` 记录，并级联删除该订阅的全部 `subscription_runs` 与 `deliveries` 记录，不可恢复；原“停用”语义保留，改由 `POST /api/v1/subscriptions/{subscription_id}/disable` 提供。
- 安全护栏：仅本人可删除；存在 `RUNNING` 运行或 `SENDING` 投递时返回 409 拒绝删除，避免与执行/发送并发冲突；越权或不存在返回 404/40408。

### 25.2 实现内容

- 服务层 `backend/app/services/subscriptions.py`：新增 `delete_subscription(subscription_id, *, user_id)`，同一事务内按 `deliveries → subscription_runs → subscriptions` 顺序删除并返回 `{subscription_id, name, deleted: true}`。
- REST `backend/app/api/subscriptions.py`：
  - `DELETE /api/v1/subscriptions/{subscription_id}` 改为彻底删除；
  - 新增 `POST /api/v1/subscriptions/{subscription_id}/disable`，保留原停用行为（`enabled=False`、`next_run_at=None`）。
- Skill `subscription_manage` 升至 **1.2.0**：
  - `manifest.json` 的 `action` 枚举与条件必填新增 `delete`（需 `subscription_id`），`SKILL.md` 同步说明删除不可恢复、执行/投递中拒绝删除；
  - `scripts/adapter.py::_handle_delete`：先校验本人订阅与执行/投递状态并返回预览；`confirm=false` 返回 `NEED_CONFIRMATION` 不删数据，`confirm=true` 调 `delete_subscription` 真正删除；越权返回 `NOT_FOUND`。
  - Agent Runtime `WRITE_ACTIONS["subscription_manage"]` 加入 `delete`，因此智能体调用会自动强制首次 `confirm=false` 并进入待确认卡片；`_SUCCESS_CLAIM_MARKERS` 加入“已删除/删除成功”。
- 前端：
  - `frontend/src/api/subscriptions.js`：`disable` 改调 `POST /subscriptions/{id}/disable`，新增 `remove` 调 `DELETE /subscriptions/{id}`；
  - `SubscriptionsView.vue` 每张订阅卡片新增红色“删除”按钮、`deletingId` 忙碌态、二次确认文案（提示会同时删除全部运行与投递记录且不可恢复，只想暂停请用“停用”），删除后自动选择下一条订阅并刷新。
- 文档：`docs/api.md` v1.12、`backend/README.md`、`docs/architecture.md`、`docs/experiments.md` v2.7、`docs/scope.md` v1.18、`docs/thesis-outline.md` v1.14 与 `README.md` 已同步。

### 25.3 验证与待办

- 后端全量：`pytest -q` → **`166 passed in 30.71s`**（新增 2 个用例：`test_delete_requires_confirmation_and_removes_records`、`test_delete_action_requires_confirmation_and_removes_subscription`；另在 REST 订阅接口用例中追加级联删除断言）；`compileall -q app` 通过；测试副作用 `data/logs/mcp_audit.jsonl` 已恢复。
- 前端：`npm run build` 通过（`SubscriptionsView` 新 bundle 含删除按钮）。
- 开发库启动/测试后已注册 `subscription_manage 1.2.0`，当前订阅 id=1/2/3 属于 user_id=2（其中 id=3 为“小米公司信息追踪”，已启用）。
- 待办：用户重启后端（以及前端 dev server 或刷新构建产物）后在订阅页点击“删除”复测；未做浏览器端到端点击删除实测。通过智能体删除时会先出现待确认预览，确认后才删除。

## 26. 2026-12-22 智能体订阅调度时间纠偏

### 26.1 问题与根因

- 现象：用户在智能体模式输入“帮我创建一个关于新能源汽车行业动态的订阅，每天早上9点推送。”，确认创建后，订阅实际下次运行时间落在对话时刻，而不是次日 09:00。
- 数据核查：`agent_runs` id=6（待确认）与 id=7（确认执行）中，模型实际调用 `subscription_manage create` 的参数为 `schedule_type="interval"`、`schedule_expr="1d"`；`agent_runs` id=7 的 `result_summary` 显示 `next_run_at=2026-12-23T04:55:54.917677+00:00`（北京时间 12:55），即对话时间 + 1 天。用户在 2026-12-22 05:00 UTC 于订阅页把 id=4 手动改成 `cron` `0 9 * * *`，`next_run_at` 才变为 `2026-12-23 01:00:00 UTC`（北京时间 09:00）。
- 根因有两层：
  1. `schedule_type` 只有 `interval/cron` 枚举，`SKILL.md` 与 manifest 示例只演示了 `interval`/`1d`，没有说明“每天固定几点必须用 Cron”，9B 模型照示例把“每天早上 9 点”翻译成了间隔 1 天。
  2. 前端与后端对 Cron 星期字段语义不一致：APScheduler 的 `from_crontab` 使用 `0=周一…6=周日`，而前端预设“每周一 09:00”写成 `0 9 * * 1` 且 `cronLabel` 按“0=周日”显示，会把周一（实际周二）显示成周一。

### 26.2 实现内容

- 新增 `backend/app/services/schedule.py`：
  - `extract_schedule_from_text(text)` 解析常见中文固定时刻：每天/每日、每周几、每月几号；支持上午/下午/晚上/凌晨、`9点`/`9点30分`/`9点半`/`09:30` 与简单中文数字；输出 `("cron", "<分> <时> <日> <月> <周>")`，星期按 APScheduler 语义 `0=周一…6=周日`；同一句出现多个时刻、或只是“每隔 30 分钟”/没有明确固定时刻时返回 `None`，不做猜测。
  - `format_schedule(schedule_type, schedule_expr)` 生成“每天 09:00”“每周一 09:00”“每 1 天”等中文说明。
- Agent Runtime `backend/app/agent/runtime.py`：
  - 系统 Prompt 增加规则：指定每天/每周/每月具体时刻时必须使用 `schedule_type="cron"` 与五字段表达式；“每天早上 9 点”禁止写成 `interval/1d`；只有“每隔 N 分钟/小时/天”才用 interval。
  - 在 `subscription_manage` 的 `create/update` 调用交给 Skill 校验前，用 `extract_schedule_from_text(message)` 对当前用户消息做确定性纠偏并覆盖模型给出的 `schedule_type/schedule_expr`；纠偏后的参数进入预览、待确认 `pending`、审计步骤与最终落库，用户确认时重放同一份纠偏后参数。
- `subscription_manage` 升至 **1.3.0**：
  - `manifest.json` 为 `schedule_type`、`schedule_expr`、`timezone` 增加字段说明与 Cron 样例；创建示例改为“政策资讯日报 / `cron` / `0 9 * * *`”，另保留固定间隔示例。
  - `SKILL.md` 新增“调度表达式（重要）”章节与正反例，明确 `interval 1d` 与“每天 09:00”的区别。
  - `scripts/adapter.py`：创建/修改预览增加 `schedule_label`，确认提示与成功消息显示中文计划（如“订阅已创建：每天 09:00（Asia/Shanghai）”）。
- 前端 `frontend/src/views/SubscriptionsView.vue`：修正“每周一 09:00”预设为 `0 9 * * 0`，`cronLabel` 改为 `0=周一…6=周日`，并在 Cron 输入提示中注明星期语义。

### 26.3 验证与待办

- 新增 `backend/tests/test_schedule_parser.py` 16 项：覆盖每天 9 点、上午 9 点 30 分、晚上 8 点/8 点半、中文数字“九点”、`09:05`、每周一/周日、每月 1 号、无明确时刻/多个时刻不猜测、每周一 Cron 实际触发在周一，以及中文标签格式化。
- 更新 `backend/tests/test_agent_runtime.py`（19 项）：新增“模型返回 interval/1d 但用户说每天早上 9 点”的创建纠偏用例（断言待确认预览、确认后数据库配置与 `next_run_at` 的北京时间 09:00，且结果消息含“每天 09:00”）和 update 纠偏用例。
- 后端全量：`pytest -q` → **`184 passed in 33.88s`**；`compileall -q app` 通过；前端 `npm run build` 通过；开发库已按启动流程注册 `subscription_manage 1.3.0`。
- 验证边界：本机 Ollama `127.0.0.1:11434` 当前未启动，未重跑真实模型与浏览器端到端复测；待用户重启后端（及前端 dev server/刷新构建）后用同一句话复测，预期预览直接显示“每天 09:00（Asia/Shanghai）”，确认后 `next_run_at` 为下一个北京时间 09:00。
- 已知边界：解析器覆盖常见单时刻中文表达，不解析“工作日”“每隔 N 天”以外的复杂自然语言；多条不同时刻的复杂要求会返回 `None` 交由模型/用户澄清。历史已按 `interval/1d` 创建的订阅（如 id=3）不会自动改写，需在订阅页或通过智能体 update 调整。

## 27. 2026-12-22 Token 账本与额度控制

### 27.1 背景与目标

`docs/scope.md` 平台基础要求 Token 余额/流水、预扣/结算/回滚、并发下余额不为负、预扣失败可回滚、账本与余额可对账，且 E4 实验必做；此前只有 `messages.prompt_tokens/completion_tokens` 记录，没有账户余额、账单流水与调用前额度门。本轮按“先继续开发功能完善功能”的要求实现 SQLite 事务版的完整 Token 账本与用户端/管理端页面；Redis Lua 预扣与 API 限流不在本轮范围。

### 27.2 数据模型与账本口径

- `token_accounts`（`backend/app/db/models.py`）：`user_id` 唯一、`balance`（可用余额）、`frozen`（预扣中的冻结额度）、`updated_at`。
- `token_ledger`：`user_id`、`biz_type`（`GRANT` / `RECHARGE` / `HOLD` / `SETTLE` / `REFUND`）、`biz_id`、`delta`、`balance_after`、唯一 `idempotency_key`、`remark`、`created_at`。
- `token_holds`：`user_id`、`amount`（预扣额）、`actual_tokens`、`status`（`HELD` / `SETTLED` / `REFUNDED`）、`biz_type`、`biz_id`、唯一 `idempotency_key`、时间戳。
- 账本口径：流水 `delta` 之和始终等于 `token_accounts.balance`；`frozen` 始终等于全部 `HELD` 预扣 `amount` 之和。预扣 `balance -= amount, frozen += amount`，流水 `HOLD -amount`；结算时 `frozen -= amount`，`actual <= amount` 退回差额 `amount - actual`，流水 `SETTLE +(amount - actual)`，`actual > amount` 从可用余额补扣，流水 `SETTLE -extra`；回滚 `balance += amount, frozen -= amount`，流水 `REFUND +amount`。
- 所有三张表由 `Base.metadata.create_all` 在启动时自动创建，不修改旧表；SQLite 连接串新增 `timeout=30` 秒以降低并发写锁等待失败概率。

### 27.3 服务层（`backend/app/services/token_ledger.py`）

- `ensure_account_in_session` / `ensure_account`：幂等确保账户存在；新用户发放 `settings.initial_token_grant`（默认 `100000`）并写入 `GRANT` 流水；注册接口（`api/auth.py`）在创建用户的同一事务内调用。
- `reserve_tokens`：条件 `UPDATE ... WHERE user_id=? AND balance >= amount`，受影响行数不为 1 时回滚并抛出 `InsufficientTokensError`（HTTP 429 / code 42902 / data 含 `balance` 和 `required`）；支持 `idempotency_key` 幂等重放，同键不同用户或不同金额返回 409/40902。
- `settle_hold`：按实际 `actual_tokens` 多退少补；已 `SETTLED` / `REFUNDED` 重复调用幂等返回，不重复改账。极端情况下实际用量超过预扣且可用余额不足以补扣时，只扣尽可用余额，保证余额不为负。
- `release_hold`：整笔退回预扣；已终态重复调用幂等。
- `recharge`：管理员模拟充值，`idempotency_key` 唯一（流水键 `recharge:<key>`），重复提交返回 `idempotent: true` 且不重复入账；同键不同金额或不同用户返回 409/40902。
- `list_ledger` / `list_accounts` / `reconcile_account`：分页查询与对账；对账校验流水累计等于余额、余额/冻结非负、活动预扣合计等于冻结额。
- `llm_call_reserve_tokens()`：单次 LLM 调用保守预扣额 = `llm_num_ctx + llm_max_tokens`（默认 4096 + 1024 = 5120），保证正常模型输出不会超过预扣。

### 27.4 接口与前端

- 新增 `backend/app/api/account.py` 并挂载到 `app/main.py`：
  - `GET /api/v1/account/balance`：返回 `user_id/balance/frozen/total/updated_at`；
  - `GET /api/v1/account/ledger?page=&page_size=&biz_type=`：当前用户流水（分页，最新在前）；
  - `POST /api/v1/admin/recharge`：ADMIN 模拟充值，请求 `{user_id, amount, idempotency_key, remark}`，返回 `{account, ledger, idempotent}`；
  - `GET /api/v1/admin/accounts`：ADMIN 查看账户列表（含 username/role）；
  - `GET /api/v1/admin/ledger?user_id=&page=&page_size=&biz_type=`：ADMIN 查看任意用户流水；
  - `GET /api/v1/admin/accounts/{user_id}/reconcile`：ADMIN 单用户对账。
- `AppError` 增加可选 `headers` 供后续 42901 限流响应携带 `Retry-After`；42902 当前不返回该头。
- 前端：
  - 新增 `frontend/src/api/account.js` 与 `frontend/src/views/AccountView.vue`（路由 `/account`）；
  - 普通用户可看可用余额、冻结中、总额度与分页流水；`auth.user.role === 'ADMIN'` 时显示“管理员模拟充值”表单、账户列表（一键选择充值/查看流水/对账）和用户流水；
  - 聊天页侧栏与订阅页侧栏新增“账户与额度”入口。

### 27.5 调用链接入

- 聊天 `POST /api/v1/chat/stream`（`backend/app/api/chat.py`）：在 `_prepare_turn`（检索与创建消息）之前按 `chat:<trace_id>` 预扣 5120 Token，余额不足直接由异常处理器返回 HTTP 429 / code 42902，不创建会话或消息；`_prepare_turn` 失败（404/409/500）时回退预扣；流式正常结束按 `prompt_tokens + completion_tokens` 结算；`LLMServiceError`、通用异常或客户端取消时，已收到 usage 则按实际 usage 结算，否则整笔回滚。结算/回滚异常只记录日志，不打断已生成内容返回。
- 工作流 `backend/app/workflows/engine.py`：含 `llm` 节点的工作流在创建 `WorkflowRun` 前预检余额，不足直接抛 42902（不创建运行）；`llm` 节点每次执行按 `wf:<run_id>:<node_id>:<随机>` 预扣，`complete_chat` 成功按实际 usage 结算，异常或重试前释放预扣。订阅调度调用 `subscription_digest` 时同样走该逻辑，余额不足会使运行记录为 `FAILED` 并在错误中保留“Token 余额不足”。
- Agent Runtime `backend/app/agent/runtime.py`：`_call_llm_json` 每次模型调用（含 JSON 格式纠正重试）按 `agent:<user_id>:<随机>` 预扣并结算，异常释放；余额不足（42902）时工具循环结束为 `FAILED`，回答“Token 余额不足，本次未调用模型。请联系管理员充值后重试。”；NEWS 意图委托 `business_news` 工作流的扣费由工作流层处理，不重复扣费。

### 27.6 验证结果

- 新增 `backend/tests/test_token_ledger.py` 9 项：注册赠送与流水/余额接口、预扣/结算/回滚/幂等/超预扣补扣、余额不足 429/42902 不落消息、12 线程并发预扣仅 3 次成功且余额与冻结可对账、ADMIN 充值权限/幂等/冲突/404/列表/流水/对账、聊天流式扣费与 429 不创建消息、模型失败回滚、工作流 LLM 节点与 Agent `_call_llm_json` 扣费、用户账本隔离。
- 后端全量：`pytest -q` → **`193 passed in 42.26s`**；`compileall -q app` 通过；测试副作用 `data/logs/mcp_audit.jsonl` 已恢复。
- 前端：`npm run build` 通过（新增 `AccountView` 页面与聊天/订阅页导航入口）。
- 未执行：真实 Ollama 模型调用下的实际 usage 结算（本机 Ollama 未启动）、浏览器端到端充值/扣费/对账点击复测、开发库 `data/agent.db` 真实用户充值/扣费验收（三张表将在下次启动后端时自动创建；现有老用户首次访问账户或发起 LLM 调用时自动补建账户并发放初始额度）。

### 27.7 已知边界与下一步功能

- 当前预扣使用数据库条件 UPDATE（SQLite 串行写 / MySQL 行锁），尚未接 Redis Lua 预扣与 API 级 42901 限流；E4 的 50/100 并发压测与 MySQL 8 迁移验证仍待完成。
- 工作流/Agent 每次 LLM 调用独立预扣与结算；多轮 Agent 运行中途余额不足时已完成的调用照常结算，后续调用停止并返回上述余额不足说明。
- 余额在服务端已强制校验；前端聊天输入区尚未提前禁用/提示余额不足，依赖后端 429 错误信息在消息气泡/错误横幅中展示。
- 下一步功能建议依次为：① 启动本机 Ollama 后端做真实对话/智能体创建订阅的扣费与余额不足 429 复测，并在浏览器检查 `/account` 页与 ADMIN 充值；② 补 API 级限流（42901 + `Retry-After`，可先进程内令牌桶再 Redis）与 Redis Lua 预扣；③ 独立管理后台（Skill/工作流/账本统一页）或评测集与 Runner；④ MySQL 8 迁移与 E4 压测实验记录。

## 28. 2026-12-23 动态接入 Skill（热安装/升级/卸载 + 角色权限动态化）

### 28.1 背景与目标

此前新增 Skill 必须把 Python 适配器部署到 `backend/app/skills/packages/<skill_id>/` 并重启后端，`ROLE_PERMISSIONS` 也硬编码在 `registry.py`，导致“其他类别 Skill”无法由管理员在线接入并授权。本轮按用户“继续开发功能，优先开发动态接入 skill”的要求，补齐**包生命周期管理 + 数据库化角色权限 + 管理员页面 + 显式点名路由**；不把动态安装宣称为安全沙箱（Skill 仍以 FastAPI 进程权限执行 Python 代码，仅管理员可安装可信包）。

### 28.2 实现内容

- **包生命周期服务** `backend/app/skills/lifecycle.py`：
  - `install_skill_package(filename, content, owner_name)`：仅接受 `.zip`；限制压缩包 `skill_package_max_bytes=2MB`、解压总量 `skill_package_max_uncompressed_bytes=10MB`、文件数 `skill_package_max_files=100`（`core/config.py`）；拒绝加密文件、绝对路径、`..` 路径穿越、非白名单后缀（仅 `.py/.md/.json/.txt/.yaml/.yml/.csv/.toml`），跳过 `__MACOSX`/`__pycache__`/`.DS_Store`；支持 ZIP 根目录直接包含 `manifest.json` 或单一顶层目录包裹；用 `load_skill_package` 校验 `SKILL.md` frontmatter 与 `manifest.json` 一致性；将包移动到 `packages/<skill_id>/`，历史包先备份，任一步失败自动恢复旧目录、清理模块缓存并刷新包缓存。
  - **热加载**：安装/升级时清理 `sys.modules` 中 `app.skills.packages.<skill_id>*`，删除新包 `__pycache__`，通过 `compile(source) + exec` 直接编译新包适配器源码并写入 `sys.modules`，绕过可能过期的 import 查找/pyc 缓存；随后做 `_load_entry` 健康检查并调用 `register_manifest`。升级后不重启即可执行新适配器代码（测试覆盖 v1 → v1.1 返回值立即切换）。
  - **版本与内置保护**：同一 `skill_id` 同版本重复上传返回 409 / code 40904；已在数据库登记为 `builtin` 的内置包禁止上传覆盖；磁盘存在同名目录但数据库无记录也拒绝覆盖；升级时保留原有启停状态（`preserve_state`）。
  - `uninstall_skill_package(skill_id)`：仅允许卸载 `owner_name != "builtin"` 的动态 Skill，删除包目录、缓存、模块与数据库 Skill/版本记录，**保留历史 `tool_calls` 审计**；内置 Skill 返回 409 / 40904。
  - `list_installed_packages()`：返回磁盘所有包的 `skill_id/name/version/disk_version/description/permissions/data_scope/enabled/registered/source/owner_name`。
- **角色权限数据库化**：
  - `backend/app/db/models.py` 新增 `skill_role_policies`（`role` 唯一、`permissions` JSON 列表），由 `create_all` 自动创建；表内无该角色记录时回退默认值（USER：`news:search/subscription:manage/notification:push`；SERVICE：`news:search`）。
  - `registry.py` 新增 `get_role_permissions(role)`、`list_role_permissions()`、`set_role_permissions(role, permissions)`；仅允许覆盖 USER / SERVICE，权限名格式 `domain:action`（小写字母/数字/点/横线/下划线，单角色最多 64 项，允许空列表）；ADMIN 始终全部放行。
  - `_check_permissions`、`is_mcp_callable` 与 Agent Runtime `_available_tools` 改为实时读取 `get_role_permissions`，管理员保存后立即对调用、MCP `skill_list` 与 Agent 工具清单生效。
- **REST 接口**（`backend/app/api/skills.py`，静态路由置于 `/{skill_id}` 之前）：
  - `GET /api/v1/skills?include_disabled=true`：管理员可查看停用项；普通用户传参也只会看到启用项；
  - `GET /api/v1/skills/packages`（ADMIN）：已安装包列表；
  - `POST /api/v1/skills/install`（ADMIN，multipart `file`）：上传 ZIP 安装或升级，返回注册后的 Skill 详情（含 `instructions/package_installed/source`）；非 ZIP 或超限返回 400/40001；
  - `DELETE /api/v1/skills/{skill_id}/package`（ADMIN）：卸载动态包；
  - `GET /api/v1/skills/permissions`（ADMIN）、`PUT /api/v1/skills/roles/{role}/permissions`（ADMIN，请求 `{permissions: [...]}`）：查看/覆盖角色权限，返回最新角色策略与 `available` 权限集合。
  - `RolePermissionsUpdate` 与 `SkillInvokeRequest` 定义在 `skills/manifest.py`；`manifest.py` 入口错误提示同步为包内脚本说明。
- **Agent 通用工具循环入口**（`agent/intent.py`、`agent/runtime.py`）：
  - 新增 `INTENT_SKILL = "SKILL"`；`detect_intent(message, skill_terms=...)` 在订阅词与竞品/渠道规则之后检查动态上传 Skill 的 `skill_id` 或名称，用户消息明确点名时返回 `SKILL`，否则保持原 NEWS 路由。
  - `SKILL` 意图进入与 SUBSCRIPTION 相同的多步工具循环，但系统 Prompt 切换为通用 Skill 执行说明；工具清单 `_matching_skill_tools` 仅暴露被点名且当前角色有权限的动态 Skill（未命中则回退全部授权工具）。
  - 这是**显式点名路由**，尚未实现“所有任意自然语言问题自动在所有 Skill 中自由选择工具”的通用 LLM 工具路由；未点名时仍走 NEWS 工作流。
- **前端**：
  - 新增 `frontend/src/api/skills.js`；`client.js` 支持 `FormData` 上传时不设置 JSON `Content-Type`、不序列化；
  - 新增 `frontend/src/views/SkillsView.vue` 与路由 `/skills`：仅 ADMIN 展示上传 ZIP 安装/升级表单、已安装包表格（来源/版本/权限/作用域/启停/卸载）、USER/SERVICE 权限勾选与保存；普通用户看到管理员提示；导航入口仅在 ADMIN 的聊天页、订阅页、账户页显示；
  - 上传失败、版本冲突、内置包保护等错误直接显示后端 `message`。

### 28.3 验证结果

- 新增 `backend/tests/test_dynamic_skill.py` 5 项：
  1. 在线安装 v1.0.0 → 调用返回 v1 → 上传 v1.1.0 后**不重启**调用返回 v2 → 包列表体现新版本 → 卸载后目录与数据库记录删除、历史 `tool_calls` 保留；
  2. 数据库角色策略动态授予 USER `policy:run` 后可调用；授权 SERVICE 后 MCP `skill_list` 动态出现该 Skill；
  3. ZIP 路径穿越、非法后缀、非 ZIP 均拒绝；支持单一顶层目录；同版本重复上传 409；内置 `news_search` 禁止覆盖且磁盘不变；安装临时目录清理；
  4. Agent `SKILL` 意图显式点名动态 Skill 时进入工具循环并调用真实适配器，Prompt 含新包 `SKILL.md` 内容；
  5. 管理接口：普通用户安装 403、ADMIN 上传 201、包列表与停用列表、USER 权限灰度到授权后调用成功、权限接口 403 鉴权、内置 Skill 卸载 409、卸载后 404。
- 后端全量：`pytest -q` → **`198 passed in 45.92s`**（原 193 + 新增 5）；`compileall -q app` 通过；前端 `npm run build` 通过；`data/logs/mcp_audit.jsonl` 测试副作用已恢复，`backend/app/skills/packages/` 未残留测试 Skill。
- 未执行：真实浏览器上传 ZIP 点击复测；真实 Ollama 多步对话调用动态 Skill 复测；开发库 `data/agent.db` 首次启动建表验收（`skill_role_policies` 与既有 Token 三表均会在下次启动 `init_db()` 时自动创建）。

### 28.4 已知边界与下一步

- 动态 Skill 没有进程隔离/权限沙箱，安装即拥有后端进程权限；仅 ADMIN 可上传，必须只安装可信包。如要做不可信第三方 Skill，需另做子进程/容器隔离与资源配额。
- 版本回滚（`activate`）仍只切换数据库当前版本 manifest；包目录中的适配器代码始终是最近一次上传的代码，未做“版本目录隔离”；回滚旧版本前应先上传对应版本/版本的适配器包。
- 动态升级目前要求 `manifest.version` 大于或不同于已安装版本，未强制 SemVer 大小比较；卸载会删除包目录，不删除 `tool_calls` 审计。
- Agent 仅对**明确点名**的动态 Skill 生效；如需“用户随便说一句就自动从所有 Skill 中选工具”，下一步应把意图路由改为通用 LLM 工具路由，并补完整评测集。
- 建议下一步：① 重启后端，在浏览器 `/skills` 上传示例 ZIP 验证热加载、升级、卸载与角色权限，再用智能体模式说“用 XXX 技能处理……”做真实端到端验收；② 完成 API 级 42901 限流与 Redis Lua 预扣；③ 评测集与 Runner（P3）/MySQL 8 迁移/工作流管理页。

## 29. 会话归档交互修复（2026-12-24）

### 29.1 现象与定位

- 用户反馈：连续归档多个会话后，后续点击归档偶发“没反应”，稍后重试又恢复正常。
- 后端核查：`backend/app/api/sessions.py` 的 `DELETE /api/v1/sessions/{conversation_id}` 校验归属后把 `status` 置为 `ARCHIVED`，重复归档同一会话仍返回 200（幂等）；2026-12-24 核查开发库 `conversations` 共 33 条，其中 29 条 `ARCHIVED`、4 条 `ACTIVE`，归档记录状态正常，未发现后端丢请求或只更新部分记录。
- 前端定位到三个风险点，均位于 `frontend/src/views/ChatView.vue`：
  1. 归档确认使用原生 `window.confirm`。连续触发多个原生对话框时，浏览器会弹出“阻止此页面创建更多对话框”，勾选后 `window.confirm` 直接返回 `false`，点击归档就不会发请求，表现正是“没反应”；刷新/重新进入页面后恢复。
  2. `archiveSession` 在本地过滤已归档会话，但发消息结束时触发的 `refreshSessionsSilently()` 等列表请求没有序号校验；如果旧列表响应晚于 `DELETE` 返回，会把刚归档的会话重新写回列表，看起来像归档未生效或状态回跳。
  3. 归档按钮在请求期间没有禁用，也没有局部 loading，快速重复点击可发出重复 `DELETE`（后端幂等不破坏数据，但交互反馈不明确）。

### 29.2 修复内容

- 用聊天页内的“归档会话”确认弹窗替换 `window.confirm`：显示会话标题、取消/确定归档按钮；归档中确认按钮显示“归档中…”并禁用两个按钮，失败时关闭弹窗并在聊天页顶部显示后端 `message`。
- 归档期间设置 `archivingSessionId`，所有归档按钮禁用，防止重复提交与连点切换。
- 会话列表全部请求增加 `sessionsRequestSeq` 递增序号：`refreshSessionsSilently` 与 `loadSessions` 只应用最新一次请求的响应；归档成功后递增序号，使归档前发出的在途列表响应直接失效，并本地过滤被归档会话。
- `Escape` 优先关闭归档弹窗（归档进行中不可关闭），否则再关闭移动端侧栏。

### 29.3 验证与边界

- 前端 `npm run build` 通过；后端未改动，沿用最近一次全量 `198 passed` 口径。
- 未做真实浏览器连续归档多轮点击复测；需重启前端 dev server（或使用新构建）后验证：连续归档多个会话均弹出页内弹窗、每次点击有反馈、列表中被归档项不会回跳、归档当前会话后进入空白新会话。
- 该修复只解决前端交互与刷新竞态；会话归档仍为软删除（`status=ARCHIVED`），暂无“查看已归档/恢复会话”前端入口。

## 30. Agent 动态 Skill 自动路由（2026-12-24）

### 30.1 背景与目标

- 第 28 节实现的 `SKILL` 意图只支持“用户明确点名 `skill_id` 或名称”，上传多个动态 Skill 后，普通自然语言请求不会自动选用；用户要求继续开发功能，MCP 与评测集暂缓，因此本轮补齐动态 Skill 的自动选择，同时不改变现有 `business_news` 资讯工作流和订阅意图的既有行为。
- 方案：只有当前用户存在**已授权且来源为 `uploaded`** 的动态 Skill 时，对普通 `NEWS` 请求增加一次轻量 LLM 路由；路由从候选中选出 0～3 个 Skill。命中则进入 `SKILL` 多步工具循环并只暴露所选 Skill；不命中、输出非法或模型调用失败则回退 `business_news`。没有已授权动态 Skill 时不调用路由，不增加任何请求或 Token 开销。

### 30.2 实现内容

- `backend/app/agent/runtime.py`：
  - 抽取 `_complete_chat_tracked()` 统一完成 LLM 调用的 Token 预扣、失败回滚、结算与 `state.usage` 累计；`_call_llm_json()` 与新增路由共用，避免重复账本逻辑。
  - 新增 `_dynamic_skill_candidates(user)`（复用 `_available_tools`，仅 `source == "uploaded"`）、`_router_summaries()`（候选仅暴露 `skill_id/name/description/instructions 前 500 字/input_fields`）与 `_auto_select_dynamic_skills(user, message, state)`。
  - 路由 Prompt 要求只返回 `{"skill_ids":[...]}` 或 `{"skill_ids":[]}`；最多选 3 个（`_ROUTER_MAX_SELECTED=3`，最多展示 20 个候选）；对模型输出的非 JSON、缺失字段、不可用/未授权 `skill_id` 做校验与过滤，非法项记入 `state.errors`，最终 0 个有效选择即回退资讯工作流。
  - `run_agent()`：`NEWS` 分支先尝试自动路由；命中后把本次运行 `intent` 改为 `SKILL`，并把路由阶段的 `route_state`（含路由 Token 用量）带入工具循环；未命中调用 `_delegate_business_news(..., pre_state=route_state)`，在资讯运行状态中合并路由用量、`state.route` 与路由错误。路由遇到 Token 余额不足 `42902` 时直接创建 `NEWS` 失败运行并返回余额不足说明。
  - `state.route` 记录 `mode`（`auto` / `explicit`）、`candidate_skill_ids`（仅自动路由）与 `selected_skill_ids`；原显式点名分支也写入 `mode=explicit` 便于审计。`state["run_id"]=run_id` 供后续 LLM Token 账本 `biz_id` 使用。
  - 复用原 6 轮工具循环、写操作确认门、敏感参数拦截、可选 `null` 清理与失败禁止声称成功等护栏；路由不改变 `detect_intent` 的确定性优先级（SUBSCRIPTION → UNSUPPORTED → 显式点名 SKILL → NEWS）。
- 测试 `backend/tests/test_dynamic_skill.py` 新增 2 项：
  1. `test_agent_auto_routes_unnamed_dynamic_skill`：上传需要 `echo:run` 权限的动态 Skill 并授权 USER，用户消息不包含 Skill 名称，模型返回 `skill_ids` 后自动进入 `SKILL` 循环调用工具并成功回答；断言 3 次 LLM 调用（路由 + 工具 + 总结）、路由 Prompt 包含候选、`state.route` 与 `usage` 包含路由调用（30/15 tokens）。
  2. `test_agent_auto_router_invalid_skill_falls_back_to_news`：路由返回不存在的 `ghost_skill`，自动回退 `business_news`，`intent=NEWS`，保留路由+工作流累计用量（30/13 tokens）与“不可用或未授权”错误记录，且只调用一次路由模型。

### 30.3 验证与已知边界

- 后端全量：`pytest -q` → **`200 passed in 49.75s`**（原 198 + 新增 2）；`python -m compileall -q app` 通过；测试后已恢复 `data/logs/mcp_audit.jsonl`。
- 未执行：真实 Ollama 下的自动路由准确率验证、多个动态 Skill 相似描述的误选评估、浏览器端到端。
- 边界：路由只看动态上传且有权限的 Skill，不把内置 `news_search`/`subscription_search` 纳入自由选择（仍由规则/工作流处理）；仅选 0～3 个 Skill，不做跨 Skill 的任务分解编排；路由失败或输出非 JSON 时会静默回退资讯工作流并在 `state.errors` 留痕，可能多消耗一次路由 Token。下一步可做外部 OpenAI 兼容 LLM 接入与真实 API 级 42901 限流/Redis Lua 预扣/MySQL 迁移验证，或补前端面向前端的 Skill 自动路由测试与归档/恢复会话入口；评测集按用户要求放到全部功能收尾后再做。

## 31. 外部 OpenAI 兼容 LLM 接入与 API 级限流（2026-12-24）

### 31.1 背景

- 此前 `LLMGateway` 只调用本地 Ollama `/api/chat`，`external_llm_base_url/api_key/model` 只是配置字段；`docs/api.md` 中 42901 限流也只有错误码约定未实现。用户要求跳过 MCP 与评测集、继续开发功能，因此本轮补齐模型网关切换与 API 级限流。

### 31.2 外部模型网关实现（`backend/app/services/llm_gateway.py`）

- 配置（`backend/app/core/config.py` + `.env.example`）：新增 `llm_provider`（默认 `auto`）、`external_llm_timeout_seconds`（默认 120）、`external_llm_include_usage`（默认 true）。
  - `auto`：`external_llm_base_url` 与 `external_llm_model` 都非空时选 `external`，否则 `ollama`；
  - 显式 `ollama` / `external` 可强制切换；`external` 下 API Key 可为空（兼容本地 vLLM 等无需鉴权的兼容服务）。
- `LLMGateway(model=None, *, provider=None)`：
  - `self.provider = resolve_llm_provider(provider)`，默认模型按 provider 取 `external_llm_model` 或 `ollama_model`；
  - 外部 URL 解析：`https://host/v1` → `https://host/v1/chat/completions`；已以 `/chat/completions` 结尾则原样使用；否则补 `/v1/chat/completions`；
  - 请求头 `Content-Type: application/json`，配置了 API Key 时加 `Authorization: Bearer <key>`；
  - 请求体：`model/messages/stream/temperature/max_tokens`，流式且 `external_llm_include_usage=true` 时附 `stream_options={"include_usage": true}`。
- 非流式 `_complete_external`：`httpx.post`，HTTP >=400 抛 `LLMServiceError("外部模型 HTTP ...")`；解析 `choices[0].message.content`（兼容 content 为文本数组）与 `usage.prompt_tokens/completion_tokens`、`finish_reason`；响应缺少 usage 时按字符估算（ASCII 4 字符≈1 token，非 ASCII 1 字符≈1 token）；响应含 `error` 或缺 `choices` 抛 `LLMServiceError`。
- 流式 `_stream_external`：`httpx.AsyncClient.stream("POST", ...)` 读取 SSE `data:` 行；忽略空行/注释/`event:`；`[DONE]` 或 `finish_reason` 视为完成标记，流提前结束抛 `LLMServiceError`；逐块产出 `LLMEvent(type="token")`，流末产出 `usage` 与 `done` 事件；`usage` 缺失同样按字符保守估算，避免外部调用结算为 0（估算仅保底，不等同服务商账单）。
- 既有调用方无需改动：聊天 SSE（`chat.py`）、工作流 LLM 节点（`workflows/engine.py`）、Agent 循环与自动路由（`agent/runtime.py`）继续使用同一个 `LLMGateway` 与 Token 预扣/结算/回滚链路。模型差异化计价（按 prompt/completion 单价折算额度）当时尚未实现，当前仍按总 token 1:1 扣减额度（后于 2026-12-25 第 33 节实现）。

### 31.3 API 级限流（`backend/app/core/rate_limit.py`）

- 进程内滑动窗口 `InMemorySlidingWindowLimiter`（线程锁 + 每 key 时间戳队列 + 定期清理空闲 key），配置项：`api_rate_limit_enabled`（默认 true）、`api_rate_limit_per_minute`（默认 60）、`api_rate_limit_window_seconds`（默认 60）。
- `enforce_api_rate_limit(user, bucket="llm")`：按 `"{bucket}:{user.id}"` 计数，超限抛 `AppError(429, 42901, "请求过于频繁，请稍后重试", data={bucket, limit, window_seconds, retry_after}, headers={"Retry-After": "<秒>"})`，由统一异常处理器输出。
- 接入点（共用 `llm` 桶）：`POST /api/v1/chat/stream`、`POST /api/v1/workflows/{workflow_id}/run`、`POST /api/v1/agent/run`、`POST /api/v1/subscriptions/{subscription_id}/run`；在读库/检索/创建消息/预扣 Token 之前执行，超限不会产生消息、运行记录或预扣流水。调度器后台运行与普通查询接口不限流；MCP 继续使用其独立 60 次/分钟限流。
- 边界：限流状态仅当前进程内存，重启清零、多实例不共享；`Retry-After` 为滑出窗口的剩余秒数（向上取整，至少 1 秒）；不是 Redis 分布式令牌桶。

### 31.4 测试与验证

- 新增 `backend/tests/test_llm_gateway.py` 7 项：`auto` 选择 external/ollama、显式 `ollama` 覆盖、外部非流式请求头/URL/请求体/usage 解析、完整 URL 且无 API Key、HTTP 401 抛错、SSE token/usage/done 解析与 `stream_options` 透传、usage 缺失字符估算、流提前结束抛错（全部 HTTP/AsyncClient 替身，不访问外网）。
- 新增 `backend/tests/test_rate_limit.py` 3 项：滑动窗口超限抛 429/42901 且带 `Retry-After`、关闭限流直接放行、真实接口 `/api/v1/agent/run` 第一次 200、第二次 429/42901（`limit=1`）。
- 全量：`pytest -q` → **`210 passed in 48.21s`**（原 200 + 10）；`python -m compileall -q app` 通过；测试后已恢复 `data/logs/mcp_audit.jsonl`。
- 未执行：真实外部 OpenAI 兼容服务联调（无 Key）、外部服务 SSE 真实断流/超时演练、分布式 Redis Lua 预扣与多实例限流、MySQL 8 迁移与 E4 并发压测。下一步可做模型差异化计价、Redis Lua 预扣/共享限流、管理员模型配置页或归档会话查看/恢复功能；评测集按用户要求待功能全部收尾后再做。

## 32. 归档会话查看/恢复（2026-12-24）

### 32.1 背景

- 归档会话原本是软删除：`DELETE /api/v1/sessions/{id}` 把 `status` 置为 `ARCHIVED`，默认会话列表不再返回，归档会话仍可在数据库与消息接口读取，但没有前端入口查看或恢复。本轮补齐归档会话的查看、恢复闭环。

### 32.2 后端实现（`backend/app/api/sessions.py`）

- `GET /api/v1/sessions` 新增可选查询参数 `status=ACTIVE|ARCHIVED`：
  - 传入 `status` 时按该状态精确过滤（优先于 `include_archived`）；
  - 未传时保持原行为：默认只返回 `ACTIVE`，`include_archived=true` 返回全部状态；
  - 排序、分页与 `total` 口径不变，均为当前用户数据。
- 新增 `POST /api/v1/sessions/{conversation_id}/restore`：
  - 校验会话归属（不存在或他人返回 `404 / 40401`）；
  - 若状态不是 `ACTIVE` 则改为 `ACTIVE` 并提交；已是 `ACTIVE` 时直接返回（幂等）；
  - 不改 `updated_at`，保留原会话更新时间；返回 `_conversation_dict`（`status=ACTIVE`）。
- 归档会话仍可通过 `GET /sessions/{id}` 与 `GET /sessions/{id}/messages` 只读查看；归档状态下继续对话仍由聊天/工作流/Agent 接口返回 `409 / 40901` 拦截（本轮未改）。
- `tests/test_auth_sessions.py::test_session_flow_and_ownership` 扩展断言：归档后消息接口仍 200、`status=ARCHIVED` 列表 total=1 且项状态为 ARCHIVED、`status=ACTIVE` total=0、非本人 restore 404/40401、本人 restore 首次与重复调用均 200/ACTIVE、恢复后 archived total=0 且 active total=1。

### 32.3 前端实现（`frontend/src/views/ChatView.vue`、`frontend/src/api/sessions.js`）

- `sessionsApi.list()` 支持可选 `status` 参数；新增 `sessionsApi.restore(conversationId)` 调用 `POST /sessions/{id}/restore`。
- 侧栏把原“最近会话”标签替换为“最近会话 / 已归档”双 Tab：
  - “最近会话”保持原 ACTIVE 列表与归档按钮；
  - “已归档”懒加载 `GET /sessions?status=ARCHIVED&page=1&page_size=100`，展示归档时间与“恢复”按钮；页面加载后后台预取一次归档数量，加载中/空列表有占位提示；
  - 归档成功若归档列表已加载，会同步插入归档列表并更新计数；`sessionsRequestSeq` / `archivedRequestSeq` 序号继续防止过期响应回写。
- 查看归档会话：
  - 点击归档列表项可加载并只读查看历史消息（`GET /messages`），`activeSession` 同时从最近列表与归档列表查找，标题与更新时间正常显示；
  - 新增 `isArchivedSession` 计算属性：归档会话下隐藏输入区，底部显示“已归档会话 · 当前为只读查看”提示与“恢复会话”按钮；推荐问题与发送入口禁用，待确认卡片（`isConfirmable`）也不可点击；头部状态显示“已归档”；
  - 空归档会话显示“该归档会话暂无消息”提示，不展示推荐问题。
- 恢复会话：
  - 侧栏列表项“恢复”与底部“恢复会话”按钮均调用 `restoreSession()`，请求期间 `restoringSessionId` 防重复点击；
  - 成功后从归档列表移除并减少总数、把返回的 ACTIVE 会话插入最近列表顶部、切回“最近会话”Tab，并后台调用 `refreshSessionsSilently()` 同步排序；
  - 若正在查看该归档会话，因当前会话已回到最近列表，`isArchivedSession` 立即变为 false，输入区恢复可用且自动聚焦输入框；恢复失败保留原状态并在页面顶部提示错误。
- 归档确认弹窗文案同步改为“归档后会从‘最近会话’移入‘已归档’，可随时查看或恢复”。

### 32.4 验证与边界

- 后端全量：`pytest -q` → **`210 passed in 47.54s`**（扩展既有会话用例，未新增测试数量）；`python -m compileall -q app` 通过；测试后已恢复 `data/logs/mcp_audit.jsonl`。
- 前端：`npm run build` 通过（`ChatView` 重新构建）。
- 未执行：真实浏览器点击复测（切换已归档 Tab、查看归档消息、恢复后继续提问）。
- 边界：归档列表前端最多取前 100 条，暂无分页加载更多/搜索；归档会话只读查看期间仍可新建会话；恢复不修改 `updated_at`，因此恢复后会话按原更新时间排序而不是固定置顶；无“永久删除会话”入口（仍为软删除恢复模型）。

## 33. 模型差异化计价与模型配置管理（2026-12-25）

### 33.1 背景

- 此前本地 Ollama 与外部 OpenAI 兼容模型统一按 `prompt_tokens + completion_tokens` 1:1 扣额度，无法体现不同模型/服务商的成本差异；管理员也没有地方维护模型单价与启停状态。
- 本轮目标：模型配置落库、仅管理员可管理；预扣与结算均按当前模型的输入/输出 Token 倍率折算；未配置的模型保持 1:1 历史口径；API Key 继续只放 `.env`，不入库、不回显。

### 33.2 数据模型与服务（`backend/app/db/models.py`、`backend/app/services/model_configs.py`）

- 新增表 `model_configs`：`provider`（仅 `ollama` / `external`，`external` 兼容输入 `openai` 等别名）、`model_name`、`display_name`、`input_multiplier` / `output_multiplier`（`Numeric(10,4)`，范围 `0～1000`，用 Decimal 计算）、`enabled`、`remark`、`created_at/updated_at`；`(provider, model_name)` 唯一约束 `uq_model_configs_provider_model`，重复返回 `409 / 40905`。
- `services/model_configs.py`：
  - `normalize_provider` / `normalize_model_name` / `normalize_multiplier` 统一校验，非法参数返回 `400 / 40001`；
  - `get_active_model_info()` 读取 `LLMGateway()` 解析出的当前 `provider` 与 `model`（仍由 `LLM_PROVIDER`、`EXTERNAL_LLM_*`、`OLLAMA_MODEL` 决定，不因配置表改变运行时默认模型）；
  - `resolve_model_pricing()` 按启用中的 `(provider, model)` 查询，未配置、停用或旧库尚未建表时回退默认 `1×输入 / 1×输出`；
  - `calculate_token_cost(prompt_tokens, completion_tokens, provider=, model=)` 用 Decimal 计算 `prompt×输入倍率 + completion×输出倍率` 并向上取整，返回 `cost`、倍率、来源与计价说明 `provider/model 计价：p×in + c×out = cost`；
  - `list/create/update/delete_model_config` 提供列表（含 `active` 当前生效模型与 `pricing_source`）、新增、更新、删除；不存在返回 `404 / 40411`。
- 开发库 `data/agent.db` 已通过 `init_db()` 幂等建出 `model_configs` 表；旧库启动时由 `create_all` 自动补建。

### 33.3 计费接入（`token_ledger.py`、`chat.py`、`workflows/engine.py`、`agent/runtime.py`）

- `llm_call_reserve_tokens(provider=None, model=None)`：预扣从固定 `llm_num_ctx + llm_max_tokens` 改为 `ceil(llm_num_ctx × 输入倍率 + llm_max_tokens × 输出倍率)`，至少为 1；不传模型参数时解析当前生效模型与倍率。默认倍率下结果仍为 `5120`。
- 结算：聊天 SSE 的 `_finalize_hold`、工作流 `llm` 节点、Agent `_complete_chat_tracked`（含自动路由与工具循环）均在调用前按当时 `LLMGateway.provider/model` 预扣；调用后统一调用 `calculate_token_cost()` 得到折算额度，再 `settle_hold(hold_id, cost, note=summary)`。`TokenHold.actual_tokens` 记录的是折算后的实际额度消耗（1:1 时等于原始总 Token），流水备注追加计价明细；`reconcile_account` 口径不变。
- 失败/取消仍整笔 `release_hold`；实际消耗超过预扣时沿用既有逻辑按可用余额补扣且不透支。工作流运行前余额预检也改为按当前模型倍率计算 `required`。
- 计费边界：预扣上限仍以配置的 `LLM_NUM_CTX + LLM_MAX_TOKENS` 为保守上限；外部模型实际 prompt 若超过 `LLM_NUM_CTX` 或倍率调整后重算，极端情况可能触发结算补扣（受可用余额限制），需要管理员按真实上下文设置 `LLM_NUM_CTX`。

### 33.4 管理员接口与前端

- `backend/app/api/account.py` 新增 4 个 ADMIN 接口：`GET /api/v1/admin/models`（配置列表 + `active` 当前模型/生效倍率/来源）、`POST /api/v1/admin/models`、`PUT /api/v1/admin/models/{model_id}`、`DELETE /api/v1/admin/models/{model_id}`；普通用户访问返回 `403 / 40301`。
- `frontend/src/api/account.js` 新增 `adminModels` / `adminCreateModel` / `adminUpdateModel` / `adminDeleteModel`。
- `frontend/src/views/AccountView.vue` 的 ADMIN 区块新增“模型计费配置”面板：顶部展示当前生效模型与倍率/来源标签；表单支持选择 `ollama`/`external`、填写模型名/显示名/输入倍率/输出倍率/备注/是否启用；列表支持编辑、删除（二次确认，删除后回退默认 1:1，历史流水保留）。普通用户仍只看到余额、冻结与流水。

### 33.5 验证与边界

- 新增 `backend/tests/test_model_pricing.py` 4 项：
  1. 管理员模型配置 API 权限（普通用户 403）、新增/重复 409/负倍率 400、列表 `active` 配置生效与停用回落 1:1、更新与删除 404；
  2. `llm_call_reserve_tokens` 与 `calculate_token_cost` 按倍率计费、未配置模型回退 1:1；
  3. 聊天 SSE 在模拟外部模型下按 `40×2 + 25×3 = 155` 结算（预扣 11264、`actual_tokens=155`、流水含计价明细、对账通过）；
  4. 工作流 `llm` 节点与 Agent `_call_llm_json` 分别按 `30×2 + 15×3 = 105` 扣费，校验余额、原始 usage 累计与对账。
- 后端全量：`pytest -q` → **`214 passed in 52.53s`**；`python -m compileall -q app` 通过；测试副作用 `data/logs/mcp_audit.jsonl` 已通过 `git checkout --` 恢复。
- 前端：`npm run build` 通过（`AccountView` 重新构建）。
- 未执行：真实外部模型 API Key 联调与真实计费验收、真实浏览器点击模型配置面板；未做 MySQL 下 Decimal/唯一约束迁移压测。
- 下一步功能队列：归档列表分页“加载更多”与关键词搜索 → 管理员工作流管理页 → Redis Lua 预扣/多实例共享限流与 MySQL 迁移验证（部署加固）→ 功能收尾后 P3 评测集；MCP 仍按用户要求后置。

## 34. 订阅检索与飞书摘要质量优化（2026-12-25）

### 34.1 背景与真实问题定位

- 用户反馈：飞书订阅推送经常出现“无新内容推送”或摘要没有实质内容。只读核查开发库 `data/agent.db` 发现：
  1. `subscription_search 1.1.0` 只遍历 `search_and_ingest()` 返回的 `outcome.chunks`（语义 Top-5 切片），不是本轮全部入库文档。12-24 “新能源汽车行业最新动态”运行中搜索返回 10 条、入库 3 篇（doc88/89/90），最终 `count=0` 记为 `NO_CHANGE`；其中 doc88 发布于 2026-12-23 且内容相关，但切片未进入 Top-5 被丢掉。
  2. 日期过滤过严：`publish_time is None` 直接丢弃（doc89 无发布时间）；超窗直接丢弃（doc90 发布 12-10，超出 7 天窗口）；两者反而占优语义 Top-5。
  3. 12-23 “小米公司动态追踪”订阅查询词是整串“小米公司 最新新闻 动态 财报 产品发布”、`lookback_days=30`，召回“小米台灣官網”、2025 年旧闻、TechWeb 首页等低质页面，`retrieve` 节点曾 120 秒超时。
  4. 工作流只看 `count > 0` 就生成并投递；历史 run id=1 虽然 `count=1`，LLM 摘要却以“根据当前提供的检索资料，无法提取出关于‘新能源汽车行业’的具体新增规则、政策、产品发布或融资渠道动态……”开头，仍生成了飞书投递。
  5. 固定站点降级只在 `search_and_ingest` 完全无 `chunks` 时触发；搜索返回了旧闻/无日期页面时不会补充新鲜候选。原 `subscription_search/SKILL.md` 写“不降级固定站点”与实际 `search_and_ingest` 行为、用户口径不一致。

### 34.2 实现内容

- **查询聚焦与搜索结果质量排序** `backend/app/search/quality.py`（新增）：
  - `focused_queries(query)`：去掉“最新新闻/动态/消息/资讯/热点/变化…”等泛词与“最近/近期”前缀，拆出核心主体；多个焦点合并为 1 个聚焦子查询（如“小米公司 最新新闻 动态 财报 产品发布”→主查询“小米公司”、子查询“小米公司 财报 产品发布”），避免多次搜索放大耗时导致 120 秒超时。
  - `query_terms(query)`：用 `jieba` 提取关键词；多段式主题额外给出主体必含词（如“小米”），供候选相关性筛选。
  - `rank_search_results()`：抓取前按文章形态（文章详情页/日期 URL 加分）、低质站点（文库/贴吧/知道/百科降权）、首页/栏目/列表/标签页（降权，结果充足时过滤明显非文章页）、新闻财经域名加分、关键词标题/正文命中、原引擎名次排序。
- **检索编排扩展** `backend/app/rag/orchestrator.py`：
  - `search_and_ingest()` 新增 `extra_queries=None`（合并去重额外搜索召回，不增加抓取名额，工具调用记录 `extra_query=True`）、`quality_rank=False`（默认保持原顺序，不影响聊天/工作流既有行为）、`use_browser=True`（订阅场景传 `False` 关闭无头浏览器回退，仍用搜索摘要兜底，控制耗时）。
  - 新增公开函数 `search_fixed_sites_and_ingest(question, plan=, top_k=)`：只走中国新闻网/钛媒体固定站点入库并返回 `SearchOutcome`，供订阅在“通用搜索没有新鲜且相关候选”时兜底。
- **`subscription_search 1.2.0`**（`backend/app/skills/packages/subscription_search/{manifest.json,SKILL.md,scripts/adapter.py}`）：
  - 使用自定义 `QueryPlan`（`BUSINESS_NEWS` + 主查询）调用 `search_and_ingest(..., extra_queries=聚焦子查询, quality_rank=True, use_browser=False)`。
  - **收集本轮全部候选文档**：从 `outcome.tool_calls` 的 `web_fetch.document_id`、`kb_refresh.document_ids` 与 `outcome.chunks` 收集文档 ID（去重）；读取 `documents` 与 `chunks` 表全部切片，按关键词命中排序挑最多 3 个切片拼接为证据内容（上限 1600 字）；数据库无对应文档时回退 `outcome.chunks`（兼容离线替身）。
  - **过滤与排序**：排除 `exclude_document_ids`；超 `lookback_days` 剔除；无发布时间但 `created_at` 在本轮 45 分钟内且命中主题的文档可作“首次发现”候选（`publish_time=null`）；其余无发布时间旧文档剔除；相关性要求命中关键词，多段主题还要求命中主体词；按相关性与时效排序取前 `limit`（最多 3）篇，每篇只返回 1 条合并结果（避免同文档多切片重复引用）。
  - **固定站点兜底**：若通用搜索筛选后无候选且本轮尚未调用过固定站点，则调用 `search_fixed_sites_and_ingest(主查询, plan)`，同样按排除/时效/相关性筛选；通用搜索零候选但固定站点有新鲜相关候选时也可入选。
  - 返回新增 `diagnostics`：`query_used`、`extra_queries`、`tool_candidates`、`excluded_documents`、`candidate_documents`、`stale_documents`、`unknown_time_documents`、`fresh_documents`、`irrelevant_documents`、`relevant_documents`、`selected_documents`、`fixed_site_fallback`。`manifest` `version=1.2.0`、`timeout_seconds=120`（上限保持 120）、`output_schema` 增加 `diagnostics`。
  - `SKILL.md` 同步检索与筛选规则，修正原“不降级固定站点”口径为“无新鲜相关候选时可尝试固定站点兜底，商品/价格问题不走该兜底”。
- **发布时间解析兜底** `backend/app/search/crawler.py`：`_extract_published(soup, html, url=None)` 在 meta / `<time>` / JSON-LD 均无日期时，尝试从文章 URL 路径推断日期（`/2026/12/24/`、`/2026-12-24/`、`/20261224/`），按当天 23:59:59 返回，避免当天文章被“最近 N 天”边界误判过期。
- **摘要质量门槛与不推空摘要** `backend/app/rag/prompt.py`、`backend/app/services/subscriptions.py`：
  - `SUBSCRIPTION_DIGEST_PROMPT` 要求每个要点写出具体主体/动作/关键信息（政策名称、产品型号、金额、时间、适用范围），不复述主题；资料不足/无关/只有旧闻时只回答“本次没有可推送的实质新增信息。”，不标引用、不凑要点；保留“发布时间未知（首次发现）”不猜日期。
  - 新增 `_is_substantive_digest(answer, citations)`：要求摘要长度 ≥12、`citations` 非空、至少一个 `[编号]` 命中有效引用索引，且开头 160 字内没有“无法提取/无法生成/没有发现/没有新增/无实质/证据不足/无法确认…”等拒答且无转折词的表述；不满足时 `execute_subscription` 记为 `NO_CHANGE`（`diagnostics.reason=NO_SUBSTANTIVE_DIGEST`），不创建 Delivery、不推送。
  - 无候选的 `NO_CHANGE` 记录 `reason=NO_FRESH_RELEVANT_DOCUMENTS`；`cursor_json.diagnostics` 在运行结束、投递成功游标推进后均保留（原 `deliver_delivery` 重写 cursor 时保留 diagnostics）。
  - `run_dict` 新增 `diagnostics` 字段；`_report_text` 对无发布时间引用标记“发布时间：未知（首次发现）”。
- **`subscription_digest`** `backend/app/workflows/definitions/subscription_digest.json` 版本升 `1.2.0`，描述同步（节点结构未变）。
- **前端** `frontend/src/views/SubscriptionsView.vue`：运行记录卡片新增 `runDiagnosticText(run)`，有 diagnostics 时显示“检索诊断：候选 N 篇，已推送排除 N 篇，超时效 N 篇，时间未知 N 篇，不相关 N 篇，入选 N 篇，已尝试固定站点兜底；摘要缺少可引用实质新增，未推送”。

### 34.3 验证结果

- 新增 `backend/tests/test_subscription_search_quality.py` 6 项：
  1. `test_focused_queries_and_terms_split_subject_and_facets`；
  2. `test_rank_search_results_prefers_articles_over_homepages`；
  3. `test_subscription_search_collects_all_fetched_documents_and_full_chunks`（语义 Top-K 只返回旧文，仍从本轮全部 `web_fetch` 文档全切片筛出 doc 好文与“首次发现”无日期新文，过期旧文被淘汰）；
  4. `test_subscription_search_requires_subject_and_falls_back_to_fixed_sites`（无关“基金财报”不命中主体词“小米”被过滤，触发固定站点并选中“小米发布新车与季度财报”）；
  5. `test_orchestrator_merges_extra_query_results`（主查询+聚焦子查询均调用，工具调用含 `extra_query=True`）；
  6. `test_crawler_url_date_fallback`。
- `backend/tests/test_subscriptions.py` 新增 1 项 `test_execute_subscription_does_not_deliver_non_substantive_digest`：模型回答“根据当前提供的检索资料，无法提取出关于该主题的具体新增动态。[1]”时状态 `NO_CHANGE`、`delivery is None`、飞书未调用、`diagnostics.reason=NO_SUBSTANTIVE_DIGEST` 且无 Delivery 行。
- 后端全量：`pytest -q` → **`221 passed in 52.74s`**（原 214 + 7）；`python -m compileall -q app` 通过；前端 `npm run build` 通过；测试副作用 `data/logs/mcp_audit.jsonl` 已通过 `git checkout --` 恢复。
- 只读验证开发库既有文档 `_select_candidates`（不联网）：查询“新能源汽车行业最新动态”、lookback=7 时，doc88 入选（`publish_time=2026-12-23T01:25:13+00:00`, 命中“新能源”, 内容 1171 字），doc89 计入 `unknown_time_documents=1`（非本轮入库且无发布时间），doc90 计入 `stale_documents=1`（12-10 超窗），`selected_documents=1`；直接对应原 `NO_CHANGE` 原因。
- 未执行：未重启后端并做真实订阅在线复测；开发库 `skills`/`workflows` 版本记录将在下次后端启动 `register_configured_skills()/register_configured_workflows()` 时同步为 `subscription_search 1.2.0`、`subscription_digest 1.2.0`（离线测试库已通过同路径注册）；未做真实浏览器点击验证前端诊断展示；未做真实 Ollama/外部模型摘要质量评估。

### 34.4 已知边界与下一步

- 订阅检索关闭了浏览器渲染回退（`use_browser=False`），依赖 JS 渲染的页面只能使用搜索摘要兜底，可能降低正文完整度；这样可避免 120 秒超时。
- 无发布时间的新文档只在 `created_at` 入库 45 分钟内可作“首次发现”候选；旧的无日期页面仍不纳入。若首次运行未推送且未成功投递，45 分钟后同一无日期文档不再入选，需重新搜索抓取才能再次获得日期未知候选。
- 相关性基于 jieba 关键词与主体词（非语义模型），极端同义词/简称（如“小米”与“小米集团”通常可命中，“新能源车”与“新能源汽车”可能仅命中“新能源”）可能漏选或误选；摘要空话/拒答判断为启发式（有效引用+拒答短语+转折词），可能误拦或漏拦极端措辞。
- 固定站点兜底仍依赖中国新闻网/钛媒体公开列表/RSS 的关键词匹配与站点可达性；检索仍受 120 秒 Skill 超时与搜索引擎可用性影响，长主题只增加 1 个聚焦子查询且不增加抓取名额控制耗时。
- 下一步建议：① 重启后端（同步 Skill/Workflow 版本）后，对“新能源汽车行业最新动态”订阅点“立即执行”，确认返回值 `SUCCEEDED`、运行诊断为候选 1+、飞书摘要包含 doc88 的新能源车险/欧盟政策/小鹏 Robotaxi 等实质内容与引用；再对“小米公司动态追踪”复测不超时且摘要为具体财报/产品动态；② 若仍出现摘要空话，可在 `diagnostics.reason=NO_SUBSTANTIVE_DIGEST` 时查看 workflow_run 的 `state.answer` 调整 Prompt/门槛；③ 继续按原队列做归档分页搜索、管理员工作流管理页、Redis/MySQL 部署加固，功能收尾后再做 P3 评测集；MCP 仍按用户要求后置。

## 35. 管理员工作流管理页（2026-12-25）

### 35.1 背景与目标

- 已有 `workflows / workflow_versions / workflow_runs` 与普通用户接口，但普通用户 `GET /api/v1/workflows` 只返回启用项，管理员没有统一入口查看停用工作流、版本历史、启停状态和全局运行记录；前端也只有 `/skills` 与账户页内置管理面板，没有 `/workflows` 页面。
- 本轮目标：补齐与现有 `/skills` 管理页风格一致的管理员工作流管理页及配套 ADMIN 接口，并同步导航入口、测试与文档；不做 MCP，不做浏览器点击验收，不修改用户文档。

### 35.2 后端实现

- **`backend/app/workflows/registry.py`** 新增管理员视图函数：
  - `list_admin_workflows()`：查询全部工作流（含停用），按 `workflow_id` 排序；附加 `current_version`、`node_count`、`version_count`、`run_count` 与 `last_run`（最近一条 `workflow_runs` 的运行 ID/状态/用户名/版本/开始结束时间/耗时/回答摘要/错误）；使用一次分组计数和一次子查询取每个工作流最新运行，避免逐行 N+1 查询。
  - `get_admin_workflow(workflow_id)`：返回当前工作流名称/描述/启停/当前版本/完整 `definition`/扁平 `nodes`，以及全部 `versions`（每项含 `version/status/current/name/description/node_count/definition/created_at`）。
  - `set_workflow_enabled(workflow_id, enabled)`：更新 `workflow.enabled` 并将当前版本状态在 `ACTIVE/DISABLED` 间切换；停用不删除版本与历史运行。
  - `activate_workflow_version(workflow_id, version_number)`：查找目标版本，将其他版本置 `DEPRECATED`、目标置 `ACTIVE`（若工作流停用则 `DISABLED`），同步 `workflow.current_version/name/description`；版本不存在返回 `404/40406`。
  - `list_admin_workflow_runs(workflow_id, limit=20, offset=0, status=None)`：跨用户分页查询该工作流执行记录，可按 `status` 过滤（`SUCCEEDED/FAILED/RUNNING/WAITING_HUMAN`），关联 `users` 返回 `username`，摘要包含 `answer_preview`（最多 200 字）、`error`（最多 300 字）与 `duration_ms`。
  - `register_definition(..., preserve_state=True)` 调整：记录磁盘版本是否已登记过；若 `preserve_state=True` 且工作流已存在、磁盘版本已登记过、当前 `current_version` 与磁盘版本不同，则保留管理员回滚后的当前版本与启停状态，仅整理版本状态；只有磁盘版本首次出现时才自动切换 `current_version`。`preserve_state=False`（管理员 API 注册新版本）行为保持原样。
- **`backend/app/api/workflows.py`** 新增 6 个 ADMIN 接口，全部依赖 `require_admin`（普通用户 `403/40301`）：
  - `GET /api/v1/admin/workflows` → `{items, total}`
  - `GET /api/v1/admin/workflows/{workflow_id}`
  - `POST /api/v1/admin/workflows/{workflow_id}/enable`
  - `POST /api/v1/admin/workflows/{workflow_id}/disable`
  - `POST /api/v1/admin/workflows/{workflow_id}/versions/{version}/activate`
  - `GET /api/v1/admin/workflows/{workflow_id}/runs?status=&limit=&offset=`（`limit` 1～100，`offset` ≥0）
  - 单条运行完整状态复用既有 `GET /api/v1/workflow-runs/{run_id}`；该接口此前已支持 ADMIN 读取任意用户运行记录，本轮前端直接复用。

### 35.3 前端实现

- 新增 `frontend/src/api/workflows.js`：封装 `workflowsApi.adminList/adminDetail/adminEnable/adminDisable/adminActivateVersion/adminRuns/adminRunDetail`，沿用 `client.js` 的 JWT 与 `ApiError` 处理。
- 新增 `frontend/src/views/WorkflowsView.vue` 与路由 `/workflows`（name `workflows`）：
  - 仅 ADMIN 显示管理内容，非管理员显示权限提示并返回对话工作台；沿用现有侧栏与 `SkillsView` 视觉样式，401 自动退出登录跳转 `/login`。
  - 概览统计（工作流总数/已启用/累计执行）与全部工作流表（含停用）：工作流名称/ID、当前版本、节点/版本数、累计执行、最近执行状态与用户时间、启停状态、查看与启停操作；点击“查看”加载详情。
  - 当前工作流详情：描述、启停按钮、元信息网格（workflow_id、当前版本、节点数、版本数、累计执行、更新时间、是否持久化会话）。
  - 节点编排表：节点 ID、类型中文标签、流转目标（next 或 condition 的 true/false 分支）、关键配置（skill_id、prompt_id/input_from、条件字段/操作符/值、memory 条数、end 固定回答摘要）。
  - 版本历史表：版本、名称、节点数、状态标签（当前生效/历史版本/已停用）、创建时间、“设为当前版本”按钮（二次确认）。
  - 执行记录：状态下拉筛选（全部/成功/失败/运行中/等待人工），分页（每页 10 条），表格显示运行 ID、状态、用户（含 ID）、版本、耗时、开始时间、结果摘要；点击“查看详情”打开弹窗加载 `/workflow-runs/{run_id}`，展示状态、版本、用户/会话 ID、时间、Trace ID、最终回答、错误与完整 `state` JSON。
- 导航入口：`ChatView.vue`、`SubscriptionsView.vue`、`AccountView.vue`、`SkillsView.vue` 侧栏新增管理员“工作流管理”链接；`WorkflowsView.vue` 侧栏保留对话工作台/订阅推送/账户与额度/Skill 管理/工作流管理，并以当前页高亮。
- 管理员账号沿用开发库 `admin / admin123`（role=ADMIN），页面不提供工作流定义在线编辑或新版本发布表单。

### 35.4 验证结果

- 新增 `backend/tests/test_admin_workflows.py` 4 项（带清理 fixture，避免测试自定义工作流与运行记录污染共享测试库）：
  1. `test_admin_workflow_routes_require_admin`：普通用户访问 4 个管理路由均 403/40301；
  2. `test_admin_lists_workflows_and_versions_with_detail`：管理员列表含内置工作流与统计字段，详情返回当前版本、节点与版本历史；
  3. `test_admin_disable_enable_and_version_rollback_persists`：自建 `admin_wf_*` 验证 1.0.0→1.1.0 后回滚 1.0.0、启动同步保留回滚、首次发现 1.2.0 自动切换、停用后普通用户列表隐藏且运行 404、重新启用恢复、缺失工作流返回 404/40406；
  4. `test_admin_workflow_runs_are_global_filterable_and_readable`：全局运行记录总量/排序/用户名/耗时/回答摘要/错误、状态过滤分页、管理员读取单条完整运行 `state`、列表最近运行摘要与 `run_count`。
- 后端全量：`pytest -q` → **`225 passed in 54.41s`**（原 221 + 4）；`python -m compileall -q app` 通过；前端 `npm run build` 通过（Vite 8.4.4，新增 `WorkflowsView` 构建产物）；测试副作用 `data/logs/mcp_audit.jsonl` 已通过 `git checkout --` 恢复。
- 未执行：未重启本机后端并在真实浏览器中点击 `/workflows` 复测；未对开发库执行真实停用/版本切换操作（接口逻辑由临时测试库验证）；未做在线工作流执行与新版本发布页面；未提交 Git。

### 35.5 已知边界与下一步

- 管理员工作流页目前只提供查看、启停、版本回滚与运行记录，不提供工作流定义在线编辑/注册新版本表单（新版本仍通过 `POST /api/v1/workflows` 或修改 `definitions/*.json` 后重启同步）；`activate` 回滚仅靠 `current_version` 指针，不隔离磁盘定义文件，若后续修改同版本号的 JSON 内容会触发 `409/40906` 而不是热替换。
- `last_run` 与运行列表摘要只展示 `answer_preview`/`error`，完整节点状态在弹窗中按需读取 `/workflow-runs/{run_id}`；运行记录按 `workflow_runs.id` 倒序分页，尚无全文搜索或按时间范围过滤。
- 下一步建议：① 本机重启后端与前端 dev server 后，用 `admin / admin123` 打开 `/workflows`，确认能看到 `business_news 1.1.0`、`subscription_digest 1.2.0`（重启同步后）及既有运行记录，并手工验证停用/启用与执行记录弹窗；② 转入原队列：归档会话列表加载更多与关键词搜索、订阅检索真实验收、Redis Lua 预扣/多实例共享限流与 MySQL 迁移验证；③ 功能收尾后再做 P3 评测集；MCP 仍按用户要求后置。

## 36. 商品客户服务 Skill（2026-12-26）

### 36.1 背景与目标

- 用户希望客户服务不绑定某个具体商品，也不要求把海量商品信息提前写入知识库：用户提问时给出商品信息，系统动态识别商品，按需去公开网络（例如京东商品页、说明书、使用问答/评论）检索资料并回答；商品信息不充分或找不到可靠证据时明确拒答。
- 本轮实现通用 Skill `product_cs 1.0.0`，目标不是接入京东订单/私有评论接口，而是把“动态识别 → 按需检索 → 临时证据 → 有证据才回答/不足则拒答”做成可复用、可审计、可离线测试的 Skill，并接入智能体模式。

### 36.2 Skill 实现

- 新增包：`backend/app/skills/packages/product_cs/{SKILL.md,manifest.json,scripts/adapter.py}`，版本 `1.0.0`，`entry=app.skills.packages.product_cs.scripts.adapter:run`，`data_scope=public`，`permissions=["product:search"]`，`timeout_seconds=120`。
- 输入：`query`（必填，完整问题，尽量保留品牌、型号或商品链接）、`limit`（1～5，默认 3）、`use_browser`（默认 `true`）。输出：`status` 固定 `OK`（Skill 执行成功）、`outcome`（`EVIDENCE_FOUND` / `NEED_MORE_INFO` / `INSUFFICIENT_EVIDENCE`）、`message`、`product`（`brand/category/model/sku/product_url/keywords`）、`results`（`title/source/source_url/content/relevance/evidence_kind/from_snippet`）与 `diagnostics`（查询词、候选数、抓取页数、浏览器页数、摘要兜底数、平台、缺失字段、错误）。
- 商品信息抽取：URL 中解析京东 `item.jd.com/<sku>.html` / `item.m.jd.com/product/<sku>.html` 等 SKU；从问题中提取型号（如 `MB-FB40Simple101`、`V12`、`iPhone 15 Pro`、`小米14`）、品牌与品类；过滤 `USB3.0`、`5G`、`4K` 等规格词，避免误当型号。**没有型号也没有商品链接时直接返回 `NEED_MORE_INFO`，不发起网络搜索**，提示补充“品牌+型号”或商品链接，不使用其他型号代替。
- 按需检索：复用 `search_web`（百度/360 公开搜索）查询“型号/品牌/品类 + 说明书 使用方法”和“使用问题 评价”；再通过 `search_ecommerce_platforms` 做京东/淘宝/拼多多平台域名限定检索（默认京东，URL 或问题明确提及其他平台时按平台选择）。不调用京东官方 API，不绕过登录、验证码、robots 或频控。
- 证据收集：对候选 URL 用 `fetch_page` 抓取公开页面（最多 `limit` 且不超过 3 页），必要时最多 1 页 `fetch_rendered_page` 无头浏览器回退；抓取失败时只用不少于 30 字的搜索摘要兜底；`clean_text` 清洗并截取包含型号/词项的片段（约 520 字）；严格按型号或 SKU/链接锚点过滤，非同一型号的页面/摘要全部丢弃；按命中型号、品牌、品类、来源类型和正文长度打分排序；不写入 SQLite/Chroma 长期知识库，每次请求临时构建证据。
- 拒答与兜底：无任何通过过滤的证据时返回 `INSUFFICIENT_EVIDENCE`，`message` 明确说明商品已识别但没有足够可靠公开资料、当前无法回答，不使用常识或相似型号猜测；`diagnostics.errors` 记录搜索/抓取异常摘要（最多 5 条）。
- 权限：`DEFAULT_ROLE_PERMISSIONS` 中 `USER` 增加 `product:search`，`SERVICE` 仍仅 `news:search`，因此 REST USER 可调用、MCP `skill_list` 不暴露 `product_cs`（管理员也可通过角色策略动态授予 SERVICE 后生效）。

### 36.3 Agent 接入与防幻觉

- **意图路由**：`backend/app/agent/intent.py` 新增 `is_product_service_query()`，识别“商品使用/操作/安装/清洗/预约/定时/故障/报错/说明书/维修/售后”等求助词，并结合商品链接、平台名、“买的/型号/品牌”等购买信号、常见商品品类或型号 code 判断；命中后 `detect_intent` 返回 `SKILL`。优先顺序上保留订阅意图优先，但“电饭煲怎么预约定时”仅因含 `定时` 被匹配时不会误判为订阅任务；真正的“每天定时推送”仍走订阅。
- **工具选择**：`backend/app/agent/runtime.py` 的 `_dynamic_skill_terms()` 纳入 `product_cs` 供显式点名；`_matching_skill_tools()` 对商品使用/故障问题只暴露 `product_cs`（用户明确点名其他 Skill 时仍按点名结果），避免模型在多个 Skill 中误选。
- **引用与拒答**：商品 Skill 返回 `EVIDENCE_FOUND` 时，Runtime 通过 `_product_cs_citations()` 把 `results` 映射为 `state["citations"]`，前端展示参考资料；返回 `NEED_MORE_INFO`/`INSUFFICIENT_EVIDENCE` 时写入 `state["product_cs_guard"]`，最终回答直接采用 Skill 的确定性拒答文案，防止模型用常识补全。`status` 仍为 `OK`，不会触发 Agent 的工具失败拦截。
- SKILL.md 正文随工具说明注入 Agent Prompt，明确要求：只依据 `results` 回答并标注标题/链接；说明书/商品页优先，评论仅作补充；资料未覆盖的部分说明无法确认；拒答时请用户补充商品信息。

### 36.4 验证结果

- 新增 `backend/tests/test_product_cs.py` 6 项：
  1. `test_identity_extraction_and_need_more_info`：提取品牌/型号/链接/SKU；只有“破壁机”信息不足时返回 `NEED_MORE_INFO` 且不触发搜索；
  2. `test_product_cs_collects_public_evidence_without_ingesting`：模拟公开搜索、平台检索与页面抓取，返回 `EVIDENCE_FOUND`、含预约内容、参考资料链接与抓取诊断，不写长期知识库；
  3. `test_product_cs_url_only_fetches_product_page`：仅给京东商品链接时提取 SKU、按 SKU 搜索并直接抓取该链接，返回 `EVIDENCE_FOUND`；
  4. `test_product_cs_refuses_when_no_evidence`：搜索和抓取均为空时返回 `INSUFFICIENT_EVIDENCE` 与“无法回答”文案；
  5. `test_product_intent_routes_agent_to_product_cs`：商品意图识别、Agent 只调用 `product_cs`、`state.citations` 生成、最终回答保留；
  6. `test_product_agent_guard_refuses_when_product_info_missing`：模型试图直接回答时被 `product_cs_guard` 确定性拒答覆盖。
- 后端全量：`pytest -q` → **`231 passed in 55.08s`**（原 225 + 6）；`python -m compileall -q app` 通过；更新 `test_skill_registry.py` 校验内置 Skill 包集合与 `product_cs` 权限。
- 在线直接调用 Skill（未重启后端、`use_browser=False`）：`MB-FB40Simple101` 返回 `INSUFFICIENT_EVIDENCE`（搜索候选为 `MB-FB40Simple111` 等其他型号，严格过滤后无证据，未拿相似型号代替）；`MB-FB40Simple111` 返回 `EVIDENCE_FOUND`（候选 9、抓取 2 页、摘要兜底 1 次，1 条什么值得买使用评价摘要）；本次百度触发安全验证、360 返回结果，未写长期知识库。
- 未执行：真实 Ollama/外部模型的智能体端到端复测；浏览器渲染模式在线抓取；重启后端后在 `/skills` 页面与聊天页点击验证；前端无改动，未重新构建；未提交 Git。

### 36.5 已知边界与下一步

- 该 Skill 目前只做公开网页检索与证据整理，不调用京东开放平台接口，也不解析订单/用户身份；京东页面若受登录/反爬/动态渲染限制，抓取会失败并退回搜索摘要或拒答。搜索结果质量依赖百度/360 可用性（在线测试时百度触发安全验证，360 正常返回）。
- 没有跨请求 TTL 缓存，每次提问都会重新检索；没有针对评论区/问答区的专用解析器，页面正文仍走通用正文抽取；评论/问答可能噪声大、缺少完整步骤，证据不足时会拒答，但证据存在不代表覆盖用户全部问题，Agent 仍需在回答中说明“资料未覆盖的部分无法确认”。
- 型号抽取覆盖常见字母数字型号与 iPhone/小米等系列名；如果用户只给“我买的电饭煲怎么用”这类信息，会要求补充型号或链接；不支持截图/铭牌 OCR。
- 下一步建议：① 重启后端，在智能体模式用“我买的美的 MB-FB40Simple111 电饭煲怎么预约定时？”或带京东商品链接的问题复测，确认 `/skills` 出现 `product_cs 1.0.0`、引用与拒答行为符合预期；② 如需提升稳定性，可增加按 `product_url/product_key` 的短 TTL 临时缓存与京东页面解析适配器（仍不绕过平台限制），并观察在线抓取耗时；③ 继续原队列：归档会话分页/关键词搜索、订阅检索真实验收、管理员工作流页真实浏览器复测、Redis/MySQL 收尾与 P3 评测集。
