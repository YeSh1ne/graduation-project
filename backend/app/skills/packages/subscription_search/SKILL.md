---
name: subscription_search
description: "通过百度、360 爬虫搜索并抓取商业资讯，排除已成功推送的文档后返回增量证据。"
metadata:
  version: "1.1.0"
  owner: builtin
---

# 订阅增量资讯搜索

## 何时使用

由订阅摘要工作流 `subscription_digest` 定时执行时使用，用于按订阅主题查找尚未推送的新资讯。通常不需要在对话中直接调用。

## 参数

- `query`（必填）：订阅主题关键词，2～500 字符。
- `exclude_document_ids`：已成功推送过的文档 ID 列表，最多 500 个。
- `lookback_days`：时效窗口（天），1～365，默认 7。
- `limit`：最多返回增量条数，1～3，默认 3。

## 约束

- 只返回未出现在 `exclude_document_ids` 中且在时效窗口内的新文档。
- 搜索失败时不降级到旧知识库或固定站点，避免把旧资料当成新资讯重复推送。
- 无新增证据时工作流不调用模型，直接记录 `NO_CHANGE`。

## 示例

```json
{"query": "淘宝商家规则最新变化", "exclude_document_ids": [12, 45], "lookback_days": 7, "limit": 3}
```