# 评测与实验方案

> 版本：v2.9　日期：2026-12-23  
> 当前补充：动态 Skill 接入与角色权限动态化（ZIP 上传校验/热安装/升级/卸载、`skill_role_policies`、MCP/Agent 权限联动、`SKILL` 显式点名路由、`/skills` 管理页）；后端全量 198 项通过（新增 `test_dynamic_skill.py` 5 项）；Token 账本 9 项、调度解析 16 项、Agent 专项等离线测试保持通过；真实 Ollama 多步对话与浏览器端到端验收仍待补  
> 目标：为论文第 5 章提供可复现的检索、生成、Agent/工作流、商业订阅、第三方投递、系统与部署实验  
> 对应范围：[scope.md](scope.md)

## 1. 固定实验配置

每次实验前记录以下项目，实验期间不随意改动；若改动则视为新配置并重新记录：

| 类别 | 需要记录 |
|---|---|
| 硬件 | GPU 型号与显存、内存、系统、CUDA/驱动版本 |
| 模型 | 本地模型 tag、量化方式、上下文长度、最大输出 token、并发数 |
| Embedding | 模型名、维度、设备（CPU/GPU）、切片长度与 overlap |
| 检索 | BM25 参数、向量 top_k、RRF 参数、重排模型与 top_k 数 |
| Prompt | 模板文件与版本号、系统提示、引用规则 |
| 采样 | `temperature`、`top_p`、随机种子（若接口支持） |
| 数据 | 文档数量、chunk 数量、评测集版本、数据日期范围 |
| 软件 | Python、FastAPI、Chroma、Ollama、依赖版本 |

本地 Qwen3.5-9B 建议配置：`num_ctx=4096`、单请求并发 1、Q4_K_M 量化；显存不足时改用 Qwen3.5-4B；Embedding 与重排放 CPU。

### 1.1 数据版本：历史种子批次与当前搜索入库知识库（2026-12-20 口径更新）

**当前知识库只保留通用搜索按需入库的资料，固定来源种子批次已从知识库移除。**

历史固定来源种子批次（2026-12-16 采集，已不再入库）：

| 来源 | 采集入口 | 历史采集篇数 | 快照 |
|---|---|---:|---|
| 中国新闻网 | 中国新闻网财经滚动页（`https://www.chinanews.com.cn/scroll-news/`） | 100 | 100 个 `.shtml` |
| 钛媒体 | 钛媒体首页/栏目文章与 RSS（`https://www.tmtpost.com/`） | 100 | 81 个 `.html` + 1 个 RSS `.xml` |
| 合计 |  | 200 | 200 个唯一 URL（历史） |

- 历史原始数据：`data/raw/real_news.jsonl`（2026-12-18 12:40 曾被一次每源 5 篇的采集覆盖，现为 10 行）；历史快照目录：`data/raw/news/chinanews`（现存 105 个文件）、`data/raw/news/tmtpost`（现存 82 个文件）。这些仅作历史存档与论文复现材料，**不参与当前检索**。
- 历史入库统计（2026-12-16 记录，现已失效）：曾入库 200 篇 / 1803 个切片；2026-12-18 被覆盖为 45 篇 / 132 个切片（其中固定来源种子仅 10 篇：中国新闻网 5 + 钛媒体 5，47 个切片）。
- **当前知识库统计（2026-12-20 实测）**：2026-12-20 已用 `python -m app.rag.collectors --remove-seed` 从开发库移除上述 10 篇固定来源种子文档（47 个切片/向量）。当前 SQLite `documents=35`、`chunks=85`；Chroma 集合 `business_knowledge` 向量数为 85，向量 ID 与切片 `vector_id` 一一对应；文档 ID 为 11–45，来源均为历次搜索入库（含标注“（搜索摘要）”的受限摘要），无中国新闻网/钛媒体种子文档。Embedding 使用 `BAAI/bge-m3`（CPU），chunk 400 字、overlap 80 字，默认从候选池 20 条按 0.55 相似度阈值过滤、按文档/链接去重后最多返回 5 个来源。
- 采集策略：只抓取公开页面，遵守 robots.txt 的 Disallow 规则，默认请求间隔 0.35 秒，保留原始快照用于回溯和复现。`app/rag/collectors.py` 的固定来源采集器（中国新闻网、钛媒体）仅作为历史采集记录、论文复现与站点解析适配器保留，不再作为种子知识库入口；其解析函数仅被运行期的固定站点降级（`app/rag/fixed_sites.py`，见 §1.7）复用。
- 历史检索验证样例（2026-12-16，种子库已移除，仅作记录）：查询“最近人工智能行业有哪些重要融资事件？”，向量检索 top-3 曾命中钛媒体《AI编程赛道，正在向头部集中》（2026-12-14）。当前知识库规模较小、主题取决于历史搜索查询分布，正式评测前需按需补充搜索入库语料，并在实验配置中记录文档数、切片数与日期范围。2026-12-20 固定站点降级在线冒烟查询“人工智能 融资 最新消息”曾从钛媒体 RSS 命中 1 篇候选文章（未写入开发库），说明该链路可作为搜索无结果时的补充来源。
- 检索后处理（2026-12-17）：检索阶段增加绝对阈值过滤与同文档/同链接去重；流式回答只发送正文中实际以 `[编号]` 引用到的来源，历史消息接口也做同样过滤。已验证明显不相关问题（如“今天天气怎么样？”）不再返回来源。阈值仍可能产生边界误召回，正式评测时需把阈值、候选池大小和引用精确率一起记录并做消融。
- 评测集状态：当前 `backend/app/eval/datasets/` 只有离线测试用的示例文档 fixture，正式 50 题评测集（规划为 150–200 题）尚未建立；示例文档不与真实知识库混用。

### 1.2 通用搜索兜底与 MCP 版本（2026-12-17）

- 采集策略：不再只依赖固定站点。普通对话先查本地知识库；未命中时按查询意图分类，当前只抓取百度、360 搜索公开结果页（百度优先、360 兜底），不调用搜索 API 或元搜索服务；抓取正文后按内容哈希去重入库，并用新入库文档限定回查。电商类查询走通用公开检索，不预置固定平台，不绕过登录、验证码或平台授权。
- 查询意图：当前代码为商业资讯、公司研究、市场研究、商品/电商、客服、通用六类；新设计将历史“客服”类迁移为竞品分析和渠道分析，代码尚未改造。分类器、检索词和引擎选择在调用测试中可复现，后续须用评测集记录准确率。
- 搜索与抓取参数：每引擎默认 5 条、合并后最多 10 条；最多抓 3 页；抓取间隔 0.35 秒；正文至少 200 字；遵守 robots.txt；原始 HTML 保存到 `data/raw/search/YYYYMMDD/`。工具调用摘要写入消息 `tool_calls`，MCP 调用写入 `data/logs/mcp_audit.jsonl`。
- 回退与拒答（2026-12-20 修正）：当百度、360（含平台检索与平台为空回退通用搜索）都没有可用结果——搜索为空、全部引擎失败或抓取后没有可入库片段——非商品问题降级到固定来源站点中国新闻网、钛媒体的公开列表 / RSS / 栏目页，按查询关键词（jieba 抽取并去除疑问/意图/泛化词，至少命中 60%）匹配文章，命中文章以来源“中国新闻网（站内检索）”/“钛媒体（站内检索）”入库后再限定新文档回查，`tool_calls` 记录 `fixed_site_search`；两个固定站点也无匹配结果或搜索被禁用时按“无证据”回答并记录工具状态，回答“检索暂时失败”，不伪装成没有相关资料，也不伪造引用；商品/价格问题不走固定站点降级；不使用低置信度本地旧片段兜底。
- 验证状态：搜索服务、查询分类、抓取、编排回退、MCP 鉴权和限流已有离线测试。360 爬虫搜索曾实测返回 3 条有效结果，兜底测试抓取 2 页、入库 1 篇；2026-12-19 真实百度搜索已返回 3 条结果。MCP 客户端已验证工具列表、知识库统计、知识库检索和 Web 搜索。
- 新增评测建议（E6）：在含知识库外问题的评测子集上比较“仅知识库”与“知识库 + 搜索兜底”，记录命中率、拒答率、引用精确率、端到端延迟和新增入库文档数；搜索带来的库增长要单独记录日期和查询分布。

### 1.3 电商平台适配与摘要兜底（2026-12-18）

- 本节取代 1.2 中“电商类查询走通用公开检索、不预置固定平台”的描述。商品/电商类问题先按查询中的平台别名选择平台（未提及时默认 `jd,taobao,pdd`），再对每个平台做 `site:` 限定的公开搜索，只保留商品详情页 URL；京东排除 `club.jd.com` 等评价页，淘宝排除 `bk.taobao.com` 等百科页，拼多多排除广告落地页。
- 实测（2026-12-18）：`iPhone 17 价格` 经 360 得到淘宝/天猫 3 条（含商品列表/详情页）并带摘要；京东结果随 360 返回波动，除商品页外多为评价页/店铺页，过滤后可能为 0；拼多多在公开索引中未找到商品详情页，结果通常为 0。京东、淘宝、天猫商品详情页用普通 httpx 抓取只得到 JS 壳或提示页，因此不能把“HTTP 200”当作可解析正文。
- 摘要兜底：当正文抓取失败且搜索结果摘要长度达到 `SEARCH_SNIPPET_MIN_CHARS`（默认 40）时，系统把摘要作为受限证据入库，并在来源中加“（搜索摘要）”后缀；`tool_calls` 记录 `snippet_ingested` / `snippet_duplicate` / `snippet_ingest_error`。摘要不足则不写入，按无证据拒答。
- 参数：`ECOMMERCE_ENABLED=true`、`ECOMMERCE_PLATFORMS=jd,taobao,pdd`、`ECOMMERCE_RESULTS_PER_PLATFORM=3`、`ECOMMERCE_MAX_RESULTS=9`、`ECOMMERCE_QUERY_DELAY_SECONDS=0.5`；`SEARCH_SNIPPET_FALLBACK=true`。
- 验证状态：新增平台选择/过滤/编排/摘要解析测试，后端 70 项测试通过（2026-12-18）。在临时 SQLite/Chroma 上用京东搜索结果摘要验证了“抓取失败 → 摘要入库 → 限定新文档回查”，回查得到 1 个片段（相似度 0.7244）；未把摘要冒充为完整正文。官方开放平台/联盟 API 与实时价格、SKU、库存、销量不在本期实现。

### 1.4 无头浏览器渲染回退（2026-12-18）

- 触发：普通 HTTP 抓取返回空（JS 壳或内容不足）且 `SEARCH_BROWSER_ENABLED=true` 时，在摘要兜底之前尝试浏览器渲染；每次搜索请求最多渲染 `SEARCH_BROWSER_MAX_PAGES` 页。
- 实现：使用 Playwright 同步 API 启动本机浏览器频道（默认 `msedge`、无头、移动端上下文），等待 `DOMContentLoaded` 后再等待 `SEARCH_BROWSER_WAIT_MS`，屏蔽图片/字体/媒体等重型资源以降低加载成本；最终 URL 仍做公开地址检查、robots 检查和登录/验证码/频控页识别，通过后复用 `parse_html` 抽取正文。
- 参数：`SEARCH_BROWSER_ENABLED=true`、`SEARCH_BROWSER_CHANNEL=msedge`、`SEARCH_BROWSER_TIMEOUT_SECONDS=30`、`SEARCH_BROWSER_WAIT_MS=3000`、`SEARCH_BROWSER_MAX_PAGES=2`、`SEARCH_BROWSER_MOBILE=true`；测试环境默认关闭。
- 实测：京东移动商品页（`item.m.jd.com`）渲染后正文约 760 字；桌面京东商品页跳转频控页，淘宝/天猫商品页跳转登录页，仍按失败处理。临时 SQLite/Chroma 中强制 HTTP 抓取失败后使用浏览器渲染，最终 `mode=web`、入库 1 篇、3 个片段，`tool_calls` 记录 `renderer=browser`；浏览器仍失败时继续回退摘要。
- 验证状态：`pytest -q` 73 项通过（2026-12-18）。局限：登录、验证码、平台风控和页面价格混淆仍无法绕过，稳定获取结构化价格需接入官方开放平台/联盟 API。

### 1.5 追问检索决策与搜索失败可见性（2026-12-18）

- 问题背景：实际对话中，第一轮回答后知识库已存入若干搜索摘要，后续追问会直接复用这些旧片段，即使新问题需要重新搜索也不会触发；同时淘宝、拼多多类问题在平台 `site:` 检索过滤后为空，系统直接回答“没有资料”，但手动 360 搜索结果中存在第三方选品文章。
- 检索决策：每轮问题重新分类，不再固定“知识库优先、未命中才搜索”。非商品问题仅当知识库最高相似度 `>= RAG_KB_STRONG_SCORE`（默认 0.66）时直接回答，否则继续搜索；商品/电商问题强制重新检索，具体商品走平台适配，商品发现/选购（如“卖什么”“好卖”“哪个好用”）走通用搜索，平台结果为空时回退通用搜索。
- 失败可见性（2026-12-20 修正）：360 返回“访问异常页面”时抛出 `SearchError`；搜索失败会在 `tool_calls` 记录错误；若通用搜索与平台检索无可用结果，非商品问题先尝试中国新闻网/钛媒体固定站点降级（记录 `fixed_site_search` 工具轨迹），两个固定站点也无匹配结果时才通过 System Prompt 告知模型“检索暂时失败”，资料为空时不回答“没有相关资料”；商品类不走固定站点降级；订阅增量检索 `subscription_search` 不降级（无新增证据即 `NO_CHANGE`）。
- 验证：新增查询分类不重写、平台发现类跳过 `site:`、商品强制跳过知识库、知识库低置信度触发搜索、平台空结果通用搜索回退、360 访问异常识别、Prompt 失败提示等测试；`pytest -q` 80 项通过（2026-12-18）。
- 实测限制：连续请求 360 后返回“访问异常页面”，因此真实淘宝/拼多多发现类查询需冷却后复测；已确认代码对发现类查询只发出一次通用搜索请求（不再向淘宝/天猫/拼多多做多个 `site:` 请求），并会明确报告搜索失败，而不绕过验证码。

### 1.6 商业订阅与投递后端 MVP（2026-12-19）

- 实现范围：`subscription_search 1.0.0` + `subscription_digest 1.0.0`，三张持久化表（`subscriptions`、`subscription_runs`、`deliveries`），interval/cron 调度、手动执行、按上次成功游标增量检索、`NO_CHANGE` 不调用模型、`DELIVERY_FAILED` 仅重投不重算、飞书自定义机器人 Webhook、可选签名和 Fernet 加密脱敏。
- 当前边界：只支持 `topic_type=NEWS` 与 `delivery_channel=feishu`；调度器只允许单后端实例运行；用户已口头确认真实飞书/调度验收，但 `SCHEDULED`/重启恢复脱敏证据仍待归档；订阅前端页已实现（2026-12-19 追加），`subscription_manage` / `notification_push` Skill 已于 2026-12-20 补齐（见 §1.9），钉钉和企业微信未实现；E7 评测矩阵尚未执行。
- 机制：每 `SCHEDULER_POLL_SECONDS`（默认 15 秒）由数据库轮询到期订阅；启动时恢复中断的运行与投递；投递失败重试复用已生成摘要。`SENDING` 阶段进程崩溃时第三方是否收到无法确认，因此不能宣称端到端严格 exactly-once；当前无数据库租约、跨进程投递锁或自动退避。
- 验证：订阅专项 8 项、后端全量 115 项离线测试通过（2026-12-19，搜索/模型/飞书使用替身）；`compileall` 与前端生产构建通过；订阅前端页完成 Edge 无头浏览器冒烟测试（使用虚拟 Webhook，未向真实飞书发送）；未进行真实订阅调度/投递验收。2026-12-20 修正固定站点降级后全量为 131 项通过（含种子移除、固定站点站内检索与编排降级用例）；同日并发加固后全量为 135 项通过（订阅专项 12 项，见 §1.8）。

### 1.7 知识库清理与固定站点降级（2026-12-20，同日修正口径）

- 知识库清理：按要求从开发库删除固定来源种子文档（中国新闻网 5 篇 + 钛媒体 5 篇，共 10 篇、47 个切片/向量），只保留通用搜索历次入库的 35 篇文档 / 85 个切片；原始种子快照仍保存在 `data/raw/news/`（仅作历史存档，不参与检索）。清理命令：`python -m app.rag.collectors --remove-seed`（幂等，只删 `source` 恰为“中国新闻网”/“钛媒体”的文档，不删“（站内检索）”来源的降级入库文档）。
- 检索链路（用户确认口径）：`本地知识库未命中/置信度不足 → 百度优先、360 兜底的通用搜索（平台检索为空回退通用搜索）→ 搜索无可用结果时，非商品问题到中国新闻网、钛媒体固定站点查找 → 命中文章入库并回查`。为什么不是检索本地知识库兜底：本地知识库本身就是“搜索后入库”的资料，低置信度旧片段不应冒充新检索结果；固定站点降级是现场读取两个站点的公开内容，命中后同样属于搜索/检索入库。
- 固定站点降级实现（`backend/app/rag/fixed_sites.py`）：复用既有站点解析器读取中国新闻网滚动新闻列表（默认 2 页）与钛媒体 RSS、首页/栏目页；用 `jieba` 抽取查询关键词并去掉疑问词、意图词与泛化词，标题与正文至少命中 60% 关键词才算相关（默认每站最多入库 2 篇，超时 12 秒）；命中文章的 `source` 标注为“中国新闻网（站内检索）”/“钛媒体（站内检索）”，入库后限定新文档向量回查；`tool_calls` 记录 `fixed_site_search`（来源、状态、关键词、候选数、尝试数、文档数），入库步骤记 `web_fetch(site_fallback=true)` 与 `kb_refresh(site_fallback=true)`。仅访问公开列表 / RSS / 栏目页 / 正文页，不访问钛媒体 `/search` 等 robots 禁止路径，不绕过登录、验证码或频控。
- 适用边界：商品/价格类查询不走固定站点降级；订阅增量检索 `subscription_search`/`subscription_digest` 不走固定站点降级（仍只使用时效窗口内本次新增证据，无新增即 `NO_CHANGE`）；`SEARCH_ENABLED=false` 时不联网（包括固定站点），直接按检索失败处理；固定站点失败只记入 `errors`，不影响另一个站点；两个站点都无匹配时返回 `mode=none`，回答“检索暂时失败”。此前误实现的“搜索失败回退本地知识库低置信度片段（`kb_fallback`）”已撤回，`prompt.py`、`chat.py`、`workflows/engine.py`、`skills/news_search.py` 不再有该标记。
- 工作流与 Skill：`business_news` 经 `news_search(ingest=true)` 调用 `search_and_ingest`，自动复用固定站点降级（返回 `mode="web"` 与固定站点文章引用）；`web_search` MCP 工具（仅搜索预览，不入库）与订阅链路保持原语义。
- 验证：SQLite `documents=35`、`chunks=85`，Chroma 向量数 85 且与 `vector_id` 一一对应，无种子来源元数据残留；离线测试 131 项通过（新增 `test_fixed_sites.py` 7 项：关键词抽取、相关性阈值、中国新闻网列表匹配、钛媒体 RSS 匹配、单站失败隔离、无关键词跳过；`test_search_orchestrator.py` 新增 6 项：搜索为空降级、全部引擎失败降级、结果不可用降级、关闭降级开关、商品问题跳过固定站点、低置信度本地片段不复用；另含种子移除 1 项并验证不误删“（站内检索）”文档）；在线冒烟：`search_fixed_sites("人工智能 融资 最新消息", per_source=1, max_pages=1)` 中钛媒体 RSS 命中 1 篇候选（`source=钛媒体（站内检索）`），中国新闻网滚动列表可访问（20 条候选、尝试 4 篇）但该查询无匹配，未写入开发库。未重跑真实百度/360 整链、Ollama 流式回答与飞书投递。

### 1.8 订阅并发与幂等加固（2026-12-20）

- 背景：订阅调度器为单进程 `AsyncIOScheduler`；原有“先查 `RUNNING` 再插入”与“先读投递状态再改 `SENDING`”均非原子，并发手动执行可能重复分析、并发重试可能重复发送。
- 实现：`subscription_runs` 新增 `active_key`（`RUNNING` 写入 `str(subscription_id)`，终态/中断恢复清空）与唯一索引 `ux_subscription_runs_active_key`，`execute_subscription` 捕获 `IntegrityError` 回滚并返回 409/40902；`deliver_delivery` 发送前调用 `claim_delivery` 执行单条原子 `UPDATE ... WHERE status IN ('PENDING','FAILED')` 抢占发送权（`attempt_count+1`），未抢到时按 `SUCCEEDED`（幂等返回）/`SENDING`（409/40903）/其他（409 稍后重试）处理；新增 `backend/app/db/migrations.py::ensure_runtime_schema(engine)` 在 `init_db()` 末尾幂等补列/建索引（兼容 SQLite 与 MySQL，不引入 Alembic）。
- 边界：只解决单后端进程内的并发；仍无跨进程租约、分布式投递锁、自动退避重试；`SENDING` 阶段进程崩溃无法确认送达，不能宣称 exactly-once；`subscriptions.request_key` 当时留到 P1，现已于同日补齐（见 §1.9）。
- 验证：`pytest -q` → `135 passed`（约 20 秒；订阅专项 12 项、工作流专项 12 项）。新增 4 项用例：并发手动执行（仅 1 次 `run_workflow`、另 1 次 409/40902）、`active_key` 唯一约束与终态清空后可再次执行、并发投递重试（仅 1 次 `send_feishu`、`attempt_count=2`、另 1 次 409/40903）、`claim_delivery` 对 `CLAIMED/SENDING/SUCCEEDED/NOT_FOUND` 的返回语义；中断恢复用例断言清空 `active_key`。开发库迁移校验：`subscription_runs` 已含 `active_key` 列与 `ux_subscription_runs_active_key` 索引，历史 3 条运行 `active_key` 为 NULL，历史投递记录未改动。未做 MySQL/多进程并发压测与真实飞书验收。
- 现状备注：开发库知识库在 13:12–13:22 CST 因用户真实对话检索自然增长为 46 篇 / 125 切片（无种子来源，Chroma 125 向量一致）。

### 1.9 P1 订阅/推送 Skill 与权限分层（2026-12-20）

- 实现范围：删除历史实验骨架 `cs_faq`（适配器、manifest、测试与开发库记录）；新增 `subscription_manage 1.0.0`（`list/get/create/update/set_enabled/disable`，`data_scope=self`，权限 `subscription:manage`）与 `notification_push 1.0.0`（`send_test/retry_delivery/get_delivery`，`data_scope=self`，权限 `notification:push`）。
- 安全与幂等：两个 Skill 入参不含 `webhook/secret/text/channel/recipient`；输出、预览与审计只含掩码与交付字段，不泄漏密文。`subscription_manage create` 只复制当前用户既有订阅的加密投递配置（无可用目标返回 `NEED_DELIVERY_TARGET` 且不落库），`subscriptions.request_key` 与 `(user_id, request_key)` 唯一索引保证同用户重复请求返回既有订阅；`update` 不允许换投递目标；写动作 `confirm=false` 只返回 `NEED_CONFIRMATION` + 预览。`notification_push send_test` 只发固定模板，同 `request_key` 幂等不重发，同订阅 60 秒冷却返回 `RATE_LIMITED`，使用 `trigger_type=TEST` 合成运行且不在订阅运行列表展示；`retry_delivery` 仅对 `FAILED` 且所属运行 `DELIVERY_FAILED` 的投递生效，复用 `claim_delivery`/`deliver_delivery`（测试投递走 `deliver_test_delivery`），`SUCCEEDED` 返回 `ALREADY_DELIVERED`、`SENDING` 返回 `IN_PROGRESS`、`attempt_count>=10` 返回 `ATTEMPT_LIMIT`。
- 权限与暴露边界：`registry.py` 改为 `ROLE_PERMISSIONS`（`USER`：`news:search/subscription:manage/notification:push`；`SERVICE`：`news:search`；`ADMIN` 全部）；新增 `is_mcp_callable`，MCP `skill_list` 过滤 `data_scope=self` 与 `SERVICE` 无权限 Skill，`skill_invoke` 调用两个新 Skill 返回 40302；REST `/api/v1/skills/{id}/invoke` 以 USER JWT 可成功调用且仅操作本人数据。
- 迁移：`ensure_runtime_schema` 补齐 `subscriptions.request_key` 列与 `ux_subscriptions_user_request_key` 唯一索引，开发库迁移已校验。
- 验证：新增 `backend/tests/test_subscription_skills.py` 12 项全离线用例（列表/详情隔离与掩码、create 复制配置与审计脱敏、无目标 `NEED_DELIVERY_TARGET`、越权来源 `NOT_FOUND`、`request_key` 幂等、update 重算与 disable 保留历史、确认门无写库、send_test 成功/幂等/冷却、retry_delivery 仅失败可重试且成功后不重发、并发两次 retry 仅发送一次、MCP 过滤与拒绝、REST USER 调用与 `user_id=None`/无权限拒绝）；更新 `test_skill_registry.py`/`test_skill_api.py` 移除 `cs_faq` 断言并改测新 Skill/权限；后端全量 **`146 passed in 25.98s`**（工作流专项 12、订阅专项 12、P1 专项 12）。开发库清理后 `skills` 为 `news_search 1.0.0`、`subscription_search 1.0.1`、`subscription_manage 1.0.0`、`notification_push 1.0.0`；知识库校验为 49 篇 / 137 切片（无种子来源）。未做真实飞书调用与真实 Ollama 搜索；发送路径在测试中使用替身。

### 1.10 P2 Agent Runtime 专项（2026-12-20）

- 实现：`app/agent/intent.py` 规则意图路由（`SUBSCRIPTION / UNSUPPORTED / NEWS`）；`app/agent/runtime.py` 订阅/推送多步工具循环（最多 6 轮、整体 120 秒、工具来自按 `ROLE_PERMISSIONS` 过滤的 Skill Registry、`news_search` 强制 `ingest=false`）；`app/api/agent.py` 三个接口；`agent_runs` 表；前端 `ChatView.vue` 默认关闭的智能体模式开关、步骤时间线、待确认卡片与历史恢复。
- 护栏：坏 JSON 重试 1 次后 `FAILED`；重复 `(tool, 规范化参数)` 记 `DUPLICATE_CALL`；敏感参数键拒绝；工具异常/超时作为观察结果反馈模型；写操作（`subscription_manage create/update/set_enabled/disable`、`notification_push send_test/retry_delivery`）首次强制 `confirm=false` 进入 `WAITING_CONFIRMATION`，模型自填 `confirm=true` 也被改写；确认后重放同一 `tool+arguments`；取消或新要求清空 pending。
- 测试：新增 `backend/tests/test_agent_runtime.py` 12 项，全部使用脚本化假模型/临时库离线的用例：意图规则与拒绝不调模型、NEWS 委托不重复落库、多步预览/确认/取消、模型自填确认被改写与审计 `false`、重复调用去重、非法 JSON 重试与连续失败降级、6 轮 `MAX_ROUNDS`、工具超时反馈、REST 运行与本人隔离、越权/归档会话在创建运行记录前拒绝、ADMIN 按 ID 读取。
- 结果：`python -m compileall -q app` 退出码 0；`pytest -q` → 160 passed（适配器迁入 `scripts/adapter.py` 后全量复测 **`160 passed in 31.74s`**）；前端未改动，沿用此前通过的 `npm run build`。
- 边界：未做真实 Ollama 智能体多步对话与浏览器点击确认/取消端到端演示；测试会写入 `data/logs/mcp_audit.jsonl`，不得把测试日志作为验收证据；`agent_runs` 由 `create_all` 建表，未写独立迁移脚本。

### 1.11 Skill 包结构向主流规范靠拢（2026-12-20）

- 变更：将 `backend/app/skills/manifests/*.json` 迁移为 `backend/app/skills/packages/<skill_id>/{SKILL.md,manifest.json}`，并进一步把 4 个适配器 `app/skills/*.py` 迁入各包 `scripts/adapter.py`（`entry` 改为 `app.skills.packages.<skill_id>.scripts.adapter:run`，4 个内置 Skill 版本统一升至 `1.1.0`）。`SKILL.md` 采用主流 Agent Skills 的 YAML frontmatter（必填 `name`、`description`，可选 `metadata`/`compatibility`/`license`）+ Markdown 正文；`manifest.json` 为可执行契约（版本、入口、Schema、权限、超时、示例）。
- 校验：新增 `backend/app/skills/package.py`，校验 frontmatter 合法、`name` 2～64 且为小写字母/数字/连字符/下划线、`description` 非空且 ≤1024、正文非空、目录名 = `name` = `manifest.skill_id`、`SKILL.md` 与 manifest 的 `description` 一致；不合法抛 `400/40002`。
- 运行时：`SkillRegistry` 维护 `SkillPackage` 缓存，`list_skills()`/`get_skill()` 返回的字典附加 `instructions`；`app/agent/runtime.py` 在系统 Prompt 的工具说明中注入 `instructions`，使模型能看到 `SKILL.md` 的使用说明与确认约束。后续将 4 个适配器迁入各包 `scripts/adapter.py`，`manifest.entry` 改为 `app.skills.packages.<skill_id>.scripts.adapter:run`，内置版本统一升至 `1.1.0`。
- 验证：新增/更新 `test_skill_registry.py` 2 项用例（内置 4 个包均符合布局且正文可读取；缺 `SKILL.md`、`name` 不一致、缺 `description` 均被拒绝），并在 `test_agent_runtime.py` 断言系统 Prompt 包含 `SKILL.md` 正文；后端全量 **`160 passed in 32.28s`**，`compileall` 退出码 0。前端无改动，沿用此前通过的 `npm run build`。

### 1.12 智能体模式实测修复（2026-12-21）

- 问题：真实提问“帮我建立一个关于小米公司的消息订阅”在智能体模式下连续三次 `subscription_manage` 报“参数无效”，模型仍声称已创建；核查数据库无该订阅。
- 根因：模型将可选整数参数 `copy_delivery_from_subscription_id` 传为 `null` 导致 JSON Schema 校验失败；`final_answer` 未校验工具执行结果，写操作失败后仍被当作成功总结。
- 修复：Runtime 调用前删除非必填字段的 `null`（必填字段仍校验）；`final_answer` 前检查最后一步状态与写操作结果，未成功则标记 `FAILED` 并回答“本次操作未完成”，不写会话消息；系统 Prompt 增加不得编造成功与可选参数省略的约束；参数校验失败时记录字段路径；`iter_skill_packages()` 跳过 `__pycache__` 与隐藏目录。
- 测试：新增可选 `null` 清理并进入确认预览、写操作无效后禁止声称成功 2 项，工具超时用例调整期望为 `FAILED`；Agent Runtime 专项 14 项，后端全量 **`162 passed, 3 warnings in 31.77s`**，`compileall` 通过。

### 1.13 重启后模型输出格式异常修复（2026-12-21）

- 问题：重启后端复测智能体模式时报“模型输出格式异常，已停止本次运行”，运行 `FAILED` 且无工具步骤。
- 根因：注入系统 Prompt 的 `SKILL.md` 示例为裸 arguments（`{"action":"create",...}`/`{"action":"list"}`），模型照抄示例输出，而 Runtime 原解析器只接受 `{"action":"tool","tool":...,"arguments":{...}}` 包装。
- 修复：Prompt 明确说明示例须包装为工具调用；`_parse_action` 按可用工具 `action` 枚举唯一映射裸 action 到对应工具（并兼容合法 `{tool, arguments}`）；`_final_answer_failure_reason` 在没有任何写步骤时拦截“已创建/已发送”等成功声明；解析失败在 `state.errors` 记录最多 300 字原始输出摘要；新增裸 action 示例反推与无工具声称创建失败 2 项用例。
- 验证：Agent Runtime 专项 16 项，后端全量 **`164 passed in 26.71s`**，`compileall` 通过；真实 Ollama `qwen3.5:9b` 单次调用经 `_call_llm_json` 正确解析为 `subscription_manage create` 工具调用（未写库/未发消息）。

### 1.14 订阅彻底删除功能（2026-12-21）

- 背景：订阅页面只有停用没有删除，测试订阅会不断累积。
- 实现：新增 `services/subscriptions.py::delete_subscription`，在同一事务删除订阅及其全部 `deliveries`、`subscription_runs` 记录；存在 `RUNNING` 运行或 `SENDING` 投递时返回 409 拒绝删除。REST 改为 `DELETE /subscriptions/{id}` 彻底删除，新增 `POST /subscriptions/{id}/disable` 保留原停用语义；`subscription_manage` 升至 `1.2.0` 并新增 `delete` 写动作（`confirm=false` 只返回预览，`confirm=true` 才删除），Agent Runtime 的 `WRITE_ACTIONS` 纳入 `delete`；前端订阅卡片新增“删除”按钮与二次确认，明确提示会同时删除全部运行/投递记录且不可恢复。
- 验证：新增 REST 级联删除断言、Skill 删除确认/越权/级联清理测试、Agent 删除确认门测试；后端全量 **`166 passed in 30.71s`**，`compileall` 与前端 `npm run build` 通过。

### 1.15 智能体订阅调度时间纠偏（2026-12-22）

- 问题：智能体模式输入“每天早上 9 点推送”，确认创建后订阅的 `schedule_type/schedule_expr` 实际为 `interval/1d`，`next_run_at` 是对话时间 + 1 天；核查 `agent_runs` id=6/7 与 `subscriptions` id=4 确认，根因是示例只展示 `interval 1d` 导致 9B 模型照抄。
- 修复：新增 `services/schedule.py` 解析常见中文固定时刻（每天/每周/每月、上午/下午/晚上、`9点`/`9点半`/`09:30` 与简单中文数字），Runtime 在 `subscription_manage create/update` 前确定性改为 Cron（按 APScheduler `0=周一…6=周日`）；`subscription_manage` 升至 `1.3.0`，Schema 与 `SKILL.md` 明确 `interval`（从当前时刻起算间隔）和 `cron`（固定时刻）的区别并更新示例；预览/结果增加 `schedule_label` 中文计划；前端修正“每周一 09:00”预设为 `0 9 * * 0` 与星期显示。
- 验证：新增 `test_schedule_parser.py` 16 项与 Agent Runtime 创建/修改纠偏 2 项；后端全量 **`184 passed in 33.88s`**，`compileall` 与 `npm run build` 通过；本机 Ollama 未启动，未做真实模型/浏览器端到端复测。

## 2. 评测集

### 2.1 规模与构成

- 最终规模：150~200 题/任务；
- 商业资讯约 40%，竞品分析约 30%，渠道分析约 20%，订阅与推送任务约 10%；
- 其中约 15%~20% 为「无法回答/证据不足」题；
- 题型：事实查询、摘要、竞品/渠道对比、多跳、对话追问、无法回答、定时触发与投递；
- 保留约 20% 作为最终质量抽查，不用来反复调参，减少过拟合。

### 2.2 文件格式（JSONL）

路径建议：`business_qa_v1.jsonl`、`competitor_analysis_v1.jsonl`、`channel_analysis_v1.jsonl`、`subscription_tasks_v1.jsonl`，均放在 `backend/app/eval/datasets/`。

```json
{
  "id": "news-001",
  "scene": "BUSINESS_INFO",
  "question": "最近一周新能源行业有哪些重要融资事件？",
  "reference_answer": "……",
  "gold_doc_ids": ["12", "45"],
  "gold_chunk_ids": ["301", "302"],
  "answerable": true,
  "question_type": "summary",
  "difficulty": "medium",
  "source_date": "2026-12-10"
}
```

字段说明：

- `reference_answer` 为人工撰写的参考答案或评分要点，不要求与模型逐字一致；
- `gold_doc_ids` / `gold_chunk_ids` 用于检索指标；
- `answerable=false` 的题没有最终答案，评价重点为是否拒答或明确说明证据不足；
- 每题至少由一人复查：问题是否清晰、引用文档是否确实包含答案。

竞品任务在同一 JSONL 规范上增加 `competitors`、`dimensions`、`time_range` 和 `gold_cells`，用于评价矩阵而不只评价最终文字：

```json
{
  "id": "competitor-001",
  "scene": "COMPETITOR_ANALYSIS",
  "question": "对比宁德时代和比亚迪最近一个月的产品、融资和渠道动作",
  "competitors": ["宁德时代", "比亚迪"],
  "dimensions": ["product", "financing", "channel"],
  "time_range": "month",
  "gold_cells": [
    {"entity": "宁德时代", "dimension": "product", "gold_doc_ids": ["45"], "answerable": true},
    {"entity": "比亚迪", "dimension": "financing", "gold_doc_ids": [], "answerable": false}
  ],
  "answerable": true,
  "question_type": "competitor_comparison",
  "difficulty": "medium"
}
```

竞品子集应包含双实体默认三维度、3～4 实体、可选维度、部分证据缺失、全部无证据、实体不足、搜索失败、时间未知和追问继承实体等类型；`answerable=false` 的单元格用于检查系统能否明确缺失，而不是要求必须生成对比结论。

### 2.3 数据与评测集管理

- 评测集版本化：`v1`、`v2`，改动时记录原因；
- 原始数据、清洗结果、评测集与结果均保留生成日期和配置；
- 不把评测集内容拼进训练数据（本项目不微调，仅需避免检索泄露）；
- 评测题来源于对已采集文档的阅读理解，避免直接复制原问题。

## 3. 指标定义

### 3.1 检索指标

| 指标 | 定义 | 用途 |
|---|---|---|
| Recall@K | 前 K 个结果包含的 gold chunk 比例 | 衡量召回覆盖 |
| MRR | 第一个相关结果的倒数排名均值 | 衡量排序质量 |
| nDCG@10 | 按相关性衰减的排序指标 | 衡量整体排序 |
| 延迟 | 单题检索耗时（不含生成） | 衡量成本 |

### 3.2 生成指标

| 指标 | 评估方式 |
|---|---|
| 答案正确性 | 对参考答案要点逐条判定，比例计算；抽样人工复核 |
| 忠实度/faithfulness | 回答中的陈述是否能被本次检索片段支持 |
| 引用精确率 | 引用片段是否真的支持相邻回答/整条回答 |
| 引用覆盖率 | 需要证据的关键结论是否都有引用 |
| 不可回答拒答率 | 无答案题是否明确拒答或说明证据不足 |
| 幻觉率 | 回答中出现无依据的事实或错误引用 |

建议用外部较强模型做批量初评，再人工复核 30%~50% 样本；论文中说明评审模型与人工复核方式。若只使用本地 9B/4B 作评审，必须说明其局限。

### 3.3 Agent 与工作流指标

| 指标 | 定义 |
|---|---|
| 意图识别准确率 | 场景/工作流路由是否正确 |
| 工具选择准确率 | 是否调用正确工具、参数是否正确 |
| 任务成功率 | 是否完成用户目标（按任务清单判定） |
| 平均轮数/工具调用次数 | 衡量 Agent 效率 |
| 超时/失败率 | 工具超时、模型失败、达到最大轮数比例 |
| 竞品/渠道分析完成率 | 是否覆盖指定实体和维度，形成有证据的对比报告 |
| 事实与推断区分正确率 | 是否把公开证据支持的事实、缺失信息和模型推断正确区分 |
| 定时触发准确率 | 到点任务是否按时区触发，是否漏跑或重复运行 |
| 增量去重正确率 | 已推送资料是否被正确过滤，新资料是否遗漏 |
| 第三方投递成功率 | 报告是否被目标平台接收，失败是否可见且只重试投递 |
| 重复推送率 | 调度重启、网络重试或手动重复触发造成的重复消息比例 |
| 动态 Skill 接入 | 不修改核心代码新增 Skill 的成功率、耗时、调用成功率 |

竞品分析额外记录以下单元格指标：

| 指标 | 定义 |
|---|---|
| 实体提取准确率 | 提取实体与人工指定实体完全一致的任务比例；实体不足时不得发起搜索 |
| 单元格证据覆盖率 | 可回答 `gold_cells` 中取得正确证据的比例，分实体和维度统计 |
| 实体归属精确率 | 矩阵证据确实属于该实体的比例，重点检查同名、简称和交叉报道 |
| 跨实体错配率 | 把企业 A 的事实或引用归到企业 B 的单元格比例 |
| 缺失处理正确率 | 不可回答单元格是否正确标记缺失/失败，且未生成无依据否定结论 |
| 单元格引用精确率 | 引用是否支持所在实体、维度和相邻结论 |
| 搜索预算遵守率 | 搜索次数是否不超过配置，超预算是否在搜索前明确拒绝 |

### 3.4 系统指标

| 指标 | 说明 |
|---|---|
| P50/P95 延迟 | 端到端与首 token 延迟分开记录 |
| 吞吐 | 每秒完成请求数（压测时） |
| 限流命中率 | 超过阈值时返回 429 的比例与正确性 |
| 错误率 | 模型/工具/数据库错误比例 |
| 账本一致性 | 余额总和与流水是否一致；并发后余额是否非负 |
| 预扣正确性 | 失败请求是否回滚、是否多扣/少扣 |
| 资源占用 | GPU 显存、RAM、CPU 在单请求/并发下的大致使用量 |

### 3.5 部署指标

- 本地模型：显存占用、首 token 延迟、生成速度（tokens/s）、并发 1 下吞吐；
- 外部 API：首 token 延迟、总延迟、单位调用成本（按实际计费或估算）；
- 质量：在相同评测子集上的正确性与引用表现；
- 记录硬件限制与不可比因素（网络、服务端负载等）。

## 4. 实验矩阵

| 编号 | 实验 | 变量/对照组 | 评测集 | 主要指标 |
|---|---|---|---|---|
| E1 | 检索方案对比 | BM25；向量；混合（RRF）；混合+重排 | 150~200 题中可回答部分 | Recall@5/10、MRR、nDCG@10、延迟 |
| E2 | RAG 对生成效果的影响 | 纯 LLM；RAG（向量）；RAG（混合+重排） | 取 100~150 题 | 正确性、忠实度、引用指标、拒答率 |
| E3 | Agent/工作流效果 | 直接 LLM；Agent+工具；不同 Prompt/工作流；动态 Skill 接入演示 | 商业资讯 20 题 + 竞品/渠道 20 题 | 成功率、工具选择、轮数、实体/维度覆盖、引用质量 |
| E4 | 系统与额度 | 并发 50/100；不同限流阈值；预扣/结算/回滚路径 | 压测脚本 | P95、429 正确性、错误率、账本一致性 |
| E5 | 部署对比 | 本地 Qwen3.5-9B Q4_K_M；外部 Qwen3.8-Flash/Max；必要时 Qwen3.5-4B | E2 子集 | 延迟、tokens/s、成本、质量、显存 |
| E6 | 知识库优先 vs 搜索兜底 | KB-only；KB+百度/360 爬虫搜索兜底；仅百度、仅 360、百度优先 360 兜底；不同查询分类 | 含知识库外问题的评测子集 | 命中率、拒答率、引用精确率、端到端延迟、新增入库文档数 |
| E7 | 商业订阅与第三方投递 | cron/间隔；正常/错过运行；进程重启；搜索失败；分析成功但推送失败；重复重试 | 至少 20 个调度/投递任务，含至少一种真实平台 | 触发准确率、增量去重、投递成功率、重复推送率、恢复正确性 |
| E8 | 竞品证据矩阵（目标实验） | 普通整问 RAG；分实体×维度检索；后者去除实体门或维度门 | 竞品分析子集，含部分缺失与交叉报道 | 单元格覆盖、归属精确率、跨实体错配率、缺失处理、引用质量、搜索次数 |

实验优先级：

1. **必做**：E1 的 BM25/向量/混合、E2 的纯 LLM 与 RAG、E3 的工具调用与动态 Skill 演示、E4 的额度与并发一致性、E7 的一种真实平台订阅投递与幂等验证；
2. **目标做**：重排效果、E5 本地与 API 对比、Agent 不同路由策略对比、E8 竞品证据矩阵消融、三种通知平台对照；
3. **时间不足可降级**：重排细节、额外工作流与通知平台数量，但不放弃 E1/E2/E3 的基本对比、E4 的正确性验证和 E7 的一种平台闭环。

## 5. 结果记录模板

目录建议：

```text
backend/app/eval/
  datasets/
    business_qa_v1.jsonl
    competitor_analysis_v1.jsonl
    channel_analysis_v1.jsonl
    subscription_tasks_v1.jsonl
  results/
    20270110_e1_retrieval/
      config.json
      raw.jsonl
      summary.csv
      notes.md
    run_agent/
      tasks.jsonl
      results.jsonl
```

每次实验至少保留：

- `config.json`：第 1 节的固定配置、日期、代码 commit；
- `raw.jsonl`：逐题原始输出、检索到的 chunk、引用、工具调用与 trace_id；
- `summary.csv`：按实验组的汇总指标；
- `notes.md`：异常、失败案例、临时改动与结论。

论文中的图表必须能追溯到某一次 `results/` 目录。

## 6. 有效性与风险说明

- 单机 8GB 显存限制实验规模；并发实验使用 Qwen3.5-4B 或外部 API，并明确说明；
- LLM-as-judge 有偏差，需人工抽样复核；
- 评测集规模有限，结论应表述为「在本数据集与本地部署条件下」；
- Prompt、切片和 top_k 都会影响结果，实验期间尽量固定并记录；
- 外部 API 结果可能随服务端模型版本变化，记录调用日期与模型名。

## 7. 理论章节需要回答的问题

1. RAG 相对纯 LLM 在商业资讯问答上是否减少事实错误、提升引用可靠性？
2. 混合检索与重排相对单一向量检索提升多少，延迟增加多少？
3. Agent 的工具调用是否提升竞品/渠道分析任务完成率和引用质量，失败主要来自哪里？
4. 动态 Skill 机制是否真的做到不改核心代码即可接入？
5. 本地 9B 部署在 8GB 显存下的质量与速度能否满足演示，和 Qwen3.8 API 相比差异如何？
6. Token 预扣/结算/回滚在并发下是否保持账本一致？
7. 持久化调度、增量游标和投递幂等能否在重启、错过运行及第三方失败后避免漏报和重复推送？

### 2026-12-22　Token 账本与 E4 前置实现

- 已实现 SQLite 事务版 Token 账本：`token_accounts`/`token_ledger`/`token_holds`、原子预扣、按实际 usage 结算、失败/取消回滚、管理员模拟充值幂等与对账接口；聊天 SSE、工作流 LLM 节点、Agent 工具循环全部接入，余额不足返回 HTTP 429 / code 42902；前端 `/account` 页可查看余额/流水，ADMIN 可模拟充值/对账。专项测试 9 项，后端全量 `193 passed in 42.26s`。
- E4 仍需补：50/100 并发压测脚本与结果目录（P95、429 正确性、错误率、账本一致性）、API 级 42901 限流与 `Retry-After`、Redis Lua 预扣对比、MySQL 8 验证。当前 12 线程并发预扣测试仅验证“余额不为负、活动预扣与冻结一致、流水可对账”。

### 2026-12-23　动态 Skill 接入实验前置

- 已实现能力：管理员 ZIP 上传在线安装/升级动态 Skill（校验路径穿越与包结构、源码级热加载、失败回滚）、卸载动态包、数据库化 USER/SERVICE 角色权限、MCP/Agent 工具清单动态联动、Agent 显式点名动态 Skill 进入工具循环；前端 `/skills` 管理页。
- 专项测试 5 项（`backend/tests/test_dynamic_skill.py`）：安装 → 升级热加载 → 卸载，ZIP 安全校验与版本冲突，角色权限与 MCP 动态联动，Agent 点名调用，管理接口鉴权；后端全量 `198 passed in 45.92s`。
- 论文第 5 章可复现实验建议：准备一个只读“文本统计/格式转换”类最小 Skill ZIP，记录安装耗时、升级后首次调用是否执行新代码、未授权 USER 的 403、授权后成功调用、停用/卸载后的拒绝调用；实验结论需如实说明当前为显式点名路由而非通用 LLM 自由选工具，且无沙箱隔离。
