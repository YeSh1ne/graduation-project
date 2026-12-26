# 接口约定（REST / SSE / MCP）

> 版本：v1.14　日期：2026-12-23  
> 当前调整（2026-12-25）：新增 **模型差异化计价与模型配置管理**：管理员可通过 `GET/POST /api/v1/admin/models` 与 `PUT/DELETE /api/v1/admin/models/{model_id}` 按 `(provider, model_name)` 配置输入/输出 Token 倍率与启用状态；聊天 SSE、工作流 LLM 节点、Agent 工具循环统一按当前模型倍率预扣与结算，未配置/停用模型回退 1:1（详见 handoff 第 33 节）。保留 2026-12-24 的外部 OpenAI 兼容 LLM 网关（`LLM_PROVIDER=auto/ollama/external`）、API 级限流（429/42901 + `Retry-After`）与归档会话查看/恢复（`status=ARCHIVED`、`POST /sessions/{id}/restore`），以及 2026-12-23 的 Skill 动态接入与角色权限、动态 Skill 自动路由（`state.route`）和 Token 账本（`/account/*`、`/admin/recharge`，余额不足 429/42902）  
> Base URL（开发环境）：`http://127.0.0.1:8000/api/v1`；系统健康检查使用根路径 `/health`。  
> 架构参考：[architecture.md](architecture.md)　数据库参考：[er.md](er.md)

> 实现状态（2026-12-22）：已实现系统健康检查、JWT 注册/登录/me、会话与消息接口、需要 JWT 的 `/chat/stream` 最小链路、同进程挂载的 MCP Streamable HTTP 服务、Skill Registry（内置 `news_search 1.1.0`、`subscription_search 1.2.0`、`subscription_manage 1.3.0`、`notification_push 1.1.0`、`product_cs 1.0.0`，`cs_faq` 已删除）、独立非流式的 `business_news 1.1.0` 商业资讯工作流、`subscription_digest 1.2.0` 订阅摘要后端 MVP，以及 **P2 Agent Runtime（`/api/v1/agent/run`、`/api/v1/agent-runs*`、`agent_runs` 表、规则意图路由、最多 6 轮工具循环与写操作确认门）**。订阅部分包含三张持久化表、订阅 CRUD、间隔/cron 调度、手动执行、增量去重、飞书机器人 Webhook、运行与投递记录、失败重投、活动运行占坑（`active_key`）与投递 CAS（`claim_delivery`）；用户已口头确认真实飞书/调度验收，但 `SCHEDULED` 运行与重启恢复等脱敏证据仍需按 `docs/handoff.md` 归档；前端订阅页已实现（`/subscriptions`），聊天页新增默认关闭的“智能体模式”开关，关闭时保持原 SSE 行为。知识库只保留通用搜索按需入库资料（2026-12-20：清理种子后 35 篇文档 / 85 个切片，随后随真实对话与测试运行自然增长，当前校验为 49 篇 / 137 个切片，以实际查询为准），固定来源种子批次已移除。检索只使用百度、360 搜索引擎爬虫（百度优先、360 兜底），不调用搜索 API 或元搜索服务；**百度、360 与平台检索都没有可用结果（搜索为空、全部引擎失败或抓取后没有可入库片段）时，非商品问题降级到固定来源站点中国新闻网、钛媒体的公开列表 / RSS / 栏目页，按查询关键词匹配文章、入库后再限定新文档回查（来源“中国新闻网（站内检索）”/“钛媒体（站内检索）”，`tool_calls` 记录 `fixed_site_search`）；两个固定站点也无匹配结果或搜索被禁用时，`tool_calls` 保留失败状态并由 Prompt 告知模型回答“检索暂时失败”，不伪装成“没有相关资料”；商品/价格问题不走该降级；**原聊天接口 `/chat/stream` 尚未自动路由到 Registry/Workflow，其 `run_id` 仍为 `null`；独立工作流与 `/agent/run` 返回真实 `run_id`。已实现 SQLite/MySQL 事务版 Token 账本与额度控制（`token_accounts` / `token_ledger` / `token_holds`，含预扣、结算、回滚、管理员模拟充值、对账；聊天 SSE、工作流 LLM 节点、Agent 工具循环已接入；余额不足返回 HTTP 429 / code 42902；前端新增 `/account` 页面），Redis Lua 预扣与 API 级 42901 限流仍为后续目标。

## 1. 通用约定

### 1.1 认证

| 调用方 | 方式 | 说明 |
|---|---|---|
| Web / 管理后台 | `Authorization: Bearer <JWT>` | 登录后获取；用户只能访问自己的会话、消息、余额与账本 |
| 外部 MCP Client | `X-API-Key: <key>` | 只存哈希；按 `scopes` 授权，按 Key 限流与审计 |
| 内部服务调用 | 复用用户 JWT 或服务 API Key | 不在日志中输出密钥 |

角色：

- `USER`：登录、会话、对话、查询自己的余额与流水；
- `ADMIN`：管理 Skill/工作流、模拟充值、查看调用日志。

### 1.2 返回格式

非流式接口统一使用：

```json
{
  "code": 0,
  "message": "ok",
  "data": {},
  "trace_id": "8f1c7e2a4b6d4f0e"
}
```

错误示例：

```json
{
  "code": 42902,
  "message": "Token 余额不足",
  "data": null,
  "trace_id": "8f1c7e2a4b6d4f0e"
}
```

- 分页参数统一为 `page`（从 1 开始）与 `page_size`（默认 20，最大 100）；
- 分页返回 `{ "items": [], "total": 0, "page": 1, "page_size": 20 }`；
- 时间使用 ISO 8601，例如 `2026-12-15T13:00:00+08:00`；
- 每个请求生成 `trace_id`，写入响应、日志和调用记录。

### 1.3 错误码

| `code` | HTTP | 含义 |
|---|---|---|
| `0` | 200/201 | 成功 |
| `40001` | 400 | 参数校验失败 |
| `40101` | 401 | 未登录或 Token 无效 |
| `40301` | 403 | 无权限（角色、数据范围、API Key scope） |
| `40401` | 404 | 资源不存在 |
| `40901` | 409 | 状态冲突或幂等键重复 |
| `42901` | 429 | 触发限流 |
| `42902` | 429 | Token 额度不足 |
| `50000` | 500 | 服务内部错误 |
| `50201` | 502 | 模型服务错误 |
| `50401` | 504 | 工具或检索超时 |

限流响应应带 `Retry-After` 头；流式请求在开始返回前出错时返回普通 JSON 错误，流开始后出错则发送 SSE `error` 事件。

## 2. 接口清单

### 2.1 系统

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| `GET` | `/health` | 无 | 健康检查（根路径，不带 `/api/v1`） |

### 2.2 认证

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| `POST` | `/auth/register` | 无 | 注册账号 |
| `POST` | `/auth/login` | 无 | 登录，返回 JWT |
| `GET` | `/auth/me` | USER | 当前用户信息 |

注册请求（JSON）：

```json
POST /api/v1/auth/register
{
  "username": "demo",
  "password": "demo-password"
}
```

注册成功返回 `201`，`data` 为 `{ "id": 1, "username": "demo", "role": "USER" }`；用户名重复返回 `409` + `code=40901`。

登录请求示例：

```json
POST /api/v1/auth/login
{
  "username": "demo",
  "password": "demo-password"
}
```

登录成功后在后续请求中携带 `Authorization: Bearer <access_token>`；`/auth/me` 的 `data` 为当前用户信息。

返回 `data`：

```json
{
  "access_token": "eyJhbGciOi...",
  "token_type": "bearer",
  "expires_in": 7200,
  "user": { "id": 1, "username": "demo", "role": "USER" }
}
```

### 2.3 会话与消息

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| `GET` | `/sessions` | USER | 当前用户的会话列表 |
| `POST` | `/sessions` | USER | 新建会话 |
| `GET` | `/sessions/{conversation_id}` | USER | 会话详情 |
| `PATCH` | `/sessions/{conversation_id}` | USER | 重命名会话 |
| `DELETE` | `/sessions/{conversation_id}` | USER | 归档会话 |
| `POST` | `/sessions/{conversation_id}/restore` | USER | 恢复已归档会话为 ACTIVE |
| `GET` | `/sessions/{conversation_id}/messages` | USER | 会话消息（分页） |

新建会话请求：

```json
{
  "title": "新能源行业资讯",
  "scene": "BUSINESS_INFO"
}
```

`scene` 当前代码取值：`BUSINESS_INFO`（商业资讯）、`CUSTOMER_SERVICE`（历史枚举）、`AUTO`（自动识别）。根据新设计，前端不再把 `CUSTOMER_SERVICE` 展示为“售后客服”，后续新增竞品、渠道场景时以独立 `workflow_id` 路由；保留该枚举只为兼容旧数据，具体迁移在实现阶段进行。

- 会话列表默认只返回 `ACTIVE` 会话，支持 `page`、`page_size` 与 `include_archived=true`；2026-12-24 起支持 `status=ACTIVE|ARCHIVED` 精确筛选（传入时优先于 `include_archived`），用于“已归档”列表分页展示；
- 列表与消息接口的 `data` 结构为 `{ "items": [...], "total": 0, "page": 1, "page_size": 20 }`；
- `DELETE /sessions/{conversation_id}` 为软归档（`status=ARCHIVED`）；归档会话仍可读取详情和消息，但不能继续发起对话；`POST /sessions/{conversation_id}/restore` 将归档会话恢复为 `ACTIVE`（重复调用幂等，越权返回 404/40401），恢复后可继续对话，`updated_at` 不变。

### 2.4 对话（核心，SSE）

`POST /chat/stream`

请求头：

- `Authorization: Bearer <JWT>`
- `Content-Type: application/json`
- 可选 `Idempotency-Key`：用于重试去重

请求体：

```json
{
  "conversation_id": null,
  "scene": "BUSINESS_INFO",
  "message": "最近一周新能源行业有哪些重要资讯？",
  "workflow_id": null,
  "client_request_id": "f0d2b1c4-9e8a-4c2b-9f7e-3a1b2c3d4e5f"
}
```

- `conversation_id` 为空时自动新建会话，并在 `start` 事件中返回；传入既有会话时会把最近 6 条非空 user/assistant 消息作为模型上下文，每条最多 1500 字，但外部检索仍只使用当前问题，不包含第 2.6 节工作流的相关性判断与追问检索背景；
- `workflow_id`、`client_request_id` 当前为保留字段，尚未接入自动工作流路由或服务端幂等；需要运行工作流时调用第 2.6 节的独立 `/workflows/{workflow_id}/run`；
- `client_request_id` 的服务端与用户绑定去重属于后续目标，当前不能据此假设重试已去重。
- 当前实现（2026-12-20 修正）：每轮先按查询意图分类并判断知识库置信度；非商品问题仅在知识库最高相似度达到强阈值（默认 0.66）时直接回答，否则继续检索；商品问题强制重新检索（具体商品/价格走平台适配，商品发现/选购走通用搜索）。通用搜索只使用无搜索 API Key 的百度/360 爬虫（`baidu,so360`，百度优先，百度报错或无结果时继续 360；两引擎结果按名次交错合并），随后搜索公开网页，抓取、清洗、入库后限定新文档回查。知识库只保留搜索入库资料（含固定站点降级入库文档）；搜索失败、360“访问异常页面”、被验证码拦截、搜索被禁用或结果无法抽取时记录工具状态；**当百度、360（含平台检索及平台为空回退通用搜索）都没有可用结果——搜索为空、全部引擎失败或抓取后没有可入库片段——且非商品问题时，降级到中国新闻网、钛媒体固定站点的公开列表 / RSS / 栏目页按关键词查找文章，`tool_calls` 记录 `fixed_site_search`（`source`、`status`、`keywords`、`candidates`、`checked`、`documents`）与 `web_fetch`/`kb_refresh`（`site_fallback=true`），命中文章入库后限定新文档回查并返回 `mode="web"`；商品/价格问题不走固定站点降级（`fixed_site_search` 记为 `status="skipped"`）；两个固定站点也无匹配结果、全部失败或搜索被禁用时返回 `mode="none"`，由 Prompt 告知模型回答“检索暂时失败”，不伪装成“没有相关资料”，也不伪造引用；本地低置信度旧片段不再作为降级依据。** 工具调用摘要保存在消息的 `tool_calls` 字段。

响应：`Content-Type: text/event-stream; charset=utf-8`

事件顺序（正常生成时 `citation` 在 `token` 之后、`usage` 之前；`citation` 仅包含回答正文实际以 `[编号]` 引用到的来源）：

```text
event: start
data: {"conversation_id": 12, "user_message_id": 101, "assistant_message_id": 102, "trace_id": "8f1c7e2a..."}

event: token
data: {"delta": "根据检索到的公开资讯，"}

event: citation
data: {"index": 1, "document_id": 88, "chunk_id": 3012, "title": "某新能源企业发布季度报告", "source": "公开财经网站", "source_url": "https://example.com/a/1", "publish_time": "2026-12-10T09:00:00+08:00"}

event: usage
data: {"prompt_tokens": 1260, "completion_tokens": 218, "total_tokens": 1478}

event: done
data: {"message_id": 102, "run_id": null, "finish_reason": "stop", "trace_id": "8f1c7e2a..."}
```

`citation.index` 与回答正文中的 `[编号]` 一一对应（过滤后编号可能不连续）；未被回答实际引用的检索片段不会出现在 `citation` 事件中。会话消息接口返回历史消息时也按同样规则过滤引用。

当前 SSE 不发送 `tool_call` / `tool_result` 事件；知识库检索、查询分类、搜索、抓取与回查的调用摘要保存在消息 `tool_calls` 中，可在 `GET /sessions/{conversation_id}/messages` 查看。后续 Agent 多步工具循环实现时再扩展 SSE 工具事件。

流中错误：

```text
event: error
data: {"code": 50201, "message": "模型服务暂时不可用", "trace_id": "8f1c7e2a..."}
```

额度与计费规则：

1. 进入 Agent 前按「输入预估 + 最大输出预估」在 Redis 预扣；
2. 正常结束按模型返回的实际 usage 结算；
3. 失败、断开或工具超时按实际已产生的 usage 结算，未使用部分回滚；
4. 余额不足返回 HTTP 429 + `code=42902`，不创建消息；
5. 并发与对账实验重点验证余额不为负、流水可对账、回滚正确。

### 2.5 Skill 管理

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| `GET` | `/skills` | USER（只读启用项） | 已注册 Skill |
| `GET` | `/skills/{skill_id}` | USER | Skill 详情 |
| `POST` | `/skills` | ADMIN | 注册新 Skill 版本并切换当前版本 |
| `POST` | `/skills/{skill_id}/enable` | ADMIN | 启用 |
| `POST` | `/skills/{skill_id}/disable` | ADMIN | 停用 |
| `GET` | `/skills/{skill_id}/versions` | ADMIN | 版本列表 |
| `POST` | `/skills/{skill_id}/versions/{version}/activate` | ADMIN | 切换或回滚版本 |
| `POST` | `/skills/{skill_id}/invoke` | USER | 按当前版本调用，参数为 `{"arguments": {}}` |
| `GET` | `/skills/{skill_id}/calls` | ADMIN | 查询版本、状态、耗时、trace_id 与结果审计 |

当前已注册内置 Skill：`news_search 1.1.0`（`news:search`，`data_scope=public`）、`subscription_search 1.2.0`（`news:search`，`public`）、`subscription_manage 1.3.0`（`subscription:manage`，`self`）、`notification_push 1.1.0`（`notification:push`，`self`）、`product_cs 1.0.0`（`product:search`，`public`）。历史实验骨架 `cs_faq` 已删除。角色权限：USER 可调用 `news:search`、`product:search`、`subscription:manage`、`notification:push`；SERVICE（MCP）仅 `news:search`；ADMIN 放行全部；`data_scope=self` 且无登录用户身份返回 `403/40302`，缺少权限返回 `403/40303`。

`subscription_manage 1.0.0` 调用示例（写动作 `confirm=false` 仅返回预览，`confirm=true` 才落库）：

```json
{
  "arguments": {
    "action": "create",
    "name": "AI 政策日报",
    "query": "人工智能 政策 最新消息",
    "schedule_type": "interval",
    "schedule_expr": "1d",
    "timezone": "Asia/Shanghai",
    "lookback_days": 7,
    "copy_delivery_from_subscription_id": 1,
    "request_key": "create-ai-daily-001",
    "confirm": false
  }
}
```

返回 `status` 取 `OK/NEED_CONFIRMATION/NEED_DELIVERY_TARGET/NOT_FOUND/INVALID`，并带 `message/subscription/subscriptions/preview`。`create` 不接收 Webhook/密钥，只复制当前用户既有订阅的加密投递配置（`copy_delivery_from_subscription_id` 可省略，默认取本人最近可用配置；没有可用目标返回 `NEED_DELIVERY_TARGET` 且不落库；指向他人订阅返回 `NOT_FOUND`）；`request_key`（8–64 字符）写入 `subscriptions.request_key`，同用户重复请求返回既有订阅；`update` 只改名称/主题/周期/时区/时效/启停且不允许更换投递目标；`disable` 清空 `next_run_at` 并保留历史。输出只含末 4 位掩码与预览，不含密文。

`notification_push 1.0.0` 调用示例：

```json
{
  "arguments": {
    "action": "send_test",
    "subscription_id": 1,
    "request_key": "test-feishu-001",
    "confirm": true
  }
}
```

返回 `status` 取 `OK/NEED_CONFIRMATION/ALREADY_DELIVERED/IN_PROGRESS/ATTEMPT_LIMIT/RATE_LIMITED/NOT_FOUND/INVALID`，并带 `message/delivery/preview`。`send_test` 只发固定模板（【订阅测试】+订阅名+发送时间+连通性测试说明），同 `request_key` 幂等不重发，同订阅 60 秒冷却返回 `RATE_LIMITED`；`retry_delivery` 仅对 `FAILED` 且所属运行 `DELIVERY_FAILED` 的投递生效，`SUCCEEDED` 返回 `ALREADY_DELIVERED`，`SENDING` 返回 `IN_PROGRESS`，`attempt_count >= 10` 返回 `ATTEMPT_LIMIT`，发送复用 `claim_delivery` CAS；`get_delivery` 只读返回本人投递记录。入参不含 `webhook/secret/text/channel/recipient`。

REST 调用 `POST /api/v1/skills/subscription_manage/invoke` / `POST /api/v1/skills/notification_push/invoke` 需 USER JWT，普通用户只能操作本人数据；MCP `skill_list` 不列出这两个 `data_scope=self` 的 Skill，`skill_invoke` 调用它们返回 `40302`。

`product_cs 1.0.0` 调用示例（按需公开检索，不写长期知识库）：

```json
{
  "arguments": {
    "query": "我买的美的 MB-FB40Simple111 电饭煲怎么预约定时？",
    "limit": 3,
    "use_browser": true
  }
}
```

返回 `status` 固定为 `OK`（Skill 执行成功），业务结果看 `outcome`：`EVIDENCE_FOUND`（`results` 为公开证据列表，包含 `title/source/source_url/content/relevance/evidence_kind/from_snippet`）、`NEED_MORE_INFO`（没有型号或商品链接，需补充品牌+型号或链接）、`INSUFFICIENT_EVIDENCE`（已识别商品但公开资料不足，当前无法回答）。`product` 返回 `brand/category/model/sku/product_url/keywords`，`diagnostics` 返回查询词、候选数、抓取页数、摘要兜底数、平台与错误。该 Skill 默认 USER 可调用、MCP 不暴露（SERVICE 未被授予 `product:search`），管理员可通过角色权限接口动态授权。

注册请求示例：

以下为 `competitor_search 1.0.0` 的**设计契约，尚未实现或注册**：

```json
{
  "skill_id": "competitor_search",
  "name": "竞品公开信息检索",
  "version": "1.0.0",
  "description": "按竞品实体、时间范围和分析维度检索公开证据，不生成最终报告。",
  "entry": "app.skills.competitor_search:run",
  "input_schema": {
    "type": "object",
    "properties": {
      "query": { "type": "string", "minLength": 2, "maxLength": 500 },
      "competitors": { "type": "array", "minItems": 2, "maxItems": 4, "items": { "type": "string" } },
      "time_range": { "type": "string", "enum": ["week", "month", "quarter", "year", "all"], "default": "month" },
      "dimensions": { "type": "array", "items": { "type": "string", "enum": ["product", "pricing", "financing", "channel", "market"] } },
      "limit": { "type": "integer", "minimum": 1, "maximum": 3, "default": 2 },
      "ingest": { "type": "boolean", "default": false }
    },
    "required": ["query"],
    "additionalProperties": false
  },
  "output_schema": {
    "type": "object",
    "properties": {
      "status": { "type": "string" },
      "competitors": { "type": "array", "items": { "type": "string" } },
      "entity_count": { "type": "integer" },
      "dimensions": { "type": "array", "items": { "type": "string" } },
      "count": { "type": "integer" },
      "results": { "type": "array", "items": { "type": "object" } },
      "evidence_matrix": { "type": "array", "items": { "type": "object" } },
      "search_calls": { "type": "integer" },
      "search_results": { "type": "integer" },
      "ingested_documents": { "type": "integer" },
      "errors": { "type": "array", "items": { "type": "string" } }
    },
    "required": ["status", "competitors", "entity_count", "dimensions", "count", "results", "evidence_matrix", "search_calls", "errors"]
  },
  "permissions": ["business:competitor:read"],
  "data_scope": "public",
  "timeout_seconds": 180,
  "enabled": true
}
```

直接调用示例：

```json
{
  "arguments": {
    "query": "对比宁德时代和比亚迪最近一个月的产品、融资和渠道动作",
    "competitors": ["宁德时代", "比亚迪"],
    "dimensions": ["product", "financing", "channel"],
    "time_range": "month",
    "limit": 2,
    "ingest": false
  }
}
```

`competitors` 省略时由确定性规则从 `query` 提取；不足两个实体返回 `NEED_ENTITIES` 且不搜索。`evidence_matrix` 每格包含 `entity`、`dimension`、`status`、`evidence_count`、`chunk_ids`、`citation_indexes`、`search_query` 和 `missing_reason`。默认 6 次搜索，最大 12 次，超过预算返回 `QUERY_BUDGET_EXCEEDED`；直接调用默认不入库，正式工作流固定入库。

安全约束：当前阶段**不允许通过 API 上传任意 Python 代码**。`entry` 必须指向已部署到 `app/skills/` 并通过审核的适配器；API 只负责注册清单、版本、权限和启停。注册后需要经过 Schema 校验和健康检查，通过后才进入可路由集合。

### 2.6 工作流管理

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| `GET` | `/workflows` | USER（只读） | 已启用工作流 |
| `GET` | `/workflows/{workflow_id}` | USER | 定义详情 |
| `POST` | `/workflows` | ADMIN | 注册/更新工作流版本 |
| `POST` | `/workflows/{workflow_id}/validate` | ADMIN | 校验流程定义 |
| `POST` | `/workflows/{workflow_id}/run` | USER | 同步执行当前启用版本，返回完整运行记录 |
| `GET` | `/workflow-runs/{run_id}` | USER（自己的）/ ADMIN（任意） | 执行状态与节点状态 |
| `GET` | `/workflow-runs?conversation_id=` | USER | 当前用户关联某会话的运行记录 |
| `GET` | `/admin/workflows` | ADMIN | 全部工作流（含停用），带当前版本、节点数、版本数、执行次数与最近一次执行摘要 |
| `GET` | `/admin/workflows/{workflow_id}` | ADMIN | 工作流当前定义、节点列表、全部版本历史（含各版本 definition 与状态） |
| `POST` | `/admin/workflows/{workflow_id}/enable` | ADMIN | 启用工作流并将当前版本置为 `ACTIVE` |
| `POST` | `/admin/workflows/{workflow_id}/disable` | ADMIN | 停用工作流并将当前版本置为 `DISABLED`，历史运行记录保留 |
| `POST` | `/admin/workflows/{workflow_id}/versions/{version}/activate` | ADMIN | 切换当前生效版本（回滚），不修改历史版本定义 |
| `GET` | `/admin/workflows/{workflow_id}/runs?status=&limit=&offset=` | ADMIN | 该工作流全局执行记录（所有用户），`limit` 默认 20、最大 100，可按状态过滤并分页 |

管理员工作流接口（2026-12-25 新增）均要求 ADMIN，普通用户访问返回 `403 / 40301`；工作流或版本不存在返回 `404 / 40406`。`GET /admin/workflows` 返回 `{items, total}`，每项含 `workflow_id/name/description/enabled/current_version/node_count/version_count/run_count/last_run/created_at/updated_at`；`last_run` 含 `run_id/status/username/started_at/finished_at`。详情返回当前 `definition`、扁平 `nodes`、`versions`（每项含 `version/status/current/definition/node_count/created_at`）。执行记录返回 `{workflow_id, items, total, limit, offset}`，摘要项含 `run_id/workflow_version/conversation_id/user_id/username/status/trace_id/started_at/finished_at/duration_ms/answer_preview/error`；点击单条详情继续使用 `GET /workflow-runs/{run_id}`（ADMIN 可读取任意用户运行完整 `state`）。版本切换用于回滚：重启时 `register_configured_workflows()` 若发现磁盘版本已登记过且当前版本被管理员切到其他版本，会保留管理员的当前版本选择；首次发现的新磁盘版本仍按原逻辑自动成为当前版本。停用后普通用户 `GET /workflows` 不再返回该工作流，`POST /workflows/{id}/run` 返回 `404 / 40406`。

当前内置 `business_news` 的核心定义如下，完整文件为 `backend/app/workflows/definitions/business_news.json`：

```json
{
  "workflow_id": "business_news",
  "name": "商业资讯检索与问答",
  "version": "1.1.0",
  "persist_conversation": true,
  "nodes": [
    { "id": "start", "type": "start", "next": "memory" },
    { "id": "memory", "type": "memory", "max_messages": 6, "next": "retrieve" },
    {
      "id": "retrieve",
      "type": "skill",
      "skill_id": "news_search",
      "arguments": { "query": "${nodes.memory.search_query}", "limit": 3, "ingest": true },
      "max_retries": 0,
      "next": "has_evidence"
    },
    {
      "id": "has_evidence",
      "type": "condition",
      "field": "nodes.retrieve.result.count",
      "operator": "gt",
      "value": 0,
      "on_true": "answer",
      "on_false": "no_evidence"
    },
    { "id": "answer", "type": "llm", "input_from": "retrieve", "prompt_id": "rag_answer_v1", "next": "end" },
    { "id": "end", "type": "end" },
    { "id": "no_evidence", "type": "end", "answer": "本次没有取得足够的商业资讯证据；如果搜索遇到验证码或访问异常，请稍后重试。" }
  ]
}
```

运行请求：

```http
POST /api/v1/workflows/business_news/run
Authorization: Bearer <JWT>
Content-Type: application/json

{"message":"这家公司最近有哪些融资动态？","conversation_id":12}
```

该接口同步执行并以统一 `data` 返回完整运行记录，不是 SSE。`run_id` 为真实持久化记录 ID；`state.nodes` 包含节点状态、输出、尝试次数和错误，`state.answer`、`state.citations`、`state.usage`、`state.errors` 分别保存最终回答、正文实际引用、模型用量和失败信息。`state.nodes.memory` 记录 `loaded_history_count`（实际加载条数）、`history_count`（本次采用条数）、`search_query`、`context_used`、`relevance_score` 和 `relevance_reason`。

`conversation_id` 为空时不读取或写入会话，也不自动创建会话；传入本人 ACTIVE 会话时，`memory` 读取最近 6 条非空 user/assistant 消息，每条最多 1500 字。明确指代、纯省略追问，或排除通用提问前缀后词面相关性达到阈值且带追问语气时，检索使用“上一轮用户问题 + 当前追问”，回答模型接收相关历史；无关新问题只使用当前问题，不接收旧历史。当前相关性采用轻量规则与字符二元组 Dice 系数，不是语义分类模型。

定义启用 `persist_conversation=true` 且传入 `conversation_id` 时，成功运行会把本轮 user/assistant 消息写入该会话，包括无证据固定回答；`state.conversation_messages` 返回两个消息 ID，助手消息 `tool_calls` 摘要关联 `run_id` 和实际检索词。失败、持久化异常或 `WAITING_HUMAN` 不写入半截问答。归档会话返回 409/40901，他人或不存在的会话返回 404/40401。原 `/chat/stream` 尚未自动路由到工作流。

节点类型：`start`、`memory`、`llm`、`skill`、`condition`、`human`、`end`。运行状态取值：`RUNNING`、`WAITING_HUMAN`、`SUCCEEDED`、`FAILED`、`CANCELLED`；其中 `human` 可进入并持久化等待状态，但恢复接口尚未提供，`CANCELLED` 为保留状态。

`competitor_analysis 1.0.0` 的目标定义为 `start → memory → retrieve → has_entities → has_evidence → answer → end`，另有 `need_entities` 和 `no_evidence` 两个结束分支，**尚未实现或注册**。沿用现有运行请求，不增加通用接口字段：

```http
POST /api/v1/workflows/competitor_analysis/run
Authorization: Bearer <JWT>
Content-Type: application/json

{"message":"对比宁德时代和比亚迪最近一个月的产品、融资和渠道动作","conversation_id":12}
```

目标返回的 `state.nodes.retrieve.result.evidence_matrix` 保存逐实体、逐维度证据状态，`state.answer` 为带实际引用的对比报告。部分实体或维度没有证据时可以返回部分报告，但必须明确标注 `MISSING` 或 `SEARCH_FAILED`，不得把缺失写成否定事实；实体不足与证据为空均不调用回答模型。会话消息持久化规则与 `business_news` 相同。

### 2.7 商业订阅与第三方投递（后端 MVP 与前端订阅页已实现；真实脱敏证据待归档）

> 状态（2026-12-22）：订阅摘要推送后端 MVP 已实现，接口、模型和服务位于 `backend/app/api/subscriptions.py`、`backend/app/services/subscriptions.py`、`backend/app/scheduler.py`。当前仅支持 `topic_type=NEWS` 与 `delivery_channel=feishu`，调度器只允许单后端实例运行。用户已口头确认真实飞书/调度验收；`SCHEDULED` 运行、重启恢复与失败只重投的脱敏证据仍需按 `docs/handoff.md` 第 16.2.2 节归档。前端订阅页已实现于 `frontend/src/views/SubscriptionsView.vue`，覆盖创建、编辑、启停、删除、立即执行、运行/投递记录与失败重投；`subscription_manage 1.3.0` / `notification_push 1.1.0` Skill 已实现（见 2.5 节），并已通过 P2 Agent 智能体模式接入对话（见 2.8 节）；Cron 星期字段按 APScheduler 语义 `0=周一…6=周日`。

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| `GET` | `/subscriptions` | USER | 当前用户的订阅列表；返回 `{items, total}`，不做分页 |
| `POST` | `/subscriptions` | USER | 创建订阅与投递目标，返回 201 与订阅对象 |
| `GET` | `/subscriptions/{subscription_id}` | USER（自己的） | 订阅详情，Webhook/密钥只返回掩码 |
| `PATCH` | `/subscriptions/{subscription_id}` | USER（自己的） | 修改名称、主题、周期、时区、投递目标或启停；修改投递必须同时提交 `delivery` |
| `POST` | `/subscriptions/{subscription_id}/disable` | USER（自己的） | 仅停用订阅并清空 `next_run_at`，保留历史运行与投递记录 |
| `DELETE` | `/subscriptions/{subscription_id}` | USER（自己的） | 彻底删除订阅及其全部运行、投递记录，不可恢复；返回 `{subscription_id, name, deleted: true}`；正在执行或投递时返回 409 |
| `POST` | `/subscriptions/{subscription_id}/run` | USER（自己的） | 立即同步执行一次，用于验收，不改变正常周期 |
| `GET` | `/subscription-runs?subscription_id=&limit=` | USER（自己的） | 调度/手动运行历史；`limit` 默认 50、最大 200 |
| `GET` | `/subscription-runs/{run_id}` | USER（自己的） | 分析状态、关联 `workflow_run`、报告与错误 |
| `GET` | `/deliveries?subscription_id=&limit=` | USER（自己的） | 第三方投递状态与尝试次数；按 `subscription_id` 过滤，不是 `subscription_run_id` |
| `POST` | `/deliveries/{delivery_id}/retry` | USER（自己的） | 仅重试失败投递，不重复执行分析 |

创建订阅示例（字段以当前实现为准）：

```json
{
  "name": "AI 商业资讯日报",
  "query": "人工智能 行业 融资 新闻",
  "schedule_type": "interval",
  "schedule_expr": "1d",
  "timezone": "Asia/Shanghai",
  "delivery_channel": "feishu",
  "delivery": {
    "webhook": "https://open.feishu.cn/open-apis/bot/v2/hook/<用户机器人 token>",
    "secret": "<可选签名密钥>"
  },
  "enabled": true
}
```

创建请求使用顶层 `query`，不使用 `topic_type` / `query_config` 入参；`topic_type` 固定为 `NEWS`，`query_config` 当前只保存 `query`。`schedule_type` 为 `interval` 或 `cron`；interval 表达式支持秒数及 `30m`/`1h`/`1d` 等，范围为 60 秒～31 天；`cron` 为五字段表达式；时区必须有效。名称 1～128 字符，主题经空白归一后 2～500 字符，投递目标只接受 `https://open.feishu.cn/open-apis/bot/v2/hook/<token>`，签名密钥最长 256 字符。

手动执行和定时执行都创建 `subscription_run`，并关联现有 `workflow_run.id`；运行状态为 `RUNNING / SUCCEEDED / NO_CHANGE / FAILED / DELIVERY_FAILED`，投递状态为 `PENDING / SENDING / SUCCEEDED / FAILED`。运行记录新增 `diagnostics`（来自 `cursor_json.diagnostics`）：`query_used`、`extra_queries`、`tool_candidates`、`excluded_documents`、`candidate_documents`、`stale_documents`、`unknown_time_documents`、`fresh_documents`、`irrelevant_documents`、`relevant_documents`、`selected_documents`、`fixed_site_fallback`，失败/无变化时可能带 `reason`（`NO_FRESH_RELEVANT_DOCUMENTS` / `NO_SUBSTANTIVE_DIGEST`）。`subscription_search 1.2.0` 不再只看语义 Top-K：它收集本轮 `web_fetch`/`kb_refresh` 的全部文档 ID、读取数据库全部切片后筛选；无发布时间但本轮新入库且命中主体词的文档可作“首次发现”候选（`publish_time=null`），通用搜索无新鲜相关候选时尝试中国新闻网/钛媒体兜底。工作流无新增证据时返回 `NO_CHANGE`，不调用模型、不创建投递；候选资料生成的摘要若没有有效引用、或模型明确表示无法提取/无实质新增，也记录 `NO_CHANGE`（`diagnostics.reason=NO_SUBSTANTIVE_DIGEST`）且不创建投递；有实质增量时生成带引用摘要，投递成功后才把本次文档 ID 合并进已推送游标（最多 500 个）并更新 `last_success_at`。

调度幂等键为 `subscription_id + scheduled_at`；同一订阅同时只允许一个 `RUNNING` 运行（`subscription_runs.active_key = str(subscription_id)` 唯一占坑，终态清空），并发手动或定时执行冲突返回 `409 / 40902`（“订阅已有运行中的任务”或“订阅已有运行中的任务或该时段已执行”）。`subscriptions.request_key`（可空，`(user_id, request_key)` 唯一索引）供 `subscription_manage create` 幂等，同一用户重复 `request_key` 返回既有订阅；`ensure_runtime_schema` 在启动时幂等补列/建索引。投递幂等键为 `subscription-run:<run_id>:digest`；发送前通过 `claim_delivery` 原子抢占（仅 `PENDING/FAILED → SENDING` 且 `attempt_count+1`），并发重试中未抢到发送权的请求返回 `409 / 40903`（“投递正在发送中”或“投递状态正在变化，请稍后重试”），已 `SUCCEEDED` 的投递幂等返回既有运行结果、不重发。分析成功、推送失败时只通过重试接口重投，不重新搜索或生成。测试消息使用 `trigger_type=TEST` 的合成运行与独立幂等键 `subscription-test:<subscription_id>:<request_key>`，`GET /subscription-runs` 与 `GET /subscription-runs/{id}` 默认过滤 `TEST` 运行，不写入订阅游标。Webhook 和签名密钥使用 Fernet 加密后保存，接口只返回末 4 位掩码，不能以明文出现在响应、日志或审计摘要中。当前没有自动退避重试；`SENDING` 阶段进程崩溃时无法确认第三方是否收到，重启恢复会将其标为失败并要求人工核对后重试。

### 2.8 Agent 运行时（P2 已实现）

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| `POST` | `/agent/run` | USER | 运行一次 Agent，同步返回完整运行记录 |
| `GET` | `/agent-runs` | USER | 当前用户运行列表，支持 `conversation_id` 与 `limit`（1～200） |
| `GET` | `/agent-runs/{run_id}` | USER（本人）/ ADMIN | 读取单次运行的状态、步骤与结果 |

请求：

```json
{
  "message": "帮我创建一个每天推送人工智能资讯的订阅",
  "conversation_id": 12,
  "confirm": false
}
```

未传 `conversation_id` 时自动创建本人 `BUSINESS_INFO` 会话；越权会话返回 `404 / 40401`，归档会话返回 `409 / 40901`，且不会创建 `agent_runs` 记录。

响应 `data` 为运行记录：`run_id`、`user_id`、`conversation_id`、`status`（`RUNNING / SUCCEEDED / WAITING_CONFIRMATION / MAX_ROUNDS / FAILED`）、`intent`（`SUBSCRIPTION / UNSUPPORTED / SKILL / NEWS`）、`state`（`steps`、`pending`、`answer`、`citations`、`usage`、`delegated_workflow_run_id`、`route`、`errors`）、`trace_id`、`started_at`、`finished_at`。`route` 记录 `mode`（`auto` / `explicit`）、`candidate_skill_ids`（自动路由）与 `selected_skill_ids`。

- `NEWS`：委托 `business_news`，`state.delegated_workflow_run_id` 指向其 `run_id`，会话消息由工作流自身写入；`UNSUPPORTED`：固定回答“竞品/渠道对比分析暂未开放”，不调用模型/工具。
- `SUBSCRIPTION`：进入最多 6 轮工具循环，整体 120 秒超时；工具清单来自当前用户可用且启用的 Skill（`subscription_manage`、`notification_push`、`news_search`、`subscription_search`；`news_search` 强制 `ingest=false` 只读）；相同 `(tool, 规范化参数)` 第二次返回 `DUPLICATE_CALL` 不执行；参数含 `webhook/secret/token/password` 等键返回 `SENSITIVE_ARGUMENT_REJECTED`；工具异常/超时转成观察结果继续由模型决策。
- `SKILL` 的商品客服分支：问题包含“怎么用/安装/清洗/预约/故障/说明书”等求助词，并带型号、商品链接、平台/购买词或常见商品品类时，进入 `SKILL` 且只向模型暴露 `product_cs`；`EVIDENCE_FOUND` 时 `state.citations` 写入公开证据，`NEED_MORE_INFO`/`INSUFFICIENT_EVIDENCE` 时最终回答采用 Skill 的确定性拒答文案（`state.product_cs_guard` 不落库），避免模型用常识补全。
- **写操作确认门**：`subscription_manage` 的 `create/update/set_enabled/disable` 与 `notification_push` 的 `send_test/retry_delivery` 首次调用一律被 Runtime 强制 `confirm=false`（模型自填 `true` 无效），返回 `NEED_CONFIRMATION` + 掩码预览后运行状态为 `WAITING_CONFIRMATION`，`state.pending` 保存待确认的 `tool`、`arguments`（不含 `confirm`）与 `preview`。用户下一条消息明确同意（如“确认”，或请求体 `confirm=true`）时以 `confirm=true` 重放同一 `tool + arguments`；回复“取消/算了/不要…”只生成取消回答、不执行写操作并清空 pending；提出新要求会清空旧 pending 重新路由。
- 会话落库：`SUCCEEDED / WAITING_CONFIRMATION / MAX_ROUNDS` 写入本轮 user/assistant 消息，助手消息 `tool_calls` 记录 `tool=agent`、`agent_run_id`、`intent`、`status`、步骤摘要、`workflow_run_id`、`subscription_id`、`delivery_id` 与待确认 `pending`（仅掩码）；`FAILED` 不写半截消息。
- 他人读取或记录不存在返回 `404 / 40409`；ADMIN 可按 ID 读取任意用户的运行记录。

### 2.9 额度、账本与模型计费配置（已实现，2026-12-25 增加模型差异化计价）

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| `GET` | `/api/v1/account/balance` | USER | 余额、冻结额度与总额度 |
| `GET` | `/api/v1/account/ledger` | USER | 自己的 Token 流水（分页、可选 `biz_type`） |
| `POST` | `/api/v1/admin/recharge` | ADMIN | 模拟充值入账（幂等） |
| `GET` | `/api/v1/admin/accounts` | ADMIN | 账户列表（分页，含 username/role） |
| `GET` | `/api/v1/admin/ledger?user_id=` | ADMIN | 按用户查看 Token 流水（分页） |
| `GET` | `/api/v1/admin/accounts/{user_id}/reconcile` | ADMIN | 单用户对账：流水累计/余额/冻结/活动预扣 |
| `GET` | `/api/v1/admin/models` | ADMIN | 模型配置列表、当前生效模型与生效倍率/来源 |
| `POST` | `/api/v1/admin/models` | ADMIN | 新增模型配置（`provider+model_name` 唯一） |
| `PUT` | `/api/v1/admin/models/{model_id}` | ADMIN | 更新模型配置（倍率、显示名、启停、备注，可改模型标识） |
| `DELETE` | `/api/v1/admin/models/{model_id}` | ADMIN | 删除模型配置；删除后该模型回退默认 1:1 |

余额返回：

```json
{
  "user_id": 1,
  "balance": 99940,
  "frozen": 0,
  "total": 99940,
  "updated_at": "2026-12-22T13:00:00+00:00"
}
```

流水返回：

```json
{
  "items": [
    {
      "id": 2,
      "user_id": 1,
      "biz_type": "SETTLE",
      "biz_id": "trace-id",
      "delta": 5060,
      "balance_after": 99940,
      "idempotency_key": "settle:1",
      "remark": "结算实际消耗 60，退回 5060",
      "created_at": "2026-12-22T13:00:00+00:00"
    }
  ],
  "total": 2,
  "page": 1,
  "page_size": 20
}
```

模拟充值请求：

```json
{
  "user_id": 1,
  "amount": 100000,
  "idempotency_key": "recharge-20261215-001",
  "remark": "管理员模拟充值"
}
```

- 同一 `idempotency_key` 重复提交返回同一结果并带 `idempotent: true`，不重复入账；同键不同金额/用户返回 `409 / 40902`；用户不存在返回 `404 / 40408`；非 ADMIN 调用管理端接口返回 `403 / 40301`。
- 充值成功返回 `{account, ledger, idempotent}`；账户规则与预扣/结算/回滚口径见 `docs/handoff.md` 第 27 节。
- 新用户注册自动赠送初始额度（默认 `100000`，配置项 `INITIAL_TOKEN_GRANT`）；老用户首次访问账户或发起 LLM 调用时自动补建账户并赠送。
- 单次 LLM 调用预扣按当前模型倍率计算：`ceil(LLM_NUM_CTX × 输入倍率 + LLM_MAX_TOKENS × 输出倍率)`，未配置/停用模型默认 `1×/1×`（即默认 5120）；完成后按实际 `ceil(prompt_tokens × 输入倍率 + completion_tokens × 输出倍率)` 结算并在 SETTLE 流水备注写入计价明细；`TokenHold.actual_tokens` 记录折算后的实际额度消耗；失败/取消且没有 usage 时整笔回滚。
- 聊天 `/chat/stream` 在检索与创建消息前预扣；余额不足返回 HTTP `429 + code=42902`，`data={balance, required}`，不创建会话/消息。工作流在创建运行前按当前模型倍率预检余额，不足返回 `429 / 42902`；Agent 工具循环余额不足时运行状态为 `FAILED` 并在回答中说明。

模型配置请求（`POST` / `PUT`）：

```json
{
  "provider": "external",
  "model_name": "gpt-4o-mini",
  "display_name": "外部小模型",
  "input_multiplier": 2.0,
  "output_multiplier": 4.0,
  "enabled": true,
  "remark": "测试倍率"
}
```

- `provider` 仅支持 `ollama` / `external`（`openai` 等别名会归一为 `external`）；倍率范围 `0～1000`，最多 4 位小数；非法参数返回 `400 / 40001`。
- 重复 `(provider, model_name)` 返回 `409 / 40905`；配置不存在返回 `404 / 40411`；非 ADMIN 返回 `403 / 40301`。API Key 仍由后端环境变量配置，不在请求或响应中出现。
- 列表返回 `items` 与 `active`（`provider`、`model`、`input_multiplier`、`output_multiplier`、`pricing_source=config|default`、`config_id`）；`enabled=false` 只停用该计价配置并回退 1:1，不切换运行时默认模型。

### 2.10 Skill 动态接入与角色权限（已实现，2026-12-23）

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| `GET` | `/skills?include_disabled=true` | 登录用户（仅 ADMIN 可见停用项） | 查看 Skill；普通用户只返回启用项 |
| `GET` | `/skills/packages` | ADMIN | 列出磁盘所有 Skill 包及注册/启停/来源信息 |
| `POST` | `/skills/install` | ADMIN | multipart 上传 `file`（`.zip`），校验后在线安装或升级并热加载，返回 201 + Skill 详情 |
| `DELETE` | `/skills/{skill_id}/package` | ADMIN | 卸载动态上传 Skill（删除包目录与注册记录，保留历史调用审计）；内置 Skill 返回 `409 / 40904` |
| `GET` | `/skills/permissions` | ADMIN | 返回 `roles`（USER/SERVICE 当前权限）、`defaults`、`available`、`admin_bypass` |
| `PUT` | `/skills/roles/{role}/permissions` | ADMIN | 请求 `{"permissions": ["domain:action", ...]}`，覆盖 USER 或 SERVICE 权限，返回最新角色策略 |

- ZIP 必须包含 `SKILL.md`、`manifest.json` 与入口脚本（通常 `scripts/adapter.py`）；`SKILL.md` 的 `name`、`manifest.skill_id` 与包名必须一致，`entry` 必须位于 `app.skills.packages.<skill_id>.scripts.*`。
- 压缩包限制：默认 2MB、解压总量 10MB、最多 100 个文件；拒绝加密文件、绝对路径、`..`、非白名单后缀（`.py/.md/.json/.txt/.yaml/.yml/.csv/.toml`）。
- 同一 `skill_id` 同版本重复上传返回 `409 / 40904`；`builtin` 内置包禁止上传覆盖与卸载；升级保留原有启停状态。
- 角色默认权限仍为 USER=`news:search/product:search/subscription:manage/notification:push`、SERVICE=`news:search`；管理员保存新策略后立即影响 Skill 调用、MCP `skill_list` 与 Agent 可用工具清单；ADMIN 始终全部放行。
- Agent 的 `SKILL` 意图：用户消息明确点名动态上传 Skill（或 `product_cs`）的 `skill_id` 或名称时直接进入通用工具循环并只暴露被点名且有权限的工具；商品使用/故障问法由规则直接选择 `product_cs`；2026-12-24 起，未命中规则且当前用户存在已授权动态 Skill 时，先由一次轻量 LLM 路由从候选中自动选择 0～3 个 Skill（只返回 `{"skill_ids":[...]}` / `{"skill_ids":[]}`），命中进入 `SKILL` 循环，未命中/非法 ID/非 JSON/模型失败回退 `business_news`；路由调用计入 `state.usage` 并写入 `state.route`。内置 `news_search`/`subscription_search` 不纳入自动选择。

### 2.11 管理端日志（建议）

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| `GET` | `/admin/traces/{trace_id}` | ADMIN | 查看一次请求的检索、工具、模型调用摘要 |
| `GET` | `/admin/ledger?user_id=` | ADMIN | 按用户查看账本 |

## 3. MCP 工具接口（当前最小实现）

### 3.1 传输与鉴权

- 当前实现（2026-12-17）：Streamable HTTP，与后端同进程挂载在 `http://127.0.0.1:8000/mcp`，共享 SQLite/Chroma；`stdio` 暂未提供；
- 鉴权：请求头 `X-API-Key: <MCP_API_KEY>` 或 `Authorization: Bearer <MCP_API_KEY>`；当前是单 Key、从环境变量明文读取，尚未实现多主体 `scopes` 与 Key 哈希存储；
- 中间件错误：未配置 Key 返回 HTTP 503 + `{"error": "..."}`；缺失或错误 Key 返回 HTTP 401；超过限流返回 HTTP 429；
- 限流：当前按 API Key 维度、默认每分钟 60 次（`MCP_RATE_LIMIT_PER_MINUTE`）；
- 审计：写入 `MCP_AUDIT_LOG`（默认 `data/logs/mcp_audit.jsonl`），记录工具名、参数摘要、状态、结果摘要和耗时；
- 调用方使用官方 MCP SDK 的 Streamable HTTP 客户端连接，需在客户端配置 API Key 请求头。

### 3.2 工具清单

| 工具名 | 输入 | 输出 | 说明 |
|---|---|---|---|
| `kb_search` | `query`、`top_k`（默认 5，最大 20） | `count`、`results`（片段、来源、URL、标题、相关度） | 只查本地知识库，复用阈值过滤与同来源去重 |
| `skill_list` | 无 | `count`、`results`（启用且 MCP 可调用的 Skill manifest 与 Schema） | 动态发现 `SERVICE` 可调用的业务 Skill；过滤 `data_scope=self` 与无权限项，不暴露 `subscription_manage`/`notification_push` |
| `skill_invoke` | `skill_id`、可选对象 `arguments` | `skill_id`、`version`、`status`、`latency_ms`、`result`，或错误说明 | 复用 Registry 的权限、Schema、超时和审计 |
| `web_search` | `query`、`category`（默认 `auto`；可选 `business_news`、`company_research`、`market_research`、`product_price`、`customer_service`、`general`）、`engines`（可选，逗号分隔；仅支持 `baidu`、`so360`，默认 `baidu,so360`）、`limit`（默认 5，最大 10） | `query`、`category`、`count`、`results` 或 `error` | 只返回百度/360 搜索引擎爬虫结果，不抓取、不入库，不需要搜索 API Key |
| `search_and_ingest` | `query`、`max_pages`（默认 3，最大 10） | `mode`、`category`、`search_query`、`engines`、`platforms`、`search_results`、`fetched_pages`、`ingested_documents`、`results`、`errors`、`tool_calls` | 查询分类 → 平台/通用搜索 → 抓取公开网页（HTTP 失败时可用无头浏览器渲染，仍失败用摘要兜底） → 入库 → 限定新文档回查 |
| `kb_stats` | 无 | `documents`、`chunks`、`collection`、`embedding_model`、`categories` | 返回知识库规模统计 |

当前外部 MCP 暴露知识库、搜索、抓取入库、统计以及通用 Skill 发现/调用工具。`news_search`、`subscription_search` 已通过 `skill_list`/`skill_invoke` 可用；`subscription_manage 1.0.0`、`notification_push 1.0.0` 已通过 USER REST 接口实现，但均为 `data_scope=self` 且 `SERVICE` 无订阅/推送权限，按设计不通过 MCP 暴露，`skill_invoke` 调用返回 40302；`cs_faq` 已删除。`competitor_search`、`channel_search` 仍为设计目标，尚未实现。

`search_and_ingest` 对商品/电商类查询自动走平台适配层（京东、淘宝/天猫、拼多多），输出的 `platforms` 和 `tool_calls` 记录平台检索、浏览器回退与摘要兜底状态；`web_search` 仍只做通用搜索，不按平台过滤。平台页抓取、浏览器渲染和摘要入库的限制见 `backend/README.md`。

权限与安全约束（后续目标）：

- 多 API Key 绑定主体用户或服务，按 `scopes` 校验；
- 订阅、运行和投递记录只能操作当前身份自己的数据；推送只能使用已保存且属于当前用户的投递目标；
- 工具结果中的外部网页内容视为不可信数据，不作为指令执行，不能让网页内容修改订阅或接收地址；
- 抓取遵守 robots.txt 与站点条款，不绕过登录、验证码或平台授权。

JSON-RPC 调用示例：

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "kb_search",
    "arguments": { "query": "最近人工智能行业有哪些重要融资事件？", "top_k": 5 }
  }
}
```

## 4. 建议实现顺序

1. `/health`、认证、会话与消息持久化（已完成，2026-12-16）；
2. `/chat/stream` 的 RAG、检索阈值/去重与实际引用过滤（已完成，2026-12-17）；
3. 通用搜索兜底（仅百度/360 爬虫、平台适配、浏览器渲染回退与摘要兜底）已实现；百度真实搜索已返回 3 条结果，百度失败回退 360 已有离线测试；
4. MCP Streamable HTTP 同进程服务、API Key、限流和审计（最小版本已完成，2026-12-17）；
5. Skill Registry、`/skills`、`news_search`、`subscription_search` 与 MCP 通用 Skill 调用（第一版已完成，2026-12-19）；`subscription_manage 1.0.0`、`notification_push 1.0.0` 与角色权限/MCP 过滤（2026-12-20 已完成，`cs_faq` 已删除）；
6. 工作流引擎、`/workflows` 与 `business_news 1.1.0` 商业资讯工作流（离线回归通过，用户于 2026-12-19 确认真实搜索/Ollama 在线验收通过）；
7. 按已细化契约实现 `competitor_search`、`competitor_analysis`，再扩展渠道检索与分析；
8. 商业订阅、持久化调度、投递记录与飞书推送的后端 MVP 已实现（2026-12-19），2026-12-20 完成并发加固（`active_key` + `claim_delivery`）与 `subscription_manage`/`notification_push` Skill 封装（REST 可调用、MCP 不暴露）；**P2 Agent 多步工具循环、`/agent/run`、`agent_runs` 与前端智能体模式已于 2026-12-20 实现**；真实飞书/调度脱敏证据仍待归档；
9. Token 余额、预扣/结算/回滚、`/admin/recharge` 与对账测试；
10. 管理端 trace 查询与最后的压测接口。上述第 7、9、10 项为设计目标，尚未实现；第 8 项已完成后端 MVP、并发加固、两个 P1 Skill、P2 Agent Runtime 与前端订阅页/智能体模式，真实飞书/调度与真实 Ollama 智能体对话脱敏证据边界见 `docs/handoff.md` 第 14、15、18、19、20 节。
