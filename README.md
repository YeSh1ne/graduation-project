# 商业资讯与客户服务的 Agent 系统

广东工业大学本科毕业设计项目仓库骨架（Python 单栈）。

## 原始材料

- [毕业设计任务书7-商业资讯与客户服务的Agent系统开发.docx](</E:/桌面/毕业设计/毕业设计任务书7-商业资讯与客户服务的Agent系统开发.docx>)
- [architecture.html](</E:/桌面/毕业设计/architecture.html>)：原 v1 架构图，保留作对比参考
- [毕业论文.docx](</E:/桌面/毕业设计/毕业论文.docx>)：论文目录与参考文献 Word 工作稿（v1.1，2026-12-17；待按 [docs/thesis-outline.md](docs/thesis-outline.md) 最新目录刷新）

## 项目文档

| 文档 | 内容 |
|---|---|
| [docs/scope.md](docs/scope.md) | 范围声明：做什么、不做什么、验收关卡 |
| [docs/architecture.md](docs/architecture.md) | v2 架构：分层、请求时序、部署、Agent/Skill/工作流设计 |
| [docs/architecture-v2.html](docs/architecture-v2.html) | v2 架构可视化页面（浏览器直接打开） |
| [docs/er.md](docs/er.md) | 数据库 ER 图与表说明 |
| [docs/api.md](docs/api.md) | REST / SSE / MCP 接口约定 |
| [docs/experiments.md](docs/experiments.md) | 评测集格式、指标与实验矩阵 |
| [docs/handoff.md](docs/handoff.md) | 当前进度、商业资讯工作流、测试结果与交接验收清单 |
| [docs/thesis-outline.md](docs/thesis-outline.md) | 论文三级目录、章节写作要点与引用建议 |
| [docs/references.md](docs/references.md) | 按主题整理的 48 条参考文献（2026-12-17 已逐条核验；GB/T 7714-2015 风格） |
| [docs/reference-verification.md](docs/reference-verification.md) | 48 条参考文献的逐条核验记录与修正说明 |
| [毕业论文.docx](</E:/桌面/毕业设计/毕业论文.docx>) | 论文目录与参考文献 Word 工作稿（v1.1，48 条参考文献已核验；后续按 thesis-outline 最新版刷新） |

## 已确认的关键决策

- 业务口径（2026-12-19 指导老师澄清）：保留任务书名称，但“客户服务”指面向企业的**商业信息与分析服务**，核心为商业资讯、竞品分析、渠道分析、用户订阅、定时触发和飞书/钉钉/企业微信消息推送；不再把 FAQ、订单、工单和转人工作为本期必做内容。订阅摘要推送后端 MVP 与前端订阅页均已实现，当前支持百度/360 增量检索、间隔/cron 调度、飞书机器人 Webhook 和投递重试；真实飞书在线验收及竞品/渠道分析尚未完成。
- 技术路线：**Python 单栈**（FastAPI + Uvicorn + SQLAlchemy + MySQL + Redis + Chroma）；当前开发/演示阶段先使用 SQLite，接通额度和限流阶段再切回 MySQL/Redis。
- 本地模型：Ollama + Qwen3.5-9B（Q4_K_M，必要时降级 Qwen3.5-4B）；外部 API 可用 Qwen3.8-Flash/Max 做对比或评审；Embedding 使用 BAAI/bge-m3（CPU），重排留到后续阶段。
- 不接入真实支付：只做 Token 余额、流水、预扣/结算/回滚与模拟充值。
- 核心工作：通用搜索与 RAG、可扩展 Skill 机制、多工作流编排、MCP 接口服务与评测。
- 范围冻结时间：2027-02-28；之后不再新增功能。

## 仓库结构

```text
backend/                 FastAPI 后端（最小骨架已建立）
  app/
    api/                 路由层
    core/                配置与安全
    services/            跨领域业务服务（账号、会话、额度、账本）
    db/                  数据模型与会话
    rag/                 采集、切片、向量化、检索、重排
    agent/               Agent Runtime、Skill Registry、工具循环
    skills/              各 Skill 实现
    workflows/           工作流引擎与定义
    mcp_server/          MCP 服务
    eval/                评测脚本与数据集
  tests/
frontend/                Vue 3 + Vite 前端（登录/聊天/订阅页已实现）
docs/                    设计文档
data/                    原始快照、处理结果与向量库（不提交 Git）
```

## 快速开始

环境尚未初始化时，先看 `backend/README.md` 和 `frontend/README.md`。

当前阶段（RAG、认证、会话、通用搜索与 MCP）不依赖 MySQL/Redis，可以跳过数据库和 Docker：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

> 启动后端时请使用 `backend\.venv\Scripts\python.exe`，不要直接运行全局 `uvicorn`。全局 Python（例如 Anaconda）里可能缺少 `chromadb`，此时首页和登录正常，但聊天会返回错误码 `50000`、提示“检索或会话初始化失败”。完整排查说明见 [backend/README.md](backend/README.md)。

健康检查：`GET http://127.0.0.1:8000/health`。

FastAPI + Uvicorn 可以直接在 Windows 上运行，不需要 Linux 或 WSL2。

当前阶段（2026-12-20）：知识库只保留通用搜索按需抓取并入库的真实商业资讯，**不再使用中国新闻网/钛媒体的固定来源种子知识**；2026-12-20 已从开发库移除 10 篇固定来源种子文档（5+5，47 个切片/向量），当前为 **35 篇搜索入库文档 / 85 个切片**（原始种子快照仅作为历史存档保留在 `data/raw/news/`，不参与检索）。BGE-M3 检索已加入相似度阈值过滤、同文档/同链接去重，只返回回答正文实际引用的来源。每轮问题都会重新判断是否检索：非商品问题只有在知识库强命中（最高相似度 ≥ 0.66）时直接回答，商品价格/对比问题强制走平台检索，商品发现/选购问题走通用搜索，平台检索为空时回退通用搜索；普通抓取失败时可按配置使用本机 Edge/Chrome 无头浏览器渲染，仍失败才回退搜索摘要，清洗入库后再回查。搜索层只使用百度、360 搜索引擎爬虫（`SEARCH_PROVIDER=crawl`、`SEARCH_ENGINES=baidu,so360`），不调用搜索 API 或元搜索服务；百度优先，失败或无结果时继续尝试 360。**如果百度、360（含平台检索与通用搜索回退）都没有可用结果（搜索为空、全部引擎失败或抓取后没有可入库片段），非商品问题会降级到固定来源站点中国新闻网、钛媒体的公开列表 / RSS / 栏目页，按查询关键词查找相关文章并入库回查；若两个固定站点也没有匹配结果，才回答“检索暂时失败”，不会伪装成“没有资料”。** 固定站点降级入库的文档来源标注为“中国新闻网（站内检索）”/“钛媒体（站内检索）”，与已退役的历史种子批次区分。后端同时通过 `/mcp` 提供 MCP Streamable HTTP 服务（工具为 `kb_search`、`skill_list`、`skill_invoke`、`web_search`、`search_and_ingest`、`kb_stats`）。详细说明见 [backend/README.md](backend/README.md) 和 [docs/architecture.md](docs/architecture.md)。

### 通用搜索与 MCP（当前实现）

- 数据源已从固定站点采集升级为**通用搜索工具层**：只抓取百度、360 搜索公开结果页（`baidu,so360`，百度优先、360 兜底），不使用搜索 API 或元搜索服务。商品/电商类问题先按平台选择器路由到京东、淘宝/天猫、拼多多，再在这些平台的域名内做公开检索，过滤店铺、评价、百科和广告页，只保留商品详情页 URL。
- 每轮问题重新判断检索策略：非商品问题知识库强命中（最高相似度 ≥ 0.66）才直接回答，否则执行查询分类 → 搜索 → 公开网页抓取 → 正文提取 → 去重 → 入库 → 限定新文档回查；商品问题不沿用旧知识库片段作答，强制重新检索——具体商品/价格走平台检索，商品发现/选购走通用搜索，平台无结果回退通用搜索。平台商品页普通抓取失败时，先按 `SEARCH_BROWSER_ENABLED` 用本机 Edge/Chrome 无头浏览器渲染公开页面；仍失败时，达到 `SEARCH_SNIPPET_MIN_CHARS` 的搜索摘要可作为受限证据入库，来源标注“（搜索摘要）”；摘要不足则不写入。**百度、360 与平台检索都没有可用结果时，非商品问题再降级到中国新闻网、钛媒体固定站点的公开列表 / RSS / 栏目页，按查询关键词匹配文章并入库回查（`tool_calls` 记录 `fixed_site_search`）；两个固定站点也无匹配结果时回答“检索暂时失败”，不伪造搜索结果；商品/价格问题不降级到这两个资讯站点。**
- MCP 服务与后端同进程挂载：`http://127.0.0.1:8000/mcp`。请求需带 `X-API-Key: <MCP_API_KEY>`（或 Bearer），Key 配置在 `backend/.env`；当前为开发用值，交付前必须更换。工具支持本地知识库检索、Web 搜索、搜索并入库和知识库统计。
- 知识库只保留搜索入库资料，不再保留中国新闻网/钛媒体的固定来源种子批次（历史采集器仍保留作论文复现与站点适配参考，不参与当前知识库）；百度与 360 爬虫均已实现。默认 `baidu,so360` 不需要搜索 Key，百度结果链接会解析为原网页 URL，百度失败或无结果时继续尝试 360；2026-12-19 真实百度搜索已返回 3 条结果。百度是实验性 HTML 适配，robots 禁止通用爬虫，且页面结构、验证码和访问控制可能变化，因此不保证持续可用，不绕过风控。
- 平台适配与抓取实测（2026-12-18）：淘宝/天猫结果可带摘要并进入摘要兜底入库；京东移动商品页用本机 Edge 无头浏览器渲染后可取得约 760 字商品正文并入库，但京东桌面页会跳频控页、淘宝/天猫商品页会跳登录页，普通 HTTP 抓取仍只得到 JS 壳或提示页；京东结果还会随 360 返回波动；拼多多在 360 公开索引中几乎没有商品详情页，结果通常为 0。平台页筛选和浏览器回退不绕过登录、验证码或平台风控；要稳定获取价格、SKU、库存等结构化数据，需要后续接入官方开放平台/联盟 API。

### Skill Registry（2026-12-20 更新）

- 已实现 manifest 注册、版本切换/回滚、启停、按角色授权、JSON Schema 输入输出校验、超时和 `tool_calls` 审计；当前内置 `news_search 1.1.0`、`subscription_search 1.2.0`、`subscription_manage 1.3.0`、`notification_push 1.1.0`、`product_cs 1.0.0`。`subscription_search 1.2.0` 围绕订阅主题拆分核心主体与聚焦子查询，抓取前对搜索结果做质量排序，从本轮全部入库文档中筛出新鲜、相关且未推送的增量证据；无新鲜相关候选时再尝试中国新闻网/钛媒体固定站点兜底，并输出检索诊断计数。`subscription_manage 1.3.0` 明确固定时刻使用 Cron，并在智能体创建/修改订阅前对“每天早上 9 点”等中文时刻做确定性纠偏。`product_cs 1.0.0` 为通用商品客户服务 Skill：动态识别型号/商品链接，按需检索公开商品页、说明书与使用问答并返回可核验证据；信息或证据不足时明确拒答，不依赖全量商品入库，也不调用京东私有接口。历史实验骨架 `cs_faq` 的适配器、manifest 与开发库记录已删除。
- Skill 已按主流 Agent Skills 的包结构组织在 `backend/app/skills/packages/<skill_id>/`：`SKILL.md`（YAML frontmatter 含 `name`、`description`，正文为使用说明）作为入口文档，同目录 `manifest.json` 保留本系统可执行契约（入口函数、输入输出 Schema、权限、超时），`scripts/adapter.py` 是该 Skill 专属的 Python 适配器；Registry 启动时校验目录名、`SKILL.md` frontmatter 与 manifest 一致、入口位于本包 `scripts/`，并把 `SKILL.md` 正文作为 `instructions` 注入 Agent 工具说明。
- 权限默认按角色授予：`USER` 拥有 `news:search`、`product:search`、`subscription:manage`、`notification:push`；`SERVICE`（MCP 调用）仅有 `news:search`；`ADMIN` 放行全部权限。`2026-12-23` 起 USER/SERVICE 权限可由管理员通过 `/api/v1/skills/roles/{role}/permissions` 动态覆盖（`skill_role_policies` 表），无需改代码；`subscription_manage` 与 `notification_push` 均为 `data_scope=self`、`confirm` 确认门、只操作本人订阅与投递记录，入参不接收 Webhook/密钥；`subscriptions.request_key` 保证创建幂等，测试消息 60 秒冷却且复用 `claim_delivery` CAS。`product_cs` 为 `data_scope=public`、`product:search`，因此默认不通过 MCP 暴露。
- **动态接入（2026-12-23，2026-12-24 补自动路由）**：管理员可在前端 `/skills` 页上传 ZIP 在线安装/升级动态 Skill，校验通过后源码级热加载适配器（无需重启），支持递增版本升级、启停与卸载（内置包禁止覆盖/卸载，历史调用审计保留）；上传包须含 `SKILL.md + manifest.json + scripts/adapter.py` 且三者一致。ZIP 校验路径穿越、加密文件、文件类型、2MB 压缩包/10MB 解压总量/100 文件限制。Agent 的 `SKILL` 意图支持两条路径：用户明确点名动态 Skill 的 `skill_id` 或名称时直接进入工具循环；未点名且存在已授权动态 Skill 时，先由一次轻量 LLM 路由在候选中自动选择 0～3 个 Skill，未命中/非法/失败则回退 `business_news` 工作流；路由调用计入 Token 用量并写入 `state.route`。
- REST 路径为 `/api/v1/skills`，管理操作需要 ADMIN；MCP 通过 `skill_list`、`skill_invoke` 动态发现和调用已启用 Skill，其中 `skill_list` 只返回非 `self` 且 `SERVICE` 有权限的 Skill，因此默认不暴露订阅管理与消息推送；为 SERVICE 授予新权限后动态生效。
- 当前已接入 P2 Agent 多步工具循环（`POST /api/v1/agent/run`、`GET /api/v1/agent-runs*`、`agent_runs` 表）；规则意图路由将资讯委托 `business_news`、订阅/推送进入最多 6 轮工具循环，写操作强制首次 `confirm=false` 预览，用户确认后重放；商品使用/故障问法（含型号或商品链接）路由到 `product_cs` 并只暴露该 Skill，信息或证据不足时由确定性文案拒答，证据映射为参考资料；前端聊天页新增默认关闭的“智能体模式”开关，关闭时仍走原 SSE。新核心规划为 `news_search`、`competitor_search`、`channel_search`，分析报告由竞品/渠道工作流完成；传统 FAQ、订单、工单不再作为本期必做内容。

### 会话归档与恢复（2026-12-24）

- 会话列表支持 `status=ACTIVE|ARCHIVED` 精确筛选与 `POST /api/v1/sessions/{id}/restore` 恢复归档会话（幂等、仅本人、越权 404、`updated_at` 不变）；归档会话可只读查看历史消息但不能继续对话。
- 聊天页侧栏提供“最近会话 / 已归档”双 Tab：已归档会话可点击查看历史消息（只读，底部显示“已恢复才能继续提问”提示与恢复按钮），也可在列表中直接点“恢复”；恢复后回到最近会话列表并恢复输入区。前端归档列表当前最多加载前 100 条，未做分页加载更多。

### 模型差异化计价与模型配置管理（2026-12-25）

- 新增 `model_configs` 表，按 `(provider, model_name)` 配置输入/输出 Token 倍率（0～1000，4 位小数）、显示名、启停与备注；`ollama` 与 `external` 可分别设置，未配置或已停用回退默认 1:1。
- ADMIN 在 `/account` 页面底部“模型计费配置”面板或通过 `GET/POST /api/v1/admin/models`、`PUT/DELETE /api/v1/admin/models/{model_id}` 管理配置；顶部展示当前生效模型与倍率来源。API Key 仍只保存在后端 `.env`，不入库、不回显。
- 聊天 SSE、工作流 LLM 节点、Agent 工具循环及自动路由统一按当前模型倍率预扣与结算：预扣 `ceil(llm_num_ctx×输入倍率 + llm_max_tokens×输出倍率)`，结算 `ceil(prompt_tokens×输入倍率 + completion_tokens×输出倍率)`；SETTLE 流水备注记录计价明细，`TokenHold.actual_tokens` 记录折算后实际额度消耗；失败/取消仍整笔回滚。
- 模型提供方与模型名仍由 `LLM_PROVIDER`、`EXTERNAL_LLM_*`、`OLLAMA_MODEL` 决定，配置表只控制计价与启停，不自动切换默认模型。

### 管理员工作流管理页（2026-12-25）

- 新增 ADMIN 接口 `GET /api/v1/admin/workflows`、`GET /api/v1/admin/workflows/{id}`、`POST /api/v1/admin/workflows/{id}/enable|disable`、`POST /api/v1/admin/workflows/{id}/versions/{version}/activate`、`GET /api/v1/admin/workflows/{id}/runs`：查看全部工作流（含停用）、当前定义与节点、版本历史、全局运行记录（状态过滤/分页），并支持启停与版本回滚。
- 新增前端 `/workflows`“工作流管理”页（仅 ADMIN 管理员入口可见），包含工作流概览、定义列表、节点编排、版本历史、执行记录筛选分页与完整运行状态弹窗；聊天/订阅/账户/Skill 页侧栏同步增加入口。
- 版本回滚在重启同步时保留管理员选择的当前版本（已登记过的磁盘版本不会强行切回）；首次发现的新版本定义仍自动成为当前版本。未实现工作流定义在线编辑/发布表单。

### 商业资讯工作流（2026-12-19）

- `business_news` 当前版本为 `1.1.0`，并使用 `workflows`、`workflow_versions`、`workflow_runs` 持久化定义、版本和运行记录，支持条件分支、节点重试、人工等待状态、失败记录和运行历史查询。
- 节点为 `start → memory → retrieve → has_evidence → answer → end`。`memory` 读取当前用户会话最近 6 条非空问答，通过明确指代和词面相关性识别追问；相关追问携带历史并拼接检索背景，无关新问题不使用旧历史。`retrieve` 调用 `news_search(limit=3, ingest=true)`，完成百度/360 搜索、正文抓取、去重入库与回查；无证据时进入 `no_evidence`，不调用模型。
- 登录后调用 `POST /api/v1/workflows/business_news/run`，请求体为 `{"message":"这家公司最近有哪些融资动态？","conversation_id":12}`；返回 `run_id`、记忆与节点状态、回答、实际引用、用量和错误信息，可通过 `/api/v1/workflow-runs/{run_id}` 回查。
- 这是独立非流式接口，不改动原 `/chat/stream`。传入本人有效 `conversation_id` 时，成功运行会写入本轮 user/assistant 消息；不传时保持无状态，不自动创建会话。用户已于 2026-12-19 确认真实搜索与 Ollama 在线端到端验收通过。详见 [docs/handoff.md](docs/handoff.md)。

### 商业订阅与飞书投递（后端 MVP，2026-12-19）

- 已实现订阅创建/修改/停用、interval/cron 时区调度、立即执行、运行记录、失败投递重试、15 秒数据库轮询和飞书自定义机器人投递；投递配置用 Fernet 加密保存并只返回掩码。
- 当前仅支持 `topic_type=NEWS`、`delivery_channel=feishu`，调度器只允许单后端实例运行；用户已口头确认完成真实飞书/调度验收，但脱敏运行证据（尤其 `SCHEDULED` 运行与重启恢复）仍需按 `docs/handoff.md` 第 16.2.2 节归档；前端订阅页已实现，可从侧栏“订阅推送”进入，完成创建/编辑/启停/立即执行和记录查看。`subscription_manage` / `notification_push` Skill 已于 2026-12-20 实现（REST 调用、确认门与权限边界见 `docs/api.md` 第 2.5 节），并经 P2 Agent 智能体模式接入对话（`/api/v1/agent/run`，第 2.8 节）。接口与字段见 [docs/api.md](docs/api.md) 第 2.7 节，验收步骤和已知风险见 [docs/handoff.md](docs/handoff.md) 第 14、15、19、20 节。

前端已实现登录/注册、对话工作台、订阅推送、账户与额度、Skill 管理与工作流管理页面（管理入口仅管理员可见）。登录后可点击侧栏“订阅推送”创建/编辑/启停订阅、立即执行、查看运行与投递记录，并重试失败投递；管理员可在“Skill 管理”和“工作流管理”页维护动态 Skill 与工作流启停/版本。后端保持运行时，另开一个终端：

```powershell
cd frontend
npm install
npm run dev
```

浏览器打开 `http://localhost:5173/`。演示账号为 `demo / demo-password`（首次登录会自动注册），也可以直接注册新账号。前端详细说明见 [frontend/README.md](frontend/README.md)。

> MySQL/Redis 在额度、限流等阶段再配置。没有 Docker 时可以使用 Windows 原生方案（MySQL 8 安装包、Memurai 等 Redis 兼容服务）；有 Docker 时再执行 `docker compose up -d mysql redis`。
>
> 16GB 内存下，建议在 Docker Desktop 设置中限制内存（例如 4GB），并避免同时运行多个重型应用。Ollama 用原生方式运行，不放进 Docker。

## 下一步

1. 12 月关卡进展：数据源已改为通用搜索按需入库，知识库可检索（2026-12-20：清理种子后为 35 篇 / 85 切片，随真实对话检索与测试运行已自然增长至 49 篇 / 137 切片，以实际查询为准；固定来源种子文档已移除）；论文目录初稿与 48 条参考文献工作稿已完成并逐条核验（见 `docs/thesis-outline.md`、`docs/references.md`、`docs/reference-verification.md`）；评测集尚未建立。
2. 第一版 RAG 垂直切片已在 SQLite + 本地 Chroma + Ollama 上跑通，JWT、会话接口和最小登录聊天页已完成；已增加“本地知识库未命中 → 百度/360 通用搜索 → 固定站点（中国新闻网/钛媒体）降级查找并入库”的兜底；后续补端到端异常处理、评测集与更完整的会话管理。
3. 后端 225 项测试通过（含模型计价专项 4 项、LLM 网关 7 项、API 限流 3 项、动态 Skill 自动路由 2 项、动态 Skill 5 项、Token 账本专项 9 项、Agent Runtime 专项 19 项、调度解析器专项 16 项、Skill 包规范测试 2 项、P1 订阅/推送 Skill 13 项、订阅专项 13 项、订阅检索质量专项 6 项、工作流专项 12 项、管理员工作流专项 4 项、固定站点降级、知识库种子移除与并发/幂等用例），`compileall` 与前端 `npm run build` 通过；**动态 Skill 接入（2026-12-23）** 已实现管理员 ZIP 上传校验/热安装/升级/卸载、`skill_role_policies` 动态 USER/SERVICE 权限、MCP/Agent 工具清单联动、`SKILL` 显式点名路由与前端 `/skills` 管理页；**2026-12-24 新增 Agent 动态 Skill 自动路由**（未点名时由轻量 LLM 路由在已授权动态 Skill 中自动选择，失败/非法回退 `business_news`，路由调用计入 Token 用量）；**2026-12-24 新增外部 OpenAI 兼容 LLM 网关**（`LLM_PROVIDER=auto/ollama/external`，非流式与 SSE 流式、usage 估算、沿用 Token 账本）与 **API 级进程内滑动窗口限流**（聊天/工作流/Agent/立即执行订阅共用 `llm` 桶，超限 429/42901 + `Retry-After`）；**2026-12-25 新增模型差异化计价与模型配置管理**（`model_configs`、ADMIN `/admin/models` CRUD、账户页“模型计费配置”面板，聊天/工作流/Agent 按模型输入/输出倍率预扣与结算，未配置回退 1:1）；Skill Registry（`packages/<skill_id>/SKILL.md + manifest.json + scripts/adapter.py`）、`subscription_manage 1.3.0`（新增确认门保护的 `delete` 动作，并在智能体中把“每天早上 9 点”纠偏为 `cron 0 9 * * *`）、`notification_push 1.1.0`、商业资讯工作流 `1.1.0`、订阅摘要推送后端 MVP、订阅前端页（支持停用与彻底删除，修正“每周一”Cron 星期映射）、P2 智能体模式（规则路由、最多 6 轮工具循环、写操作确认门、`agent_runs`、可选 `null` 清理、写失败防假成功、SKILL.md 裸 action 示例兼容与调度时间纠偏）与 **Token 账本/额度控制**（`token_accounts`/`token_ledger`/`token_holds`，预扣/结算/回滚/模拟充值/对账，聊天 SSE、工作流 LLM 节点、Agent 工具循环已接入，余额不足 429/42902，前端新增 `/account`“账户与额度”页与 ADMIN 充值/流水/对账/模型计费配置面板）均已完成离线验证；`cs_faq` 已删除。订阅已加入 `active_key` 运行占坑、`claim_delivery` 投递 CAS 与 `request_key` 创建幂等。**2026-12-24 新增归档会话查看/恢复**（`status=ARCHIVED` 筛选、`POST /sessions/{id}/restore`、聊天页“已归档”Tab 只读查看与一键恢复）；**2026-12-25 新增订阅检索与摘要质量优化**（`subscription_search 1.2.0` / `subscription_digest 1.2.0`：核心主体+聚焦子查询、搜索结果质量排序、本轮全部入库文档全切片筛选、时效/主体相关性门槛、URL 日期兜底与“首次发现”无日期候选、无新鲜相关候选时固定站点兜底、诊断计数、摘要无可引用实质新增时 `NO_CHANGE` 不推送）；**2026-12-25 新增管理员工作流管理页**（ADMIN `/api/v1/admin/workflows*` 接口、`/workflows` 页面、启停、版本回滚与全局执行记录筛选分页）；下一阶段：本机重启后端后做真实 Ollama/真实外部模型及倍率计费联调、动态 Skill 自动路由、真实浏览器归档查看/恢复、工作流管理页与模型配置面板、`/account` 与 `/skills` 端到端复测，并补归档真实飞书/SCHEDULED 调度/重启恢复脱敏证据 → 归档列表分页搜索、Redis Lua 预扣/多实例共享限流、MySQL 迁移验证 → 评测集（P3，功能收尾后）。竞品/渠道分析当前仅保留设计，按指导老师最新口径不再作为当前必要交付；不得把 Redis/MySQL 或设计写成已实现成果。
