"""应用配置，统一从环境变量 / .env 读取。"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    app_name: str = "商业资讯与客户服务 Agent 系统"
    app_env: str = "dev"

    # 开发阶段默认使用 SQLite，避免被 MySQL/Docker 阻塞；最终部署可切回 MySQL。
    database_url: str = "sqlite:///./data/agent.db"
    redis_url: str = "redis://127.0.0.1:6379/0"
    chroma_path: str = "./data/chroma"

    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    # 主模型：Qwen3.5-9B（约 6.6GB 权重，8GB 显存需实测）；显存不足改 qwen3.5:4b
    ollama_model: str = "qwen3.5:9b"
    ollama_api_key: str = "ollama"

    # 模型后端：auto = 配置了外部 URL+模型时用 external，否则用 ollama；
    # 也可显式设置 ollama / external。
    llm_provider: str = "auto"
    external_llm_base_url: str = ""
    external_llm_api_key: str = ""
    external_llm_model: str = ""
    external_llm_timeout_seconds: float = 120.0
    # 流式请求是否附带 stream_options.include_usage；不支持的服务商可关闭，usage 缺失时按字符估算。
    external_llm_include_usage: bool = True

    # RAG / Embedding。BGE-M3 已在本机缓存；CPU 运行，给本地 9B 模型留出显存。
    embedding_model: str = "BAAI/bge-m3"
    embedding_device: str = "cpu"
    embedding_local_files_only: bool = True
    embedding_batch_size: int = 16

    rag_collection: str = "business_knowledge"
    rag_chunk_size: int = 400
    rag_chunk_overlap: int = 80
    rag_top_k: int = 5
    # 先召回更大的候选池，低于阈值的丢弃，再按文章/链接去重。
    rag_candidate_k: int = 20
    rag_min_score: float = 0.55
    # 非商品类问题：知识库命中片段的最高分达到此值才直接回答，
    # 低于该值说明已有片段只是“有点像”，需要再联网检索补充。
    rag_kb_strong_score: float = 0.66

    # 通用搜索：知识库未命中时执行。默认使用无 API Key 的百度/360 爬虫；
    # 百度为实验性适配，失败或无结果时继续尝试 360。
    # 不限定固定站点；电商内容也通过通用搜索的公开结果发现。
    search_enabled: bool = True
    search_provider: str = "crawl"
    search_engines: str = "baidu,so360"
    commerce_search_engines: str = "baidu,so360"
    search_results_per_engine: int = 5
    search_max_results: int = 10
    search_timeout_seconds: float = 30.0

    # 搜索结果的公开网页抓取与正文入库。
    search_fetch_enabled: bool = True
    search_fetch_max_pages: int = 3
    search_fetch_timeout_seconds: float = 20.0
    search_fetch_max_bytes: int = 2_000_000
    search_fetch_min_chars: int = 200
    search_fetch_delay_seconds: float = 0.35
    search_fetch_respect_robots: bool = True
    search_fetch_max_content_chars: int = 30_000
    search_fetch_user_agent: str = (
        "Mozilla/5.0 (compatible; BusinessKnowledgeBot/0.1; local research)"
    )
    search_snapshot_dir: str = "./data/raw/search"
    # 页面抓取失败（如 JS 壳、robots 拒绝）时，用搜索结果摘要兜底入库。
    search_snippet_fallback: bool = True
    search_snippet_min_chars: int = 40
    # JS 页面渲染回退：httpx 抓取失败时，用无头浏览器加载公开页面。
    # 默认使用本机 Edge；缺少时再尝试 Chrome / Playwright Chromium。
    search_browser_enabled: bool = True
    search_browser_channel: str = "msedge"
    search_browser_timeout_seconds: float = 30.0
    search_browser_wait_ms: int = 3000
    search_browser_max_pages: int = 2
    search_browser_mobile: bool = True

    # 通用搜索（百度/360）以及平台检索都没有可用结果时，到固定来源站点
    # （中国新闻网、钛媒体）公开列表 / RSS 中按关键词查找并入库。
    fixed_site_fallback_enabled: bool = True
    fixed_site_results_per_source: int = 2
    fixed_site_list_pages: int = 2
    fixed_site_timeout_seconds: float = 12.0

    # 电商平台适配层：商品类查询先选择平台，再按平台域名限定公开搜索。
    ecommerce_enabled: bool = True
    ecommerce_platforms: str = "jd,taobao,pdd"
    ecommerce_results_per_platform: int = 3
    ecommerce_max_results: int = 9
    ecommerce_query_delay_seconds: float = 0.5

    # 对外 MCP 服务（streamable HTTP）。
    mcp_api_key: str = ""
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8765
    mcp_rate_limit_per_minute: int = 60
    mcp_audit_log: str = "./data/logs/mcp_audit.jsonl"

    # 商业订阅：数据库保存配置，单实例轮询到期任务；测试可关闭后台调度。
    scheduler_enabled: bool = True
    scheduler_poll_seconds: int = 15
    delivery_encryption_key: str = ""
    delivery_timeout_seconds: float = 20.0

    # 本地 LLM 生成参数（Ollama /api/chat）。
    llm_num_ctx: int = 4096
    llm_max_tokens: int = 1024
    llm_temperature: float = 0.2
    llm_think: bool = False

    # Token 额度：新用户初始赠送，单次 LLM 调用按 num_ctx + max_tokens 保守预扣。
    initial_token_grant: int = 100000

    # API 级限流（进程内滑动窗口）：聊天/工作流/Agent/立即执行订阅共用 llm 桶。
    api_rate_limit_enabled: bool = True
    api_rate_limit_per_minute: int = 60
    api_rate_limit_window_seconds: int = 60

    # 动态 Skill 包上传限制：管理员上传 ZIP 后在线校验、安装并热加载。
    skill_package_max_bytes: int = 2_000_000
    skill_package_max_uncompressed_bytes: int = 10_000_000
    skill_package_max_files: int = 100

    jwt_secret: str = "change-me-in-dev-please-use-a-long-random-secret"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 120

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
