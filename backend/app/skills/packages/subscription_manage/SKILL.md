---
name: subscription_manage
description: "在当前登录用户名下管理商业订阅：列表、详情、创建、修改、启停、删除。不接收 Webhook 或签名密钥等敏感参数；创建时只能复制本人既有订阅的加密投递配置，没有可用投递目标时提示先在订阅推送页配置；写操作 confirm=false 时只返回预览，confirm=true 才执行。"
metadata:
  version: "1.3.0"
  owner: builtin
---

# 商业订阅管理

## 何时使用

用户要查看自己的订阅、查看某个订阅详情、创建定时资讯订阅、修改名称/主题/调度、启用、停用或删除订阅时使用。

## 动作与参数

- `list`：列出当前用户全部订阅。
- `get`：需要 `subscription_id`，查看单个订阅详情。
- `create`：需要 `name`、`query`、`schedule_type`（`interval` / `cron`）、`schedule_expr`；可选 `timezone`、`lookback_days`、`enabled`、`copy_delivery_from_subscription_id`、`request_key`。
- `update`：需要 `subscription_id`，可改 `name`、`query`、`schedule_type`、`schedule_expr`、`timezone`、`lookback_days`、`enabled`。
- `set_enabled`：需要 `subscription_id` 与 `enabled`。
- `disable`：需要 `subscription_id`，停用订阅并保留历史记录。
- `delete`：需要 `subscription_id`，彻底删除订阅及其全部运行与投递记录，不可恢复；只停用请用 `disable`。

## 调度表达式（重要）

- 用户说“每隔 30 分钟 / 每 2 小时 / 每 1 天”这类**固定间隔**时：`schedule_type="interval"`，`schedule_expr` 写 `30m`、`2h`、`1d`。间隔从创建/修改时刻起算，不是每天固定时刻。
- 用户指定“每天 / 每周 / 每月几点”这类**固定时刻**时：必须用 `schedule_type="cron"`，`schedule_expr` 是五字段 `分 时 日 月 周`（星期字段 `0=周一`、`1=周二`……`6=周日`）：
  - 每天早上 9 点：`0 9 * * *`
  - 每天晚上 8 点 30 分：`30 20 * * *`
  - 每周一早上 9 点：`0 9 * * 0`
  - 每月 1 号上午 9 点：`0 9 1 * *`
- **禁止**把“每天早上 9 点”写成 `schedule_type="interval"`、`schedule_expr="1d"`，否则实际执行时间会变成对话时间 + 1 天，而不是次日 09:00。

## 确认与安全约束

- 写操作（`create` / `update` / `set_enabled` / `disable` / `delete`）首次调用必须传 `confirm=false`，只返回 `preview` 预览；系统会向用户展示预览并等待确认，确认后再以 `confirm=true` 执行。
- `delete` 会级联删除该订阅的运行和投递记录且不可恢复；订阅正在执行或投递时拒绝删除，需稍后再试。
- 不要向用户索要 Webhook、签名密钥或投递地址；`create` 只能复制当前用户本人已有订阅的加密投递配置。
- 没有可用投递目标时返回 `NEED_DELIVERY_TARGET`，提示用户先去“订阅推送”页面配置 Webhook。
- 同一用户重复 `request_key` 会幂等返回既有订阅，不会重复创建。

## 示例

```json
{"action": "list"}
```

```json
{
  "action": "create",
  "name": "政策资讯日报",
  "query": "新能源汽车政策最新变化",
  "schedule_type": "cron",
  "schedule_expr": "0 9 * * *",
  "timezone": "Asia/Shanghai",
  "copy_delivery_from_subscription_id": 1,
  "request_key": "create-policy-daily-001",
  "confirm": false
}
```

固定间隔示例（只有“每隔 6 小时”这类表达才使用）：

```json
{
  "action": "create",
  "name": "行业快讯",
  "query": "人工智能 行业动态",
  "schedule_type": "interval",
  "schedule_expr": "6h",
  "timezone": "Asia/Shanghai",
  "request_key": "create-ai-6h-001",
  "confirm": false
}

```json
{"action": "delete", "subscription_id": 1, "confirm": false}
```