# 参考文献核验记录

> 核验日期：2026-12-17
> 核验对象：[references.md](references.md) 中的 48 条参考文献
> 核验方式：arXiv API、Crossref REST API、ACL Anthology、DBLP/OpenReview/会议与出版社页面、标准与官方网站页面，并辅以官方镜像和搜索索引确认。
> 结论：**48/48 条均可在权威来源中定位，未发现虚构条目。** 所有条目已补充 DOI、arXiv ID 或官方链接；关键元数据修正 7 处，另有 3 处出版信息差异已记录在下方。

## 一、元数据修正

| 编号 | 原问题 | 处理 |
|---|---|---|
| [6] | 题名“BGE M3-Embedding”不准确，原条目仅按 arXiv 预印本著录 | 改为正式版本：M3-Embedding，Findings of ACL 2024，2318-2335，DOI: 10.18653/v1/2024.findings-acl.137 |
| [7] | 缺少正式页码 | 补页码 641-649 |
| [30] | 原链接为平台文档页，在本区域访问会被重定向到不可用页面 | 改为可访问的 Anthropic 官方文章《Building agents with Agent Skills: Equipping agents for specialized work》 |
| [40] | 缺少标准官方链接 | 补充全国标准信息公共服务平台链接，著录改为 [S/OL] |
| [45] | 原链接 /scroll-news/ 返回 403；条目名称为“财经滚动新闻” | 改为可访问的 https://www.chinanews.com.cn/scroll-news/news1.html，题名改为“滚动新闻” |
| [47] | 作者顺序及作者名单有误 | 改为 Shinn N, Cassano F, Berman E, et al. |
| [48] | DOI 10.1145/3605764.3623987 在 Crossref 无法解析 | 改为 10.1145/3605764.3623985，并核对作者、AISec '23、页码 79-90 |

## 二、需要保留说明的出版信息差异

- **[3] BM25 的卷期与页码**：DOI 10.1561/1500000019 可解析；Crossref 与 Emerald DOI 页面给出 Volume 4, Issue 1-2, pages 1-174，而 ACM、Scopus、Google Scholar 及论文通行引用为 2009, 3(4): 333-389。本表沿用学术界通行引用，并在 DOI 处保留可追溯入口。
- **[5] Sentence-BERT 的页码**：Crossref 记录为 3980-3990，ACL Anthology 官方记录为 3982-3992；本表采用 ACL Anthology 官方页码。
- **[8] BEIR 的题名拼写**：arXiv 标题写作 “Heterogenous”，DBLP 与正式版本写作 “Heterogeneous”；本表采用正式版拼写。
- **[21] Gorilla**：arXiv 2305.15334 可核验；另有 NeurIPS 2024 正式发表版本，本表保留 arXiv 版，正式见会议记录即可替换。
- **[29] Dynamic Agent Skills**：arXiv 2607.10113 与 TMLR 2026 录用记录均可核验；OpenReview 链接为 https://openreview.net/forum?id=cjU3YbcRr8 。本表采用 arXiv 链接作为稳定入口。
- **[32] MCP 安全综述**：arXiv 2503.23278 已核对；其后续正式发表信息如有变更，可在定稿时按最新版本替换。

## 三、逐条核验记录

| 序号 | 文献标识 | 核验依据 | 结论 |
|---|---|---|---|
| [1] | RAG, NeurIPS 2020 | arXiv:2005.11401；NeurIPS 2020 官方 proceedings 页面；Google Scholar 页码记录 | 题名、作者、会议、年份、页码一致 |
| [2] | Dense Passage Retrieval, EMNLP 2020 | Crossref DOI: 10.18653/v1/2020.emnlp-main.550 | 通过 |
| [3] | BM25 and Beyond, FNTIR 2009 | Crossref/DOI: 10.1561/1500000019；ACL/Scopus/Scholar 索引 | 存在；卷期页码有出版元数据差异，见第二节 |
| [4] | Reciprocal Rank Fusion, SIGIR 2009 | Crossref DOI: 10.1145/1571941.1572114 | 通过 |
| [5] | Sentence-BERT, EMNLP-IJCNLP 2019 | Crossref DOI: 10.18653/v1/D19-1410；ACL Anthology | 通过；页码以 ACL 官方为准 |
| [6] | M3-Embedding, Findings of ACL 2024 | ACL Anthology；Crossref DOI: 10.18653/v1/2024.findings-acl.137 | 已纠正题名、会议、页码和版本 |
| [7] | C-Pack, SIGIR 2024 | Crossref DOI: 10.1145/3626772.3657878 | 通过，已补页码 |
| [8] | BEIR, NeurIPS 2021 D&B | arXiv:2104.08663；DBLP 记录 | 通过，采用正式题名拼写 |
| [9] | RAG Survey | arXiv:2312.10997 | 通过 |
| [10] | Self-RAG, ICLR 2024 | arXiv:2310.11511 | 通过 |
| [11] | Corrective RAG | arXiv:2401.15884 | 通过 |
| [12] | RAGAs, EACL 2024 | Crossref DOI: 10.18653/v1/2024.eacl-demo.16；ACL Anthology | 通过 |
| [13] | Searching for Best Practices in RAG, EMNLP 2024 | Crossref DOI: 10.18653/v1/2024.emnlp-main.981；ACL Anthology | 通过 |
| [14] | Lost in the Middle, TACL 2024 | Crossref DOI: 10.1162/tacl_a_00638 | 通过 |
| [15] | Agentic RAG Survey | arXiv:2501.09136 | 通过 |
| [16] | CRUD-RAG | arXiv:2401.17043 | 通过 |
| [17] | ReAct, ICLR 2023 | arXiv:2210.03629 | 通过 |
| [18] | Toolformer, NeurIPS 2023 | arXiv:2302.04761 | 通过 |
| [19] | Tool Learning with Foundation Models | arXiv:2304.08354 | 通过 |
| [20] | ToolLLM, ICLR 2024 | arXiv:2307.16789 | 通过 |
| [21] | Gorilla | arXiv:2305.15334；NeurIPS 2024 官方页面 | 通过；另存在 NeurIPS 2024 正式版 |
| [22] | LLM Autonomous Agents Survey, FCS 2024 | Crossref DOI: 10.1007/s11704-024-40231-1 | 通过，18(6):186345 |
| [23] | The Rise and Potential of LLM Based Agents | arXiv:2309.07864 | 通过 |
| [24] | AgentBench, ICLR 2024 | arXiv:2308.03688 | 通过 |
| [25] | AutoGen | arXiv:2308.08155 | 通过 |
| [26] | MetaGPT, ICLR 2024 | arXiv:2308.00352 | 通过 |
| [27] | Agent Workflow Memory | arXiv:2409.07429 | 通过 |
| [28] | Agent Skills for LLMs | arXiv:2602.12430；arXiv comment 标注 Agent Skills '26 Workshop | 通过，2026-02-12 |
| [29] | Dynamic Agent Skills | arXiv:2607.10113；TMLR 2026；OpenReview | 通过，OpenReview: cjU3YbcRr8 |
| [30] | Anthropic Agent Skills 官方文章 | claude.com 资源页（HTTP 200） | 通过；已替换原平台文档链接 |
| [31] | MCP Specification: 2025-11-25 | 官方规范页面及搜索索引、规范 .md 路径 | 通过；本地网络直连超时 |
| [32] | MCP Security Survey | arXiv:2503.23278 | 通过 |
| [33] | Judging LLM-as-a-Judge, NeurIPS 2023 | arXiv:2306.05685 | 通过 |
| [34] | ARES, NAACL 2024 | Crossref DOI: 10.18653/v1/2024.naacl-long.20 | 通过，338-354 |
| [35] | Qwen2.5 Technical Report | arXiv:2412.15115 | 通过 |
| [36] | Qwen3 Technical Report | arXiv:2505.09388 | 通过 |
| [37] | Qwen3.5 Blog | 官方博客 https://qwen.ai/blog?id=qwen3.5；Qwen3.5-9B 模型卡引用信息 | 通过，2026-02-16 |
| [38] | Qwen3.5-9B 模型卡 | 官方 Hugging Face 页面；通过 hf-mirror 镜像读取 README 确认 | 通过；本地直连 HF 超时 |
| [39] | OWASP Top 10 for LLM Applications 2025 | genai.owasp.org 页面（HTTP 200） | 通过 |
| [40] | GB/T 45288.1-2025 | 全国标准信息公共服务平台；标准号、名称、发布/实施日期 2025-02-28 | 通过，已补官方链接 |
| [41] | 大模型落地路线图研究报告（2024年） | 中国信通院官方 PDF（HTTP 200） | 通过 |
| [42] | Ollama Documentation | 官方站点（搜索索引确认） | 通过；本地直连超时 |
| [43] | Chroma Documentation | 官方站点（搜索索引确认） | 通过；本地直连超时 |
| [44] | FastAPI Documentation | 官方站点（搜索索引确认） | 通过；本地直连超时 |
| [45] | 中国新闻网滚动新闻 | news1.html（HTTP 200） | 通过；原 /scroll-news/ 为 403 |
| [46] | 钛媒体首页 | tmtpost.com（HTTP 200） | 通过 |
| [47] | Reflexion, NeurIPS 2023 | arXiv:2303.11366 | 通过；已纠正作者顺序 |
| [48] | Indirect Prompt Injection, AISec '23 | Crossref DOI: 10.1145/3605764.3623985 | 通过；已纠正 DOI |

## 四、说明

- 上表中的“通过”表示：官方 API 或官方页面能返回该条目；或官方镜像、官方页面搜索索引能确认其题名、作者、年份、会议/期刊信息与条目一致。
- 个别数据库的出版元数据存在差异（尤其是 [3] 和 [5]），已在第二节说明，并在工作稿中保留学术界通行引用与稳定 DOI。
- 本地网络对 Hugging Face、platform.claude.com、modelcontextprotocol.io 及部分官方文档存在直连限制；这些条目改用官方镜像、官方替代页面或官方页面索引完成核验，不代表文献不存在。
- 参考文献现已全部具有可追溯入口。后续定稿时如出现新的正式发表版本，应保留 DOI/arXiv 链接并同步更新页码与版本。
