"""固定来源（中国新闻网、钛媒体）的历史种子采集器与站点适配器。

2026-12-20 起，知识库只保留通用搜索按需抓取并入库的资料，固定来源种子
文档已从知识库移除；本模块仅作为历史采集记录、论文复现材料与站点解析
适配器保留，采集结果不再作为知识库种子批量入库。

如需清理旧知识库中残留的固定来源种子文档，可在 backend 目录执行：
    .\\.venv\\Scripts\\python.exe -m app.rag.collectors --remove-seed

历史种子批次接入两个公开来源：
- 中国新闻网财经：滚动新闻列表 -> 正文页
- 钛媒体：RSS 全文 + 首页/资讯/栏目列表 -> 正文页

只采集公开页面，控制请求频率，并保存 HTML 原始快照和 JSONL 清洗素材，
便于论文中说明数据来源、时间与可复现性。
"""

from __future__ import annotations

import argparse
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup
from sqlalchemy import delete, select

from app.core.config import PROJECT_ROOT
from app.db import SessionLocal, init_db
from app.db.models import Chunk, Document
from app.rag.ingest import RawDocument, ingest_path
from app.rag.text import clean_text
from app.rag.vector_store import close_chroma_client, delete_chunks

DEFAULT_CATEGORY = "商业资讯"
# 历史固定来源种子文档的 source 字段取值（仅用于识别和清理旧种子）。
SEED_SOURCES: tuple[str, ...] = ("中国新闻网", "钛媒体")
MIN_CONTENT_CHARS = 120
BEIJING = timezone(timedelta(hours=8))

REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}

CHINANEWS_BASE = "https://www.chinanews.com.cn"
CHINANEWS_SCROLL = CHINANEWS_BASE + "/scroll-news/news{page}.html"
CHINANEWS_ARTICLE_PATH = re.compile(
    r"/cj/\d{4}/\d{2}-\d{2}/\d+\.shtml$"
)

TMT_BASE = "https://www.tmtpost.com"
TMT_ARTICLE_PATH = re.compile(r"/\d+\.html$")
TMT_RSS_URL = TMT_BASE + "/rss.xml"
TMT_RSS_CONTENT_TAG = (
    "{http://purl.org/rss/1.0/modules/content/}encoded"
)
TMT_CANDIDATE_PAGES = (
    TMT_BASE + "/",
    TMT_BASE + "/new",
    TMT_BASE + "/business",
    TMT_BASE + "/column/3189960",
    TMT_BASE + "/column/3882530",
    TMT_BASE + "/column/3882486",
    TMT_BASE + "/column/2446153",
)

_CN_DATETIME_RE = re.compile(
    r"(\d{4})年(\d{1,2})月(\d{1,2})日\s*(\d{1,2}):(\d{2})"
)
_TMT_DATETIME_RE = re.compile(
    r"(\d{4})[./-](\d{1,2})[./-](\d{1,2})\s+(\d{1,2}):(\d{2})"
)


def _fetch_text(url: str, session: requests.Session, timeout: float = 25.0) -> str:
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            response = session.get(url, timeout=timeout)
            response.raise_for_status()
            # 两个站点页面都声明 UTF-8；requests 在服务端未给 charset 时会猜成 ISO-8859-1。
            return response.content.decode("utf-8", errors="replace")
        except requests.RequestException as exc:
            last_error = exc
            if attempt == 0:
                time.sleep(1.0)
    if last_error is not None:
        raise last_error
    raise RuntimeError(f"请求失败：{url}")


def _normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def _save_snapshot(
    snapshot_dir: Path | None,
    source: str,
    url: str,
    text: str,
) -> None:
    if snapshot_dir is None:
        return
    target_dir = snapshot_dir / source
    target_dir.mkdir(parents=True, exist_ok=True)
    name = Path(urlparse(url).path).name
    if not name or "." not in name:
        name = re.sub(r"[^a-zA-Z0-9_-]", "_", url)[-100:] + ".html"
    (target_dir / name).write_text(text, encoding="utf-8")


def _parse_chinanews_datetime(text: str) -> datetime | None:
    match = _CN_DATETIME_RE.search(text)
    if not match:
        return None
    try:
        return datetime(*(int(part) for part in match.groups()))
    except ValueError:
        return None


def _parse_tmtpost_datetime(text: str) -> datetime | None:
    match = _TMT_DATETIME_RE.search(text)
    if not match:
        return None
    try:
        return datetime(*(int(part) for part in match.groups()))
    except ValueError:
        return None


def _beijing_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(BEIJING).replace(tzinfo=None)


def parse_chinanews_links(
    html: str, base_url: str = CHINANEWS_BASE + "/"
) -> list[tuple[str, str]]:
    """从滚动新闻页面提取财经文章链接，保持出现顺序并去重。"""
    soup = BeautifulSoup(html, "lxml")
    links: list[tuple[str, str]] = []
    seen: set[str] = set()
    for anchor in soup.select("a[href]"):
        url = _normalize_url(urljoin(base_url, anchor.get("href", "")))
        parsed = urlparse(url)
        if not url or not parsed.hostname:
            continue
        if not parsed.hostname.endswith("chinanews.com.cn"):
            continue
        if not CHINANEWS_ARTICLE_PATH.search(parsed.path) or url in seen:
            continue
        seen.add(url)
        links.append((url, anchor.get_text(" ", strip=True)))
    return links


def parse_chinanews_article(html: str, url: str) -> RawDocument | None:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    title = ""
    for heading in soup.select("h1"):
        title = heading.get_text(" ", strip=True)
        if title:
            break
    if not title and soup.title:
        title = soup.title.get_text(" ", strip=True)
    title = re.sub(r"\s*[-_|]\s*中国新闻网.*$", "", title).strip()

    body_node = soup.select_one(".left_zw")
    if body_node is None:
        return None
    content = clean_text(body_node.get_text("\n", strip=True))
    if not content:
        return None

    source_node = soup.select_one(".content .source, .source")
    source = "中国新闻网"
    if source_node:
        source = re.sub(
            r"^来源[:：]\s*",
            "",
            clean_text(source_node.get_text(" ", strip=True)),
        ).strip() or source

    time_node = soup.select_one(".content_left_time") or soup.select_one(
        "#pubtime_baidu"
    )
    publish_time = None
    if time_node:
        publish_time = _parse_chinanews_datetime(
            time_node.get_text(" ", strip=True)
        )

    return RawDocument(
        title=title or "中国新闻网财经资讯",
        content=content,
        source=source,
        source_url=url,
        publish_time=publish_time,
        category=DEFAULT_CATEGORY,
    )


def parse_tmtpost_links(
    html: str, base_url: str = TMT_BASE + "/"
) -> list[tuple[str, str]]:
    """从钛媒体页面提取文章链接（仅 /数字.html 形式）。"""
    soup = BeautifulSoup(html, "lxml")
    links: list[tuple[str, str]] = []
    seen: set[str] = set()
    for anchor in soup.select("a[href]"):
        url = _normalize_url(urljoin(base_url, anchor.get("href", "")))
        parsed = urlparse(url)
        if not url or parsed.hostname not in {"www.tmtpost.com", "tmtpost.com"}:
            continue
        if not TMT_ARTICLE_PATH.fullmatch(parsed.path) or url in seen:
            continue
        seen.add(url)
        links.append((url, anchor.get_text(" ", strip=True)))
    return links


def parse_tmtpost_article(html: str, url: str) -> RawDocument | None:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    title = ""
    meta_title = soup.select_one('meta[property="og:title"], meta[name="og:title"]')
    if meta_title:
        title = str(meta_title.get("content") or "").strip()
    if not title and soup.title:
        title = soup.title.get_text(" ", strip=True)
    title = re.sub(r"\s*[-_|]\s*钛媒体官方网站.*$", "", title).strip()

    article_node = soup.select_one("article")
    if article_node is None:
        return None
    content = clean_text(article_node.get_text("\n", strip=True))
    if not content:
        return None

    time_node = soup.select_one(".time")
    publish_time = None
    if time_node:
        publish_time = _parse_tmtpost_datetime(
            time_node.get_text(" ", strip=True)
        )

    return RawDocument(
        title=title or "钛媒体商业资讯",
        content=content,
        source="钛媒体",
        source_url=url,
        publish_time=publish_time,
        category=DEFAULT_CATEGORY,
    )


def parse_tmtpost_feed(xml_text: str) -> list[RawDocument]:
    """解析钛媒体 RSS 的 content:encoded 全文。"""
    root = ET.fromstring(xml_text)
    documents: list[RawDocument] = []
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        link = _normalize_url(item.findtext("link") or "")
        content_html = (
            item.findtext(TMT_RSS_CONTENT_TAG)
            or item.findtext("description")
            or ""
        )
        content = clean_text(
            BeautifulSoup(content_html, "lxml").get_text("\n", strip=True)
        )
        if not title or not link or len(content) < MIN_CONTENT_CHARS:
            continue

        publish_time = None
        raw_date = item.findtext("pubDate")
        if raw_date:
            try:
                publish_time = _beijing_naive(parsedate_to_datetime(raw_date))
            except (TypeError, ValueError, OverflowError):
                publish_time = None

        documents.append(
            RawDocument(
                title=title,
                content=content,
                source="钛媒体",
                source_url=link,
                publish_time=publish_time,
                category=DEFAULT_CATEGORY,
            )
        )
    return documents


def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(REQUEST_HEADERS)
    return session


def collect_chinanews(
    limit: int,
    *,
    session: requests.Session | None = None,
    delay: float = 0.35,
    snapshot_dir: Path | None = None,
    max_pages: int = 10,
) -> list[RawDocument]:
    """采集中国新闻网财经文章，滚动页只取 /cj/ 文章链接。"""
    if limit <= 0:
        return []
    own_session = session or _make_session()
    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()
    for page in range(1, max_pages + 1):
        page_url = CHINANEWS_SCROLL.format(page=page)
        try:
            page_html = _fetch_text(page_url, own_session)
        except requests.RequestException as exc:
            print(f"[chinanews] 列表页失败 {page_url}: {exc}")
            continue
        found = parse_chinanews_links(page_html, page_url)
        for item in found:
            if item[0] not in seen:
                seen.add(item[0])
                candidates.append(item)
        print(f"[chinanews] 第 {page} 页新增 {len(found)} 条，候选 {len(candidates)}")
        if len(candidates) >= limit + 40:
            break
        if page < max_pages:
            time.sleep(delay)

    documents: list[RawDocument] = []
    for url, _anchor_title in candidates:
        if len(documents) >= limit:
            break
        try:
            article_html = _fetch_text(url, own_session)
        except requests.RequestException as exc:
            print(f"[chinanews] 正文失败 {url}: {exc}")
            continue
        document = parse_chinanews_article(article_html, url)
        if document is None or len(document.content) < MIN_CONTENT_CHARS:
            print(f"[chinanews] 跳过无效正文 {url}")
            continue
        _save_snapshot(snapshot_dir, "chinanews", url, article_html)
        documents.append(document)
        print(f"[chinanews] {len(documents)}/{limit} {document.title[:40]}")
        if len(documents) < limit:
            time.sleep(delay)
    return documents


def collect_tmtpost(
    limit: int,
    *,
    session: requests.Session | None = None,
    delay: float = 0.35,
    snapshot_dir: Path | None = None,
) -> list[RawDocument]:
    """先读取钛媒体 RSS 全文，再补抓首页/资讯/栏目文章。"""
    if limit <= 0:
        return []
    own_session = session or _make_session()
    documents: list[RawDocument] = []
    seen: set[str] = set()

    try:
        rss_text = _fetch_text(TMT_RSS_URL, own_session)
        _save_snapshot(snapshot_dir, "tmtpost", TMT_RSS_URL, rss_text)
        for document in parse_tmtpost_feed(rss_text):
            if document.source_url and document.source_url not in seen:
                seen.add(document.source_url)
                documents.append(document)
                if len(documents) >= limit:
                    break
        print(f"[tmtpost] RSS 得到 {len(documents)} 条")
    except (requests.RequestException, ET.ParseError) as exc:
        print(f"[tmtpost] RSS 失败：{exc}")
    if len(documents) >= limit:
        return documents

    candidates: list[tuple[str, str]] = []
    candidate_seen: set[str] = set()
    for page_url in TMT_CANDIDATE_PAGES:
        if len(documents) + len(candidates) >= limit + 20:
            break
        try:
            page_html = _fetch_text(page_url, own_session)
        except requests.RequestException as exc:
            print(f"[tmtpost] 列表页失败 {page_url}: {exc}")
            continue
        found = parse_tmtpost_links(page_html, page_url)
        for item in found:
            if item[0] in seen or item[0] in candidate_seen:
                continue
            candidate_seen.add(item[0])
            candidates.append(item)
        print(f"[tmtpost] 页面 {page_url} 新增 {len(found)} 条，候选 {len(candidates)}")
        time.sleep(delay)

    for url, _anchor_title in candidates:
        if len(documents) >= limit:
            break
        try:
            article_html = _fetch_text(url, own_session)
        except requests.RequestException as exc:
            print(f"[tmtpost] 正文失败 {url}: {exc}")
            continue
        document = parse_tmtpost_article(article_html, url)
        if document is None or len(document.content) < MIN_CONTENT_CHARS:
            print(f"[tmtpost] 跳过无效正文 {url}")
            continue
        _save_snapshot(snapshot_dir, "tmtpost", url, article_html)
        documents.append(document)
        print(f"[tmtpost] {len(documents)}/{limit} {document.title[:40]}")
        if len(documents) < limit:
            time.sleep(delay)

    return documents


def collect_all(
    limit_per_source: int,
    *,
    delay: float = 0.35,
    snapshot_dir: Path | None = None,
) -> list[RawDocument]:
    session = _make_session()
    documents = collect_chinanews(
        limit_per_source,
        session=session,
        delay=delay,
        snapshot_dir=snapshot_dir,
    )
    documents.extend(
        collect_tmtpost(
            limit_per_source,
            session=session,
            delay=delay,
            snapshot_dir=snapshot_dir,
        )
    )
    return documents


def write_jsonl(
    documents: Iterable[RawDocument], path: Path, category: str
) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8") as handle:
        for raw in documents:
            record = {
                "title": raw.title,
                "content": raw.content,
                "source": raw.source,
                "source_url": raw.source_url,
                "publish_time": (
                    raw.publish_time.isoformat() if raw.publish_time else None
                ),
                "category": raw.category or category,
            }
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    return count


def clear_knowledge_base() -> None:
    """只删除文档/切片/向量，保留用户、会话与消息。"""
    init_db()
    with SessionLocal() as db:
        vector_ids = list(db.scalars(select(Chunk.vector_id)))
        if vector_ids:
            delete_chunks(vector_ids)
        db.execute(delete(Chunk))
        db.execute(delete(Document))
        db.commit()


def remove_seed_documents() -> dict[str, int]:
    """从知识库移除固定来源（中国新闻网、钛媒体）种子文档及其切片/向量。

    只删除 ``Document.source`` 属于 ``SEED_SOURCES`` 的文档；通用搜索入库的
    资料（来源为具体站点域名或带“（搜索摘要）”后缀）保持不变。返回删除计数。
    """
    init_db()
    with SessionLocal() as db:
        seed_ids = list(
            db.scalars(select(Document.id).where(Document.source.in_(SEED_SOURCES)))
        )
        if not seed_ids:
            return {"documents": 0, "chunks": 0, "vectors": 0}
        vector_ids = list(
            db.scalars(select(Chunk.vector_id).where(Chunk.document_id.in_(seed_ids)))
        )
        if vector_ids:
            delete_chunks(vector_ids)
        chunk_count = int(
            db.execute(delete(Chunk).where(Chunk.document_id.in_(seed_ids))).rowcount
            or 0
        )
        document_count = int(
            db.execute(delete(Document).where(Document.id.in_(seed_ids))).rowcount
            or 0
        )
        db.commit()
        return {
            "documents": document_count,
            "chunks": chunk_count,
            "vectors": len(vector_ids),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="采集真实资讯并写入 Chroma")
    parser.add_argument(
        "--limit-per-source",
        type=int,
        default=100,
        help="每个来源最多采集的文章数（默认 100）",
    )
    parser.add_argument(
        "--output",
        default=str(PROJECT_ROOT / "data" / "raw" / "real_news.jsonl"),
        help="清洗后 JSONL 输出路径",
    )
    parser.add_argument(
        "--category", default=DEFAULT_CATEGORY, help="写入文档的分类"
    )
    parser.add_argument(
        "--snapshot-dir",
        default=str(PROJECT_ROOT / "data" / "raw" / "news"),
        help="HTML 原始快照目录",
    )
    parser.add_argument(
        "--delay", type=float, default=0.35, help="请求间隔秒数"
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="清空知识库后再入库（不删除用户和会话）",
    )
    parser.add_argument(
        "--no-ingest", action="store_true", help="只采集并保存 JSONL"
    )
    parser.add_argument(
        "--remove-seed",
        action="store_true",
        help="只从知识库删除中国新闻网/钛媒体种子文档（保留搜索入库文档），不联网采集",
    )
    args = parser.parse_args()

    if args.remove_seed:
        try:
            removed = remove_seed_documents()
            print(
                "已移除种子文档：documents={documents}, chunks={chunks}, "
                "vectors={vectors}".format(**removed)
            )
        finally:
            close_chroma_client()
        return

    if args.limit_per_source <= 0:
        parser.error("--limit-per-source 必须大于 0")

    snapshot_dir = Path(args.snapshot_dir) if args.snapshot_dir else None
    print(
        f"开始采集：每个来源最多 {args.limit_per_source} 篇，"
        f"间隔 {args.delay}s"
    )
    documents = collect_all(
        args.limit_per_source,
        delay=args.delay,
        snapshot_dir=snapshot_dir,
    )
    if not documents:
        parser.exit(1, "没有采集到任何文章，请检查网络和来源页面结构。\n")

    output_path = Path(args.output)
    count = write_jsonl(documents, output_path, args.category)
    print(f"已写入 {count} 篇到 {output_path}（含 HTML 快照：{snapshot_dir}）")

    if args.no_ingest:
        return
    try:
        if args.replace:
            print("清空旧知识库（保留用户、会话和消息）...")
            clear_knowledge_base()
        stats = ingest_path(output_path, default_category=args.category)
        print(
            "入库完成：files={files}, documents={documents}, "
            "chunks={chunks}, skipped={skipped}".format(**stats)
        )
    finally:
        close_chroma_client()


if __name__ == "__main__":
    main()
