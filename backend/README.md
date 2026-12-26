# 后端（FastAPI + Uvicorn）

> 业务设计调整（2026-12-19）：按指导老师说明，“客户服务”改为商业信息、竞品/渠道分析与订阅推送。当前订阅摘要推送后端 MVP 已实现：`subscription_search`、`subscription_digest`、订阅 CRUD、持久化调度、飞书机器人 Webhook、运行与投递记录及失败重试；真实飞书在线验收尚未完成，前端订阅页已实现（`/subscriptions`），竞品/渠道分析暂缓。

当前状态（2026-12-20）：已打通通用搜索兜底与 RAG 链路——每轮按问题类型与知识库置信度判断是否重新检索，需要时先使用百度、360 搜索引擎爬虫（百度优先、360 兜底），抓取公开网页（普通抓取失败时可按配置用无头浏览器渲染，再失败用搜索摘要兜底）、清洗并入库，再限定新文档回查；**如果百度、360（含平台检索与通用搜索回退）都没有可用结果，非商品问题再降级到固定来源站点中国新闻网、钛媒体的公开列表 / RSS / 栏目页，按查询关键词查找相关文章并入库回查（来源标注“中国新闻网（站内检索）”/“钛媒体（站内检索）”）；两个固定站点也无匹配结果时才回答“检索暂时失败”**；同时提供同进程 MCP Streamable HTTP 服务。搜索层不调用搜索 API 或元搜索服务。**知识库只保留搜索入库的真实商业资讯，固定来源种子批次（中国新闻网/钛媒体）已于 2026-12-20 从知识库移除；当前开发库为 35 篇搜索入库文档、85 个切片，原始种子快照仅作历史存档。** 已接入 JWT 注册/登录/me、会话与消息接口、最小登录聊天页；运行使用 SQLite（开发）+ 嵌入式 Chroma + Ollama，不依赖 MySQL/Redis/Docker。业务接口按 [../docs/api.md](../docs/api.md) 逐步实现。

> 技术栈：FastAPI + Uvicorn，Windows 原生可运行，不需要 Linux/WSL2。

## 目录结构

```text
backend/
  app/
    main.py              FastAPI 入口与中间件
    core/                配置、安全、依赖
    api/                 路由层（auth / chat / sessions / skills / workflows / subscriptions / account / admin）
    services/            跨领域业务服务（账号、会话、额度、账本、订阅、调度、通知、加密）
    db/                  SQLAlchemy 模型、会话与数据库迁移
    rag/                 采集、清洗、切片、向量化、检索、重排、搜索编排
    search/              平台选择、百度/360 搜索引擎爬虫、引擎合并去重、公开网页抓取与正文提取
    agent/               Agent Runtime（意图路由、工具循环）、查询分类
    skills/              Skill Registry、packages/<skill_id>/（SKILL.md + manifest.json）、业务适配器与执行审计
    workflows/           工作流引擎与流程定义
    mcp_server/          MCP Server 与 MCP Client
    eval/                评测脚本、数据集与结果
  tests/                 pytest 测试
```

## 本地启动

需要 Python 3.11+（当前已在 Python 3.13.9 下验证）。Windows PowerShell：

当前健康检查、JWT 会话和 RAG 核心不依赖 MySQL/Redis，无需先启动数据库或 Docker：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env

# 之后每次启动后端都必须用项目虚拟环境的解释器
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

> 不要直接运行全局的 `uvicorn app.main:app`。如果 `uvicorn` 来自 Anaconda 或其他全局 Python，`/health` 和登录可能正常，但聊天检索会因缺少 `chromadb` 等依赖返回 `50000`（后端日志中的实际异常是 `ModuleNotFoundError`）。如果已经用错解释器启动，请停止该进程，再用上面的 `.venv` 命令重启。

访问 `http://127.0.0.1:8000/health`，应返回：

```json
{"status": "ok", "env": "dev"}
```

Swagger 文档：`http://127.0.0.1:8000/docs`。

## 第一版 RAG 链路

当前 `.env` 默认使用 SQLite（`sqlite:///./data/agent.db`），无需 MySQL/Redis。Embedding 默认使用已经缓存在本机的 `BAAI/bge-m3`（CPU，首次加载约数秒）。如果换机器或缓存缺失，请先准备模型文件，或把 `EMBEDDING_MODEL` 改成可访问的模型路径。

1. 启动 Ollama 并确认模型存在：

```powershell
ollama list
ollama pull qwen3.5:9b
```

2. 准备知识库（当前开发库已有 35 篇搜索入库文档 / 85 个切片；新机器或空库可跳过预置，直接提问触发按需搜索入库）。知识库不再预置中国新闻网/钛媒体种子批次，`app.rag.collectors` 仅作为历史采集器与站点适配器保留，不参与当前知识库。需要清理旧库中残留的固定来源种子文档时执行：

```powershell
.\.venv\Scripts\python.exe -m app.rag.collectors --remove-seed
```

`--remove-seed` 只删除 `source` 为中国新闻网/钛媒体的文档、切片与 Chroma 向量，保留搜索入库文档与账号/会话/消息；运行前先停止后端，避免多个进程同时写 Chroma。`--replace` 会清空整个知识库（documents、chunks 与向量，不删除账号、会话和消息），只在确需重建时使用；历史种子采集命令 `python -m app.rag.collectors --limit-per-source 100 --replace` 仅用于论文复现旧种子批次，不得再对当前知识库执行。`app/eval/datasets/sample_docs.jsonl` 是用于离线测试的虚构示例集，不要与真实知识库混用。

3. 启动后端：

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

4. 另开一个 PowerShell 窗口测试流式对话，推荐直接用仓库里的测试脚本（内部用 httpx 发送标准 JSON，避免 PowerShell 对 JSON 双引号的转义问题）：

```powershell
.\.venv\Scripts\python.exe scripts\chat_stream_demo.py
.\.venv\Scripts\python.exe scripts\chat_stream_demo.py --question "最近人工智能行业有哪些重要融资事件？" --scene BUSINESS_INFO
```

脚本默认使用 `demo / demo-password`：先调用登录接口，账号不存在时自动注册，再携带 JWT 请求流式对话。已有账号时可用 `--username`、`--password` 指定，已有未过期 Token 时可用 `--token <JWT>` 跳过登录。也可以先在 Swagger 的 `/auth/register` 注册、`/auth/login` 登录，然后点右上角 **Authorize** 填入 Token。

如果一定要用 `curl.exe`，先把 JSON 写入文件再发送，避免 Windows PowerShell 5.1 把参数里的双引号拆掉：

```powershell
$loginBody = '{"username":"demo","password":"demo-password"}'
$token = (Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/auth/login" -ContentType "application/json" -Body $loginBody).data.access_token
'{"scene":"BUSINESS_INFO","message":"最近人工智能行业有哪些重要融资事件？"}' |
  Set-Content -Encoding utf8 .\request.json
curl.exe -N -X POST "http://127.0.0.1:8000/api/v1/chat/stream" `
  -H "Authorization: Bearer $token" `
  -H "Content-Type: application/json" `
  --data-binary "@request.json"
```

如果还没有 `demo` 账号，先向 `POST /api/v1/auth/register` 提交 `{"username":"demo","password":"demo-password"}`。

如果看到 `json_invalid`、`Expecting property name enclosed in double quotes` 或 `loc: ["body", ...]`，表示**请求体本身不是合法 JSON**，不是后端接口异常。常见原因是使用了单引号、中文引号、末尾多逗号，或者 PowerShell 把 JSON 参数中的双引号拆掉了。Swagger 中可以直接使用下面的最小合法请求体：

```json
{"scene":"BUSINESS_INFO","message":"最近人工智能行业有哪些重要融资事件？"}
```

浏览器端打开 `http://127.0.0.1:8000/docs` 也可以调用 `/api/v1/chat/stream`，但需要先登录并点击 **Authorize** 填入 Bearer Token；Swagger 的流式页面不一定适合观察逐事件输出，调试时优先使用上面的脚本。

当前已接入 JWT、会话与消息接口，密码使用 bcrypt 哈希；检索/搜索/MCP 工具链路已启用并把工具调用摘要保存在消息 `tool_calls` 字段。Skill Registry 第一版已完成，当前内置 `news_search 1.1.0`、`subscription_search 1.2.0`、`subscription_manage 1.3.0`、`notification_push 1.1.0`、`product_cs 1.0.0`（历史 `cs_faq` 已删除）；`product_cs 1.0.0` 为通用商品客户服务：从用户问题提取品牌/型号/商品链接，按需公开检索商品页、说明书与使用问答，信息或证据不足时拒答（`NEED_MORE_INFO`/`INSUFFICIENT_EVIDENCE`），不写长期知识库、不调用京东私有接口；`subscription_search 1.2.0` 与 `subscription_digest 1.2.0` 已加入订阅检索与摘要质量优化（聚焦子查询、搜索结果质量排序、本轮全部入库文档全切片筛选、主体相关性与时效门槛、URL 日期兜底、无新鲜相关候选时固定站点兜底、诊断计数与空摘要拦截）；商业资讯 `business_news` 工作流已实现独立的非流式运行接口和持久化运行记录；`/chat/stream` 尚未自动路由到 Registry/Workflow，其 `run_id` 仍为 `null`；P2 智能体多步工具循环已实现（`/api/v1/agent/run`、`agent_runs`、写操作确认门与前端“智能体模式”）；Token 账本、模型差异化计价与 API 级限流已实现（SQLite 事务版预扣/结算/回滚、管理员模拟充值、对账、`model_configs` 按 `provider+model_name` 配置输入/输出倍率、`/api/v1/account/*`、`/api/v1/admin/models`、前端 `/account` 页模型计费配置面板，聊天 SSE/工作流 LLM 节点/Agent 工具循环已按当前模型倍率接入，余额不足 429/42902，进程内 42901 限流）；Redis Lua 预扣与多实例共享限流尚未实现。当前知识库只由搜索入库资料构成（2026-12-20 清理种子后为 35 篇 / 85 个切片，随后因真实对话与测试运行自然增长，当前校验为 49 篇 / 137 切片，以实际查询为准）；示例集仅保留作离线测试 fixture，不代表当前知识库内容。`JWT_SECRET` 和 `MCP_API_KEY` 目前是开发占位值，部署前必须改成随机长密钥。

## 历史种子采集器（已不再作为知识库来源）

2026-12-20 起，知识库只保留通用搜索按需抓取并入库的资料；中国新闻网/钛媒体的固定来源种子批次已从知识库移除，本节仅保留历史采集记录与复现说明：

- 历史种子批次（2026-12-16）：来源为中国新闻网财经滚动页 100 篇、钛媒体 100 篇（RSS 19 篇 + 页面正文 81 篇），原始 JSONL `data/raw/real_news.jsonl` 与快照 `data/raw/news/chinanews`（100 个 `.shtml`）、`data/raw/news/tmtpost`（81 个 `.html` + 1 个 RSS `.xml`）作为历史存档保留，**不参与当前检索**。注意 12-18 一次每源 5 篇的采集曾覆盖该 JSONL（现存 10 行），因此当前开发库的种子文档仅剩过 5+5 篇，已随 2026-12-20 清理一并删除。
- 当前知识库（2026-12-20 校验）：SQLite `documents=35`、`chunks=85`；Chroma collection `business_knowledge` count=85，向量 ID 与切片 `vector_id` 一一对应；来源均为历次通用搜索入库（含标注“（搜索摘要）”的受限摘要）。Embedding 使用 `BAAI/bge-m3`（CPU），切片 400 字、重叠 80 字。此后当百度/360 与平台检索都没有可用结果时，运行期可继续通过固定站点降级（中国新闻网/钛媒体）按查询关键词入库，来源标注为“中国新闻网（站内检索）”/“钛媒体（站内检索）”；它们属于运行期降级入库文档，`--remove-seed` 不会删除（该命令只匹配历史种子的精确来源名“中国新闻网”“钛媒体”）。
- 清理命令（只删固定来源种子，保留搜索入库文档与用户数据）：

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.rag.collectors --remove-seed
```

采集器本身只抓取公开页面，遵守 robots 协议中的 Disallow 规则（如钛媒体的 `/sns/`、`/wp-content/`、`/search` 等），默认请求间隔 0.35 秒；历史命令 `python -m app.rag.collectors --limit-per-source 100 --replace` 仍可复现旧种子批次，但会清空当前知识库，论文复现请在独立数据库/Chroma 目录中进行。

采集器和入库 CLI 退出时会调用 `close_chroma_client()`，后端 lifespan 也会在关闭时调用它，避免 Chroma HNSW 索引只写了一半。如果异常强制结束进程后出现 `Error loading hnsw index`，先备份并移走 `data/chroma` 下对应的 segment 目录，再重新启动后端（Chroma 会尝试从 WAL 重建）；必要时重新执行采集/入库命令。

## 通用搜索兜底与 MCP（2026-12-17；抓取与平台适配更新 2026-12-18）

检索链路现在是 **每轮按问题类型与知识库置信度决策**：

1. 每轮先做查询分类。非商品问题对本地知识库做带阈值过滤和同来源去重的向量检索，最高相似度达到 `RAG_KB_STRONG_SCORE`（默认 0.66）才直接用知识库回答；低于阈值仍会重新搜索，不会因为上一轮有资料就沿用旧片段；
2. 商品/电商问题不直接用旧知识库片段作答，强制重新检索；具体商品、价格、对比类问题由平台适配层选择京东、淘宝/天猫、拼多多，在平台域名内做 `site:` 限定检索，过滤店铺、评价、百科和广告页，只保留商品详情页 URL；平台没有结果时回退通用搜索；
3. 商品发现/选购类问题（如“卖什么”“好卖”“哪个好用”）不做平台限定，直接走通用搜索；其他类别（商业资讯、公司研究、市场研究、客服、通用）也只使用百度/360 搜索引擎爬虫，不调用搜索 API 或元搜索服务；
4. 对搜索结果抓取公开网页、提取正文与发布时间、保存原始快照、写入 `documents`/`chunks` 和 Chroma，再限定这批新文档做一次回查；平台商品页抓取失败但搜索摘要达到阈值时，按“搜索摘要”入库并在来源中标明；全程把 `kb_search`、`query_router`、`ecommerce_search`、`web_search`、`fixed_site_search`、`web_fetch`、`kb_refresh` 等调用摘要写入消息的 `tool_calls`；
5. 平台检索只访问公开页面，不绕过登录、验证码或平台授权；拼多多在 360 公开索引中通常没有商品详情页结果，需要官方 API 或另行提供数据。

**固定站点降级（2026-12-20 修正）**：当百度、360（含平台检索及通用搜索回退）没有可用结果——搜索为空、全部引擎失败或抓取后没有可入库片段——且 `FIXED_SITE_FALLBACK_ENABLED=true` 时，非商品问题会到中国新闻网、钛媒体两个固定来源站点查找：复用既有站点适配器读取公开滚动新闻列表 / RSS / 首页与栏目页，用 jieba 抽取查询关键词（去掉疑问词、意图词与泛化词）按标题和正文匹配（默认每站最多入库 2 篇、每个关键词至少命中 60%），命中文章写入知识库后再限定这些新文档回查；`tool_calls` 记录 `fixed_site_search`（来源、关键词、候选数、命中数、状态）。只访问公开页面，不访问钛媒体 `/search` 等 robots 禁止路径，不绕过登录、验证码或频控；商品/价格问题不走固定站点降级（仍按“未取得可用结果”处理）。若两个固定站点也没有匹配结果，或搜索被禁用（`SEARCH_ENABLED=false`），记录工具状态并通过 Prompt 告知模型“检索暂时失败”，不要误报成“没有相关资料”。

普通 HTTP 抓取只得到 JS 壳或正文不足时，若 `SEARCH_BROWSER_ENABLED=true`，后端用 Playwright 启动本机 Edge/Chrome（默认 `msedge`、移动端上下文、无头模式）访问最终公开 URL；浏览器结果复用 `parse_html` 抽取，仍失败才按上文摘要兜底。浏览器调用仍检查公开地址、robots.txt，并识别、拒绝登录页/验证码页/频控页；成功、空结果、异常分别记录 `renderer=browser`、`browser_empty`、`browser_error`。

在 `backend/.env` 中配置：

```dotenv
RAG_KB_STRONG_SCORE=0.66
SEARCH_ENABLED=true
SEARCH_PROVIDER=crawl
SEARCH_ENGINES=baidu,so360
COMMERCE_SEARCH_ENGINES=baidu,so360
SEARCH_FETCH_MAX_PAGES=3
SEARCH_FETCH_DELAY_SECONDS=0.35
SEARCH_FETCH_RESPECT_ROBOTS=true
SEARCH_SNIPPET_FALLBACK=true
SEARCH_SNIPPET_MIN_CHARS=40
FIXED_SITE_FALLBACK_ENABLED=true
FIXED_SITE_RESULTS_PER_SOURCE=2
FIXED_SITE_LIST_PAGES=2
FIXED_SITE_TIMEOUT_SECONDS=12
SEARCH_BROWSER_ENABLED=true
SEARCH_BROWSER_CHANNEL=msedge
SEARCH_BROWSER_TIMEOUT_SECONDS=30
SEARCH_BROWSER_WAIT_MS=3000
SEARCH_BROWSER_MAX_PAGES=2
SEARCH_BROWSER_MOBILE=true
ECOMMERCE_ENABLED=true
ECOMMERCE_PLATFORMS=jd,taobao,pdd
ECOMMERCE_RESULTS_PER_PLATFORM=3
ECOMMERCE_MAX_RESULTS=9
ECOMMERCE_QUERY_DELAY_SECONDS=0.5
SEARCH_SNAPSHOT_DIR=./data/raw/search
MCP_API_KEY=change-me-mcp-key
MCP_RATE_LIMIT_PER_MINUTE=60
MCP_AUDIT_LOG=./data/logs/mcp_audit.jsonl
```

当前本地 `.env` 默认 `SEARCH_PROVIDER=crawl`、`SEARCH_ENGINES=baidu,so360`、`COMMERCE_SEARCH_ENGINES=baidu,so360`，无需搜索 API Key。百度优先，百度报错、触发安全验证、无结果或链接无法解析时，搜索服务会继续尝试 360；两个引擎的结果按名次交错合并并按链接去重。

百度适配位于 `app/search/baidu.py`，抓取公开 HTML 结果页，解析 `div.result`、标题、摘要、来源与相对发布时间，并对 `www.baidu.com/link?...` 发送低频请求以取得原网页地址；最多跟随 3 次跳转，不下载最终文章正文，不处理或绕过验证码。不要传非标准 `rn` 参数，否则百度可能只返回百科/聚合卡片；结果数量由本地 `limit` 截取。

百度公开结果页的 robots 规则禁止通用爬虫，因此该模式是按用户选择加入的**实验性例外**，不代表合规或稳定性保证。2026-12-19 已用下面的命令真实返回 3 条百度结果；后续仍可能因页面变化、验证码或访问控制失效：

```powershell
.\.venv\Scripts\python.exe -m app.search.service "人工智能 融资" --engines baidu --per-engine 3
```

如只需 360，将两个引擎配置都改为 `so360` 并重启后端。

搜索提供方已缩减为仅 `crawl`，引擎仅支持 `baidu` 和 `so360`。其它提供方名称会返回“不支持的搜索提供方”，不存在搜索 API 或元搜索配置入口。百度和 360 都可能触发验证码或访问异常，直接抓取电商结果页也可能只得到 JS/验证提示页；遇到这些情况会显式记录失败，不绕过访问控制。

**电商平台适配（2026-12-18）**：`backend/app/search/platforms.py` 定义京东、淘宝/天猫、拼多多的域名、别名与商品 URL 规则。具体商品/价格类查询先选平台，再按 `site:` 限定域名检索并过滤；可用 `ECOMMERCE_PLATFORMS` 启用平台，用 `ECOMMERCE_RESULTS_PER_PLATFORM`、`ECOMMERCE_MAX_RESULTS` 控制结果数量，`ECOMMERCE_QUERY_DELAY_SECONDS` 控制平台查询间隔。商品发现/选购类查询（如“淘宝卖什么比较好卖”）会跳过平台 `site:` 限定直接走通用搜索，避免只保留商品详情页时删掉第三方选品文章；平台结果为空时回退通用搜索。京东、淘宝/天猫的商品详情页多为 JS 壳或反爬页面，普通 httpx 抓不到正文；抓取失败且摘要长度达到 `SEARCH_SNIPPET_MIN_CHARS`（默认 40）时，摘要会写入知识库，来源标记为“（搜索摘要）”，`tool_calls` 记录 `snippet_ingested` / `snippet_duplicate` / `snippet_ingest_error`。摘要不足不入库，不伪造正文。拼多多公开索引通常没有商品详情页，结果可能为 0；官方开放平台/联盟 API 需要开发者授权，暂未接入。

**浏览器渲染回退（2026-12-18）**：普通 `httpx` 抓取返回空（JS 壳或正文不足）且 `SEARCH_BROWSER_ENABLED=true` 时，在摘要兜底之前调用 `backend/app/search/browser.py`，用 Playwright 启动本机 Edge/Chrome（默认无头、移动端上下文）渲染公开页面；每次搜索最多渲染 `SEARCH_BROWSER_MAX_PAGES` 页。渲染结果仍执行公开地址、robots 与登录/验证码/频控页检查，通过后复用 `parse_html` 抽取正文。实测京东移动商品页可取得约 760 字正文并入库；京东桌面页会跳频控页、淘宝/天猫商品页会跳登录页，仍按失败处理并回退摘要。浏览器依赖已写入 `requirements.txt`（`playwright`）；若本机没有 Edge/Chrome，可执行 `playwright install chromium` 安装内置 Chromium。测试环境（`backend/tests/conftest.py`）默认设置 `SEARCH_BROWSER_ENABLED=false`，避免单测启动真实浏览器。

MCP 服务随后端生命周期启动，同进程挂载在 `http://127.0.0.1:8000/mcp`（Streamable HTTP），避免多个进程同时写嵌入式 Chroma。请求必须带 `X-API-Key: <MCP_API_KEY>` 或 `Authorization: Bearer <MCP_API_KEY>`；当前只支持单 Key，尚未实现多主体 scope 与 Key 哈希。已注册工具：

| 工具 | 作用 |
|---|---|
| `kb_search` | 只查本地知识库，返回去重后的片段和相关度 |
| `skill_list` | 列出当前 `SERVICE` 可用的 Skill 版本（过滤 `data_scope=self` 及无权限项，不暴露订阅管理与消息推送） |
| `skill_invoke` | 通过 Skill Registry 调用已注册 Skill |
| `web_search` | 只调用百度/360 搜索引擎爬虫，返回公开网页结果，不抓取正文、不入库 |
| `search_and_ingest` | 分类 → 搜索 → 抓取 → 入库 → 回查，返回新入库统计和证据片段 |
| `kb_stats` | 返回文档、切片、集合与分类统计 |

2026-12-17 已用 MCP 客户端验证 `tools/list`、`kb_stats`、`kb_search` 和 `web_search` 调用；缺失或错误 API Key 返回 401，缺少 Key 配置返回 503。`skill_list`、`skill_invoke` 已加入 MCP 服务并由离线测试覆盖。当前 `MCP_API_KEY` 为本地开发值，交付前必须更换。

## Skill Registry 与业务 Skill（2026-12-20 更新）

启动时自动加载 `app/skills/packages/*/{SKILL.md,manifest.json}`，并检查 `app.skills.<module>:<function>` 适配器是否可调用；每个包目录为 `SKILL.md`（YAML frontmatter 含 `name`/`description`，正文为使用说明）、`manifest.json`（执行契约）与 `scripts/adapter.py`（该 Skill 专属 Python 适配器），启动时校验目录名、frontmatter 与 manifest 一致且 `entry` 指向本包 `scripts/`，正文作为 `instructions` 注入智能体 Prompt。当前内置：

- `news_search`：复用百度/360 爬虫，默认只返回搜索结果，`ingest=true` 时执行搜索、抓取、入库与回查；
- `subscription_search 1.2.0`：订阅增量“证据采集器”；围绕订阅主题拆分核心主体与 1 个聚焦子查询（多个焦点合并），通用搜索（百度/360）结果合并去重后按文章形态/站点质量/关键词/日期线索排序再抓取（订阅场景不启用浏览器渲染回退，抓取失败使用摘要兜底）；收集本轮 `web_fetch`/`kb_refresh` 的全部文档 ID，从数据库读取全部切片，按 `exclude_document_ids` 排除已推送文档，按 `lookback_days`（默认 7 天）过滤；无发布时间但本轮新入库且命中主体词的文档以“首次发现”身份纳入，结果 `publish_time=null`；要求命中核心关键词（多段主题还要求命中主体关键词）；通用搜索没有新鲜且相关候选时再尝试中国新闻网/钛媒体固定站点兜底。输出 `diagnostics`（候选/超时效/时间未知/不相关/入选/是否固定站点兜底）；`count=0` 时订阅工作流以 `NO_CHANGE` 结束，不调用模型；
- `subscription_manage 1.3.0`：`data_scope=self`、权限 `subscription:manage`，支持 `list/get/create/update/set_enabled/disable/delete`；入参不接收 Webhook/密钥，`create` 只能复制当前用户既有订阅的加密投递配置（无可用目标返回 `NEED_DELIVERY_TARGET`），`request_key` 幂等，写动作默认 `confirm=false` 只返回预览，`confirm=true` 才落库；`delete` 在确认后彻底删除订阅及其运行/投递记录，执行或投递中拒绝删除；不允许修改投递目标；固定时刻必须用 Cron（如每天早上 9 点=`0 9 * * *`），预览与结果返回中文 `schedule_label`；
- `notification_push 1.1.0`：`data_scope=self`、权限 `notification:push`，支持 `send_test/retry_delivery/get_delivery`；`send_test` 只发固定模板并带 60 秒冷却与 `request_key` 幂等，`retry_delivery` 仅对 `FAILED` 且所属运行 `DELIVERY_FAILED` 的投递生效，复用 `claim_delivery` CAS 防止并发重复发送；入参不接收 Webhook/文本/接收人。

历史实验骨架 `cs_faq` 的适配器、manifest、测试与开发库记录已于 2026-12-20 删除。权限默认按角色授予：`USER` 拥有 `news:search`、`product:search`、`subscription:manage`、`notification:push`；`SERVICE`（MCP 调用）仅有 `news:search`；`ADMIN` 放行全部权限；`2026-12-23` 起 USER/SERVICE 权限可由管理员通过接口动态覆盖并立即生效。`data_scope=self` 的 Skill 无法在无用户身份时调用（40302）。`product_cs` 声明 `product:search`，默认 USER 可用、MCP 不暴露；管理员为 SERVICE 授予该权限后才可经 MCP 调用。

`/api/v1/skills` 提供列表、详情、注册、启停、版本列表、版本回滚、调用与审计。USER 可查看和调用启用项，ADMIN 才能注册、启停、切换版本和查看调用记录。每次执行校验输入输出 JSON Schema，记录版本、用户、trace_id、耗时与 OK/ERROR/TIMEOUT 状态；重启加载内置清单不会重新启用管理员已停用的 Skill。

**动态 Skill 接入（2026-12-23）**：新增 `app/skills/lifecycle.py` 与管理员接口 `GET /skills/packages`、`POST /skills/install`（multipart ZIP）、`DELETE /skills/{skill_id}/package`、`GET /skills/permissions`、`PUT /skills/roles/{role}/permissions`。管理员上传符合包规范（`SKILL.md + manifest.json + scripts/adapter.py`）的 ZIP 后，服务校验路径穿越、加密文件、文件类型/体积/数量与 manifest 一致性，原子替换目录并源码级编译加载适配器，无需重启即可调用；同版本重复上传返回 409/40904，内置包禁止上传覆盖与卸载，升级失败自动恢复旧包。角色权限保存在 `skill_role_policies`，USER/SERVICE 可动态覆盖并在 Skill 调用、MCP `skill_list` 与 Agent 可用工具清单中立即生效；ADMIN 始终全部放行。Agent 的 `SKILL` 路由既支持用户明确点名 `skill_id`/名称，也在 2026-12-24 起支持**未点名自动路由**：当命中 `NEWS` 且当前用户有已授权动态 Skill 时，先调用一次轻量 LLM 路由器从候选中选择 0～3 个 Skill，命中进入原 `SKILL` 工具循环，未命中/非法/失败回退 `business_news`；路由调用计入 Token `usage` 并保留 `state.route`。注意：Skill 适配器运行在 FastAPI 进程内，无沙箱隔离，只应安装可信代码。

**模型网关、限流与模型计费配置（2026-12-24/25）**：`LLMGateway` 支持 `LLM_PROVIDER=auto/ollama/external`；`auto` 仅在配置 `EXTERNAL_LLM_BASE_URL` 与 `EXTERNAL_LLM_MODEL` 时使用外部 OpenAI-compatible `/chat/completions`，支持非流式与 SSE 流式、Bearer API Key、`stream_options.include_usage`，usage 缺失按字符估算，流式/非流式用量走 Token 账本。`app/core/rate_limit.py` 提供进程内滑动窗口限流，聊天、工作流、Agent 与立即执行订阅共用 `llm` 桶（默认 60 次/60 秒），超限返回 429/42901 + `Retry-After`。`app/services/model_configs.py` 与 `model_configs` 表支持 ADMIN 按 `provider+model_name` 配置输入/输出倍率（`Numeric(10,4)`，0～1000，默认 1:1）、启停及增删改查（`/api/v1/admin/models`）；预扣按 `llm_num_ctx×输入倍率 + llm_max_tokens×输出倍率` 向上取整，聊天/工作流/Agent 统一按 `prompt×输入倍率 + completion×输出倍率` 向上取整结算并在 SETTLE 流水记录计价明细，`TokenHold.actual_tokens` 记录折算后的实际额度消耗，未配置/停用回退 1:1。模型提供方/模型名仍由环境变量决定，`model_configs` 只管理计价与启停，API Key 不入库；Redis Lua 分布式预扣/限流与 MySQL 迁移压测尚未实现。

## 商业资讯工作流（2026-12-19）

启动时自动注册 `app/workflows/definitions/business_news.json`，当前版本为 `1.1.0`。流程为：

```text
start
→ memory（最近 6 条消息、相关性判断、追问检索背景）
→ retrieve（news_search，limit=3，ingest=true，max_retries=0）
→ has_evidence（nodes.retrieve.result.count > 0）
→ answer（非流式 LLM + 相关历史 + RAG Prompt + 实际引用过滤）
→ end

无证据时：has_evidence → no_evidence，不调用模型。
```

`memory` 只读取当前用户会话的最近 6 条非空 user/assistant 消息，每条最多 1500 字。明确指代、纯省略追问，或排除通用提问前缀后字符二元组 Dice 相关性不低于 0.35 且带追问语气时，才把上一轮用户问题拼入检索词，并把相关历史交给回答模型；无关新问题的检索词保持原样，模型也不接收旧历史。这是可解释的轻量规则，不是语义相关性模型。

`ingest=true` 是正式商业资讯流程的显式配置，会执行搜索、公开正文抓取、去重入库和回查；独立调用 `news_search` 时仍默认 `ingest=false`，用于只搜索预览。执行器支持 `start/memory/skill/condition/llm/human/end`、定义连通性与循环校验、节点持久化、条件分支、按配置重试、失败状态和人工等待状态；`tool_calls` 可关联工作流 `run_id`。

登录后运行：

```http
POST /api/v1/workflows/business_news/run
Authorization: Bearer <JWT>
Content-Type: application/json

{"message":"这家公司最近有哪些融资动态？","conversation_id":12}
```

返回统一的 `data` 中包含 `run_id`、`workflow_version`、`status`、`state`、`trace_id` 和时间字段；`state` 保存每个节点的状态/输出，以及最终 `answer`、`citations`、`usage`、`errors`。`state.nodes.memory` 另外记录加载/采用的历史条数、实际检索词、相关性分数与原因。使用 `GET /api/v1/workflow-runs/{run_id}` 查看单次运行，`GET /api/v1/workflow-runs?conversation_id=<id>` 查看当前用户关联记录。

该接口是**独立非流式**工作流入口，不改动原 `/chat/stream`。传入本人 ACTIVE 会话时，成功运行（包括无证据固定回答）会把本轮 user/assistant 消息写入既有会话，并在 `state.conversation_messages` 返回消息 ID；不传 `conversation_id` 时保持无状态，不自动创建会话。失败或等待人工不写半截问答；归档会话返回 409，他人会话返回 404。用户已于 2026-12-19 确认真实百度/360 + Ollama 在线端到端验收通过。P2 Agent 多步工具循环已实现（见下一节）；订阅摘要推送后端 MVP 已完成；竞品/渠道分析当前仅保留设计，不再列为当前必要交付。

### 管理员工作流管理（2026-12-25）

- 管理接口（均要求 ADMIN，普通用户 `403 / 40301`）：`GET /api/v1/admin/workflows`（全部含停用，汇总当前版本/节点数/版本数/累计执行/最近执行摘要）、`GET /api/v1/admin/workflows/{workflow_id}`（当前定义、扁平节点、全部版本历史）、`POST /api/v1/admin/workflows/{workflow_id}/enable|disable`、`POST /api/v1/admin/workflows/{workflow_id}/versions/{version}/activate`、`GET /api/v1/admin/workflows/{workflow_id}/runs?status=&limit=&offset=`（全局执行记录、状态过滤与分页）。
- `app/workflows/registry.py` 新增 `list_admin_workflows`、`get_admin_workflow`、`set_workflow_enabled`、`activate_workflow_version`、`list_admin_workflow_runs`；停用只改 `enabled` 与当前版本状态 `DISABLED`，不删除历史运行；版本切换用于回滚，历史 `workflow_versions` 定义不可变。
- 启动同步 `register_definition(..., preserve_state=True)` 在磁盘版本已登记过且管理员已切换当前版本时保留管理员选择；仅新发现版本自动成为当前版本，避免重启覆盖回滚。不存在的工作流或版本返回 `404 / 40406`，同版本内容冲突仍为 `409 / 40906`。
- 管理员查看任意用户运行详情复用 `GET /api/v1/workflow-runs/{run_id}`；前端页面与路由见 `frontend/src/views/WorkflowsView.vue`（`/workflows`）。

### Agent 智能体模式（P2，2026-12-20）

### Agent 智能体模式（P2，2026-12-20）

- 接口：`POST /api/v1/agent/run`（同步返回完整运行记录）、`GET /api/v1/agent-runs/{run_id}`、`GET /api/v1/agent-runs?conversation_id=&limit=`；新增 `agent_runs` 表持久化 `status/intent/state/trace_id`。
- 路由：`app/agent/intent.py` 规则路由 `SUBSCRIPTION / UNSUPPORTED / SKILL / NEWS`；`NEWS` 委托 `business_news`（不重复写会话消息），`UNSUPPORTED` 固定说明不调用模型，`SUBSCRIPTION` 进入最多 6 轮工具循环（`subscription_manage`、`notification_push`、`news_search`、`subscription_search`，其中 `news_search` 强制 `ingest=false`）；商品使用/故障问法识别为 `SKILL` 并只暴露 `product_cs`，`NEED_MORE_INFO`/`INSUFFICIENT_EVIDENCE` 时用 Skill 文案确定性拒答。
- 护栏：整体 120 秒超时；坏 JSON 重试 1 次后降级；重复 `(tool,args)` 记 `DUPLICATE_CALL` 不执行；工具异常/超时作为观察反馈模型；敏感参数键拒绝；写操作首次强制 `confirm=false` 进入 `WAITING_CONFIRMATION`，用户下一条消息确认后以 `confirm=true` 重放同一 `tool+arguments`，取消/新要求清空 pending；`SUCCEEDED / WAITING_CONFIRMATION / MAX_ROUNDS` 写入会话消息并记录 `tool_calls` 摘要，`FAILED` 不写半截消息。
- 前端：聊天输入区新增默认关闭的“智能体模式”开关，展示步骤时间线、待确认卡片（确认执行/取消）与最终回答/引用；关闭时保持原 `/chat/stream` SSE 行为。
- 验证：`tests/test_agent_runtime.py` 12 项全离线用例通过；后端全量 **158 passed**；`compileall` 与 `npm run build` 通过。未做真实 Ollama 智能体对话与浏览器端到端验收。

## 订阅摘要推送与飞书投递（后端 MVP，2026-12-19）

本轮已实现 `subscription_search 1.0.0`、`subscription_digest 1.0.0`、订阅 CRUD、interval/cron 时区调度、立即执行、运行与投递记录、失败投递重试、15 秒数据库轮询和飞书自定义机器人 Webhook。主要文件：

- `app/api/subscriptions.py`：`/api/v1/subscriptions`、`/subscription-runs`、`/deliveries` 接口（字段与状态见 `../docs/api.md` 第 2.7 节）；
- `app/services/subscriptions.py`：调度时间计算、执行、投递、游标推进、中断恢复；
- `app/scheduler.py`：FastAPI lifespan 启动的模块级 APScheduler，每 `SCHEDULER_POLL_SECONDS`（默认 15 秒）按 `next_run_at` 扫描到期订阅；
- `app/services/notifications.py`：飞书 Webhook 校验、签名、纯文本发送；`app/services/secret_box.py`：Fernet 加密与解密；
- `app/skills/subscription_search.py` 与 `app/skills/packages/subscription_search/{SKILL.md,manifest.json}`、`app/workflows/definitions/subscription_digest.json`；
- `app/db/models.py`：`subscriptions`（含 `request_key` 与 `(user_id, request_key)` 唯一索引）、`subscription_runs`（含 `active_key` 活动运行唯一占坑列与唯一索引）、`deliveries` 三张表；`app/db/migrations.py` 在 `init_db()` 中幂等补齐 `active_key`、`subscriptions.request_key` 列与对应唯一索引；`tests/test_subscriptions.py` 为订阅专项测试，`tests/test_subscription_skills.py` 覆盖两个 P1 Skill。
- 并发与幂等（2026-12-20）：`execute_subscription` 为 `RUNNING` 运行写入 `active_key=str(subscription_id)`，终态/中断恢复清空，唯一索引兜底并发手动/定时执行（冲突返回 409/40902）；`deliver_delivery` 发送前调用 `claim_delivery` 原子 CAS（`PENDING/FAILED → SENDING` 且 `attempt_count+1`），并发重试只发送一次（另一请求返回 409/40903）；`subscription_manage create` 使用 `subscriptions.request_key` 幂等；`SENDING` 阶段崩溃无法确认送达，仍不能承诺 exactly-once。
- P1 Skill 发送路径（2026-12-20）：`send_test` 创建 `trigger_type=TEST` 的合成运行与固定模板 `Delivery`（`idempotency_key=subscription-test:<subscription_id>:<request_key>`），同 `request_key` 返回既有记录且不重发，同订阅 60 秒冷却返回 `RATE_LIMITED`；`retry_delivery` 复用 `claim_delivery`/`deliver_delivery`（测试投递走 `deliver_test_delivery`）且不重新执行工作流；REST 运行列表中过滤 `TEST` 运行；其它唯一约束与状态不变。

配置示例见 `.env.example`：

```dotenv
SCHEDULER_ENABLED=true
SCHEDULER_POLL_SECONDS=15
DELIVERY_ENCRYPTION_KEY=
DELIVERY_TIMEOUT_SECONDS=20
```

当前仅支持 `topic_type=NEWS`、`delivery_channel=feishu`；用户已口头确认真实飞书/调度验收，但 `SCHEDULED` 运行、重启恢复与失败只重投的脱敏证据仍需按交接文档归档；`subscription_manage` 与 `notification_push` Skill 已实现并可由 USER 经 REST 调用，也已通过 P2 Agent 智能体模式接入对话；前端订阅页已实现。`DELIVERY_ENCRYPTION_KEY` 为空时由 `JWT_SECRET` 派生，修改 JWT 密钥会导致已有 Webhook 密文失效，正式环境应显式配置并备份。调度器只允许单后端实例运行；单进程内已由 `subscription_runs.active_key` 唯一索引防止并发重复分析、由 `claim_delivery` CAS 防止并发重复发送；仍无跨进程租约/分布式锁与自动退避重试，`SENDING` 阶段进程崩溃后只能人工核对再重试，不能承诺 exactly-once。完整验收步骤与风险见 `../docs/handoff.md` 第 14、15、18、19 节。

## 运行测试

```powershell
pytest -q
```

当前后端 225 项测试通过（2026-12-25），覆盖认证/会话、RAG 检索阈值与去重、真实引用过滤、采集器与种子文档清理、固定来源站点（中国新闻网/钛媒体）站内检索与降级、百度/360 爬虫与搜索服务、查询分类、网页抽取（含 URL 日期兜底）、平台适配、浏览器渲染回退、摘要兜底、编排回退、检索决策、搜索失败可见性、MCP 鉴权/限流、Skill 注册/版本/权限/Schema/超时/审计、Skill 包 `SKILL.md` 布局与 frontmatter/manifest 一致性校验、商业资讯工作流定义校验/证据分支/引用回答/失败持久化/配置重试/运行记录隔离/REST 接口，以及订阅创建、调度计算、权限隔离、游标、投递、并发手动执行/并发投递重试/`claim_delivery` 语义、`active_key` 唯一约束与中断恢复；**管理员工作流专项 4 项**覆盖 ADMIN 权限拒绝、全部工作流与版本详情、启停与版本回滚重启持久化、全局执行记录过滤/分页/详情与最近运行摘要；**订阅检索质量专项 6 项**覆盖聚焦查询/主体词提取、搜索结果质量排序、本轮全部入库文档全切片候选（非语义 Top-K）、主体相关性过滤、无新鲜相关候选时固定站点兜底与编排层额外子查询合并；**订阅专项 13 项**新增非实质摘要（拒答/无引用）不生成飞书投递与诊断字段断言；P1 专项 13 项覆盖订阅/推送 Skill 的本人隔离、掩码、`NEED_DELIVERY_TARGET`、`request_key` 幂等、`confirm` 门、删除确认与级联清理、60 秒冷却、失败重试与并发只发一次、MCP 过滤与 REST 调用；P2 专项 19 项覆盖规则路由、NEWS 委托不重复落库、多步预览/确认/取消、可选参数 `null` 清理、模型自填 confirm 被改写、重复调用去重、坏 JSON 重试与降级、6 轮上限、工具超时反馈、写操作失败禁止声称成功、无工具调用时禁止直接声称已创建、SKILL.md 裸 `action` 示例反推工具、删除动作确认门、中文固定时刻纠偏为 Cron、运行记录用户隔离、越权/归档会话拒绝与 ADMIN 读取；调度解析专项 16 项覆盖每天/每周/每月时刻、中文数字、无明确时刻/多时刻不猜测与星期语义；Token 账本专项 9 项覆盖注册赠送与流水/余额接口、预扣/结算/回滚/幂等/超预扣补扣、余额不足 429/42902 不落消息、12 线程并发预扣不透支、ADMIN 模拟充值权限/幂等/冲突/对账、聊天流式扣费与失败回滚、工作流 LLM 节点与 Agent `_call_llm_json` 扣费以及用户账本隔离；模型计价专项 4 项覆盖 ADMIN 配置接口与当前生效模型解析、倍率预扣/成本计算、聊天 SSE 按倍率结算与流水计价明细、工作流 LLM 节点与 Agent 按倍率扣费（并验证未配置模型回退 1:1）。其中工作流专项 12 项覆盖明确指代追问、词面相关追问、无关话题切换、通用句式下的新实体、6 条历史窗口、成功消息持久化、归档与越权会话；订阅专项 13 项、订阅检索质量专项 6 项、P1 与 P2 专项均使用离线搜索/模型/通知替身，不代表真实飞书、调度、外部模型计费或 Ollama 智能体在线验收已通过。真实百度搜索曾返回 3 条结果；百度失败回退 360 已有离线测试；固定站点检索已对钛媒体 RSS 做在线冒烟（查询“人工智能 融资 最新消息”命中 1 篇入库候选，中国新闻网列表可访问但该查询前两页无匹配）。

## 外部服务（计划配置）

- MySQL：`agent_platform` 库，字符集 `utf8mb4`；
- Redis：本地 6379；
- Chroma：嵌入式，目录由 `CHROMA_PATH` 指定；
- Ollama：本地 `http://127.0.0.1:11434/v1`，默认 `qwen3.5:9b`（开发/兜底可用 `qwen3.5:4b`），模型名以 `.env` 为准；
- Embedding：`BAAI/bge-m3`，CPU 运行；当前默认从本机 Hugging Face 缓存离线加载；
- 通用搜索：仅百度/360 搜索引擎爬虫（`SEARCH_PROVIDER=crawl`、`SEARCH_ENGINES=baidu,so360`，无需搜索 Key），百度优先、360 兜底；两者无可用结果时非商品问题降级到中国新闻网/钛媒体固定站点公开列表 / RSS 按关键词查找并入库；
- MCP：与后端同进程，统一入口 `/mcp`，使用 `MCP_API_KEY`；审计日志写入 `MCP_AUDIT_LOG`；
- 模型拉取：`ollama pull qwen3.5:9b`，显存不足时 `ollama pull qwen3.5:4b`；
- MySQL/Redis 使用 Docker Compose 时，为容器设置内存限制；本地模型不放进 Docker。

## 编码约定

- 路由层只做参数校验、鉴权与响应组装，业务逻辑放 `services` 或对应领域模块；
- 模型调用统一经过 LLM Gateway，禁止在业务代码里直接拼接厂商 SDK 请求；
- Skill 的 manifest 和输入输出 Schema 必须随实现一起维护；
- 新增接口先更新 `docs/api.md`，再写实现；
- 不在代码或日志中输出 `.env` 中的密钥。
