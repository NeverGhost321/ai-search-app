# backend/cache.py
import json
import redis
import logging
from datetime import timedelta
from typing import Optional, List, Tuple
import os
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
CACHE_TTL = int(os.getenv("CACHE_TTL", "3600"))

_redis_client: Optional[redis.Redis] = None


def get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        try:
            _redis_client = redis.from_url(REDIS_URL, decode_responses=True)
            _redis_client.ping()
            logger.info("✓ Connected to Redis")
        except redis.ConnectionError as e:
            logger.warning(f"⚠ Redis not available: {e}")
            _redis_client = None
    return _redis_client


def _get_cache_key(query: str, category: str = None) -> str:
    key = f"arxiv:search:{query.lower().strip()}"
    if category:
        key += f":cat:{category}"
    return key


# 👇 ИЗМЕНЕНО: возвращаем кортеж (articles, total)
def get_cache(query: str, category: str = None) -> Optional[Tuple[List[dict], int]]:
    client = get_redis()
    if not client:
        return None
    
    key = _get_cache_key(query, category)
    try:
        cached = client.get(key)
        if cached:
            data = json.loads(cached)
            # 👇 Поддержка старого формата (только список) и нового (словарь)
            if isinstance(data, list):
                logger.info(f"✓ Cache hit (legacy): {key}")
                return data, len(data)  # fallback для старого кэша
            elif isinstance(data, dict) and "articles" in data:
                logger.info(f"✓ Cache hit: {key}")
                return data["articles"], data.get("total", len(data["articles"]))
    except (redis.RedisError, json.JSONDecodeError, KeyError) as e:
        logger.error(f"Cache read error: {e}")
    
    return None


# 👇 ИЗМЕНЕНО: принимаем total и сохраняем как объект
def set_cache(query: str, articles: List[dict], category: str = None, total: int = None) -> bool:
    client = get_redis()
    if not client:
        return False
    
    key = _get_cache_key(query, category)
    cache_data = {
        "articles": articles,
        "total": total if total is not None else len(articles),  # 👈 Сохраняем total
        "cached_at": None  # можно добавить метку времени при необходимости
    }
    try:
        client.setex(key, CACHE_TTL, json.dumps(cache_data, ensure_ascii=False))
        logger.info(f"✓ Cache set: {key} (TTL: {CACHE_TTL}s, total: {cache_data['total']})")
        return True
    except (redis.RedisError, TypeError) as e:
        logger.error(f"Cache write error: {e}")
        return False


def clear_cache(query: str = None, category: str = None) -> int:
    client = get_redis()
    if not client:
        return 0
    
    pattern = "arxiv:search:*"
    if query:
        pattern = f"arxiv:search:{query.lower().strip()}*"
    if category:
        pattern = f"arxiv:search:*:cat:{category}*"
    
    keys = client.keys(pattern)
    if keys:
        return client.delete(*keys)
    return 0