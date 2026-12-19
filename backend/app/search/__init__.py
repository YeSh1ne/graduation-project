"""通用搜索层：仅使用百度与 360 搜索引擎爬虫。"""

from app.search.base import (
    SearchError,
    SearchNotConfigured,
    SearchProvider,
    SearchResult,
)
from app.search.baidu import BaiduCrawlProvider
from app.search.crawl_search import CrawlSearchProvider
from app.search.service import available_engines, get_search_provider, search_web

__all__ = [
    "BaiduCrawlProvider",
    "CrawlSearchProvider",
    "SearchError",
    "SearchNotConfigured",
    "SearchProvider",
    "SearchResult",
    "available_engines",
    "get_search_provider",
    "search_web",
]
