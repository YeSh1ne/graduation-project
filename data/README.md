# 数据目录

| 目录 | 内容 | 是否提交 Git |
|---|---|---|
| `raw/` | 采集的原始 HTML/JSON 快照 | 否 |
| `processed/` | 清洗后的文本、切片结果 | 否 |
| `chroma/` | Chroma 持久化目录 | 否 |
| `exports/` | 评测结果导出、账本导出等 | 否 |

原始快照建议保存：来源 URL、采集时间、原始文本、HTTP 状态、解析器版本。

## 通用搜索快照（2026-12-17 起）

- 知识库未命中时，搜索兜底抓取到的公开网页由 `save_snapshot()` 保存到 `raw/search/YYYYMMDD/<url哈希>.html`；每个新入库文档保留标题、来源、原始 URL、发布时间和正文。
- 搜索只使用百度、360 搜索引擎爬虫，不需要搜索 API Key；触发搜索兜底并成功抓取公开网页后才会生成快照。
- 搜索结果先按 URL 去重，入库时再按正文内容哈希去重；同一文章不会重复入库。搜索动态数据与下面的固定来源种子数据共用 `documents`、`chunks` 和 Chroma 集合。
- 抓取只访问公开页面，遵守 robots.txt、站点条款和搜索服务条款；不绕过登录、验证码或平台授权。

## 固定来源种子知识库（2026-12-16）

| 来源 | 采集页面 | 份数 | 原始快照 |
|---|---|---:|---|
| 中国新闻网 | 财经滚动页（从滚动新闻页筛选 `/cj/` 财经链接） | 100 | `raw/news/chinanews/` 下 100 个 `.shtml` |
| 钛媒体 | RSS 与首页/栏目文章页 | 100 | `raw/news/tmtpost/` 下 81 个 `.html` + 1 个 RSS `.xml` |
| 合计 |  | 200 | 200 篇、200 个唯一 URL |

- 统一 JSONL：`raw/real_news.jsonl`（200 行），包含标题、正文、来源、原始 URL、发布时间和分类；发布时间无缺失，正文长度为 122–12,484 字符。
- 已入库：200 个文档、1803 个切片（BGE-M3 CPU，chunk=400 / overlap=80），Chroma 集合 `business_knowledge` 的向量数为 1803；这些数据替换了此前的 5 篇示例资料。示例资料仍保留在 `backend/app/eval/datasets/sample_docs.jsonl`，只用于离线测试。
- 重跑命令（先停止后端，避免并发写 Chroma）：

```powershell
cd ..\backend
.\.venv\Scripts\python.exe -m app.rag.collectors --limit-per-source 100 --replace
```

`--replace` 只清理知识库相关的 documents、chunks 与 Chroma 向量，不会删除用户、会话和消息。
