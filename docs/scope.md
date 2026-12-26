# 范围声明（Scope Statement）

> 项目：商业资讯与客户服务的 Agent 系统开发  
> 版本：v1.19　日期：2026-12-23  
> 技术路线：Python 单栈  
> 目标硬件：RTX 4060 Laptop 8GB 显存 / 16GB 内存  
> 默认决策：不接入真实支付；只保留 Token 账本与模拟充值  
> 依据：毕业设计任务书《商业资讯与客户服务的 Agent 系统开发》

## 1. 项目目标

1. 保留任务书“商业资讯与客户服务”名称，但根据指导老师 2026-12-19 的说明，将“客户服务”解释为**面向企业用户的商业信息与分析服务**，不是传统售后 FAQ、订单查询或工单客服。
2. 完成商业资讯、竞品分析、渠道分析三类核心场景的 Agent Skill 与工作流集成，并支持订阅后的定时分析和第三方消息推送。
3. 支持动态接入其他类别 Skill，新增 Skill 不修改 Agent 核心代码。
4. 支持多工作流开发与应用，工作流可配置、可追踪、可恢复。
5. 完成大模型部署、向量数据库、MCP 接口服务的实现与实验。
6. 完成公开数据采集、清洗、入库和 RAG 检索增强问答，形成可复现的毕业设计系统与论文。

### 1.1 业务口径与边界

- **商业信息**：行业、企业、融资、产品、政策、市场等公开资讯的检索、摘要和追踪。
- **竞品分析**：围绕用户指定的竞争企业、产品和时间范围，收集公开证据，对产品动态、价格、融资、渠道和市场动作进行带引用对比；事实与模型推断分开表述。
- **渠道分析**：围绕电商、内容、社交或自有渠道，比较渠道规则、用户触达、费用、内容形式和公开趋势，不承诺获取未授权的内部经营数据。
- **商业订阅**：用户保存主题、竞品/渠道、分析维度、频率、时区和推送目标；系统到点执行相应工作流，去重后生成报告并记录投递结果。
- **第三方接入**：通过飞书、钉钉或企业微信的机器人 Webhook/官方授权接口发送结果。MVP 只要求真实接通其中一个平台，其余通过统一适配器扩展，不绕过平台鉴权。

## 2. 必做范围（MVP）

| 模块 | 必做内容 | 验收标准 |
|---|---|---|
| 数据采集与清洗 | 仅以百度、360 搜索引擎爬虫（`SEARCH_PROVIDER=crawl`、`SEARCH_ENGINES=baidu,so360`，百度优先、360 兜底）为通用搜索入口，不使用搜索 API 或元搜索服务；按查询意图动态发现公开网页；商品／电商问题先按平台选择器路由到京东、淘宝／天猫、拼多多，再做平台域名限定的公开检索（平台官方 API 作为后续可替换适配层，需授权）；保留原始快照及竞品、渠道、时间和来源元数据；知识库只保留通用搜索按需入库资料（固定来源种子批次已移除，截至 2026-12-20 搜索入库 35 篇），目标扩展至 500~2000 篇 | 原始数据可回溯；清洗、去重、切片、向量化脚本可重复运行；知识库不命中时触发搜索补全，百度/360 无可用结果时非商品问题降级到中国新闻网/钛媒体固定站点按关键词查找并入库，两个固定站点也无匹配时说明“检索暂时失败”；平台检索排除店铺、评价、百科、广告页并保留平台字段 |
| 商业分析数据 | 竞品、渠道和商业资讯公开资料；为分析任务保存实体、渠道、时间范围、证据和分析维度，不再建设 mock 订单/工单库 | 关键结论可回溯到公开文档和 chunk；事实、缺失信息与推断可区分 |
| RAG 问答 | 向量检索、流式输出、引用来源、多轮会话 | 引用可定位到文档和 chunk；多轮上下文可用 |
| 检索增强（实验必需） | BM25、向量、RRF 混合；重排作为目标项 | 给出检索对比实验；若进度落后，优先保 BM25/向量/混合，重排可降级 |
| Skill 机制 | manifest 注册、版本管理、权限、启停、JSON Schema 参数校验 | Skill Registry 可通过配置注册和启停 Skill |
| Agent 业务 Skill | 核心为 `news_search`、`competitor_search`、`channel_search`（至少 3 个）；`subscription_manage`、`notification_push` 作为订阅推送能力 | 每个 Skill 有输入输出契约、超时、调用日志和测试；订阅与推送按用户隔离并保证幂等 |
| 动态 Skill | 不改 Agent 核心代码，接入一个新 Skill | 现场演示：新增 manifest/适配器后即可调用，并通过 MCP 暴露 |
| 多工作流 | 至少 2 条：现有 `business_news`、新增 `competitor_analysis`；目标增加 `channel_analysis` 和 `subscription_digest` | 工作流状态持久化；支持条件分支、重试和人工节点；竞品/渠道报告有证据矩阵和实际引用 |
| 商业订阅与调度 | 订阅增删改查、启停、立即执行、cron/间隔、时区、下次执行时间、去重游标、失败重试和运行历史 | 到点只触发一次；重启后订阅仍在；手动执行可验收；重复资料不重复推送 |
| 第三方通知 | 统一通知接口，飞书/钉钉/企业微信至少真实接通一种；支持文本摘要、来源链接、签名/密钥保护和投递记录 | 测试消息与一次真实分析报告推送成功；失败可见且可重试，不重复轰炸用户 |
| MCP 服务 | MCP Server 暴露 Skill 工具；MCP Client 或外部客户端调用 | MCP Inspector 或外部客户端调用成功；有 API Key、调用审计、工具级限流 |
| Agent 运行时 | 意图路由、工具调用循环、最大轮数、超时、异常兜底 | 超过轮数或工具失败时可停止/降级，不无限循环 |
| 平台基础 | JWT 登录、会话、消息、Token 余额/流水、预扣/结算/回滚、Redis 限流 | 并发下余额不为负；预扣失败回滚；429 生效；账本与余额可对账 |
| 前端 | 登录、对话（流式/引用/场景切换）、订阅与推送配置、管理后台（Skill、工作流、账本） | 可演示即时分析，以及创建订阅 → 手动触发 → 第三方接收报告的闭环 |
| 评测与可观测 | 150~200 题/任务评测集；trace_id、检索日志、工具调用日志、模型与 Prompt 版本、调度和投递记录 | 能复现论文中的实验结果；每次定时运行和投递可追踪 |
| 部署 | MySQL/Redis 用 Docker（限制内存）；Ollama 原生；Chroma 嵌入式；单实例持久化调度器；项目 README | 新机器按文档可启动并跑通一次对话和一次手动订阅推送 |

## 3. 加分项（时间允许再做）

- BM25 + 向量 + RRF + cross-encoder 重排的完整对比实验。
- 本地 Qwen3.5-9B（必要时 4B）与外部 Qwen3.8-Flash/Max 的延迟、质量、成本对比。
- 飞书、钉钉、企业微信从“至少接通一个”扩展到三个，并增加富文本卡片或交互按钮。
- 日报、周报、专题追踪、报告导出和订阅推荐。
- 模拟充值与每日账本对账任务。
- 简单的监控/统计页面。

## 4. 明确不做（写入论文「未来工作」）

- 传统售后客服 FAQ、订单查询、物流、工单和转人工不作为本期核心验收内容；历史实验骨架 `cs_faq` 的适配器、manifest、测试与开发库记录已于 2026-12-20 删除。
- 微信支付、支付宝、Stripe 等真实支付；退款、发票、结算、第三方分成。
- 第三方 OAuth（微信、Google 等）登录；飞书/钉钉/企业微信接入只用于消息投递，不等于接入其组织通讯录或登录体系。
- 竞品或渠道的内部经营数据、非公开财务数据、实时全量销量等未授权数据；不得把公开搜索推断写成确定事实。
- 音乐场景、开放 API 商业化、对象存储 OSS、多租户。
- Kubernetes、服务网格、复杂微服务拆分、灰度发布和多实例分布式调度。
- 大模型微调（任务书未要求，时间不足则不做）。

## 5. 约束与假设

- 单卡 8GB：本地 Qwen3.5-9B 使用 Q4_K_M、上下文 4096、应用层并发限制为 1；显存不足时降级 Qwen3.5-4B；Embedding/重排放 CPU。
- 16GB 内存：Chroma 嵌入式；MySQL 限内存 1GB、Redis 限内存 256MB；不部署 Milvus、Elasticsearch 或 K8s。
- 数据合规：只采集公开或授权内容，遵守 robots.txt、站点条款、搜索服务条款与各平台规则；不绕过登录、验证码或平台授权；控制频率；保留来源与时间；平台适配层不得伪造价格、库存、销量或竞品动作。
- 第三方通知只向用户明确配置的地址发送；Webhook 和签名密钥不得出现在日志、引用或前端回显中，推送必须有幂等键、频率限制和失败记录。
- 定时调度首期只支持单后端实例；通过数据库唯一键和执行租约避免重复触发，不引入 Kafka、Quartz 集群或独立调度平台。
- 真实支付不接入：Token 是算力/费用模拟单位；充值由管理员模拟入账。
- 并发与压测实验使用 Qwen3.5-4B 或外部 API；本地 9B 只做单请求质量与部署验证。
- 模型选型（2026-12 更新）：本地主模型 Qwen3.5-9B，开发/兜底 Qwen3.5-4B；Qwen2.5 不再作为主模型；云端 API 用 Qwen3.8-Flash/Max 做对比与评审。
- 实验期间固定模型版本、Embedding 版本、Prompt 版本、chunk 策略与检索参数，记录在实验配置中。

## 6. 进度关卡

| 日期 | 关卡 | 未通过时的处理 |
|---|---|---|
| 2026-12-31 | 数据可检索；30 篇文献；论文目录完成 | 减少数据源，不减少文献 |
| 2027-01-31 | ≥3 个商业 Skill、≥2 条分析工作流、MCP 外部客户端调通；至少一种第三方推送跑通手动订阅闭环 | 暂停管理后台、混合检索等加分项，先补核心；三平台全接入可降级为一个 |
| 2027-02-28 | 150~200 题评测集；第 1~3 章初稿；功能冻结 | 功能冻结不可突破，未完成功能转「未来工作」 |
| 2027-03-31 | 实验完成；第 4~5 章初稿；演示视频 | 优先保证实验与论文，砍非核心页面 |

## 7. 范围变更规则

1. 新增功能必须先更新本文件，并说明替换掉了哪些工作。
2. 每次只做一条主线：数据与 RAG → Skill/Agent → 工作流/MCP → 平台与额度 → 实验。
3. 2027-02-28 后不再新增功能，只做修复、稳定化、评测与论文。
4. 论文写作与开发并行：每个月底检查一次进度关卡。

## 8. 变更记录

### 2026-12-17　数据源改为通用搜索工具（种子知识库条款已被 2026-12-20 变更取代）

- 原“接入 2 个合法、公开、易抓取的商业资讯源”改为通用搜索工具层：默认抓取 360 搜索公开结果页（`SEARCH_PROVIDER=crawl`，无需 API Key）；也可切换 `SEARCH_PROVIDER=serpapi` 调用 Google 与百度。查询分类器按商业资讯、公司研究、市场研究、商品／电商、客服、通用查询等意图选择检索词与搜索引擎。
- 知识库优先：先做向量检索；未命中时才执行查询分类 → 搜索引擎检索 → 公开网页抓取 → 正文提取 → 去重 → 入库 → 回查知识库并回答；所有来源保留标题、来源、链接、发布时间与原始快照。
- 现有 200 篇中国新闻网／钛媒体真实资讯保留为种子知识库（**已被 2026-12-20 变更取代：种子文档已从知识库移除，仅搜索入库资料保留，见 §8**）；`backend/app/rag/collectors.py` 作为历史种子采集器和站点适配器保留，不再作为主要数据入口。
- 国内电商平台内容通过通用搜索公开检索发现并抓取公开页面（默认 360；可选 SerpAPI 的 Google／百度）；需要登录、验证码、反爬绕过或平台专属授权的数据不在本期范围。默认爬虫搜索无需 Key；切换到 SerpAPI 但未配置 `SERPAPI_API_KEY` 时，搜索补全返回“未配置”，知识库本身仍可用，不伪造搜索结果。
- 实测边界：Google 在当前网络连接失败，百度、搜狗搜索页触发验证码，直接抓取电商结果页多为 JS/验证码壳，因此爬虫模式只支持 360；需要 Google／百度官方结果时切换 SerpAPI。
- 本变更不降低 Agent／MCP 闭环要求：后续仍按 ≥3 个 Skill、≥2 条工作流、MCP 外部客户端调通关卡推进；具体接口与实现见 `docs/architecture.md`。

### 2026-12-18　电商平台适配层（公开搜索兜底）

- 按用户选择，电商类查询不再只走通用公开检索，而是先按查询意图选择平台，再在该平台的域名范围内用现有搜索后端（默认 360 爬虫，可选 SearXNG／SerpAPI）做公开检索；本期实现平台注册表、平台选择、商品 URL 过滤和结果元数据（`platform`），先覆盖京东、淘宝／天猫、拼多多。
- 替换关系：2026-12-17 变更中“电商内容通过通用搜索发现、不预置固定平台”改为“平台选择器 + 平台域名限定检索 + 平台过滤”；资讯类查询仍走原有通用搜索，未删除通用搜索兜底。官方开放平台／联盟 API 适配器作为后续替换项，不在本期实现（需要开发者账号、授权，部分需要企业资质）。
- 平台检索只抓取公开页面：京东排除 `club.jd.com` 评价页等，淘宝排除 `bk.taobao.com` 百科页等，拼多多排除广告落地页和 APP 下载页；只保留商品详情 URL。拼多多在 360 公开索引下几乎没有商品详情结果，可能返回 0 条，需官方 API 或另行提供数据；不得绕过登录、验证码或平台风控。
- 本期不实现实时价格、SKU、库存、销量等结构化商品数据，也不承诺价格时效；商品数据存储结构留到后续（关系库先保留标题、来源、URL、发布时间与正文；平台字段的保存位置见下条）。
- 2026-12-18 补充：当前“平台字段”保存在搜索结果与工具调用日志中，关系库文档表保留标题、来源、URL、发布时间和正文，尚未增加独立的平台列；平台商品详情页抓取失败时，长度达到阈值的搜索摘要可作为受限证据入库并在来源标注“（搜索摘要）”，摘要不足则按无证据拒答。官方开放平台／联盟 API 留作后续替换项（需要授权）。
- 不减少原有 RAG、Agent、MCP 范围；验收目标不变。具体实现与边界见 `docs/architecture.md` 和 `backend/README.md`。

### 2026-12-18　抓取增强：无头浏览器渲染回退

- 普通 HTTP 抓取只得到 JS 壳、正文不足或进入频控页时，新增无头浏览器渲染回退：使用本机已安装的 Edge/Chrome（由 `SEARCH_BROWSER_CHANNEL` 指定），默认采用移动端上下文和无头模式；浏览器渲染仍遵守 robots.txt，只访问公开页面并控制频率。
- 浏览器返回登录页、验证码页、频控页或内容不足时视为失败，不绕过登录、验证码或平台风控；浏览器不可用或渲染后仍失败时，继续使用长度达标且注明“（搜索摘要）”的搜索结果摘要作为受限证据。
- 新增参数：`SEARCH_BROWSER_ENABLED`、`SEARCH_BROWSER_CHANNEL`、`SEARCH_BROWSER_TIMEOUT_SECONDS`、`SEARCH_BROWSER_WAIT_MS`、`SEARCH_BROWSER_MAX_PAGES`、`SEARCH_BROWSER_MOBILE`；依赖 `playwright`，没有可用本机浏览器的环境可执行 `playwright install chromium`。
- 实测：京东移动商品页可以渲染取得商品正文并入库；京东桌面商品页会跳频控页，淘宝/天猫商品页会跳登录页，仍不能以浏览器回退替代官方开放平台/联盟 API。当前后端 73 项测试通过（2026-12-18）。

### 2026-12-18　检索决策：每轮重新判断是否检索（种子与失败回退条款已被 2026-12-20 变更取代）

- 本节取代 2026-12-17 变更中“知识库优先、未命中时才搜索”的固定顺序。每轮用户问题都重新判断：商品/电商问题不再直接由旧知识库片段作答，必须重新检索；非商品问题只有知识库最高相似度达到强阈值 `RAG_KB_STRONG_SCORE`（默认 0.66）才直接回答，否则继续搜索补全。
- 商品/电商问题继续区分两类：具体商品、价格、对比查询走平台适配层（京东、淘宝/天猫、拼多多）；“卖什么”“好卖”“哪个好用”等商品发现/选购类查询不做平台 `site:` 限定，直接走通用搜索，避免因商品详情页 URL 过滤而丢掉第三方选品文章。平台检索没有商品结果时自动回退通用搜索。
- 固定来源采集器仍只作为种子数据（**已被 2026-12-20 变更取代：种子文档已移除，固定站点仅在百度/360 无可用结果时作为降级查找来源，见 §8**）；通用搜索仍是可插拔提供方（默认 360 爬虫，可选 SerpAPI、SearXNG）。360 返回“访问异常”页面时视为搜索失败并显式记录，搜索失败会在 Prompt 中告知模型；非商品问题在百度/360 与平台检索均无可用结果时，转入中国新闻网/钛媒体固定站点按关键词查找文章并入库回查（2026-12-20 修正），两个固定站点也无匹配时才说明“检索暂时失败”，不再把失败伪装成“没有相关资料”。
- 验证：新增强阈值、商品跳过知识库、低置信度触发搜索、平台空结果回退通用搜索、商品发现查询分类、360 访问异常识别和失败提示测试；后端 80 项测试通过（2026-12-18）。真实 360 访问在多次探测后出现访问异常，需要冷却后复测，不绕过验证码或平台风控。

### 2026-12-18　百度官方网页搜索提供方（已由 2026-12-19 变更取代）

- 当日曾新增百度千帆官方 API 适配；用户随后明确选择不使用搜索 API，因此该实现、配置和测试已由 2026-12-19 的纯爬虫方案替换，不再作为当前项目能力或交接依据。

### 2026-12-19　默认改为百度无 Key 爬虫，360 兜底

- 按用户选择，移除百度官方 API 适配，新增 `BaiduCrawlProvider` 并接入现有 `CrawlSearchProvider`。默认 `SEARCH_PROVIDER=crawl`、`SEARCH_ENGINES=baidu,so360`、`COMMERCE_SEARCH_ENGINES=baidu,so360`，不需要搜索 API Key；百度报错、安全验证、无结果或链接无法解析时继续尝试 360。
- 百度适配解析公开 HTML 中的 `div.result`、标题、摘要、来源和相对发布时间；对 `www.baidu.com/link?...` 最多跟随 3 次跳转，取得原网页 URL，复用现有去重、平台过滤、抓取、入库、回查和 MCP 链路。结果数量由本地截取，不传非标准 `rn` 参数。
- 本节是对第 5 节通用 robots 约束的明确实验性例外：百度 `robots.txt` 禁止通用爬虫，用户选择 HTML 爬虫不代表该限制消失。实现只用于低频公开搜索，不绕过验证码、登录或访问控制；文章正文抓取仍执行原有 robots 检查。部署或正式实验前须重新评估站点条款和合规要求。
- 2026-12-19 真实命令 `python -m app.search.service "人工智能 融资" --engines baidu --per-engine 3` 返回 3 条百度结果，包含解析后的原网页 URL；这不构成持续可用保证。离线测试覆盖 HTML 解析、跳转链、跳转上限、去重、安全验证、HTTP 错误、提供方分发与百度失败后 360 回退。

### 2026-12-19　搜索层缩减为仅百度、360 爬虫

- 按用户要求，删除第三方搜索 API 与自建元搜索提供方及其配置、测试、部署样例和独立部署文档。此前变更记录中出现的这些可选路径均已被本节取代，不再是当前项目能力或配置依据。
- 当前只保留 `crawl` 搜索提供方，以及 `baidu`、`so360` 两个引擎；兼容的提供方别名也只映射到同一个爬虫实现。百度优先，失败或无结果时继续 360，不调用任何搜索 API。
- 本次缩减只针对搜索提供方，不删除项目自身的登录、聊天 REST 接口、模型服务配置或 MCP 服务，也不改变平台选择、网页抓取、正文入库、知识库回查等后续链路。
- 缩减后后端 82 项测试通过；搜索爬虫、百度失败回退、引擎去重、网页抓取与 MCP 回归测试保留。

### 2026-12-19　Skill Registry 第一版与两个业务 Skill

- 新增 `skills`、`skill_versions`、`tool_calls` 表，实现 manifest 注册、版本切换/回滚、启停、权限检查、JSON Schema 输入输出校验、超时和调用审计。启动时从 `backend/app/skills/manifests/` 加载清单，新增适配器与清单不需要修改 Agent 核心；重启不会覆盖管理员停用状态。
- （历史记录，已被后续口径取代）首批接入 `news_search`、`cs_faq`：资讯搜索复用纯百度/360 爬虫与可选抓取入库；FAQ 只检索 `customer_service`、`faq`、`product_faq` 分类的本地文档。当前业务 Skill 数为 2，尚未达到至少 3 个的关卡；FAQ 100～300 条语料、订单与工单 Skill 仍需后续补齐。2026-12-20 已删除 `cs_faq`，当前业务 Skill 为 `news_search`、`subscription_search`、`subscription_manage`、`notification_push` 共 4 个。
- REST 提供列表、详情、注册、启停、版本、回滚、调用与审计接口；MCP 新增 `skill_list`、`skill_invoke` 通用入口。管理操作需要 ADMIN，普通 USER 只能查看和调用启用项。
- 当前聊天仍使用原 RAG 编排，尚未接入完整 Agent 多步工具循环；该阶段的工作流仍未实现。新增 13 项离线测试后，后端共 95 项测试通过。

### 2026-12-19　商业资讯工作流第一版，客户服务暂缓

- 按用户“优先推进商业资讯设计”的要求，新增独立 `business_news` 工作流，不改动已验收的原 SSE 搜索与聊天主链路。客户服务本阶段暂缓，不等同于从任务书或最终范围中永久删除；当时 `cs_faq` 骨架保留（2026-12-20 已删除），FAQ、订单和工单数据/Skill 不在本次实现范围内。
- 新增 `workflows`、`workflow_versions`、`workflow_runs` 表和轻量执行器，支持 `start`、`skill`、`condition`、`llm`、`human`、`end` 节点，以及定义校验、版本注册、每节点状态持久化、条件分支、按节点配置重试、失败状态和运行记录查询。Skill 调用审计可关联 `run_id`。
- `business_news` 固定调用 `news_search`，参数为 `limit=3`、`ingest=true`：搜索 → 抓取正文/受限摘要 → 去重入库 → 回查证据 → 有证据时生成带引用回答；无证据时走独立结束节点，不调用模型。这里的工作流明确入库，与独立 Skill 默认 `ingest=false` 的安全预览行为不冲突。
- 新增 `POST /api/v1/workflows/business_news/run` 非流式接口及工作流列表、详情、注册、校验和运行记录接口。`conversation_id` 只关联运行记录，不自动创建聊天消息；原 `/chat/stream` 未自动路由到 Registry/Workflow，其 `run_id` 仍为 `null`，完整 Agent 工具循环尚未实现。
- 新增 6 项离线工作流测试后，后端共 101 项测试通过，`compileall` 与前端生产构建通过。测试使用搜索和模型替身；真实百度/360 + 正文入库 + Ollama 的在线端到端验收尚未执行，不能据离线结果声称在线验收完成。
- 下一步优先做商业资讯工作流的真实搜索与 Ollama 在线验收，再推进 Agent 多步工具循环和评测；至少两条工作流及至少三个业务 Skill 的原有最终关卡仍保留，客户服务何时恢复由后续排期决定。

### 2026-12-19　指导老师澄清“客户服务”为商业信息、竞品、渠道与订阅服务

- 本节取代此前“传统客服暂缓、恢复后补 FAQ/订单/工单”的排期理解。项目任务书名称不变，但核心业务口径调整为面向企业用户的商业信息与分析服务：商业资讯、竞品分析、渠道分析、商业订阅及第三方消息推送。传统售后 FAQ、订单、物流、工单和转人工不再属于本期必做范围。
- 新增核心 Skill 设计 `competitor_search`、`channel_search`，与现有 `news_search` 组成至少三个商业 Skill；分析报告由 `competitor_analysis`、`channel_analysis` 工作流完成，避免把“资料检索”和“多步骤报告生成”混为一个工具。`subscription_manage`、`notification_push` 用于订阅和投递。
- 新增 `subscription_digest` 目标流程：读取订阅 → 按时间游标检索增量资料 → 去重 → 调用资讯/竞品/渠道分析 → 生成带引用摘要 → 第三方推送 → 保存运行与投递记录。MVP 只要求飞书、钉钉、企业微信三者之一真实接通，统一适配器保留其余平台扩展。
- 调度采用单实例、数据库持久化方案，支持 cron/间隔、时区、启停、立即执行、下次执行时间、失败重试和幂等；不以内存定时器作为唯一存储，不在本次文档变更中创建任何真实定时任务或第三方推送。
- 现有 `cs_faq` 代码当时暂时保留为历史实验骨架（2026-12-20 已删除），不再作为核心业务 Skill 验收依据；本次仅修改设计、接口、数据、实验和交接文档，不删除或修改代码，不声称竞品、渠道、订阅或第三方推送已经实现。
- 后续顺序调整为：完成 `business_news` 在线验收 → 实现竞品检索 Skill 与竞品分析工作流 → 渠道分析 → 订阅调度与至少一种第三方推送 → Agent 自动路由与评测。

### 2026-12-19　商业资讯工作流 1.1.0：相关性追问与短期记忆

- 原 SSE `/chat/stream` 已会把既有会话最近 6 条非空问答交给模型，但外部检索只使用当前问题；本次不修改这条已验收链路，只增强独立 `business_news` 工作流。
- `business_news` 升级为 `1.1.0`，新增 `start → memory → retrieve` 的记忆节点。传入会话时默认读取最近 6 条非空 user/assistant 消息，每条最多 1500 字；无会话时保持无状态。
- 相关性采用轻量可解释规则：明确指代、纯省略追问直接视为依赖上下文；其他候选追问在排除“介绍一下”等通用前缀后计算字符二元组 Dice 系数，达到 0.35 且带追问语气才启用上下文。相关追问拼接上一轮用户问题作为检索背景，无关新问题的检索词和模型上下文均不受旧对话影响。该实现不是语义查询改写模型，复杂隐喻、跨多轮实体对齐仍需后续评测和增强。
- 工作流定义新增 `persist_conversation=true`。传入本人 ACTIVE 会话且运行成功时写入本轮 user/assistant 消息，无证据固定回答也保存；失败、持久化异常和人工等待不写半截消息。归档会话拒绝运行，会话归属继续按用户隔离。
- 商业资讯专项测试增至 12 项，后端全量 107 项通过，`compileall` 和前端生产构建通过；均为离线搜索/模型替身回归，真实百度/360 + Ollama 在线端到端验收仍是下一步，不改动 360 搜索核心代码。

### 2026-12-19　商业资讯验收确认与竞品分析 MVP 设计

- 用户已确认 `business_news 1.1.0` 在线验收无问题，本阶段商业资讯工作流视为用户验收通过；验收 run_id 和结果快照未随反馈提供，后续交接时可补充归档。
- 下一阶段确定为 `competitor_search 1.0.0` 与 `competitor_analysis 1.0.0`。MVP 只比较 2～4 个明确企业，默认产品、融资、渠道三个维度；不自动猜测竞品，不处理复杂集团/品牌/型号实体对齐。
- 检索按“实体 × 维度”生成查询，默认 6 次、最多 12 次顺序调用百度/360 爬虫；超预算在搜索前提示缩减范围。每个单元格最多选 1 条证据，要求同时通过实体与维度归属校验，避免把其他公司的资料错配到当前公司。
- 工作流复用 `memory`、Skill、条件分支和消息持久化，新增实体不足与无证据分支；有任意合格证据时允许生成部分报告，但每个缺失单元格必须区分 `MISSING`、`SEARCH_FAILED` 和 `DATE_UNKNOWN`，不得编造否定事实或自动评选全面领先者。
- 新 `competitor_analysis_v1` Prompt 输出分析范围、对比表、有证据的关键异同、缺失与异常；引用仍只保留正文实际使用项。MVP 不新增数据库表，矩阵存入运行状态，文档复用知识库。
- 本轮仅完成设计和文档更新，未新增 Skill、工作流定义、Prompt 或测试，不得描述为竞品功能已实现。下一步按 `docs/architecture.md` 第 5.3.1 节实施并先完成离线测试，再做真实在线验收。

### 2026-12-20　订阅并发与幂等加固（P0，单进程）

- 实现：`subscription_runs.active_key` 活动运行唯一占坑（`RUNNING` 写入 `str(subscription_id)`，终态/中断恢复清空，唯一索引 `ux_subscription_runs_active_key`）；`execute_subscription` 捕获唯一约束冲突回滚并返回 409/40902，定时执行在占坑成功同一事务中推进 `next_run_at`；`deliver_delivery` 通过 `claim_delivery` 原子 CAS 抢占发送权（`PENDING/FAILED → SENDING` 且 `attempt_count+1`），并发重试只发送一次，未抢到返回 409/40903；`backend/app/db/migrations.py::ensure_runtime_schema` 在 `init_db()` 幂等补列/建索引。
- 边界：替代 2026-12-19 节中“无数据库级执行租约、投递级互斥锁、并发手动执行可能重复分析、并发重试可能重复发送”的当前限制；但仍只允许单后端实例运行（无跨进程租约/分布式锁）、无自动退避重试与严格 exactly-once，`SENDING` 阶段崩溃无法确认送达。
- 验证：后端 135 项离线测试通过（订阅专项 12 项，新增并发手动执行、并发投递重试、`claim_delivery` 语义、`active_key` 唯一约束与终态清空用例）；开发库迁移校验通过（`active_key` 列与唯一索引存在，历史记录未改动）；未做 MySQL/多进程并发压测与真实飞书验收，真实投递/调度证据仍待补齐。
- 现状备注：知识库清理后为 35 篇 / 85 切片，2026-12-20 13:33 CST 快照因真实对话检索增长至 46 篇 / 125 切片（无种子来源，SQLite 与 Chroma 一致）。
- 本变更不改变 1/31 范围关卡要求（≥3 个商业 Skill、≥2 条分析工作流等），竞品/渠道暂缓是否覆盖关卡仍需与指导老师确认。

### 2026-12-20（修正）　固定站点降级链路：本地知识库 → 百度/360 → 中国新闻网/钛媒体

- 口径澄清（取代下一节中“搜索失败降级本地知识库”的实现）：检索顺序为“先查本地知识库（强命中才直接回答）→ 未命中/置信度不足则百度优先、360 兜底的通用搜索（搜索后入库并回查）→ 百度、360 与平台检索都没有可用结果时，非商品问题到中国新闻网、钛媒体固定站点按查询关键词查找公开文章并入库回查”。不再使用本地知识库低置信度旧片段兜底（误加的 `kb_fallback` 标记已从检索编排、Prompt、对话接口、工作流与 Skill 中撤回）。
- 固定站点降级实现：新增 `backend/app/rag/fixed_sites.py`，复用既有站点解析器读取中国新闻网滚动新闻列表与钛媒体 RSS、首页/栏目页；`jieba` 抽取查询关键词并去除疑问/意图/泛化词，标题+正文至少命中 60% 关键词才算相关（默认每站最多入库 2 篇、列表 2 页、超时 12 秒，参数 `FIXED_SITE_FALLBACK_ENABLED` 等）；命中文章以来源“中国新闻网（站内检索）”/“钛媒体（站内检索）”入库并限定新文档回查；`tool_calls` 记录 `fixed_site_search`。仅访问公开列表 / RSS / 栏目页 / 正文页，不访问 robots 禁止路径，不绕过登录、验证码或频控。
- 边界：商品/价格类查询不走固定站点降级；搜索被禁用（`SEARCH_ENABLED=false`）或两个固定站点也无匹配时，返回 `mode=none` 并回答“检索暂时失败”；`business_news` 工作流经 `news_search(ingest=true)` 自动复用固定站点降级；订阅增量检索 `subscription_search`/`subscription_digest` 不降级。
- 验证：后端 131 项离线测试通过（新增固定站点检索 7 项、编排降级 6 项，含种子移除幂等与不误删“（站内检索）”文档）；在线冒烟“人工智能 融资 最新消息”从钛媒体 RSS 命中 1 篇候选（未写入开发库），中国新闻网滚动列表可访问但该查询无匹配；未重跑真实百度/360 整链、Ollama 与飞书。README、backend/README、data/README、architecture、experiments、thesis-outline、api、architecture-v2.html、handoff 已按本口径统一。
- 本变更不改变 1/31 范围关卡要求（≥3 个商业 Skill、≥2 条分析工作流等），竞品/渠道暂缓是否覆盖关卡仍需与指导老师确认。

### 2026-12-20　知识库仅保留搜索入库资料（降级口径已被同日修正取代）

> 说明：本节“知识库仅保留搜索入库资料”的清理决定继续有效；其中“搜索失败降级本地知识库（`mode=kb_fallback`）”的降级实现已被同日修正取代，当前规则以上一节为准。

- 本节取代 2026-12-17 变更中“现有 200 篇中国新闻网／钛媒体真实资讯保留为种子知识库”的口径：按要求从开发库删除剩余固定来源种子文档（中国新闻网 5 篇 + 钛媒体 5 篇，共 10 篇、47 个切片/向量），知识库只保留通用搜索历次入库的文档（2026-12-20 实测 35 篇文档 / 85 个切片，SQLite 与 Chroma 一一对应）。原始种子快照 `data/raw/news/` 与 `data/raw/real_news.jsonl` 仅作历史存档与论文复现材料保留，不参与检索；`backend/app/rag/collectors.py` 仅作为历史采集器、站点适配器与 `--remove-seed` 清理工具保留，不再向当前知识库批量写入种子批次。
- 检索降级（历史记录，已被取代）：~~外部搜索失败、被禁用或没有取得可用片段时，非商品问题降级检索本地知识库已有资料（`mode=kb_fallback`）……~~ 现改为百度/360 与平台检索无可用结果时降级到中国新闻网/钛媒体固定站点查找并入库。
- 验证：清理后 SQLite `documents=35`、`chunks=85`、Chroma 85 向量一一对应；最新测试基线为 131 项（见上一节）。
- 本变更不改变 1/31 范围关卡要求（≥3 个商业 Skill、≥2 条分析工作流等），竞品/渠道暂缓是否覆盖关卡仍需与指导老师确认。

### 2026-12-19　订阅摘要推送后端 MVP 实现与验收边界

- 已完成 `subscription_search 1.0.0`、`subscription_digest 1.0.0`、订阅 CRUD、interval/cron 时区调度、立即执行、运行与投递记录、失败投递重试、15 秒数据库轮询和飞书自定义机器人投递；投递配置使用 Fernet 加密，接口只返回掩码。实现文件见 `docs/handoff.md` 第 14 节。
- 开发环境使用 SQLite 新增 `subscriptions`、`subscription_runs`、`deliveries` 三张表；仍不支持 MySQL/Redis、Token 额度与账本、管理后台。
- （历史记录，当前限制已被 2026-12-20 并发加固节更新）当前仅支持 `topic_type=NEWS`、`delivery_channel=feishu`，且调度器只允许单后端实例运行。当时没有数据库级执行租约、投递级互斥锁和自动退避重试；并发手动执行可能重复分析，并发重试可能重复发送，`SENDING` 阶段崩溃无法确认送达，不能承诺 exactly-once。
- （历史记录）当前离线结果为订阅专项 8 项、后端全量 115 项；后续已于 2026-12-20 完成并发加固（135 项）、P1 Skill（146 项）并删除了 `cs_faq`。订阅前端页已实现（2026-12-19 追加，路由 `/subscriptions`），并完成 Edge 无头浏览器冒烟测试（虚拟 Webhook，未向真实飞书发送）；用户已口头确认订阅真实验收，但 `SCHEDULED` 运行与重启恢复脱敏证据仍待归档；Agent 多步工具循环尚未完成。
- 本轮不改动竞品/渠道分析的暂缓决定；上述真实飞书/调度脱敏证据及 Agent 工作完成后，再按 `docs/handoff.md` 第 14.7、16.2.2 节归档验收。

### 2026-12-20　P1 订阅/推送 Skill、角色权限与 `cs_faq` 删除

- 删除历史实验骨架 `cs_faq`（`backend/app/skills/cs_faq.py`、`manifests/cs_faq.json`、相关测试与开发库 `skills`/`skill_versions`/`tool_calls` 记录），传统 FAQ、订单、工单不纳入本期核心。
- 新增 `subscription_manage 1.0.0`（`subscription:manage`，`data_scope=self`）与 `notification_push 1.0.0`（`notification:push`，`data_scope=self`）：只操作当前登录用户本人订阅/投递记录，入参不含 Webhook/密钥/任意文本或接收人；写动作 `confirm=false` 只返回预览、`confirm=true` 才执行；`create` 只复制本人既有加密投递配置且无可用目标返回 `NEED_DELIVERY_TARGET`，`subscriptions.request_key` 保证同用户创建幂等；`send_test` 固定模板 + 60 秒冷却 + `request_key` 幂等，`retry_delivery` 仅对 `FAILED` 生效并复用 `claim_delivery` CAS。
- 权限模型：`USER` 可调用 `news:search`、`subscription:manage`、`notification:push`；`SERVICE`（MCP）仅有 `news:search`；`ADMIN` 放行全部。MCP `skill_list` 过滤 `data_scope=self` 与无权限 Skill，因此不暴露两个新 Skill，`skill_invoke` 调用返回 40302；REST `/api/v1/skills/{id}/invoke` 以 USER JWT 可调用。
- 验证：后端 146 项离线测试通过（新增 P1 专项 12 项：本人隔离/掩码、复制投递配置与审计脱敏、无目标/越权、`request_key` 幂等、update/disable、确认门、`send_test` 幂等与冷却、失败重试、并发重试只发一次、MCP 过滤、REST 调用与无身份/无权限拒绝）；开发库迁移校验 `subscriptions.request_key` 列与 `ux_subscriptions_user_request_key` 索引就绪；未做真实飞书发送与真实 Ollama/搜索。
- 本变更不改变 1/31 范围关卡口径：当前商业 Skill 为 4 个（`news_search`、`subscription_search`、`subscription_manage`、`notification_push`），其中 `subscription_search` 是订阅增量证据采集器；竞品/渠道暂缓是否覆盖分析工作流/竞品渠道 Skill 要求仍需与指导老师确认。

### 2026-12-20　P2 Agent Runtime 多步工具循环与智能体模式

- 新增 `backend/app/agent/runtime.py`、`backend/app/agent/intent.py`、`backend/app/api/agent.py`、`agent_runs` 表（`create_all` 自动建表）与前端“智能体模式”开关（默认关闭，关闭时保持原 `/chat/stream` SSE 行为）。
- 范围：规则意图路由 `SUBSCRIPTION / UNSUPPORTED / NEWS`；`NEWS` 委托既有 `business_news` 工作流（会话消息由工作流写入，不重复落库）；`UNSUPPORTED`（竞品/渠道对比类）固定回答暂未开放，不调用模型与工具；`SUBSCRIPTION` 进入最多 6 轮、整体 120 秒的工具循环，工具来自 `SkillRegistry` 并按角色权限过滤，`news_search` 在 Agent 直调时强制 `ingest=false`。
- 护栏：写操作（`subscription_manage create/update/set_enabled/disable`、`notification_push send_test/retry_delivery`）首次强制 `confirm=false` 进入 `WAITING_CONFIRMATION`，返回掩码预览；用户下一条明确同意后以 `confirm=true` 重放同一 `tool+arguments`；取消或新要求清空 pending。重复调用、敏感参数键、非法 JSON、工具异常/超时均按设计降级并写入运行状态/审计。
- 接口：`POST /api/v1/agent/run`、`GET /api/v1/agent-runs/{run_id}`、`GET /api/v1/agent-runs`；运行记录本人隔离，ADMIN 可按 ID 读取；越权/归档会话在创建运行记录前返回 404/409。
- 验证：后端 158 项测试通过（新增 `test_agent_runtime.py` 12 项离线专项），`compileall` 与前端构建通过（含最后一次 `ChatView.vue` 小改后重跑）；未做真实 Ollama 智能体多步对话与浏览器端到端确认/取消演示；竞品/渠道检索与分析仍仅为设计，不在本次范围变更内。
- 现状备注：P1 之后的既有待办（真实飞书 `SCHEDULED`/重启恢复脱敏证据归档）仍保留；P3 评测集、Token 额度/账本与 Redis/MySQL 仍为后续范围。

### 2026-12-20　Skill 包结构向主流 Agent Skills 规范靠拢

- 将 `backend/app/skills/manifests/*.json` 迁移为 `backend/app/skills/packages/<skill_id>/{SKILL.md,manifest.json}`：`SKILL.md` 使用 YAML frontmatter（`name`、`description`、可选 `metadata`）与 Markdown 正文说明何时使用、动作、约束、示例；`manifest.json` 保留本系统执行契约（入口、Schema、权限、数据范围、超时、示例），版本号不变。
- 新增 `app/skills/package.py` 做包校验（目录名 = `name` = `skill_id`、两处 `description` 一致、正文非空、长度与字符集限制）；Registry 将 `SKILL.md` 正文作为 `instructions` 附加到 Skill 字典并注入 Agent 系统 Prompt；未改数据库已有 `skill_versions` 记录与停用状态。
- 验证：后端 160 项测试通过（新增/更新 Skill 包布局与非法包拒绝用例 2 项），`compileall` 通过；前端未改动。未改变业务 Skill 行为、权限模型或 MCP 暴露范围。

### 2026-12-20　Skill 适配器迁入包目录 `scripts/adapter.py`

- 4 个内置 Skill 的 Python 适配器从 `backend/app/skills/*.py` 迁入 `backend/app/skills/packages/<skill_id>/scripts/adapter.py`，各包新增 `__init__.py` 与 `scripts/__init__.py`；`manifest.json` 的 `entry` 改为 `app.skills.packages.<skill_id>.scripts.adapter:run`。
- 因入口契约变化，4 个内置 Skill 版本统一升至 `1.1.0`（`news_search`、`subscription_search`、`subscription_manage`、`notification_push`）；`SkillManifest` 只接受位于 `app.skills.packages.<module>.scripts.<module>` 的入口，包加载器进一步要求入口属于当前 Skill 包；业务逻辑、权限模型、确认门与 MCP 暴露范围未变。
- 验证：后端全量 `160 passed in 31.74s`（含 Skill 包布局测试断言 `scripts/adapter.py` 存在且 `entry` 指向本包）；`compileall` 通过；前端未改动。

### 2026-12-21　智能体模式实测问题修复

- 问题：真实提问创建“小米公司动态追踪”订阅时，可选参数 `copy_delivery_from_subscription_id=null` 导致 `subscription_manage` 参数校验失败，模型随后在工具未成功的情况下回答“已创建”。
- 修复：Agent Runtime 调用前清理非必填字段的 `null`；`final_answer` 前校验最后一步与写操作结果，未成功则置为 `FAILED` 并如实说明“本次操作未完成”，不写会话消息；系统 Prompt 增加不得声称未成功操作完成的约束；Skill 参数校验错误附带字段路径；Skill 包扫描跳过 `__pycache__`/隐藏目录。
- 验证：Agent Runtime 专项增至 14 项，后端全量 `162 passed in 31.77s`，`compileall` 通过；未做重启后的真实浏览器端到端复测。

### 2026-12-21　重启后模型输出格式异常修复（SKILL.md 裸 action 示例兼容）

- 问题：重启复测时运行 `FAILED`、无步骤，提示“模型输出格式异常”。复现确认模型照抄 `SKILL.md` 中 `{"action":"create",...}`/`{"action":"list"}` 这类裸 arguments 示例，而 Runtime 只接受 `{"action":"tool","tool":...,"arguments":{...}}` 包装。
- 修复：系统 Prompt 说明 SKILL.md 示例须包装为工具调用；`_parse_action` 按可用工具的 `action` 枚举唯一映射裸 action 到对应工具，并兼容合法 `{tool, arguments}`；没有任何写步骤时拦截 final_answer 的“已创建/已发送”等成功声明；解析失败在 `state.errors` 保留最多 300 字符原始输出摘要；新增裸 action 示例反推与无工具声称创建失败测试。
- 验证：后端全量 `164 passed in 26.71s`（Agent Runtime 专项 16 项），`compileall` 通过；真实 Ollama 单次调用经 `_call_llm_json` 正确解析为 `subscription_manage create` 工具调用；尚未做重启后的浏览器端到端点击验收。

### 2026-12-21　订阅彻底删除功能

- 背景：订阅目前只能停用，测试/废弃订阅不断累积，需要可彻底清理且不可恢复的删除能力。
- 实现：新增 `delete_subscription` 事务删除订阅及其全部运行、投递记录；执行中（`RUNNING`）或投递中（`SENDING`）拒绝删除并返回 409。REST 改为 `DELETE /subscriptions/{id}` 彻底删除，新增 `POST /subscriptions/{id}/disable` 保留原停用语义；`subscription_manage` 升级至 `1.2.0` 并新增确认门保护的 `delete` 动作，Agent Runtime 将 `delete` 纳入写操作；前端订阅卡片新增“删除”按钮、二次确认和提示。
- 验证：新增 REST、Skill 与 Agent 删除用例；后端全量 `166 passed in 30.71s`，`compileall` 通过，前端 `npm run build` 通过。删除仅处理本人订阅，越权返回 `NOT_FOUND`/404。

### 2026-12-22　智能体订阅调度时间纠偏（`subscription_manage 1.3.0`）

- 问题：用户在智能体模式要求“每天早上 9 点推送”，模型返回 `schedule_type="interval"`、`schedule_expr="1d"`，确认后下次运行变成对话时间 + 1 天，而非次日 09:00。
- 修复：新增 `backend/app/services/schedule.py` 将常见中文固定时刻解析为 Cron；Agent Runtime 在 `subscription_manage create/update` 调用前用当前用户消息做确定性纠偏；`subscription_manage` 升至 `1.3.0`，manifest Schema 与 `SKILL.md` 明确固定时刻必须用 Cron 并更新为“每天 9 点 → `0 9 * * *`”示例；预览与确认结果返回中文 `schedule_label`；前端“每周一”预设与星期显示改为 APScheduler 语义（0=周一，6=周日）。
- 边界：解析器只处理常见单时刻中文表达，“每天 9 点和 18 点”这类多时刻要求不猜测；历史按 `interval/1d` 创建的订阅不会自动改写。验证：后端全量 `184 passed in 33.88s`（调度解析 16 项、Agent 专项 19 项），`compileall` 与前端 `npm run build` 通过；开发库已注册 `subscription_manage 1.3.0`；未执行真实 Ollama 与浏览器端到端复测（当时本机 Ollama 未启动）。

### 2026-12-22　Token 账本与额度控制（SQLite 事务版）

- 背景：平台基础与 E4 实验要求 Token 余额/流水、预扣/结算/回滚、并发下余额不为负、账本可对账；此前只有消息 token 计数，无账户与额度门。
- 实现：新增 `token_accounts`、`token_ledger`、`token_holds` 表与 `services/token_ledger.py`，以数据库事务条件 `UPDATE` 原子预扣（SQLite/MySQL 可运行，不依赖 Redis），按实际 usage 多退少补结算，失败/取消整笔回滚，管理员模拟充值幂等，流水/余额/冻结/活动预扣对账。新用户注册赠送 `INITIAL_TOKEN_GRANT`（默认 100000），单次 LLM 调用按 `llm_num_ctx + llm_max_tokens` 保守预扣。聊天 SSE（创建消息前拦截，余额不足 429/42902 不落消息）、工作流 `llm` 节点、Agent 工具循环均已接入；新增 6 个账户/管理端接口，前端新增 `/account`“账户与额度”页（ADMIN 可充值、看流水、对账）。
- 边界：Redis Lua 预扣与 API 级 42901 限流、MySQL 8 迁移与 50/100 并发压测仍未实现/验收；真实 Ollama 与浏览器端到端扣费/充值复测未执行。
- 验证：新增 `test_token_ledger.py` 9 项（含 12 线程并发预扣仅 3 次成功），后端全量 `193 passed in 42.26s`，`compileall` 与 `npm run build` 通过。

### 2026-12-23　动态 Skill 接入与角色权限动态化

- 背景：新增 Skill 原本必须部署包目录并重启后端，`ROLE_PERMISSIONS` 硬编码，无法在线接入“其他类别 Skill”并授权。
- 实现：`skills/lifecycle.py` 支持 ADMIN 上传 ZIP 在线校验（路径穿越/加密/类型/体积/数量）、安装/递增版本升级/卸载，源码级编译加载适配器并清理旧模块缓存，无需重启；内置包禁止覆盖与卸载，失败自动恢复原包。新增 `skill_role_policies` 表与 `/skills/permissions`、`/skills/roles/{role}/permissions`，USER/SERVICE 权限可动态配置并立即作用于 Skill 调用、MCP `skill_list` 与 Agent 工具清单。Agent 新增 `SKILL` 显式点名路由；前端新增 `/skills` 管理页。
- 边界：动态 Skill 运行于 FastAPI 进程内，不是安全沙箱，仅安装可信包；版本回滚仍只切 manifest，不隔离历史适配器文件；Agent 仅支持点名触发，未实现任意问题的通用 LLM 工具路由。真实浏览器上传/真实 Ollama 多步对话未复测。
- 验证：新增 `test_dynamic_skill.py` 5 项，后端全量 `198 passed in 45.92s`，`compileall` 与 `npm run build` 通过。

### 2026-12-24　Agent 动态 Skill 自动路由

- 背景：此前动态 Skill 只有在用户明确点名 `skill_id` 或名称时才会进入 `SKILL` 工具循环；上传多个 Skill 后，普通自然语言请求不会自动选用。
- 实现：在 `NEWS` 规则分支且用户存在已授权动态 Skill 时，先调用一次轻量 LLM 路由，从候选列表（`skill_id/name/description/instructions 截断/input_fields`）中选择 0～3 个；命中进入原 `SKILL` 6 轮工具循环且只暴露所选 Skill，未命中、非法/未授权 ID、非 JSON 或模型失败回退 `business_news`。路由调用复用 Token 预扣/结算/回滚并计入 `state.usage`，路由结果写入 `state.route`（`mode/candidate_skill_ids/selected_skill_ids`）；无动态 Skill 候选时不调用路由。
- 边界：自动路由只覆盖动态上传 Skill，不改变订阅、竞品拒绝与 `business_news` 资讯工作流；尚未在真实 Ollama 上评估多 Skill 路由准确率，不做跨 Skill 任务分解。
- 验证：新增 2 项离线测试（未点名自动路由并调用、非法选择回退 NEWS 且累计路由用量），后端全量 `200 passed in 49.75s`，`compileall` 通过。

### 2026-12-24　外部 OpenAI 兼容 LLM 接入与 API 级限流

- 背景：模型网关此前只支持本地 Ollama，外部模型配置未接入；错误码 42901 限流只有约定未实现。
- 实现：`LLMGateway` 支持 `LLM_PROVIDER=auto/ollama/external`，外部 `/chat/completions` 非流式与 SSE 流式均接入，支持 Bearer API Key、超时、错误映射、`stream_options.include_usage` 和 usage 缺失时字符估算，调用方与 Token 账本不变。`core/rate_limit.py` 为进程内滑动窗口限流，聊天/工作流/Agent/立即执行订阅共用 `llm` 桶（默认 60 次/60 秒），超限返回 429/42901 + `Retry-After`，且在检索/扣费前拦截。
- 边界：未用真实外部 API Key 做在线联调；限流为单进程内存版，重启清零、多实例不共享；模型差异化计价与 Redis Lua/MySQL 尚未实现（模型差异化计价已于 2026-12-25 实现，见下节）。
- 验证：新增 `test_llm_gateway.py` 7 项与 `test_rate_limit.py` 3 项，后端全量 `210 passed in 48.21s`，`compileall` 通过。

### 2026-12-24　归档会话查看/恢复

- 背景：归档会话只能通过接口读取，前端没有查看或恢复入口。
- 实现：`GET /sessions?status=ACTIVE|ARCHIVED` 精确筛选；新增 `POST /sessions/{id}/restore`（幂等、仅本人、不修改 `updated_at`）。聊天页侧栏增加“最近会话/已归档”Tab，已归档会话可只读查看历史消息并一键恢复；归档查看时隐藏输入区、禁用推荐问题与待确认卡片，恢复后回到最近列表并可继续对话。
- 边界：归档列表最多加载前 100 条，暂无分页加载更多/搜索；无永久删除入口；未做真实浏览器点击复测。
- 验证：扩展 `test_auth_sessions.py` 会话流用例覆盖归档筛选、归档消息可读、越权恢复 404、恢复幂等与恢复后列表状态；后端全量 `210 passed in 47.54s`，`compileall` 与前端 `npm run build` 通过。

### 2026-12-25　模型差异化计价与模型配置管理

- 背景：本地 Ollama 与外部模型此前统一按总 Token 1:1 扣额度，无法区分模型成本，也没有管理员维护入口。
- 实现：新增 `model_configs` 表（`provider+model_name` 唯一，输入/输出倍率 `Numeric(10,4)` 范围 0～1000，启用状态与备注），`services/model_configs.py` 负责配置 CRUD、当前模型解析、计价计算与默认 1:1 回退；管理员接口 `GET/POST /api/v1/admin/models`、`PUT/DELETE /api/v1/admin/models/{model_id}`；聊天 SSE、工作流 LLM 节点、Agent 工具循环与自动路由统一按当前 `LLMGateway.provider/model` 倍率预扣与结算，SETTLE 流水备注记录计价公式，`TokenHold.actual_tokens` 记录折算后实际额度消耗；前端账户页 ADMIN 区块新增“模型计费配置”面板。
- 边界：模型提供方/模型名仍由环境变量与 `LLM_PROVIDER` 决定，配置表只控制计价与启停，不保存 API Key、不自动切换默认模型；未配置或停用回退 1:1。预扣上限仍依赖 `LLM_NUM_CTX + LLM_MAX_TOKENS`，真实外部长上下文可能触发结算补扣（受可用余额限制）；未用真实外部 API Key 联调，未做浏览器点击复测；Redis Lua 预扣/共享限流与 MySQL 迁移仍未实现。
- 验证：新增 `test_model_pricing.py` 4 项（管理员配置接口与当前模型解析、预扣与倍率计算、聊天 SSE 倍率结算、工作流与 Agent 倍率扣费）；后端全量 `214 passed in 52.53s`，`compileall` 与前端 `npm run build` 通过；测试副作用已恢复，开发库已创建 `model_configs` 表。

### 2026-12-25　订阅检索与飞书摘要质量优化（`subscription_search 1.2.0` / `subscription_digest 1.2.0`）

- 背景：真实订阅运行出现 `NO_CHANGE` 或飞书摘要没有实质内容：`subscription_search 1.1.0` 只看 `search_and_ingest` 的语义 Top-5 切片，本轮已入库但未进 Top-5 的新文章被丢弃；无发布时间或超出窗口的页面混在 Top-5 里；完整长主题（如“小米公司 最新新闻 动态 财报 产品发布”）召回旧闻、站点首页和聚合页，并曾触发 120 秒 `retrieve` 超时；模型在资料不足时输出“无法提取具体新增动态”仍被推送。
- 实现：新增 `backend/app/search/quality.py`：拆分核心主体+最多 1 个聚焦子查询（合并多个焦点以控制耗时）、jieba 主体/焦点关键词提取、对搜索结果按文章形态/站点质量/关键词命中/URL 日期线索排序并降权首页与低质站点；`orchestrator.search_and_ingest` 支持 `extra_queries`（搜索召回合并去重，不增加抓取名额）、`quality_rank` 与 `use_browser`（订阅场景关闭浏览器渲染回退，抓取失败继续用搜索摘要兜底）；新增 `search_fixed_sites_and_ingest` 供订阅在通用搜索没有新鲜相关候选时尝试中国新闻网/钛媒体兜底。
- `subscription_search 1.2.0`：从本轮 `web_fetch`/`kb_refresh` 工具调用收集全部候选文档 ID（不再只看 `outcome.chunks`），从数据库读取文档全部切片并按关键词命中挑选最多 3 个切片拼成证据内容（无数据库文档时回退 `outcome.chunks`，兼容离线替身）；按 `exclude_document_ids` 排除已推送、按 `lookback_days` 过滤超时效；无发布时间但本轮 45 分钟内新入库且命中主体词的文档可“首次发现”身份入选（`publish_time=null`）；相关性要求命中关键词，多段主题还要求主体关键词（如“小米公司 …”要求命中“小米”）；结果按相关性/时效排序最多 3 篇；输出 `diagnostics` 计数（候选、排除、超时效、时间未知、新鲜、不相关、相关、入选、固定站点兜底与查询词）。`crawler._extract_published` 增加 URL 日期兜底（`/2026/12/24/`、`/2026-12-24/`、`/20261224/`，按当天 23:59:59）。
- `subscription_digest 1.2.0` 与 `services/subscriptions.py`：摘要 Prompt 要求写出具体主体/动作/关键信息与引用，资料不足时只回答“本次没有可推送的实质新增信息。”；`_is_substantive_digest` 要求有有效 `[编号]` 引用且不是拒答/无实质措辞，否则记录 `NO_CHANGE`（`diagnostics.reason=NO_SUBSTANTIVE_DIGEST`）且不创建飞书投递；无候选的 `NO_CHANGE` 记录 `reason=NO_FRESH_RELEVANT_DOCUMENTS`；运行记录 `cursor_json.diagnostics` 持久化并通过 `run_dict` 返回 `diagnostics`；推送报告对无发布时间候选标注“发布时间：未知（首次发现）”；前端订阅页运行记录展示“检索诊断：候选 N 篇，超时效 N 篇…”。
- 验证：新增 `test_subscription_search_quality.py` 6 项（聚焦查询与主体词、搜索结果排序、全量入库文档全切片筛选非语义 Top-K、主体相关性过滤与固定站点兜底、额外子查询合并、URL 日期兜底）与 `test_subscriptions.py` 1 项（非实质摘要不投递），后端全量 `221 passed in 52.74s`，`compileall` 与前端 `npm run build` 通过；测试副作用 `data/logs/mcp_audit.jsonl` 已恢复。只读校验开发库既有文档：查询“新能源汽车行业最新动态”时 doc88（12-23）入选，doc89（无发布时间且非本轮入库）计为时间未知、doc90（12-10 超 7 天窗口）计为超时效，复现了原 `NO_CHANGE` 的直接原因。
- 边界：未重启后端并触发真实订阅做在线复测（需重启使内置 Skill/Workflow 同步为 `1.2.0`，再对“新能源汽车行业最新动态”或“小米公司动态追踪”点“立即执行”，重点检查 diagnostics 与飞书摘要）；订阅检索关闭浏览器渲染回退，依赖 JS 渲染的页面只能拿到搜索摘要；无发布时间的新文档只在入库后 45 分钟内可作“首次发现”候选；旧资料/无日期旧页面仍不进入摘要；固定站点兜底仍受站点公开列表/RSS 与关键词匹配限制；摘要空话/拒答判断为启发式（有效引用+拒答短语），极端措辞可能误拦或漏拦。

### 2026-12-25　管理员工作流管理页（第 35 节）

- 背景：工作流已有 `workflows/workflow_versions/workflow_runs` 与运行接口，但普通用户只能看已启用列表，管理员缺少查看停用工作流、版本历史、启停与全局执行记录的统一入口；前端也没有 `/workflows` 页面。
- 实现：`backend/app/workflows/registry.py` 新增 `list_admin_workflows`、`get_admin_workflow`、`set_workflow_enabled`、`activate_workflow_version`、`list_admin_workflow_runs`，补充版本状态/节点数/执行次数/最近运行摘要与用户名；`backend/app/api/workflows.py` 新增 ADMIN 接口 `GET /api/v1/admin/workflows`、`GET /admin/workflows/{workflow_id}`、`POST /admin/workflows/{workflow_id}/enable|disable`、`POST /admin/workflows/{workflow_id}/versions/{version}/activate`、`GET /admin/workflows/{workflow_id}/runs`（状态过滤与分页）。`register_definition(..., preserve_state=True)` 在磁盘版本已登记过时保留管理员回滚后的 `current_version`，仅新版本首次发现时自动切换；同一版本内容冲突仍返回 `409/40906`。
- 前端：新增 `frontend/src/api/workflows.js` 与 `frontend/src/views/WorkflowsView.vue`，路由 `/workflows`（name `workflows`）。页面仅 ADMIN 显示管理内容：概览统计、全部工作流列表（含停用、当前版本、节点/版本数、累计执行、最近执行、启停操作）、当前工作流详情与节点编排、版本历史（含“设为当前版本”回滚确认）、全局执行记录（状态过滤、分页、结果摘要与完整状态弹窗）；聊天/订阅/账户/Skill 页侧栏同步新增管理员“工作流管理”入口。
- 边界：版本回滚只切换当前指针，不删除历史版本定义；同一版本定义不可修改；历史运行记录保留其原 `workflow_version`。未做真实浏览器点击复测；重启后真实运行入口按当前版本执行仍需后端重启后验证；未做工作流定义的在线可视化编辑/新版本发布表单。
- 验证：新增 `backend/tests/test_admin_workflows.py` 4 项覆盖管理员权限拒绝、全部工作流与版本详情、停用/启用与版本回滚持久化、全局执行记录过滤/分页/详情与最近运行摘要；后端全量 `225 passed in 54.41s`，`compileall -q app` 与前端 `npm run build` 通过，测试副作用 `data/logs/mcp_audit.jsonl` 已恢复。

### 2026-12-26　商品客户服务 Skill（`product_cs 1.0.0`）

- 背景：用户希望客户服务不绑定某个具体商品、也不要求把海量商品信息提前入库；由用户提问提供商品信息，系统动态识别商品后按需到公开网络检索商品页、说明书与使用问答，信息或证据不足时明确拒答。
- 实现：新增内置包 `backend/app/skills/packages/product_cs/{SKILL.md,manifest.json,scripts/adapter.py}`（`data_scope=public`、`product:search`、超时 120 秒、版本 1.0.0）。从问题中提取品牌/品类/型号/京东商品链接与 SKU；没有型号或链接时返回 `NEED_MORE_INFO` 不发起搜索；随后用百度/360 公开搜索查询说明书与使用评价，并用平台域名限定检索发现京东等候选商品页；抓取公开页面（最多 3 页，浏览器最多 1 页），失败时用不少于 30 字的搜索摘要兜底；只保留能匹配型号或 SKU/链接锚点的证据，证据不足返回 `INSUFFICIENT_EVIDENCE`；不写长期知识库、不调用京东官方接口、不绕过登录或验证码。
- 权限：`USER` 默认增加 `product:search`，`SERVICE` 仍仅 `news:search`，ADMIN 全部放行；因此默认通过 REST USER 可调用，MCP `skill_list` 仍只暴露 `news_search`、`subscription_search`。当前业务 Skill 共 5 个（新增 `product_cs`，`cs_faq` 已删除），商业资讯/订阅等工作流未变化。
- Agent：`intent.py` 新增商品使用/故障问法识别，`detect_intent` 返回 `SKILL`（“电饭煲怎么预约定时”不会因含“定时”误判订阅）；`runtime.py` 对商品问题只暴露 `product_cs`，将 `EVIDENCE_FOUND` 的公开证据映射为 `state.citations`，对 `NEED_MORE_INFO`/`INSUFFICIENT_EVIDENCE` 使用确定性拒答文案覆盖模型最终回答，避免用常识或相似型号补全。
- 边界：不解析京东订单/用户身份；公开评论/问答只是证据之一，噪声大或资料不足时会拒答；暂无跨请求 TTL 缓存、评论区专用解析器和截图/铭牌 OCR；在线抓取受搜索引擎可用性与页面风控影响（本次在线试跑百度触发安全验证、360 返回结果，`use_browser=False`）。
- 验证：新增 `backend/tests/test_product_cs.py` 6 项（信息不足拒答、公开证据收集且不入库、仅商品链接时按 SKU 检索并抓取、无证据拒答、Agent 路由与引用、缺失信息时确定性拒答兜底）；后端全量 `231 passed in 55.08s`，`compileall` 通过。在线直接调用：`MB-FB40Simple101` 因只匹配到其他型号返回 `INSUFFICIENT_EVIDENCE`，`MB-FB40Simple111` 返回 `EVIDENCE_FOUND`（1 条搜索摘要，未写库）。未做真实模型/浏览器点击复测与重启后端登记。
