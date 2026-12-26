# 系统架构 v2

> 版本：v2.12　日期：2026-12-23  
> 当前调整：动态 Skill 接入（管理员 ZIP 上传校验/热安装/升级/卸载、`skill_role_policies` 动态角色权限、MCP/Agent 权限联动、`SKILL` 显式点名工具循环与前端 `/skills` 管理页）；保留 P2 Agent Runtime、Skill 包规范、P1 `subscription_manage`/`notification_push`、Token 账本与额度控制  
> 业务口径：任务书中的“客户服务”按指导老师说明解释为商业信息、竞品/渠道分析与订阅推送，不是传统售后客服  
> 对应范围：[scope.md](scope.md)  
> 可视化版本：[architecture-v2.html](architecture-v2.html)  
> 原 v1 架构图：[architecture.html](</E:/桌面/毕业设计/architecture.html>)

## 1. 设计目标与原则

1. **核心是 Agent，不是知识库页面**：系统必须能完成「识别意图 → 选择 Skill/工作流 → 调用工具与检索 → 带引用回答」的闭环。
2. **Skill 可扩展**：Skill 由 manifest、实现、权限和评测用例组成，新增 Skill 不修改 Agent 核心代码。
3. **工作流可配置**：工作流定义与执行引擎分离，执行状态持久化，支持重试、分支和人工转接。
4. **MCP 是统一工具接口**：Agent 内部与外部客户端使用同一套工具描述、鉴权、限流和审计机制。
5. **本地优先、云端兜底**：本地 Ollama（Qwen3.5-9B，必要时 4B）完成部署与质量实验，外部 API（如 Qwen3.8-Flash/Max）用于对比、评审和降级。
6. **可评测**：每次调用可追踪 `trace_id`，记录模型、Prompt、检索结果、工具调用和 Token 消耗。
7. **视图分离**：逻辑分层、请求时序和部署视图分别成图，不在一张图上混画在线请求、离线流水线和支撑系统。

## 2. 逻辑架构

```mermaid
flowchart TB
    subgraph ACCESS["① 接入层"]
        WEB["Web 对话页"]
        ADMIN["管理后台"]
        MCP_CLIENT["外部 MCP Client"]
    end

    subgraph APP["② 应用层"]
        AUTH["认证 / 会话 / 消息"]
        QUOTA["限流 / 额度预扣与结算"]
        LEDGER["Token 账本 / 模拟充值"]
        SUBSCRIBE["商业订阅 / 投递配置"]
        SCHEDULE["定时调度 / 增量游标"]
    end

    subgraph AGENT["③ Agent 编排层（核心）"]
        RUNTIME["Agent Runtime<br/>意图路由 · 工具循环 · 记忆 · 护栏"]
        REGISTRY["Skill Registry<br/>manifest · 版本 · 权限 · 启停"]
        WORKFLOW["Workflow Engine<br/>状态机 / DAG · 重试 · 人工节点"]
        TRACE["Trace & Eval<br/>trace_id · 检索日志 · 工具日志"]
    end

    subgraph CAP["④ 能力层"]
        RAG["RAG<br/>BM25 + 向量 → RRF → 重排 → 引用"]
        SEARCH["通用搜索<br/>仅百度/360 搜索引擎爬虫"]
        GATEWAY["LLM Gateway<br/>本地 Ollama + 外部 API"]
        MODEL["本地 Ollama / 外部模型"]
        EMBED["Embedding / Rerank（CPU）"]
        MCP_SERVER["MCP Server / Client"]
        TOOLS["业务工具<br/>资讯检索 · 竞品检索 · 渠道检索"]
        NOTIFY["第三方通知<br/>飞书 / 钉钉 / 企业微信"]
    end

    subgraph STORAGE["⑤ 数据层"]
        MYSQL[("MySQL 8<br/>业务 · 账本 · 元数据")]
        CHROMA[("Chroma<br/>chunk 向量")]
        REDIS[("Redis<br/>缓存 · 限流 · 预扣")]
        FILES["本地文件<br/>原始快照 · 导出"]
    end

    subgraph OFFLINE["⑥ 数据流水线（按需搜索入库）"]
        COLLECT["搜索/采集"] --> RAW["原始快照"] --> CLEAN["清洗去重"] --> CHUNK["切片"] --> VECTORIZE["向量化"] --> INDEX["增量索引"]
    end

    subgraph CROSS["⑦ 横切能力"]
        SEC["鉴权 / 安全"]
        OBS["日志 / 监控"]
        EVAL["评测"]
        OPS["Docker / 部署"]
    end

    WEB --> AUTH
    ADMIN --> AUTH
    WEB --> SUBSCRIBE
    SUBSCRIBE --> SCHEDULE
    SCHEDULE --> WORKFLOW
    AUTH --> QUOTA
    AUTH --> LEDGER
    QUOTA --> LEDGER
    QUOTA --> RUNTIME
    RUNTIME --> REGISTRY
    RUNTIME --> WORKFLOW
    RUNTIME --> TRACE
    WORKFLOW --> RAG
    WORKFLOW --> MCP_SERVER
    WORKFLOW --> GATEWAY
    WORKFLOW --> NOTIFY
    RAG --> EMBED
    RAG --> CHROMA
    RAG --> MYSQL
    RAG -.-> SEARCH
    SEARCH -.-> COLLECT
    MCP_CLIENT --> MCP_SERVER
    MCP_SERVER --> TOOLS
    MCP_SERVER -.-> SEARCH
    MCP_SERVER -.-> REGISTRY
    TOOLS --> MYSQL
    TOOLS --> REDIS
    GATEWAY --> MODEL
    GATEWAY --> MYSQL
    TRACE --> MYSQL
    INDEX --> CHROMA
    INDEX --> MYSQL
    RAW --> FILES
```

### 层次说明

| 层次 | 职责 | 不负责 |
|---|---|---|
| 接入层 | 用户、管理端、外部 MCP 客户端入口 | 业务规则、模型调用 |
| 应用层 | 登录、会话、消息、商业订阅、投递配置、额度与账本 | RAG、Prompt、分析与通知工具编排 |
| Agent 编排层 | 意图路由、Skill 选择、工作流执行、工具循环、追踪 | 具体检索算法、支付渠道 |
| 能力层 | RAG、通用搜索、模型网关、Embedding/重排、MCP、业务工具 | 用户权限的最终判定 |
| 数据层 | MySQL、Chroma、Redis、本地文件 | 业务逻辑 |
| 数据流水线 | 搜索/采集、清洗、切片、向量化、索引 | 在线对话生成 |
| 横切能力 | 安全、日志监控、评测、部署 | 业务功能 |

## 3. 核心请求时序

```mermaid
sequenceDiagram
    autonumber
    actor User as 用户
    participant FE as Web 前端
    participant API as FastAPI
    participant Redis as Redis
    participant Agent as Agent Runtime
    participant WF as Workflow Engine
    participant RAG as RAG
    participant VDB as Chroma
    participant Tools as MCP / 业务工具
    participant LLM as LLM Gateway
    participant DB as MySQL

    User->>FE: 输入问题并选择场景
    FE->>API: POST /api/v1/chat/stream（JWT）
    API->>API: 鉴权、参数校验、生成 trace_id
    API->>Redis: 限流检查 + 额度预扣（Lua）
    Redis-->>API: 通过 / 429
    API->>Agent: 启动任务
    Agent->>WF: 按意图路由选择工作流
    WF->>RAG: 检索（query + filters）
    RAG->>VDB: 向量检索 top 20
    RAG->>RAG: BM25 召回 + RRF + 重排
    RAG-->>WF: chunks + scores + citations
    WF->>Tools: 按需调用工具（如 competitor_search）
    Tools-->>WF: 工具结果
    WF->>LLM: 组装 Prompt 与工具定义
    LLM-->>WF: 流式 token + usage
    WF-->>API: 事件流（token / citation / tool）
    API-->>FE: SSE
    API->>Redis: 结算实际额度，失败时回滚预扣
    API->>DB: 写消息、Token 流水、调用日志
    API-->>FE: done + trace_id
```

失败处理：

- 限流或额度不足：在进入模型前返回 429，不创建消息。
- 检索或工具失败：降级回答并记录错误；工具失败不直接导致整个请求失败。
- 模型失败：记录错误，释放预扣，返回 `error` 事件。
- 连接断开：已生成部分按实际 usage 结算；未返回部分回滚预扣。

## 4. 部署视图

```mermaid
flowchart LR
    subgraph WIN["Windows 笔记本（RTX 4060 Laptop 8GB / 16GB RAM）"]
        BROWSER["浏览器 / Vue 前端"]
        BACKEND["FastAPI + Uvicorn"]
        OLLAMA["Ollama<br/>Qwen3.5-9B Q4_K_M · 4B 兜底<br/>上下文 4096 · 并发 1"]
        CHROMA["Chroma 嵌入式"]
        subgraph DOCKER["Docker Desktop（MySQL / Redis，内存限额）"]
            MYSQL["MySQL 8（≤1GB）"]
            REDIS["Redis 7（≤256MB）"]
        end
        FILES["本地文件 / data"]
    end
    EXT_API["外部 LLM API（可选）"]
    EXT_MCP["外部 MCP Client"]

    BROWSER --> BACKEND
    BACKEND --> OLLAMA
    BACKEND --> MYSQL
    BACKEND --> REDIS
    BACKEND --> CHROMA
    BACKEND --> FILES
    BACKEND -.-> EXT_API
    EXT_MCP --> BACKEND
```

部署原则：

- FastAPI + Uvicorn 直接在 Windows 上运行，无需 Linux 或 WSL2。
- 大模型用原生 Ollama 运行，不放进 Docker。
- Embedding 与重排默认在 CPU 上运行，把 8GB 显存留给 9B 模型（必要时降级 4B）。
- Chroma 使用嵌入式 `PersistentClient`，不单独启服务；不引入 Elasticsearch、Milvus 或 Kubernetes。
- MySQL、Redis 用 Docker Compose（Windows 上可用 Docker Desktop），设置内存限制；16GB 内存下避免同时开多个重型应用。
- 并发与压测实验使用 Qwen3.5-4B 或外部 API；本地 9B 只测单请求质量、速度和部署占用。

## 5. 核心组件设计

### 5.1 Agent Runtime

一次 Agent 任务的基本循环：

1. 接收问题、历史消息、场景、用户身份与权限；
2. 意图路由：选择工作流，或直接选择 Skill；
3. 调用检索/工具，收集观察结果；
4. 把系统提示、历史、检索片段、工具结果交给 LLM；
5. 校验输出和引用，必要时继续下一轮工具调用；
6. 达到最大轮数、超时或异常时终止并降级。

护栏：

- 最大工具轮数：默认 6 轮；
- 单工具超时与整体超时；
- 同一工具同参数不重复调用；
- 工具参数先做 JSON Schema 校验；
- 本地 9B 用应用层信号量限制并发为 1；
- 记录每次工具调用、检索结果、模型消耗与 trace_id。

**实现状态（P2，2026-12-20）**：`app/agent/runtime.py` 的 `run_agent()` 已落地上述循环的子集：新闻/业务资讯类问题仍由规则意图直接委托 `business_news` 工作流（不重复走 LLM 工具循环）；订阅/推送类进入最多 6 轮、整体 120 秒的多步工具循环，工具来自 `SkillRegistry` 并按 `ROLE_PERMISSIONS` 过滤。新增写操作确认门：`subscription_manage` 的 `create/update/set_enabled/disable` 与 `notification_push` 的 `send_test/retry_delivery` 首次强制 `confirm=false`，返回掩码预览并停在 `WAITING_CONFIRMATION`，用户确认后以 `confirm=true` 重放同一 `tool+arguments`。实现与 §5.3.1/§5.4 草图的差异见 `docs/handoff.md` §20.2；本地 9B 并发信号量、通用多意图路由与工具结果引用校验仍为后续项。

### 5.2 Skill Registry

Skill 不是单个 Prompt，而是一个可注册、可版本化、可评测的能力单元。2026-12-20 起内置 Skill 按主流 Agent Skills 的“目录 + `SKILL.md`”方式组织，同时保留本系统的可执行清单：

```text
backend/app/skills/packages/<skill_id>/
├── SKILL.md          # 入口文档：YAML frontmatter（name、description、metadata），正文写何时使用、动作、约束与示例
├── manifest.json     # 可执行契约：entry、input_schema、output_schema、permissions、data_scope、timeout_seconds、examples
└── scripts/
    └── adapter.py    # 该 Skill 专属 Python 适配器（entry 必须指向本包 scripts 目录）
```

Registry 启动时扫描 `packages/*/`，校验目录名 = `SKILL.md` 的 `name` = `manifest.json` 的 `skill_id`，`SKILL.md` 的 `description` 与 manifest 完全一致，正文不为空，且 `entry` 必须位于 `app.skills.packages.<skill_id>.scripts.*`。`list_skills()`/`get_skill()` 返回的字典附加 `instructions`（即 `SKILL.md` 正文），Agent Runtime 将其随工具说明注入系统 Prompt。2026-12-20 适配器 `*.py` 已从 `app/skills/` 迁入各包 `scripts/adapter.py`，manifest `entry` 随之变更，因此 4 个内置 Skill 版本统一升至 `1.1.0`；`SKILL.md` 正文不写入 `skill_versions.manifest`，管理员停用状态保持。

```yaml
id: competitor_search
name: 竞品公开信息检索
version: 1.0.0                  # 设计目标，尚未实现
description: 按竞品实体、时间范围和分析维度检索公开证据，不直接生成最终报告。
entry: app.skills.competitor_search:run
input_schema:
  type: object
  properties:
    query: { type: string, minLength: 2, maxLength: 500 }
    competitors: { type: array, minItems: 2, maxItems: 4, items: { type: string } }
    time_range: { type: string, enum: [week, month, quarter, year, all], default: month }
    dimensions: { type: array, items: { type: string, enum: [product, pricing, financing, channel, market] } }
    limit: { type: integer, minimum: 1, maximum: 3, default: 2 }
    ingest: { type: boolean, default: false }
  required: [query]
output_schema:
  type: object
  properties:
    status: { type: string }
    competitors: { type: array }
    entity_count: { type: integer }
    dimensions: { type: array }
    count: { type: integer }
    results: { type: array }
    evidence_matrix: { type: array }
    search_calls: { type: integer }
    errors: { type: array }
permissions: [business:competitor:read]
data_scope: public       # 只检索公开资料；用户身份用于审计
timeout_seconds: 180
enabled: true
```

生命周期：

`注册 -> 校验 manifest -> 启停 -> 版本切换 -> 暴露为工具 -> 调用 -> 审计 -> 下架/回滚`

规则：

- manifest 与实现必须同时提供输入输出 Schema、权限、超时、示例与至少一个测试用例；
- Registry 启动或运行时可重新加载，新增 Skill 不需要修改 Runtime 代码；
- Skill 可以作为内部能力直接调用，也可以自动映射为 MCP 工具；
- Skill 版本和当前启用版本写入 MySQL，调用记录关联版本。

当前实现（2026-12-26）：开发环境使用与 ER 同构的 SQLite 表；启动加载 `app/skills/packages/*/{SKILL.md,manifest.json}` 并校验 `SKILL.md` frontmatter 与 manifest 一致，代码中已有 `news_search 1.1.0`、`subscription_search 1.2.0`（聚焦查询、搜索结果质量排序、本轮全部入库文档筛选、主体相关性与时效门槛、无新鲜相关候选时固定站点兜底与诊断计数）、`subscription_manage 1.3.0`（确认门保护的 `delete` 彻底删除订阅及运行/投递记录、中文固定时刻纠偏）、`notification_push 1.1.0`、`product_cs 1.0.0`（动态识别商品型号/链接，按需公开检索说明书、商品页与使用问答，信息或证据不足时拒答，不写长期知识库、不调用京东私有接口）；历史实验骨架 `cs_faq` 适配器、manifest 与开发库记录已删除。`competitor_search`、`channel_search` 仍为设计目标、尚未实现。`backend/app/skills/registry.py` 负责版本、按角色权限（`USER`：`news:search/product:search/subscription:manage/notification:push`；`SERVICE`：`news:search`；`ADMIN` 全部）、JSON Schema、超时和 `tool_calls` 审计；REST 与 MCP 共用该执行器。`subscription_manage`/`notification_push` 为 `data_scope=self`、`confirm` 确认门、不接收 Webhook/密钥，创建幂等使用 `subscriptions.request_key`，发送复用 `claim_delivery` CAS；`product_cs` 为 `data_scope=public`、需要 `product:search`，默认 USER 可用但 SERVICE 无权限，MCP `skill_list` 过滤 `data_scope=self` 与无权限 Skill，因此外部 MCP 仍只暴露 `news_search`、`subscription_search`。只读 Skill 使用线程池执行超时，超时返回后底层线程无法强制终止，因此写操作必须依赖幂等键与状态回查，不能把超时直接当作未执行。管理员停用状态跨重启保留。

### 5.3 Workflow Engine

工作流定义与执行分离，定义存 `workflows` / `workflow_versions`，执行状态存 `workflow_runs.state`。

节点类型：

| 节点 | 说明 |
|---|---|
| `start` | 入口 |
| `memory` | 读取短期历史、判断追问相关性、生成检索背景 |
| `llm` | 模型生成或分类 |
| `skill` | 调用已注册 Skill |
| `condition` | 条件分支 |
| `human` | 人工转接/等待处理 |
| `end` | 结束 |

执行规则：

- 每次执行生成 `run_id`，状态持久化；
- 节点失败按配置重试，超过次数进入失败或降级分支；
- `human` 节点保存等待状态，返回给前端，后续可恢复；
- 记录节点输入输出、耗时和错误。

当前实现（2026-12-19，商业资讯 `1.1.0`）：

- 定义契约位于 `backend/app/workflows/definition.py`，启动时从 `backend/app/workflows/definitions/*.json` 注册；`backend/app/workflows/registry.py` 管理版本和查询，`engine.py` 逐节点执行并保存状态，`memory.py` 负责短期记忆、相关性判断和会话消息持久化。
- 已支持 `start/memory/skill/condition/llm/human/end`、连通性/循环/节点引用校验、`${...}` 参数解析、条件运算、按节点 `max_retries` 重试、失败状态和人工等待状态；每次 Skill 审计关联 `run_id`。
- `human` 当前能持久化 `WAITING_HUMAN`，但尚未提供恢复执行接口；`CANCELLED` 是保留状态，尚未提供取消接口。
- `business_news` 当前流程为 `start → memory → retrieve(news_search, limit=3, ingest=true) → has_evidence → answer → end`，无证据时进入 `no_evidence`。LLM 节点使用非流式 `complete_chat()`，只保留正文实际引用的来源。
- `memory` 默认读取最近 6 条非空问答；明确指代、纯省略或达到词面相关阈值的追问才携带历史并拼接上一轮用户问题作为检索背景。无关新问题的检索词不变，模型历史为空。该规则可解释、无额外模型调用，但不能等同于完整的语义查询改写。
- 独立 REST 运行接口返回并持久化真实 `run_id`；原 `/chat/stream` 未改动，仍使用原 RAG 编排和最近 6 条基础历史，`run_id=null`。工作流传入本人 ACTIVE 会话时，成功后写入本轮消息；不传会话则无状态运行，失败或等待人工不写消息。

业务工作流状态：

1. **商业资讯检索与问答 `business_news`**：`1.1.0` 已完成短期记忆、相关性追问和消息持久化的离线验证，用户于 2026-12-19 确认真实搜索/Ollama 在线验收通过；语义查询改写、混合检索和重排仍属后续增强；
2. **竞品分析 `competitor_analysis`（下一条核心流程，未实现）**：确认竞品实体与时间范围 → `competitor_search` 分实体检索 → 去重入库 → 按产品/价格/融资/渠道/市场动作构建证据矩阵 → 生成带引用对比 → 标注缺失信息与推断；
3. **渠道分析 `channel_analysis`（目标流程，未实现）**：确认渠道与分析维度 → `channel_search` 检索公开规则、费用、用户触达和趋势证据 → 分渠道对比 → 生成带引用报告；
4. **订阅分析与推送 `subscription_digest`（后端 MVP 已实现，真实脱敏证据待归档）**：当前 `1.2.0` 已实现 `start → retrieve(subscription_search 1.2.0) → has_new_evidence → answer / no_change`；`retrieve` 主题拆为核心主体+聚焦子查询，通用搜索结果质量排序后抓取，收集本轮全部入库文档（`web_fetch`/`kb_refresh` 文档 ID）并从数据库读取全部切片，排除已推送文档、应用 `lookback_days` 时效过滤、主体关键词相关性门槛与排序，最多取 3 篇；无发布时间但本轮新入库且相关的文档可作为“首次发现”候选；通用搜索无新鲜相关候选时再尝试中国新闻网/钛媒体固定站点兜底。无新增证据时不调用模型直接 `NO_CHANGE`；有候选时生成带引用摘要，摘要无可引用实质新增（拒答/空话/无有效引用）也记录 `NO_CHANGE` 且不创建投递；诊断计数写入 `subscription_runs.cursor_json.diagnostics` 并通过运行接口返回。订阅接口、调度器、投递记录和离线测试见 `docs/handoff.md` 第 14、18、19、34 节。

#### 5.3.1 竞品分析 MVP 实施设计（已细化，未实现）

**范围与实体约束**

- 第一版只做 2～4 个明确企业实体的对比，不根据一家企业自动猜测其竞品，不自动扩展到集团、品牌和产品型号的复杂层级。
- `competitor_search` 必须接收 `query`；直接调用 Skill 时可另传 `competitors` 显式指定实体。未显式指定时，用确定性规则从“对比 A 和 B／A 与 B／A vs B”等表达中提取实体、去重并保持输入顺序，不调用额外 LLM。
- 无法得到至少两个实体时返回 `NEED_ENTITIES`，搜索调用数为 0，由工作流要求用户补充；实体别名表只做少量可审计映射，不把模型猜测当作实体确认结果。
- 默认维度为 `product`、`financing`、`channel`，可选 `pricing`、`market`。默认时间范围为 `month`；时间词进入搜索查询，已知发布时间用于过滤，未知时间只能作为 `DATE_UNKNOWN` 补充证据，不计入严格时间窗口覆盖。

**检索与调用预算**

1. 对每个“实体 × 维度”生成一条带实体、维度词和时间词的查询，复用现有百度优先、360 兜底爬虫；不使用搜索 API 或元搜索服务。
2. 默认两个实体、三个维度，共 6 次搜索。每次取前 2 个候选，矩阵每个单元格最多保留 1 条最相关证据，保证 Prompt 规模可控。
3. 最大允许 12 次搜索；`实体数 × 维度数 > 12` 时在搜索前返回 `QUERY_BUDGET_EXCEEDED`，要求减少实体或维度，不静默丢弃用户要求的维度。
4. 搜索按顺序执行并复用现有限频、robots、验证码识别和正文抓取回退，不并发轰击搜索引擎。单个单元格失败只记录该格错误，继续其他格；全局 Skill 异常才使工作流节点失败。
5. 正式工作流固定 `ingest=true`，公开正文去重入库后回查；直接 Skill 默认 `ingest=false`，仅预览搜索结果。沿用现有内容哈希和来源 URL 去重，不新建竞品专用文档表。

**证据归属与矩阵**

- 每条候选必须同时通过实体门和维度门：标题/正文命中实体或其已配置别名，且命中对应维度关键词。只提到另一实体的内容不能归入当前单元格，避免交叉错配。
- 同一文档可以支持多个单元格，但每个单元格独立记录实体、维度、查询和引用；稳定排序为“实体输入顺序 × 维度配置顺序”。
- `results` 保存扁平化、可转换为 `RetrievedChunk` 的证据，标题带实体和维度标签；`evidence_matrix` 保存结构化覆盖状态，供 Prompt、运行审计和后续前端表格复用。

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

单元格状态为 `COVERED`、`MISSING`、`SEARCH_FAILED`、`DATE_UNKNOWN`。`MISSING` 表示搜索完成但未取得合格证据，`SEARCH_FAILED` 表示搜索或抓取异常，两者不得混写为“该公司没有发生相关事件”。

**工作流与 Prompt**

```text
start
→ memory（复用最近 6 条历史与相关性追问）
→ retrieve（competitor_search，ingest=true）
→ has_entities（entity_count >= 2）
→ has_evidence（count > 0）
→ answer（competitor_analysis_v1）
→ end

实体不足：has_entities → need_entities
证据为空：has_evidence → no_evidence
```

- 现有引擎无需循环或并行节点；批处理边界放在 `competitor_search` 内，实体、维度和证据矩阵均在运行状态中可审计。
- 执行器需要按 `prompt_id` 分派 Prompt：原 `rag_answer_v1` 保持不变，新 `competitor_analysis_v1` 额外接收证据矩阵。报告结构固定为“分析范围 → 对比表 → 有证据的关键异同 → 缺失与检索异常”。
- 只要至少一条合格证据即可生成**部分报告**，但必须逐实体、逐维度标明空缺；不得自动评选“全面领先者”，不得用一家企业资料推断另一家企业，也不得把 `MISSING` 写成否定事实。
- 引用编号与扁平化 `results` 一致，仍通过 `select_used_citations()` 只保留正文实际引用。`persist_conversation=true`、会话归属、成功落库和失败不写半截消息的规则与 `business_news 1.1.0` 一致。
- MVP 不新增数据库表；证据矩阵保存在 `workflow_runs.state.nodes.retrieve.result`，文档与切片复用现有表。后续订阅只保存竞品实体和分析配置，并复用该工作流。

### 5.4 商业订阅、定时调度与第三方通知（后端 MVP 已实现）

> 当前实现（2026-12-20）：订阅 CRUD、启停、interval/cron、时区、手动执行、15 秒数据库轮询、飞书自定义机器人投递、投递记录与重投、Fernet 加密、`active_key` 活动运行占坑、`claim_delivery` 投递 CAS、`subscriptions.request_key` 幂等迁移与 `subscription_manage 1.0.0`/`notification_push 1.0.0`（REST 可调用、MCP 不暴露）已完成；前端订阅页（`/subscriptions`，创建/编辑/启停/立即执行/记录与失败重投）已实现，详见 `docs/handoff.md` 第 14、15、18、19 节与 `docs/api.md` 第 2.7 节。当前仅支持 `topic_type=NEWS`、`delivery_channel=feishu`；用户已口头确认真实飞书/调度验收，但 `SCHEDULED` 运行、重启恢复等脱敏证据待归档；两个新 Skill 尚待 P2 接入 Agent 对话。以下 5.4.1～5.4.3 保留目标设计和扩展方向，具体差异见 5.4.2、5.4.3 末尾。

#### 5.4.1 用户侧使用方式

用户可以提出“每周一 9 点跟踪 A、B 两家竞品并推送到飞书”，系统将其转换为可确认的订阅配置，而不是只在大模型对话里口头答应。最小配置包括：

- `name`：订阅名称；
- `topic_type`：`NEWS`、`COMPETITOR`、`CHANNEL`；
- `query_config`：主题、竞品实体、渠道、分析维度、时间窗口和结果数量；
- `schedule_type`、`schedule_expr`、`timezone`：间隔或 cron，默认时区 `Asia/Shanghai`；
- `delivery_target`：目标平台及 Webhook/签名密钥引用；
- `enabled`、`next_run_at`、`last_success_at`：启停和调度状态。

订阅创建、修改、启停和立即执行均校验当前用户所有权。报告只能发送到用户明确配置的地址，模型不能自行新增接收人或修改推送目标。

#### 5.4.2 调度与幂等

建议采用 **APScheduler 应用内调度 + 关系库业务记录**，与 Python 单栈和单实例部署一致；调度器只负责触发，分析逻辑仍由 Workflow Engine 执行：

```text
到点扫描/触发 subscriptions
→ 创建 subscription_run（subscription_id + scheduled_at 唯一）
→ 获取该订阅执行租约，单订阅不并发
→ 创建 workflow_run 并执行对应分析流程
→ 生成 deliveries（subscription_run_id + channel + idempotency_key 唯一）
→ 推送成功后才推进 last_success_at / 去重游标
→ 失败记录原因，按上限退避重试
```

- 应用重启后从数据库恢复订阅和下次运行时间，不能只把任务放在内存里；
- 单订阅 `max_instances=1`，错过多次运行时默认只补最近一次，避免重启后集中轰炸；
- `subscription_id + scheduled_at` 防止调度重复，投递幂等键防止第三方重试造成重复消息；
- 搜索、分析、投递分别记录状态。分析成功但推送失败时只重试投递，不重复抓取和生成；
- 首期不承诺多实例分布式调度，部署文档必须禁止多个后端进程同时运行同一调度器。

**当前实现与差距（2026-12-20）**：`backend/app/scheduler.py` 使用模块级 `AsyncIOScheduler`，默认每 15 秒按数据库 `next_run_at` 扫描到期订阅；应用启动时 `start_scheduler()` 先调用 `recover_interrupted_runs()`，将中断的 `SENDING` 投递标为 `FAILED`、中断的 `RUNNING` 运行标为 `FAILED` 并清空 `active_key`。`subscription_id + scheduled_at` 与投递幂等键已建立，手动执行和定时执行共用执行链路；2026-12-20 已加固单进程并发：`subscription_runs.active_key`（`RUNNING` 写入 `str(subscription_id)`，终态清空，唯一索引 `ux_subscription_runs_active_key`）兜底并发手动/定时执行，定时执行在创建运行占坑的同一事务中推进 `next_run_at`，冲突时回滚并返回 409/40902（不再提前推进下次运行时间）；`deliver_delivery` 通过 `claim_delivery` 原子 CAS 抢占发送权（`PENDING/FAILED → SENDING` 且 `attempt_count+1`），并发重试返回 409/40903 且只发送一次；`backend/app/db/migrations.py::ensure_runtime_schema` 在 `init_db()` 中幂等补列/建索引。**仍无跨进程数据库租约、分布式投递锁、自动退避重试和多 worker 协调**，因此只允许单后端实例运行。`SENDING` 阶段崩溃时无法确认消息是否到达，只能人工核对后重试，不能承诺端到端 exactly-once。

#### 5.4.3 第三方消息适配

当前仅实现 `feishu` 适配器（`backend/app/services/notifications.py`）：校验飞书自定义机器人 HTTPS Webhook、纯文本消息（最多 15,000 字）和可选签名，投递配置加密保存、接口返回掩码。目标中的统一 `NotificationChannel.send()` 多平台接口以及钉钉、企业微信适配尚未抽象和实现。搜索仍只使用百度/360 爬虫；这里的 Webhook 仅用于消息投递，不属于搜索 API。

推送内容以纯文本摘要为最低兼容格式：订阅名称、数据时间范围、3～5 条关键结论、实际来源链接、生成时间和 `run_id`。富文本卡片属于增强项。Webhook 与签名密钥加密保存或放入服务端安全配置，前端只显示掩码，日志不得记录完整地址或密钥；第三方返回、重试次数和投递时间写入 `deliveries`。

### 5.5 RAG 与检索

数据来源与入库流程（2026-12-20 口径更新：固定来源种子批次已从知识库移除，仅保留原始快照作历史存档）：

`通用搜索/平台适配（按需） -> 原始快照 -> 正文提取（失败时无头浏览器渲染，仍失败用达标搜索摘要兜底） -> 去重 -> 清洗 -> 切片 -> Embedding -> 写 Chroma 与 SQLite/MySQL 元数据`

当前知识库只由历次搜索入库资料构成（2026-12-20 开发库：35 篇文档 / 85 个切片）；`app/rag/collectors.py` 中的固定来源采集器（中国新闻网、钛媒体）仅作为历史采集记录、论文复现材料与站点解析适配器保留，其采集结果不再批量写入当前知识库。运行期当百度、360 与平台检索都没有可用结果时，非商品问题会降级调用 `app/rag/fixed_sites.py`：复用上述站点解析器读取中国新闻网滚动新闻列表 / 钛媒体 RSS、首页与栏目页的公开内容，用 jieba 抽取查询关键词匹配标题和正文，命中文章以来源“中国新闻网（站内检索）”/“钛媒体（站内检索）”入库后再回查（与历史种子来源名区分）。

每轮检索决策流程（2026-12-20 修正：通用搜索与平台检索都无可用结果时降级到中国新闻网/钛媒体固定站点；另含平台路由、浏览器渲染回退和摘要兜底）：

- 非商品类：`本地知识库向量检索 -> 最高相似度 >= RAG_KB_STRONG_SCORE(0.66) 则直接回答；否则 -> 查询分类 -> 通用搜索（仅百度+360 搜索引擎爬虫，百度优先、360 兜底） -> 公开网页抓取 -> 正文/时间/来源提取 -> 内容哈希去重 -> 入库 -> 限定新文档向量回查 -> Prompt`；**若百度、360 都没有可用结果（搜索为空、全部引擎失败或抓取后没有可入库片段），再降级到固定来源站点中国新闻网、钛媒体的公开列表 / RSS / 栏目页按关键词查找文章，命中文章入库后限定新文档回查（`tool_calls` 记录 `fixed_site_search` 的来源、关键词、候选数、命中数与状态）；两个固定站点也无匹配结果、或搜索被禁用时返回 `mode=none` 并在 Prompt/回答中说明“检索暂时失败”；不会退而使用低置信度本地旧片段**
- 商品/电商具体查询：`查询分类 -> 商品/电商 -> 平台选择（京东/淘宝·天猫/拼多多） -> 各平台 site: 限定公开检索 -> 商品详情 URL 过滤；平台结果为空则回退通用搜索 -> 抓取正文或摘要兜底 -> 去重 -> 入库 -> 限定新文档向量回查 -> Prompt`；商品/价格问题不走固定站点降级，搜索失败且无证据时返回 `mode=none`
- 商品发现/选购查询（如“卖什么”“好卖”“哪个好用”）：`查询分类 -> 商品/电商 -> 不再强制平台 site: 限定，直接通用搜索 -> 抓取正文或摘要兜底 -> 去重 -> 入库 -> 限定新文档向量回查 -> Prompt`（仍属商品/电商类，不走固定站点降级）
- 检索决策：非商品问题仅在知识库最高相似度达到 `RAG_KB_STRONG_SCORE`（默认 0.66）时直接回答，否则继续外部检索；商品/电商问题不直接用旧知识库片段作答，强制重新检索，避免追问时沿用上一轮资料；
- 查询分类：当前代码仍是商业资讯、公司研究、市场研究、商品/电商、客服、通用六类；新设计将“客服”迁移为“竞品分析、渠道分析”，并保留商业资讯、公司研究、市场研究和通用类，具体代码改造尚未执行。商品/电商类先按查询中的平台别名选择京东、淘宝（含天猫）、拼多多，未提及时使用配置中的所有平台，再由 `backend/app/search/platforms.py` 做域名限定检索并过滤店铺、评价、百科和广告页，只保留商品详情页 URL；商品发现/选购类查询不进入平台限定检索；
- 当前检索参数：切片 400 字/块、重叠 80 字；候选池 20 条；余弦相似度进入候选阈值 0.55；知识库决定直接回答的强阈值 0.66；同文档/同链接去重；默认最多 5 个来源；只有回答正文实际引用的来源进入 `citation`；
- 当前搜索参数：每引擎 5 条、合并最多 10 条；最多抓取 3 页；抓取间隔 0.35 秒；正文至少 200 字；遵守 robots.txt；原始 HTML 保存到 `data/raw/search/YYYYMMDD/`；平台检索默认每平台最多 3 条、合并最多 9 条、平台查询间隔 0.5 秒；
- 浏览器渲染回退：普通 HTTP 抓取失败且启用浏览器时，用 Playwright 启动本机 Edge/Chrome（默认移动端、无头）访问最终公开 URL；渲染结果同样执行公开地址、robots 与登录/验证码/频控页检查，通过后复用正文抽取；成功、空结果和异常分别记录 `renderer=browser`、`browser_empty`、`browser_error`，失败后继续摘要兜底；
- 摘要兜底：平台商品页抓取失败时，若搜索结果摘要长度达到 `SEARCH_SNIPPET_MIN_CHARS`（默认 40），以来源后缀“（搜索摘要）”写入该摘要，不冒充完整正文；摘要不足则按无证据处理；
- 固定站点降级：当通用搜索与平台检索没有可用结果时，非商品问题到中国新闻网、钛媒体公开页面按查询关键词查找（默认每站最多入库 2 篇、列表最多 2 页、超时 12 秒、至少命中 60% 关键词；参数 `FIXED_SITE_FALLBACK_ENABLED`、`FIXED_SITE_RESULTS_PER_SOURCE`、`FIXED_SITE_LIST_PAGES`、`FIXED_SITE_TIMEOUT_SECONDS`）；仅访问公开列表 / RSS / 首页 / 栏目页 / 正文页，不访问钛媒体 `/search` 等 robots 禁止路径，不绕过登录、验证码或频控；来源标注“中国新闻网（站内检索）”/“钛媒体（站内检索）”；`tool_calls` 记录 `fixed_site_search`（`source`、`status=ok|empty|error`、`keywords`、`candidates`、`checked`、`documents`）；若两个站点也无匹配结果、全部失败或搜索被禁用，则记录工具失败并通过 Prompt 告知模型“检索暂时失败”，不把失败伪装成“没有相关资料”，也不伪造引用；订阅增量检索 `subscription_search 1.2.0` 在通用搜索没有新鲜且相关候选时也会尝试中国新闻网/钛媒体兜底，但仍强制时效、主体相关性与未推送筛选，无新增即 `NO_CHANGE`；
- 实测边界：京东结果随 360 返回波动，拼多多在公开索引中几乎没有商品详情页；普通 HTTP 抓取京东/淘宝/天猫商品页多为 JS 壳，浏览器渲染可取得京东移动商品页正文，但京东桌面页会跳频控页、淘宝/天猫会跳登录页；360 对连续自动访问会返回“访问异常页面”，已识别为搜索失败；平台检索不绕过登录、验证码或平台风控，官方开放平台/联盟 API 留作后续适配器；
- 搜索/抓取工具调用摘要（`kb_search`、`query_router`、`ecommerce_search`、`web_search`、`fixed_site_search`、`web_fetch`、`kb_refresh`）写入消息 `tool_calls`，浏览器回退、摘要兜底与固定站点降级会记录 `renderer`/`browser_empty`/`browser_error`/`snippet_ingested`/`site_fallback` 等状态。

后续实验目标（尚未实现）：

- 召回：BM25 top 20 + 向量 top 20；融合：RRF 选 top 8；重排：cross-encoder 选 top 4；
- metadata 继续使用 `document_id`、`source`、`publish_time`、`category`、`doc_version`、`chunk_index`；
- 上下文预算：生成模型 4096 token，回答最大输出约 1024 token。

约束：

- 关系库（当前 SQLite，后续 MySQL）保存文档正文、元数据与版本；Chroma 是可重建索引；
- 文档更新时先写新版本，再重建该文档的 chunk 向量，避免半更新；
- 回答中的引用必须来自本次检索结果，输出前校验 `chunk_id` 存在；
- 检索不到足够证据时明确回答无法确认，不编造引用；
- 通用搜索只访问公开页面，不绕过登录、验证码、反爬或平台授权，保留原始快照与来源 URL。

### 5.6 LLM Gateway

统一 OpenAI 兼容接口，配置切换本地与外部模型。

- 本地：Ollama `/v1`，Qwen3.5-9B Q4_K_M（开发/兜底 Qwen3.5-4B），`num_ctx=4096`，并发 1；
- 外部：Qwen3.8-Flash / Qwen3.8-Max（或 DeepSeek 等），作为对比、评审和备用；
- 统一处理：超时、重试、流式输出、usage 解析、错误映射、模型版本记录；
- 结构化输出用 JSON 模式 + Pydantic 校验，校验失败重试一次，仍失败则走兜底；
- Prompt 使用模板文件并记录版本号，写入调用日志。

### 5.7 MCP

当前实现（2026-12-17 最小版本）：

- 同进程 Streamable HTTP 挂载在 `/mcp`，共享 SQLite/Chroma，避免多进程并发写嵌入式 Chroma；
- 每个 FastAPI 生命周期重新创建独立的 FastMCP 实例和 session manager；
- 鉴权支持 `X-API-Key` 或 `Authorization: Bearer`；未配置 Key 返回 503，缺失或错误返回 401；当前为单 Key、环境变量明文保存，尚未实现多主体 scope 和 Key 哈希；
- 默认每个 Key 每分钟 60 次请求，超限返回 429；
- 工具：`kb_search`、`skill_list`、`skill_invoke`、`web_search`、`search_and_ingest`、`kb_stats`；调用审计写入 JSONL；`skill_list` 动态返回启用清单，`skill_invoke` 复用 Registry 的权限、Schema、超时和版本审计；`search_and_ingest` 对商品/电商意图自动走平台适配层并返回 `platforms`；
- 已验证 MCP 客户端 `tools/list`、`kb_stats`、`kb_search`、`web_search`；知识库检索复用阈值和去重，Web 搜索只使用百度/360 爬虫，百度失败时会继续尝试 360。

目标设计（后续）：

- **MCP Server**：支持本地 stdio 与 HTTP 传输，并把 Skill 映射为 MCP 工具；
- **MCP Client**：Agent 内部通过工具注册表或 MCP Client 调用工具；
- **鉴权与权限**：多 API Key、scope 校验、内部调用复用用户权限上下文；
- **限流与审计**：工具级与 API Key 级限流，记录工具名、参数、结果摘要、耗时、调用方与 trace_id；
- **安全**：Schema 校验、参数白名单；订阅和投递配置只允许当前用户管理，推送工具不能由模型任意指定新接收地址。

### 5.8 数据一致性

- **MySQL 是权威数据源**：用户、会话、消息、Token 账本、Skill/工作流、文档元数据、商业订阅、调度运行和投递记录；
- **Chroma 是可重建索引**：索引失败不影响原始数据，提供重建/增量脚本；
- **Redis 只做缓存、限流与额度预扣**：余额最终以 MySQL 账本为准；
- **额度流程**：请求前按预估输入 + 最大输出预扣；完成后按实际 usage 结算；失败回滚；定时对账；
- **幂等**：支付模拟/额度流水使用 `idempotency_key`；工作流节点使用 `run_id + node_id`；调度使用 `subscription_id + scheduled_at`，第三方投递使用独立投递幂等键；
- **游标推进**：只有分析和全部必需投递成功后才推进订阅增量游标，推送失败不重复执行已成功的分析。

### 5.9 安全与可观测

- JWT 登录、密码哈希、API Key 哈希存储，密钥只放 `.env`；
- 工具结果视为不可信数据，不作为指令执行；
- 不提供任意 SQL、命令执行或文件读取工具；
- 结构化日志带 `trace_id`，记录模型、Prompt 版本、检索与工具调用，不记录密钥；
- 评测脚本与实验配置随代码提交，原始数据按 `.gitignore` 不入库。

## 6. 与 v1 架构的差异

| 项目 | v1 架构图 | v2 架构 |
|---|---|---|
| Agent 核心 | 只有 RAG 与通用对话 | 新增 Agent Runtime、Skill Registry、Workflow Engine、Trace |
| Skill 动态接入 | 无 | manifest + Registry + 版本/权限/启停 + 动态加载演示 |
| 多工作流 | 无 | 工作流引擎与 2~3 条业务工作流 |
| MCP | 只对外暴露检索工具 | Skill 工具统一经 MCP 暴露，内部外部共用协议 |
| 支付与商业化 | 真实支付、退款、发票、结算、分成 | 只保留 Token 账本与模拟充值，其他列为未来工作 |
| 场景 | 音乐 / 商业 / 热点资讯 | 商业资讯 / 竞品分析 / 渠道分析 / 订阅推送 |
| 技术栈 | Java + Python 边界不清 | Python 单栈 |
| 向量库 | FAISS / Chroma / Milvus 未定 | Chroma 嵌入式 |
| 模型 | LLM API 调用 | 本地 Ollama + 外部 API 兜底 |
| 评测 | 无 | 评测集、指标、日志、版本记录 |
| 架构视图 | 一张分层图混画在线、离线与支撑层 | 逻辑、时序、部署三张图 |

## 7. 关键选型

| 选型 | 结论 | 理由 |
|---|---|---|
| 后端 | Python + FastAPI | 本人熟悉 Python；LLM/MCP/Embedding 生态集中；单栈减少联调 |
| 模型 | Ollama + Qwen3.5-9B Q4_K_M（必要时 4B） | 本地部署满足任务书要求；9B 级在 8GB 显存上需实测，4B 作为开发/兜底 |
| Embedding | BAAI/bge-m3 | 中文/多语言检索效果好，CPU 可运行；本机已缓存并在第一版 RAG 切片中验证（1024 维） |
| 重排 | bge-reranker-base | 提升检索精度；先 CPU，性能不足再评估 GPU |
| 向量库 | Chroma 嵌入式 | 无需单独服务，适合小规模题库 |
| 关系库 | MySQL 8 | 与任务书方向一致；业务数据、账本、元数据统一管理 |
| Agent 框架 | 自研轻量循环 | 核心逻辑可控、可解释，论文能讲清楚；官方 MCP SDK 负责协议层 |
| 工作流 | 自研状态机 | 规模可控，满足多工作流与人工节点，不引入重框架 |
| 前端 | Vue 3 + Element Plus | 与后端分离，三类页面足以演示系统 |

## 8. 模型选型说明（2026-12）

2026 年本地与云端模型已迭代多代：Qwen3.5 于 2026-02 开源，Qwen3.8 系列于 2026-08 发布，其中 Qwen3.8-Max 是云端旗舰，Qwen3.8-27B 是 Apache 2.0 开源权重。模型选型必须同时满足「本地 8GB 显存部署」和「任务书的大模型部署要求」，不能直接照搬云端最大模型：

| 模型 | 形态 | RTX 4060 Laptop 8GB 可行性 | 本项目定位 |
|---|---|---|---|
| Qwen3.8-Max | 云端 API（开放权重为 2.4T-A95B 文本模型） | 无法本地运行 | 云端对比、少量评审 |
| Qwen3.8-Flash | 云端 API | 无法本地运行 | 云端对比（成本更低） |
| Qwen3.8-27B | 开源 27B，Q4_K_M 约 17GB + 投影器 0.9GB | 不适合 8GB 显存 | 不采用 |
| Qwen3.5-9B | 开源多模态 9B，Q4_K_M 约 6.6GB（含视觉投影器） | 可尝试：4096 上下文、并发 1，需实测 | **本地主模型** |
| Qwen3.5-4B | 开源 4B | 显存宽裕 | 开发调试、本地兜底 |
| Qwen2.5-7B | 上一代开源模型 | 可运行，但能力较旧 | 不作为主模型；可作为旧基线对比（可选） |

- 本地主模型使用 `ollama pull qwen3.5:9b`；若 8GB 显存出现 OOM 或速度不理想，改用 `ollama pull qwen3.5:4b`。
- RAG 场景优先使用 4096 上下文、并发 1；视觉投影器与 KV Cache 也占显存，需在 8GB 上实测，不能只看权重文件大小。
- 云端对比建议 Qwen3.8-Flash；需要少量高质量评审时再用 Qwen3.8-Max，避免整篇论文的评测都依赖昂贵 API。
- 论文实验期间固定模型 tag、量化方式、上下文、并发数与启用日期；云端模型会更新，必须记录调用日期。

参考：

- [Qwen3.5 官方发布](https://qwen.ai/blog?id=qwen3.5)
- [Qwen3.8-Max 官方发布](https://qwen.ai/blog?id=qwen3.8)
- [Ollama qwen3.5:9b](https://registry.ollama.com/library/qwen3.5:9b)
- [Ollama qwen3.8:27b-q4_K_M](https://registry.ollama.com/library/qwen3.8:27b-q4_K_M)

## 9. 实现快照：RAG、Skill、工作流、订阅摘要与 MCP（2026-12-20 更新）

当前已经打通“知识库检索/搜索兜底（百度/360 → 固定站点中国新闻网/钛媒体） → 资料入库 → Prompt 组装 → 本地模型流式回答 → 引用与消息落库”的最小链路，用于尽早验证技术可行性和接口形态；它还不是完整的 Agent 系统：

- 运行方式：FastAPI + Uvicorn + SQLite（开发模式）+ 嵌入式 Chroma + Ollama，不依赖 MySQL、Redis、Docker；
- 数据来源与入库：知识库只保留通用搜索按需抓取并入库的真实商业资讯；固定来源种子批次（中国新闻网/钛媒体）已于 2026-12-20 从知识库移除（仅保留 `data/raw/news/` 历史快照与 `data/raw/real_news.jsonl` 历史存档，不参与检索）。2026-12-20 校验当前开发库为 **35 篇搜索入库文档 / 85 个切片**，Chroma 集合 `business_knowledge` 向量数与切片 `vector_id` 一一对应。文档按内容哈希去重，正文按 400 字切片、80 字重叠；`python -m app.rag.ingest <文件或目录>` 仍支持直接导入 txt/md/html/jsonl/json；`python -m app.rag.collectors --remove-seed` 可清理残留的固定来源种子文档；历史种子采集器仅作论文复现与站点适配保留，不再作为知识库入口；
- 检索：`BAAI/bge-m3` 在 CPU 上编码，Chroma 使用余弦距离；检索候选池默认 20 条，先按 0.55 相似度阈值过滤，再按文档/来源链接去重，最多返回 5 个唯一来源；`RAG_KB_STRONG_SCORE=0.66` 是每轮决定直接回答的门槛；回答 SSE 与历史消息只展示正文实际引用的来源；`bge-reranker-base` 重排与 BM25 混合检索留到下一阶段；
- 检索降级：通用搜索（百度优先、360 兜底）与平台检索没有可用结果时，非商品问题降级到中国新闻网、钛媒体固定站点的公开列表 / RSS / 栏目页按关键词查找文章，入库后再限定新文档回查（来源“中国新闻网（站内检索）”/“钛媒体（站内检索）”，`tool_calls` 记录 `fixed_site_search`）；`business_news` 工作流经 `news_search(ingest=true)` 自动复用该降级；两个固定站点也无匹配结果或搜索被禁用时回答“检索暂时失败”；商品/价格问题不走固定站点降级；订阅增量检索在通用搜索无新鲜相关候选时可用固定站点兜底（仍需时效与主题相关性，无新增即 `NO_CHANGE`）；不再退而使用低置信度本地旧片段；
- 通用搜索：每轮先按查询意图分类并判断知识库置信度；非商品问题强命中可直接回答，否则搜索；商品问题强制重新检索。非商品及商品发现类走通用搜索（仅百度+360 搜索引擎爬虫），具体商品/价格类先按平台别名选择京东、淘宝/天猫、拼多多（未提及时默认全选）做平台域名限定检索，平台结果为空时回退通用搜索。随后抓取公开网页、提取正文、按内容哈希去重、入库并限定新文档回查；若上述检索都没有可用结果，非商品问题再走固定站点降级。京东商品页结果存在波动，淘宝/天猫可取得带摘要的商品页，拼多多公开索引目前无商品详情页。公开页面多为 JS 壳，普通抓取失败时先用本机 Edge/Chrome 无头浏览器渲染（默认移动端，遵守 robots 并识别登录/验证码/频控页），仍失败才使用已通过最小长度校验的搜索摘要作为受限证据入库。爬虫模式已实测（百度/360 解析、百度跳转还原、验证码检测、百度失败回退 360、兜底抓取入库）；百度结果页 robots 禁止通用爬虫且可能触发验证码，因此百度是用户明确选择的实验性例外，不保证持续可用。搜索失败且最终无证据时会在 Prompt 中说明“检索暂时失败”，不冒充“没有资料”；
- 认证与会话：`POST /api/v1/auth/register`、`POST /api/v1/auth/login`、`GET /api/v1/auth/me` 已实现，密码使用 bcrypt 哈希，JWT 为 HS256；`/api/v1/sessions` 提供会话列表、新建、详情、重命名、归档和消息分页，并按用户隔离数据；
- Skill Registry：已实现 `packages/<skill_id>/` 包目录（`SKILL.md` 入口文档 + `manifest.json` 执行契约，启动校验两者一致，正文作为 `instructions` 注入 Agent 工具说明）、`SKILL.md` frontmatter/manifest 一致性、版本注册与回滚、启停、按角色权限、Schema、超时与调用审计，代码内置 `news_search`、`subscription_search`、`subscription_manage`、`notification_push`、`product_cs`（`cs_faq` 已删除），REST 可独立调用全部 5 个，MCP 仅暴露 `data_scope=public` 且 `SERVICE` 有权限的 2 个；新核心 `competitor_search`、`channel_search` 尚未实现，当前规则路由覆盖订阅/推送、竞品渠道拒绝、新闻、显式/商品客服 Skill，另有动态上传 Skill 的 LLM 自动路由；Token 账本已实现，Redis 预扣/限流尚未实现；
- 工作流：已有 `workflows`、`workflow_versions`、`workflow_runs` 和轻量执行器，支持定义校验、版本注册、逐节点状态持久化、条件分支、按配置重试、失败及人工等待状态；`business_news 1.1.0` 固定 `news_search(ingest=true)`（内部走通用搜索及固定站点降级），无证据不调用模型，有证据生成带实际引用的非流式回答；新增 `memory` 节点，以最近 6 条历史、明确指代和词面相关性支持追问，并隔离无关新话题；`subscription_digest 1.2.0` 已实现 `lookback_days` 时效过滤、主体相关性筛选、聚焦检索、固定站点兜底、无新增/无实质摘要不调用或 `NO_CHANGE` 不推送、摘要生成和失败状态；人工恢复和取消接口尚未提供；
- 对话：`POST /api/v1/chat/stream` 按 `docs/api.md` 输出，必须携带 JWT；检索/搜索调用摘要写入消息 `tool_calls`，聊天仍使用原 RAG 编排和最近 6 条基础历史，尚未自动路由到 Skill Registry/Workflow，其 `run_id` 仍为 `null`；独立 `/workflows/business_news/run` 返回真实 `run_id`，传入本人 ACTIVE 会话时成功后写入本轮 user/assistant 消息，无会话时保持无状态；另有 `POST /api/v1/agent/run` 智能体运行时（规则路由三类意图：NEWS 委托 `business_news`、UNSUPPORTED 固定拒绝、SUBSCRIPTION 多步工具循环+写操作确认门），`GET /api/v1/agent-runs*` 查询运行记录，结果落 `agent_runs`，助手消息 `tool_calls` 记录 `tool=agent` 与步骤摘要；前端聊天页“智能体模式”默认关闭，开启时走 `/agent/run`，关闭时保持 SSE；聊天 SSE、工作流 `llm` 节点与 Agent 工具循环均已接入 Token 账本预扣/结算/回滚，余额不足返回 429/42902（聊天在创建消息前拦截）；
- Token 账本与额度（2026-12-22）：`token_accounts`、`token_ledger`、`token_holds` 三张表 + `services/token_ledger.py`；数据库事务条件 `UPDATE` 原子预扣（SQLite/MySQL 可运行，余额不为负），按实际 usage 多退少补结算，失败/取消回滚，管理员模拟充值 `idempotency_key` 幂等，流水/余额/冻结/活动预扣可对账；新用户初始赠送 100000 Token，单次 LLM 调用保守预扣 `llm_num_ctx + llm_max_tokens`；接口 `/account/balance`、`/account/ledger`、`/admin/recharge`、`/admin/accounts`、`/admin/ledger`、`/admin/accounts/{user_id}/reconcile`；前端 `/account` 页含 ADMIN 充值/流水/对账面板；Redis Lua 预扣与 API 级 42901 限流尚未实现；
- MCP：与后端同进程的 Streamable HTTP 服务，入口 `/mcp`，API Key 鉴权、每分钟 60 次限流和 JSONL 审计；已注册 `kb_search`、`skill_list`、`skill_invoke`、`web_search`、`search_and_ingest`、`kb_stats`；已用外部 MCP 客户端验证工具列表和知识库调用，新增 Skill 工具由离线测试验证。当前单 Key、明文环境变量、无 scope，stdio 尚未实现；
- 测试用示例资料：`backend/app/eval/datasets/sample_docs.jsonl` 是虚构演示资料，只用于离线测试，不代表当前知识库内容；
- 已验证：2026-12-20 从开发库移除 10 篇固定来源种子文档（47 个切片/向量）后为 35 篇文档 / 85 个切片，随后随真实对话检索与测试运行自然增长，当前校验为 49 篇 / 137 个切片（无种子来源，SQLite 与 Chroma 一致）；2026-12-21 修复智能体模式实测问题（可选参数 `null` 清理、写操作未成功时拦截 `final_answer` 假成功、SKILL.md 裸 action 示例按工具枚举反推、参数校验错误附带字段路径、Skill 包扫描跳过 `__pycache__`），2026-12-22 补齐 Token 账本与额度控制（SQLite 事务版预扣/结算/回滚、模拟充值、对账、`/account` 前端页、聊天/工作流/Agent 接入），新增 `test_token_ledger.py` 9 项，后端 **193 项测试通过**，`compileall` 与 `npm run build` 通过；真实 Ollama/浏览器端到端与 Redis/MySQL 压测尚未执行；固定站点检索已对钛媒体 RSS 做在线冒烟（查询“人工智能 融资 最新消息”命中 1 篇入库候选，中国新闻网列表可访问但该查询前两页无匹配）。12 项工作流专项与 17 项 Agent 专项均使用离线搜索/模型替身，覆盖相关追问、无关话题切换、6 条窗口、成功消息落库、路由、确认门、可选 `null` 参数清理、写失败防假成功、无工具调用禁称已创建、删除确认门与 SKILL.md 裸 action 示例兼容等；用户已于 2026-12-19 确认商业资讯真实百度/360 + 入库 + Ollama 在线端到端验收通过；该结论依据用户验收反馈，运行 run_id 与结果快照未归档。订阅用户已口头确认真实验收，脱敏 `SCHEDULED`/重启恢复证据仍待归档；真实 Ollama 智能体多步工具对话与浏览器端到端点击确认/取消尚未执行；
- Chroma 索引：采集/入库 CLI 与后端 lifespan 退出时会调用 `close_chroma_client()`，避免 Windows 上进程异常结束导致 HNSW 索引不完整；Chroma 是 SQLite 中元数据和切片的可重建投影。

下一步优先级：补齐 API 级 42901 限流与 Redis/MySQL 迁移验证 → 启动真实 Ollama 做智能体多步对话/浏览器 `/account` 充值扣费、`/skills` 上传安装与角色授权端到端冒烟 → 归档订阅真实飞书/`SCHEDULED` 调度/重启恢复脱敏证据 → P3 评测集 → 若指导老师重新要求，再启动竞品/渠道分析（当前仅保留设计）。Token 账本（SQLite 事务版）与 `/account` 前端页已实现（见 `docs/handoff.md` 第 27 节）；动态 Skill 接入与 `/skills` 管理页已实现（见 `docs/handoff.md` 第 28 节）；不得把 Redis/MySQL 或竞品/渠道设计写成已实现成果。

## 10. 2026-12-23 动态 Skill 接入架构补充

- 包生命周期：`skills/lifecycle.py` 处理 ZIP 校验、临时解压、`load_skill_package` 校验、目录备份/替换、失败回滚、源码级编译加载适配器（绕过旧 import/pyc 缓存）、注册与卸载；管理员接口在 `api/skills.py`，前端为 `/skills` 管理页。
- 权限：`skill_role_policies` 表保存 USER / SERVICE 权限覆盖策略；`registry.get_role_permissions` 在 Skill 调用、MCP `skill_list` 与 Agent 工具清单三处统一读取，保存后立即生效；ADMIN 始终放行。
- Agent 路由：在 NEWS / SUBSCRIPTION / UNSUPPORTED 之外新增 `SKILL` 意图；显式点名动态上传 Skill 的 `skill_id` 或名称时确定性进入工具循环，只暴露被点名且有权限的工具；2026-12-24 起未命中规则且用户存在已授权动态 Skill 时，先做一次轻量 LLM 自动路由，命中 0～3 个 Skill 则进入 `SKILL` 循环，未命中/非法/失败回退 `business_news`，路由调用计入 Token 用量并记录 `state.route`。尚未把内置工具与所有任意自然语言请求统一交给通用 LLM 工具编排。
- 安全边界：动态 Skill 适配器在 FastAPI 进程内以普通 Python 权限执行，不是沙箱；上传入口仅 ADMIN 可用，必须只安装可信包；版本回滚仍只切换 manifest 当前指针，不隔离历史适配器代码文件。

## 11. 2026-12-24 Agent 动态 Skill 自动路由补充

- 触发条件：仅当 `detect_intent` 落入 `NEWS` 且当前用户存在 `source=uploaded` 且已授权的动态 Skill 候选时，才在 `run_agent()` 中调用一次轻量 LLM 路由器；无候选时不增加 LLM 调用，保持原 `business_news` 委托行为。
- 路由协议：系统 Prompt 向模型提供候选 `skill_id/name/description/instructions（截断）/input_fields`，要求只返回 `{"skill_ids":[...]}` 或 `{"skill_ids":[]}`；模型最多选 3 个，服务端只接受当前授权候选并过滤非法/未授权 ID，记录 `state.errors`。
- 执行与回退：命中后以 `intent=SKILL` 进入原 6 轮工具循环（只暴露所选 Skill）；空选择/非法输出/模型失败回退 `_delegate_business_news`，路由阶段的 `usage`、`state.route` 与错误合并进最终运行状态。路由调用使用 `_complete_chat_tracked` 走 Token 预扣/结算/回滚并计入 `state.usage`；余额不足 42902 直接返回失败说明。
- 审计：`state.route` 记录 `mode`（`auto` / `explicit`）、`candidate_skill_ids`（自动路由）与 `selected_skill_ids`；原显式点名仍走确定性路由，不调用路由模型。
- 当前边界：路由只针对动态 Skill 候选，不将内置 `news_search`/`subscription_search` 纳入自由选择；不做事前语义评测集，真实 Ollama 路由准确率待实测。

## 12. 2026-12-24 外部 LLM 网关与 API 级限流补充

- 模型网关：`services/llm_gateway.py` 的 `LLMGateway` 统一封装本地 Ollama `/api/chat` 与外部 OpenAI-compatible `/chat/completions`。`LLM_PROVIDER=auto` 在外部 URL 与模型名均配置时选 `external`，否则选 `ollama`；支持显式 `ollama`/`external`。外部非流式与 SSE 流式均支持 Bearer Key、超时与错误映射；流式默认带 `stream_options.include_usage`，缺失 usage 时按字符保守估算。聊天、工作流、Agent 调用方不变，usage 仍由原 Token 账本预扣/结算/回滚；2026-12-25 起按模型配置倍率差异化计价（见第 14 节）。
- API 级限流：`core/rate_limit.py` 实现进程内滑动窗口限流器，`enforce_api_rate_limit` 按用户与桶计数，超限抛 `AppError(429, 42901)` 并带 `Retry-After`。`/chat/stream`、`/workflows/{id}/run`、`/agent/run`、`/subscriptions/{id}/run` 在进入读库/检索/预扣 Token 之前共用 `llm` 桶（默认 60 次/60 秒）；后台调度与普通查询接口不限流，MCP 使用独立限流。该实现为单进程内存版，重启清零、多实例不共享，Redis Lua 与 MySQL 迁移仍为后续目标。

## 13. 2026-12-24 归档会话查看/恢复补充

- 后端：`GET /sessions` 新增可选 `status=ACTIVE|ARCHIVED` 精确筛选（优先于 `include_archived`）；新增 `POST /sessions/{conversation_id}/restore`，仅本人可调用，将 `ARCHIVED` 置回 `ACTIVE`，重复调用幂等，不修改 `updated_at`。归档会话仍允许读详情与消息，禁止继续发起聊天/工作流/Agent 对话（409/40901）。
- 前端：聊天页侧栏“最近会话 / 已归档”双 Tab，归档列表懒加载；归档会话可只读查看历史消息，底部隐藏输入区并显示只读提示与“恢复会话”按钮；侧栏列表项也可直接恢复；恢复后移回最近列表并自动聚焦输入框。归档列表当前只加载前 100 条，未做分页加载更多。

## 14. 2026-12-25 模型差异化计价与模型配置管理补充

- 配置模型：新增 `model_configs` 表，按 `(provider, model_name)` 唯一保存 `display_name`、`input_multiplier`、`output_multiplier`（`Numeric(10,4)`，Decimal 计算，范围 `0～1000`）、`enabled` 与 `remark`。运行时默认模型仍由 `LLM_PROVIDER`、`EXTERNAL_LLM_*`、`OLLAMA_MODEL` 决定，管理员可配置计价倍率与启停，配置表不保存 API Key、不负责切换默认模型。
- 计价解析：`services/model_configs.py::resolve_model_pricing(provider, model)` 查询启用配置；未配置、停用或旧库无表时回退 `1×输入 / 1×输出`。`calculate_token_cost` 返回 `ceil(prompt_tokens × 输入倍率 + completion_tokens × 输出倍率)` 与计价摘要；`llm_call_reserve_tokens` 按相同倍率加权 `llm_num_ctx + llm_max_tokens` 向上取整，默认倍率下仍为 5120。
- 统一接入：聊天 SSE、工作流 `llm` 节点、Agent `_complete_chat_tracked`（含自动路由与工具循环）在创建 `LLMGateway` 后按其实例 `provider/model` 预扣；完成后 `settle_hold(..., cost, note=summary)` 按折算额度多退少补，并将计价公式写入 SETTLE 流水备注。`TokenHold.actual_tokens` 记录折算后的实际额度消耗；回滚、对账与管理员充值口径不变。
- 管理入口：ADMIN 通过 `/api/v1/admin/models` 增删改查配置并查看当前生效模型与 `pricing_source`；账户页 ADMIN 区块新增“模型计费配置”面板。普通用户只读自己的余额与流水。
- 边界：预扣上限依赖配置的 `LLM_NUM_CTX` / `LLM_MAX_TOKENS`；真实外部模型超长上下文或价格调整后极端情况可能触发结算补扣（受可用余额限制，不透支）。Redis Lua 预扣/共享限流与 MySQL 数值迁移验证仍待后续。

## 15. 2026-12-25 管理员工作流管理页补充

- 后端查询与运维：`workflows/registry.py` 在原有注册/执行函数上增加管理员视图：`list_admin_workflows()` 汇总全部工作流（含停用）的当前版本、节点数、版本数、累计执行次数与最近一次执行摘要（含用户名）；`get_admin_workflow()` 返回当前定义、扁平节点列表和全部版本历史；`list_admin_workflow_runs()` 支持按状态筛选与 `limit/offset` 分页并返回 `answer_preview/error/duration_ms`；`set_workflow_enabled()` 同步维护当前版本 `ACTIVE/DISABLED` 状态；`activate_workflow_version()` 切换当前版本并同步名称/描述，历史版本保持不可变。
- 回滚持久化：`register_definition(..., preserve_state=True)` 发现磁盘版本已存在于数据库且管理员把 `current_version` 切到另一版本时，保留管理员当前版本；只有首次发现的新版本才自动成为当前版本。该逻辑避免重启同步覆盖管理员回滚选择，同时保持新定义文件发布后自动生效。
- API 与权限：`api/workflows.py` 增加 `/api/v1/admin/workflows*` 六个 ADMIN 接口（列表、详情、启停、版本切换、全局执行记录），普通用户统一 `403/40301`；运行详情复用 `GET /workflow-runs/{run_id}`，ADMIN 可读取任意用户完整 `state`，历史记录不因停用或回滚删除。
- 前端：新增 `/workflows` 路由与 `WorkflowsView.vue`，侧栏管理员入口同步到聊天、订阅、账户与 Skill 管理页；页面包含工作流总览、全部工作流表、当前工作流节点编排、版本历史回滚、全局执行记录筛选分页与执行详情弹窗。未实现工作流定义在线编辑/新版本发布表单与真实浏览器点击复测；评测管理页仍未实现。
