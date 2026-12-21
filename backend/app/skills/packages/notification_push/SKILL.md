---
name: notification_push
description: "在当前登录用户名下发送固定模板测试消息、重试失败投递或查询投递记录。不接收 Webhook、签名密钥、任意文本、渠道或接收人参数；只能操作本人的订阅与投递记录；写操作 confirm=false 时只返回预览，confirm=true 才执行；发送复用投递 CAS 与幂等键，测试消息同订阅 60 秒冷却。"
metadata:
  version: "1.1.0"
  owner: builtin
---

# 订阅消息推送

## 何时使用

用户要验证某个订阅能否收到飞书消息、重试一条失败的投递，或查看某条投递记录的状态时使用。

## 动作与参数

- `send_test`：需要 `subscription_id` 与 `request_key`（8～64 字符），向本人该订阅的飞书目标发送固定模板测试消息。
- `retry_delivery`：需要 `delivery_id`，仅对本人所属运行状态为 `DELIVERY_FAILED` 且投递状态为 `FAILED` 的记录重试。
- `get_delivery`：需要 `delivery_id`，只读查询本人投递记录。

## 确认与安全约束

- 写操作（`send_test` / `retry_delivery`）首次调用必须传 `confirm=false` 只拿预览；用户确认后再以 `confirm=true` 执行。
- 不接收也不询问 Webhook、签名密钥、任意文本、渠道或接收人。
- 同一 `request_key` 幂等不重发；同订阅测试消息 60 秒内再次发送返回 `RATE_LIMITED`。
- 投递已成功返回 `ALREADY_DELIVERED`，正在发送返回 `IN_PROGRESS`，重试次数达到上限返回 `ATTEMPT_LIMIT`。

## 示例

```json
{"action": "send_test", "subscription_id": 1, "request_key": "test-feishu-001", "confirm": false}
```

```json
{"action": "retry_delivery", "delivery_id": 1, "confirm": false}
```

```json
{"action": "get_delivery", "delivery_id": 1}
```