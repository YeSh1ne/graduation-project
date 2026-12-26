# 数据库设计（ER）

> 版本：v1.5　日期：2026-12-23  
> 数据库：MySQL 8，字符集 `utf8mb4`，排序规则 `utf8mb4_0900_ai_ci`  
> 对应模块：用户与会话、Token 账本、文档与知识库、Skill/工作流、商业订阅与第三方投递、Agent 运行记录  
> 实现边界：`token_accounts`、`token_ledger`、`token_holds`（2026-12-22）、`model_configs`（2026-12-25 模型计费倍率配置）、`skill_role_policies`（2026-12-23 动态 Skill 权限策略）、`subscriptions`、`subscription_runs`、`deliveries`、`agent_runs` 已在开发环境 SQLite 中实现，启动时由 `init_db()` 的 `create_all` 幂等创建并由 `ensure_runtime_schema` 补齐 `active_key`、`request_key` 与唯一索引；MySQL 部署与新机器迁移尚未验收。原 `cs_orders`、`tickets` 移出核心范围

## 1. 设计原则

- MySQL 是业务数据的权威数据源；Chroma 中的向量是可重建索引。
- Token 数量用 `BIGINT` 整数表示，时间统一用 `DATETIME`（UTC 或统一东八区，项目内保持一致）。
- JSON 字段用于保存清单、消息引用、工具调用参数等可变结构；需要检索或统计的字段单独建列。
- 所有表包含 `created_at`；需要更新的表包含 `updated_at`。
- 交易和外部可重试调用使用幂等键。
- 评测集与原始数据以文件形式存放在 `data/` 与 `backend/app/eval/datasets/`，不进入业务库。

## 2. ER 图

```mermaid
erDiagram
    users ||--|| token_accounts : owns
    users ||--o{ token_ledger : has
    users ||--o{ token_holds : reserves
    users ||--o{ conversations : starts
    users ||--o{ api_keys : issues
    conversations ||--o{ messages : contains
    conversations ||--o{ workflow_runs : produces
    documents ||--o{ chunks : splits
    users ||--o{ subscriptions : owns
    subscriptions ||--o{ subscription_runs : schedules
    subscriptions ||--o{ deliveries : sends
    workflow_runs ||--o{ subscription_runs : executes
    subscription_runs ||--o{ deliveries : produces
    skills ||--o{ skill_versions : versions
    workflows ||--o{ workflow_versions : versions
    workflows ||--o{ workflow_runs : executes
    messages ||--o{ tool_calls : records
    workflow_runs ||--o{ tool_calls : invokes

    users {
        bigint id PK
        varchar username UK
        varchar password_hash
        varchar role "USER / ADMIN"
        varchar status "ACTIVE / DISABLED"
        datetime created_at
        datetime updated_at
    }

    api_keys {
        bigint id PK
        bigint owner_user_id FK
        varchar key_hash UK
        varchar name
        json scopes
        boolean enabled
        datetime expires_at
        datetime created_at
    }

    token_accounts {
        bigint id PK
        bigint user_id FK UK
        bigint balance "可用 Token"
        bigint frozen "预扣中的 Token"
        datetime updated_at
    }

    token_ledger {
        bigint id PK
        bigint user_id FK
        varchar biz_type "GRANT / RECHARGE / HOLD / SETTLE / REFUND"
        varchar biz_id
        bigint delta
        bigint balance_after
        varchar idempotency_key UK
        varchar remark
        datetime created_at
    }

    token_holds {
        bigint id PK
        bigint user_id FK
        bigint amount "预扣额度"
        bigint actual_tokens "实际 usage，可空"
        varchar status "HELD / SETTLED / REFUNDED"
        varchar biz_type "CHAT / WORKFLOW / AGENT"
        varchar biz_id
        varchar idempotency_key UK
        datetime created_at
        datetime settled_at
    }

    conversations {
        bigint id PK
        bigint user_id FK
        varchar title
        varchar scene "BUSINESS_INFO / CUSTOMER_SERVICE / AUTO"
        varchar workflow_id
        varchar status "ACTIVE / ARCHIVED"
        datetime created_at
        datetime updated_at
    }

    messages {
        bigint id PK
        bigint conversation_id FK
        varchar role "user / assistant / tool"
        text content
        json citations
        json tool_calls
        int prompt_tokens
        int completion_tokens
        varchar trace_id
        datetime created_at
    }

    documents {
        bigint id PK
        varchar source
        varchar source_url
        varchar title
        text content
        datetime publish_time
        varchar category
        varchar content_hash UK
        varchar version
        varchar status "ACTIVE / ARCHIVED"
        datetime created_at
        datetime updated_at
    }

    chunks {
        bigint id PK
        bigint document_id FK
        int chunk_index
        text content
        int token_count
        varchar vector_id
        json metadata
        varchar doc_version
        datetime created_at
    }

    skills {
        bigint id PK
        varchar skill_id UK
        varchar name
        varchar description
        varchar current_version
        boolean enabled
        varchar owner_name
        datetime created_at
        datetime updated_at
    }

    skill_versions {
        bigint id PK
        bigint skill_id FK
        varchar version
        json manifest
        varchar status "ACTIVE / DEPRECATED / DISABLED"
        datetime created_at
    }

    skill_role_policies {
        bigint id PK
        varchar role UK
        json permissions
        datetime created_at
        datetime updated_at
    }

    workflows {
        bigint id PK
        varchar workflow_id UK
        varchar name
        varchar description
        varchar current_version
        boolean enabled
        datetime created_at
        datetime updated_at
    }

    workflow_versions {
        bigint id PK
        bigint workflow_id FK
        varchar version
        json definition
        varchar status "ACTIVE / DEPRECATED / DISABLED"
        datetime created_at
    }

    workflow_runs {
        bigint id PK
        bigint workflow_id FK
        varchar workflow_version
        bigint conversation_id FK
        bigint user_id FK
        varchar status "RUNNING / WAITING_HUMAN / SUCCEEDED / FAILED / CANCELLED"
        json state
        varchar trace_id
        datetime started_at
        datetime finished_at
    }

    tool_calls {
        bigint id PK
        bigint run_id FK
        bigint message_id FK
        varchar skill_id
        varchar tool_name
        json args_json
        json result_json
        varchar status "OK / ERROR / TIMEOUT"
        int latency_ms
        varchar trace_id
        datetime created_at
    }

    subscriptions {
        bigint id PK
        bigint user_id FK
        varchar name
        varchar topic_type "NEWS / COMPETITOR / CHANNEL"
        json query_config
        varchar schedule_type "interval / cron"
        varchar schedule_expr
        varchar timezone
        varchar delivery_channel "feishu / dingtalk / wecom"
        text delivery_config_ciphertext
        boolean enabled
        datetime next_run_at
        datetime last_success_at
        varchar request_key "可空；Skill create 幂等键，(user_id, request_key) 唯一"
        datetime created_at
        datetime updated_at
    }

    subscription_runs {
        bigint id PK
        bigint subscription_id FK
        bigint workflow_run_id FK
        datetime scheduled_at
        varchar trigger_type "SCHEDULED / MANUAL / RETRY"
        varchar status "PENDING / RUNNING / SUCCEEDED / FAILED"
        varchar active_key "RUNNING 时写入 subscription_id，终态清空"
        json cursor_json
        text error
        datetime started_at
        datetime finished_at
        datetime created_at
    }

    deliveries {
        bigint id PK
        bigint subscription_id FK
        bigint subscription_run_id FK
        varchar channel "feishu / dingtalk / wecom"
        varchar target_masked
        json payload_json
        varchar status "PENDING / SENDING / SUCCEEDED / FAILED"
        varchar idempotency_key UK
        int attempt_count
        varchar response_summary
        datetime delivered_at
        datetime created_at
        datetime updated_at
    }
```

## 3. 表说明

| 表 | 作用 | 关键约束 |
|---|---|---|
| `users` | 用户账号与角色 | `username` 唯一；密码只存哈希 |
| `api_keys` | 外部 MCP / API 调用凭证 | `key_hash` 唯一；只存哈希；支持过期与禁用 |
| `token_accounts` | 每个用户的 Token 余额 | `user_id` 唯一；`balance >= 0` 且 `frozen >= 0`；已实现 |
| `token_ledger` | Token 变动流水 | `idempotency_key` 唯一；记录每次可用余额变动后的 `balance_after`；流水 `delta` 合计等于 `token_accounts.balance`；已实现 |
| `token_holds` | 一次 LLM 调用的预扣记录 | `idempotency_key` 唯一；状态 `HELD → SETTLED / REFUNDED`；`HELD` 预扣 `amount` 合计等于 `token_accounts.frozen`；`actual_tokens` 为经模型倍率折算后的实际额度消耗；已实现 |
| `model_configs` | 模型计费倍率配置 | `(provider, model_name)` 唯一（`uq_model_configs_provider_model`）；`input_multiplier` / `output_multiplier` 为 `Numeric(10,4)`（0～1000），未配置/停用回退 1:1；不保存 API Key；已实现 |
| `conversations` | 用户会话 | 按用户和创建时间索引 |
| `messages` | 对话消息 | 按会话和创建时间索引；保存引用与 token 消耗 |
| `documents` | 文档元数据与正文 | `content_hash` 唯一，用于去重 |
| `chunks` | 文档切片及向量定位 | `document_id + chunk_index` 唯一；`doc_version` 支持重建 |
| `skills` | Skill 当前状态 | `skill_id` 唯一；`enabled` 控制启停 |
| `skill_versions` | Skill 版本清单 | `skill_id + version` 唯一 |
| `skill_role_policies` | 角色级 Skill 权限策略（2026-12-23 新增，2026-12-26 增补商品客服权限） | `role` 唯一，仅 USER / SERVICE；`permissions` 为该角色权限名 JSON 数组；表内无该角色记录时使用代码默认值（USER：`news:search/product:search/subscription:manage/notification:push`；SERVICE：`news:search`）；ADMIN 始终放行全部权限；由 `create_all` 自动建表 |
| `workflows` | 工作流当前状态 | `workflow_id` 唯一；`enabled` 控制启停 |
| `workflow_versions` | 工作流版本定义 | `workflow_id + version` 唯一 |
| `agent_runs` | 已新增（2026-12-20）：`id`、`user_id`（FK users，索引）、`conversation_id`（可空 FK conversations，索引）、`status`（RUNNING/SUCCEEDED/WAITING_CONFIRMATION/MAX_ROUNDS/FAILED）、`intent`（SUBSCRIPTION/UNSUPPORTED/SKILL/NEWS）、`state` JSON（steps/pending/answer/citations/usage/workflow_run_id 等）、`trace_id`、`started_at`、`finished_at`；由 `create_all` 自动建表，尚未写 Alembic 迁移 |
| `workflow_runs` | 工作流执行实例 | 保存运行状态与节点状态 JSON；`trace_id` 关联日志 |
| `tool_calls` | Skill/工具调用记录 | 可按 `run_id`、`trace_id` 查询；记录耗时与状态 |
| `subscriptions` | 用户商业订阅与投递配置 | 只属于对应用户；保存调度状态；Webhook/密钥密文保存；`request_key` 可空，`(user_id, request_key)` 唯一索引保证 Skill 创建幂等（同用户重复请求返回既有订阅） |
| `subscription_runs` | 每次定时或手动分析运行 | `subscription_id + scheduled_at` 唯一；`active_key` 活动运行唯一索引（`RUNNING` 写入 `subscription_id`，终态清空）；关联 `workflow_run_id`；保留增量游标 |
| `deliveries` | 每次第三方消息投递 | 幂等键唯一；目标只存掩码；记录状态、重试和响应摘要 |

## 4. 建议索引与约束

```sql
-- 关键索引示例
CREATE UNIQUE INDEX uk_users_username ON users(username);
CREATE UNIQUE INDEX uk_token_ledger_idem ON token_ledger(idempotency_key);
CREATE UNIQUE INDEX uk_token_holds_idem ON token_holds(idempotency_key);
CREATE INDEX idx_token_holds_user_status ON token_holds(user_id, status);
CREATE UNIQUE INDEX uk_documents_hash ON documents(content_hash);
CREATE UNIQUE INDEX uk_chunks_doc_idx ON chunks(document_id, chunk_index);
CREATE UNIQUE INDEX uk_skill_versions ON skill_versions(skill_id, version);
CREATE UNIQUE INDEX uk_skill_role_policies_role ON skill_role_policies(role);
CREATE UNIQUE INDEX uk_workflow_versions ON workflow_versions(workflow_id, version);
CREATE UNIQUE INDEX uk_subscription_run_schedule ON subscription_runs(subscription_id, scheduled_at);
CREATE UNIQUE INDEX ux_subscription_runs_active_key ON subscription_runs(active_key);
CREATE UNIQUE INDEX ux_subscriptions_user_request_key ON subscriptions(user_id, request_key);
CREATE UNIQUE INDEX uk_deliveries_idem ON deliveries(idempotency_key);

CREATE INDEX idx_conversations_user_time ON conversations(user_id, created_at);
CREATE INDEX idx_messages_conv_time ON messages(conversation_id, created_at);
CREATE INDEX idx_token_ledger_user_time ON token_ledger(user_id, created_at);
CREATE INDEX idx_workflow_runs_conv ON workflow_runs(conversation_id);
CREATE INDEX idx_tool_calls_run ON tool_calls(run_id);
CREATE INDEX idx_subscriptions_due ON subscriptions(enabled, next_run_at);
CREATE INDEX idx_subscription_runs_sub_time ON subscription_runs(subscription_id, scheduled_at);
CREATE INDEX idx_deliveries_run ON deliveries(subscription_run_id);
```

## 5. 一致性规则

1. **下标关系**：`messages` 与 `tool_calls` 的关联允许工具调用记录晚于消息写入，依赖事务或幂等重试补齐。
2. **余额**：`token_ledger.balance_after` 应与 `token_accounts.balance` 对齐；2026-12-22 已以数据库事务 + 条件 `UPDATE` 实现预扣/结算/回滚（SQLite/MySQL 均可运行，并发预扣不产生负余额、失败整笔释放），并由 `/admin/accounts/{user_id}/reconcile` 对账；Redis Lua 预扣与 MySQL 异步落账/压测仍为后续增强。
3. **文档版本**：文档正文更新后，旧 chunk 与新 chunk 以 `doc_version` 区分；索引切换完成后将旧版本标记为归档。
4. **Skill/工作流版本**：`skills.current_version` 与 `workflows.current_version` 指向当前生效版本；回滚只改变指向，不删除旧版本。
5. **外部调用身份**：`api_keys.owner_user_id` 是外部工具调用的默认主体；订阅、立即执行和投递重试只接受路径中的资源 ID，再从服务端校验 `user_id`，避免越权。
6. **调度幂等**：`subscription_runs(subscription_id, scheduled_at)` 唯一；只有分析和投递成功后才推进 `last_success_at` 与增量游标。2026-12-20 已实现 `active_key` 活动运行唯一占坑（`RUNNING` 写入 `str(subscription_id)`，终态清空；唯一索引 `ux_subscription_runs_active_key`，由 `ensure_runtime_schema` 幂等迁移），单进程并发手动/定时执行只允许一个成功；仍无跨进程租约与分布式锁，部署保持单后端实例。
7. **投递幂等**：`deliveries.idempotency_key` 唯一；分析成功但推送失败时只新增投递尝试，不重新执行分析。2026-12-20 已实现 `claim_delivery` 原子 CAS（`PENDING/FAILED → SENDING` 且 `attempt_count+1`），并发重试只发送一次，另一请求得到 409/40903。测试消息使用独立幂等键 `subscription-test:<subscription_id>:<request_key>` 与 `trigger_type=TEST` 合成运行，不进入订阅运行列表/游标；同订阅 60 秒冷却。完整 Webhook、签名密钥和第三方响应中的敏感内容不得写入普通日志。
8. **订阅创建幂等**：`subscriptions(user_id, request_key)` 唯一（`request_key` 可空，多个 NULL 不冲突）；`subscription_manage create` 先查同用户同键返回既有订阅，插入冲突回滚后重查，不产生第二条订阅。开发库已由 `ensure_runtime_schema` 幂等补列/建索引。

## 6. 待定项

- 是否需要 `audit_logs` 独立表：首版可用结构化日志文件 + `tool_calls` 覆盖；若管理后台需要筛选“登录、启停 Skill、充值”等操作，再加 `audit_logs`。
- 是否需要把评测集也入库：首版用 JSONL 文件，便于版本管理和复现。
- Token 账本是否需要按月分表：毕设数据量不需要，先单表 + 索引。
