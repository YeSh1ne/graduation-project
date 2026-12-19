# 项目交接文档

> 项目：商业资讯与客户服务的 Agent 系统  
> 更新日期：2026-12-19  
> 本次主题：商业资讯工作流相关性追问、短期记忆与消息持久化
> 适用环境：Windows 原生后端与前端；开发阶段 SQLite + 嵌入式 Chroma + Ollama

## 1. 交接摘要

当前已完成数据与 RAG 的最小闭环、通用搜索兜底、JWT 认证、会话与消息、流式聊天页、最小 MCP 服务、Skill Registry 第一版、`news_search`、历史实验骨架 `cs_faq`，以及独立非流式的 `business_news 1.1.0` 商业资讯工作流。该工作流固定搜索并抓取入库，回查到证据后生成带引用回答；无证据时明确结束，不调用模型。新增 `memory` 节点后可读取最近 6 条会话消息，只让相关追问携带历史并拼接检索背景，无关新问题不受旧对话影响；成功运行会把本轮问答写回既有会话。2026-12-31 关卡中的“数据可检索、至少 30 篇文献、论文目录”已有对应成果：200 篇真实种子资讯、1803 个切片、48 条已核验参考文献和论文目录工作稿。

搜索层只保留 `crawl + baidu,so360`：百度优先，百度失败、无结果或链接无法解析时继续尝试 360，不需要搜索 API Key。商业资讯工作流通过独立 REST 接口运行，不替换已验收的原 SSE 聊天链路；原 SSE 已有最近 6 条基础模型历史，但检索仍只用当前问题，且尚未自动路由到 Registry/Workflow，其 `run_id` 仍为 `null`。

根据指导老师最新说明，“客户服务”重新明确为面向企业的商业信息、竞品/渠道分析与订阅推送，不是传统售后客服。本期不再建设 FAQ、订单、工单；新增竞品、渠道、订阅和第三方推送设计已完成，但代码尚未实现，详见第 11 节。本次代码与验证范围见第 12 节。

本次实际验证结果：

- 后端：107 项 pytest 测试全部通过，其中商业资讯工作流专项 12 项；
- 后端：`compileall` 语法检查通过；
- 前端：`npm run build` 生产构建通过；
- 工作流测试使用离线搜索与模型替身，覆盖成功、无证据、失败持久化、配置重试、定义校验、运行记录隔离、REST 接口、相关追问、无关话题切换、历史窗口、消息持久化和会话边界；尚未执行真实百度/360 + 正文抓取入库 + Ollama 的在线端到端验收；
- 真实百度搜索的历史结果与最近复测限制见第 3.3 节；
- 前端没有独立单元测试脚本，本次未执行浏览器端端到端测试；
- 未启动或遗留后端、前端开发服务器。

## 2. 当前功能进度

以下状态依据代码、项目文档和本次测试整理；“已完成”表示已有最小实现，不等于全部达到最终验收标准。

| 模块 | 当前状态 | 交接说明 |
|---|---|---|
| 种子数据 | 已完成首批 | 中国新闻网 100 篇、钛媒体 100 篇；200 个唯一 URL；原始快照保留在 `data/raw` |
| 数据处理与 RAG | 最小闭环已完成 | 清洗、内容哈希去重、400 字切片、80 字重叠、BGE-M3、Chroma；1803 个 chunks |
| 检索与引用 | 已完成第一版 | 相似度阈值、候选池、同文档/同链接去重；只展示回答正文实际引用的来源 |
| 检索决策 | 已完成第一版 | 非商品问题强命中才直接回答；商品问题强制重新检索；平台空结果回退通用搜索 |
| 通用搜索 | 已缩减为纯爬虫 | 只保留百度/360 搜索引擎爬虫，百度优先、360 兜底；无搜索 API 或元搜索提供方 |
| 网页抓取 | 已完成第一版 | 普通 HTTP、公开地址检查、robots、正文抽取、原始快照；可回退无头浏览器与达标搜索摘要 |
| 电商平台适配 | 已完成公开搜索版 | 京东、淘宝/天猫、拼多多选择与商品 URL 过滤；不等于官方实时商品数据接口 |
| 认证与会话 | 已完成第一版 | JWT 注册、登录、me；会话列表、新建、详情、重命名、归档、消息分页；按用户隔离 |
| 对话 | 最小链路已完成 | `/api/v1/chat/stream` 流式输出，最近 6 条基础历史进入模型，检索与工具摘要写入消息 `tool_calls` |
| MCP | 最小版本已完成 | 同进程 `/mcp`；API Key、限流、审计；新增 `skill_list`、`skill_invoke` 动态 Skill 入口 |
| 前端 | 登录与聊天页已完成 | Vue 3 + Vite；生产构建通过 |
| 论文准备 | 目录与文献工作稿已完成 | 48 条参考文献已逐条核验；正文与实验结果仍需继续完成 |
| Skill Registry | 第一版已完成 | manifest、版本/回滚、权限、启停、Schema、超时、审计；REST/MCP 已接入，审计可关联工作流 `run_id` |
| 核心商业 Skill | 已实现 1 个，另有 1 个历史骨架 | 核心为 `news_search`；`cs_faq` 仅是历史实验；`competitor_search`、`channel_search` 尚未实现 |
| Agent 多步工具循环 | 尚未实现 | 当前有查询路由与工具调用摘要，不是完整 Agent Runtime；原 SSE 聊天的 `run_id` 仍为 `null` |
| 工作流引擎 | 第一版已完成并增加记忆节点 | 定义/版本、持久化、条件分支、重试、失败与人工等待状态、运行记录、`memory`；人工恢复和取消接口待做 |
| 商业资讯工作流 | `1.1.0` 已完成离线验证 | `business_news` 固定 `ingest=true`，搜索、入库、回查、证据分支、引用回答、相关性追问和成功消息落库；在线验收未做 |
| 竞品/渠道工作流 | 设计已完成，代码未实现 | 下一条为 `competitor_analysis`，再扩展 `channel_analysis`；最终至少 2 条的要求尚未达成 |
| 商业订阅与定时调度 | 设计已完成，代码未实现 | 订阅 CRUD、cron/间隔、时区、手动执行、持久化恢复、增量游标和幂等均为目标 |
| 第三方消息推送 | 设计已完成，代码未实现 | 飞书/钉钉/企业微信至少接通一种；统一适配器、投递记录与失败重试均为目标 |
| 传统售后客服 | 移出本期核心范围 | `cs_faq` 骨架暂保留；FAQ、订单、工单和转人工不再作为本期必做内容 |
| 混合检索 | 尚未实现 | BM25、向量、RRF 对比是实验必做；重排可降级 |
| 额度与 Redis | 尚未实现 | Token 余额、流水、预扣/结算/回滚、并发一致性与 429 限流待做 |
| 管理后台 | 尚未实现 | Skill、工作流、账本管理页待做 |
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

当前目录不是 Git 仓库，没有可提供的 commit 或 `git diff`；交接时建议先初始化或接入版本管理，再提交上述变更。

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

本次结果：后端 107 项通过，语法检查通过，前端构建通过；商业资讯工作流专项 12 项通过。前端 `package.json` 当前只有 `dev`、`build`、`preview`，没有单元测试命令。工作流测试可用 `.\.venv\Scripts\python.exe -m pytest -q tests/test_business_workflow.py` 单独运行；这些测试不访问真实搜索引擎或 Ollama。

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
11. 当前相关性是明确指代、纯省略与词面 Dice 阈值组成的轻量规则，不是语义模型；复杂跨轮指代仍可能误判，应通过后续评测集验证。12 项工作流专项测试均为离线替身测试，真实百度/360、正文抓取入库与 Ollama 的端到端在线验收尚未执行。
12. `cs_faq` 目前只有历史检索骨架。根据指导老师最新口径，传统 FAQ、订单、工单不再属于本期核心范围，不能把旧的“客服暂缓”记录继续当作当前需求。
13. 当前超时控制针对只读搜索/检索 Skill；线程超时后无法强制终止。后续订阅修改和第三方推送等写操作必须增加幂等键和状态回查，不能在超时后直接重复写入或重复推送。
14. 竞品、渠道、订阅、调度和第三方通知目前只有设计文档，没有实现代码、数据库表或真实平台验收；第三方 Webhook 是消息投递接口，不是搜索 API。
15. 定时调度首期仅允许单后端实例运行；必须通过订阅运行唯一键、执行租约和投递幂等避免重启、补跑或网络重试造成重复报告。

## 7. 建议的接手顺序

1. 先对 `business_news` 做一次真实百度/360 + 正文抓取入库 + 回查 + Ollama 的在线验收，保存 `run_id`、节点状态、引用和错误记录；搜索引擎访问异常时冷却后低频复测，不绕过验证；
2. 实现 `competitor_search` 和 `competitor_analysis`，形成至少两个核心商业 Skill、两条工作流；再扩展 `channel_search` 与 `channel_analysis`，达到至少三个核心 Skill；
3. 实现订阅 CRUD、单实例持久化调度、手动立即执行、运行记录和增量去重；先通过手动执行验收，再验证定时触发和进程重启恢复；
4. 选择飞书、钉钉或企业微信中的一个平台接通机器人 Webhook，完成测试消息和一次真实分析报告推送；验证投递失败只重试投递、不重复分析或重复发送；
5. 将聊天接入 Agent 多步工具循环，复用 Skill Registry 和 Workflow Engine，并完成 MCP 外部客户端验收；
6. 建立商业资讯、竞品、渠道、订阅任务评测集，再完成混合检索、RAG、Agent/工作流、调度投递和账本一致性实验；按 2027-02-28 功能冻结约束控制范围。360 既有验收不受本次文档调整影响。

## 8. 交接验收清单

- [ ] 新机器按文档启动后端，`/health` 返回正常；
- [ ] Ollama 模型和 BGE-M3 本地缓存可用；
- [ ] 后端 107 项测试通过，语法检查与前端构建通过；
- [ ] 登录、新建会话、流式问答和来源展示可用；
- [ ] USER 可查看并调用 `news_search` 和历史骨架 `cs_faq`，ADMIN 可注册、启停、回滚版本并查看调用审计；
- [ ] `competitor_search` 与竞品分析工作流能按实体和维度生成带引用报告；
- [ ] 创建订阅后可立即执行，进程重启后调度配置仍在，到点运行不重复；
- [ ] 至少一种第三方平台收到真实分析报告，推送失败只重试投递且不泄露 Webhook/密钥；
- [ ] 停用 Skill 后重启后端仍保持停用，重新启用后恢复；
- [ ] MCP 工具列表、鉴权、知识库检索、Web 搜索、`skill_list` 和 `skill_invoke` 可用；
- [ ] `GET /api/v1/workflows` 可见 `business_news`，详情版本为 `1.1.0`；
- [ ] 同一会话中，“这家公司……”和“宁德时代呢”能携带历史并使用拼接检索词；切换到“请介绍一下百度”时只检索新问题且模型不接收旧历史；
- [ ] 成功工作流运行后，既有会话增加本轮 user/assistant 消息并关联 `run_id`；失败、人工等待、归档或越权会话不产生异常写入；
- [ ] 无搜索 API Key 时，百度爬虫返回原网页结果；百度失败后 360 能继续返回结果；
- [ ] 完成一次 `business_news` 真实搜索、正文抓取入库、回查和 Ollama 引用回答，保存 `run_id` 与验证记录；
- [ ] 无证据运行不调用模型，返回明确说明；失败运行保留节点错误，运行记录不能跨普通用户读取；
- [ ] 只配置 `crawl + so360` 时原有 SSE 链路仍可用；
- [ ] 所有真实密钥仅保留在接收人的安全环境，不进入交接文档或版本库。


## 9. Skill Registry 阶段交接（历史记录；新业务口径见第 11 节）

### 9.1 本阶段完成内容

- 数据表：新增 `skills`、`skill_versions`、`tool_calls`，开发环境启动时由 `init_db()` 幂等创建；保留当前版本指针与完整历史 manifest。
- 注册执行器：`backend/app/skills/registry.py` 提供注册、列表、详情、启停、版本切换、Schema 校验、权限、超时、执行与审计。
- 内置 Skill：`news_search` 复用纯百度/360 搜索和可选抓取入库；`cs_faq` 只检索客服/FAQ 分类文档，不使用商业资讯冒充 FAQ。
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
POST /api/v1/skills/cs_faq/invoke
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
2. 在 `backend/app/skills/manifests/` 增加同能力 JSON，填写版本、入口、输入输出 Schema、权限、数据范围、超时和示例。
3. 为适配器、Registry 分支和 REST/MCP 路径增加离线测试；写操作另测幂等、越权和超时后的状态回查。
4. 重启后端完成健康检查，通过 `/api/v1/skills` 或 MCP `skill_list` 确认新 Skill 已登记。
5. 新版本必须递增 `major.minor.patch`；同版本内容不同会返回 409，回滚使用 `activate`，不要直接改历史记录。

### 9.4 本阶段边界

- 该历史阶段只有 `news_search` 与 `cs_faq` 两个 Skill；按最新业务口径，核心只保留 `news_search`，新增竞品/渠道 Skill 见第 11 节。
- FAQ 专用语料和 mock 订单不再属于本期核心数据；`cs_faq` 暂留作历史骨架，不作为核心验收依据。
- 聊天仍走原 RAG 编排，没有完整 Agent 多步工具循环；该 Skill 阶段尚未实现工作流，后续商业资讯工作流见第 10 节。
- 默认 USER/SERVICE 仅授予 `news:search`、`cs:faq:read`，其它权限需要管理员或后续更细粒度授权模型。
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

因此，传统 `cs_faq`、`order_query`、`ticket_create` 不再是核心路线。已有 `cs_faq` 只是历史代码骨架，本期不再补 FAQ、订单或工单数据。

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
