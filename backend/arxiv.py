# backend/arxiv.py
import requests
import feedparser
import logging
from typing import Optional, List
from urllib.parse import quote

logger = logging.getLogger(__name__)
ARXIV_API = "http://export.arxiv.org/api/query"

# Доступные категории arXiv
ARXIV_CATEGORIES = {
    "cs.AI": "Artificial Intelligence",
    "cs.LG": "Machine Learning",
    "cs.CL": "Computation and Language",
    "cs.CV": "Computer Vision",
    "cs.NE": "Neural and Evolutionary Computing",
    "stat.ML": "Machine Learning (Statistics)",
    "physics": "Physics",
    "math": "Mathematics",
}


def fetch_arxiv(
    query: str,
    max_results: int = 10,
    category: Optional[str] = None,
    sort_by: str = "relevance",
    sort_order: str = "descending",
    start: int = 0  # 👈 НОВЫЙ ПАРАМЕТР
) -> str:

    if category and category in ARXIV_CATEGORIES:
        search_query = f"cat:{category} AND {query}"
    else:
        search_query = query

    params = {
        "search_query": search_query,
        "start": start,  # 👈 ИСПОЛЬЗУЕМ ПАРАМЕТР (вместо 0)
        "max_results": min(max_results, 100),
        "sortBy": sort_by,
        "sortOrder": sort_order,
    }

    logger.info(f"🔍 arXiv API request: {params}")

    response = requests.get(ARXIV_API, params=params, timeout=30)
    response.raise_for_status()
    return response.text


def parse_arxiv(xml: str) -> tuple[List[dict], int]:
    """Парсит XML ответ arXiv в список статей и общее количество"""
    import xml.etree.ElementTree as ET
    
    feed = feedparser.parse(xml)
    
    # 👇 Надёжное извлечение totalResults через прямой парсинг XML
    total_results = 0
    try:
        root = ET.fromstring(xml)
        # ArXiv использует namespace: http://a9.com/-/spec/opensearch/1.1/
        ns = {"os": "http://a9.com/-/spec/opensearch/1.1/"}
        total_elem = root.find(".//os:totalResults", ns)
        if total_elem is not None and total_elem.text:
            total_results = int(total_elem.text)
    except Exception as e:
        logger.warning(f"⚠️ Could not parse totalResults via XML: {e}")
    
    # Fallback: пробуем через feedparser (менее надёжно)
    if total_results == 0:
        feed_dict = getattr(feed, "feed", {})
        for key in ["opensearch_totalresults", "opensearch:totalresults", "totalresults"]:
            val = feed_dict.get(key)
            if val:
                try:
                    total_results = int(val)
                    break
                except (ValueError, TypeError):
                    continue
    
    # Последний fallback: количество записей (но это неверно для пагинации!)
    if total_results == 0:
        total_results = len(feed.entries)
        logger.warning("⚠️ Using entries count as totalResults (pagination may be incorrect)")
    
    articles = []
    for entry in feed.entries:
        # Надёжное извлечение title
        title = "No title"
        if hasattr(entry, "title"):
            title = entry.title
        elif hasattr(entry, "title_detail") and isinstance(entry.title_detail, dict):
            title = entry.title_detail.get("value", "No title")
        
        # Надёжное извлечение summary
        summary = "No summary"
        if hasattr(entry, "summary"):
            summary = entry.summary
        elif hasattr(entry, "summary_detail") and isinstance(entry.summary_detail, dict):
            summary = entry.summary_detail.get("value", "No summary")
        
        # Авторы
        authors = []
        if hasattr(entry, "authors"):
            authors = [getattr(a, "name", "") for a in entry.authors]
        elif hasattr(entry, "author"):
            authors = [entry.author]
        
        # Категории
        categories = [getattr(t, "term", "") for t in getattr(entry, "tags", [])]
        
        # PDF ссылка
        pdf_link = None
        for link in getattr(entry, "links", []):
            if getattr(link, "type", "") == "application/pdf":
                pdf_link = getattr(link, "href", None)
                break
        
        article = {
            "id": getattr(entry, "id", getattr(entry, "link", "")),
            "title": str(title).strip(),
            "summary": str(summary).strip(),
            "authors": [a for a in authors if a],
            "categories": [c for c in categories if c],
            "published": getattr(entry, "published", ""),
            "updated": getattr(entry, "updated", ""),
            "pdf": pdf_link or getattr(entry, "link", ""),
            "link": getattr(entry, "link", ""),
        }
        articles.append(article)
    
    logger.info(f"✓ Parsed {len(articles)} articles, total available: {total_results}")
    return articles, total_results