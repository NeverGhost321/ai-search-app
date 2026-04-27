# backend/main.py
import logging
from fastapi import FastAPI, Depends, HTTPException, status, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from typing import Optional, List
from models import SearchStats  # ← Импортируем модель статистики
from datetime import datetime, timedelta
from sqlalchemy import func, desc
# Импорт модулей
from database import SessionLocal, engine, Base
from models import User, SavedArticle, Cache
from auth import (
    hash_password, verify_password, create_token,
    get_current_user, verify_token
)
from arxiv import fetch_arxiv, parse_arxiv, ARXIV_CATEGORIES
from cache import get_cache, set_cache, clear_cache
from logging_config import logger  # Наш настроенный логгер

from fastapi.responses import StreamingResponse
from pdf_report import generate_search_report
import io  # ← Добавьте эту строку
import requests  # ← Для прямых запросов к arXiv
from fastapi import Form  # ← Добавьте в импорты, если нет

# 👇 ДОБАВИТЬ ПОСЛЕ СУЩЕСТВУЮЩИХ ИМПОРТОВ В НАЧАЛЕ ФАЙЛА

# Импорт схем для response_model
from schemas import UserResponse, ProfileUpdate

# Импорт модели истории поиска
from models import SearchHistory


# Инициализация БД
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="AI Search Assistant",
    description="Academic paper search engine with arXiv integration",
    version="1.2.0",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",  # Если используете другой порт
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Dependency для БД
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# =====================
# 📦 HEALTH & INFO
# =====================

@app.get("/")
def root():
    """Root endpoint with API info"""
    logger.info("Root endpoint accessed")
    return {
        "name": "AI Search Assistant",
        "version": "1.2.0",
        "docs": "/docs",
        "categories": list(ARXIV_CATEGORIES.keys()),
    }


@app.get("/health")
def health_check():
    """Health check for Docker/K8s"""
    return {"status": "ok"}


# =====================
# 🔐 AUTH
# =====================

@app.post("/register", tags=["Auth"])
def register(
    email: str = Form(..., min_length=3, max_length=100),  # ← Query → Form
    password: str = Form(..., min_length=6),                # ← Query → Form
    db: Session = Depends(get_db)
):
    """Регистрация нового пользователя"""
    logger.info(f"Registration attempt: {email}")
    
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    user = User(email=email, password=hash_password(password))
    db.add(user)
    db.commit()
    db.refresh(user)
    
    logger.info(f"✓ User registered: {email}")
    return {"message": "Registration successful", "user_id": user.id}


@app.post("/login", tags=["Auth"])
def login(
    email: str = Form(...),      # ← Query → Form
    password: str = Form(...),   # ← Query → Form
    db: Session = Depends(get_db)
):
    """Вход и получение JWT токена"""
    logger.info(f"Login attempt: {email}")
    
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(password, user.password):
        logger.warning(f"✗ Failed login: {email}")
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    token = create_token({"sub": user.email})
    logger.info(f"✓ Login successful: {email}")
    return {"token": token, "token_type": "bearer"}


# =====================
# 🔍 SEARCH (с категориями и сортировкой)
# =====================

@app.get("/search", tags=["Search"], response_model=dict)
async def search(
    query: str = Query(..., min_length=1, description="Search query"),
    category: Optional[str] = Query(None, description="arXiv category"),
    sort_by: str = Query("relevance", description="Sort field"),
    sort_order: str = Query("descending", description="Sort order"),
    limit: int = Query(10, ge=1, le=50, description="Number of results"),
    offset: int = Query(0, ge=0, description="Offset for pagination"),
    current_user: Optional[User] = Depends(lambda: None),  # 👈 ДОБАВЛЕНО: может быть гость
    db: Session = Depends(get_db)
):
    logger.info(f"🔍 Search: query='{query}', offset={offset}, limit={limit}")
    
    # 👇 Кэш только для первой страницы
    if offset == 0:
        cached_result = get_cache(query, category)
        if cached_result:
            articles, total = cached_result
            logger.info(f"✓ Cache hit: {len(articles)} articles, total={total}")
            
            # 🔹 Сохраняем в историю (если пользователь авторизован)
            if current_user:
                try:
                    from models import SearchHistory
                    search_record = SearchHistory(
                        user_id=current_user.id,
                        query=query,
                        category=category,
                        results_count=len(articles),
                        created_at=datetime.utcnow()
                    )
                    db.add(search_record)
                    db.commit()
                except Exception as e:
                    logger.warning(f"⚠️ Could not save cached search to history: {e}")
                    db.rollback()
            
            return {
                "source": "cache",
                "total": total,
                "count": len(articles),
                "results": articles
            }
    
    # Запрос к arXiv
    try:
        xml = fetch_arxiv(
            query=query,
            max_results=limit,
            category=category,
            sort_by=sort_by,
            sort_order=sort_order,
            start=offset
        )
        articles, total_results = parse_arxiv(xml)
        
        # 👇 Кэшируем только первую страницу с total
        if offset == 0:
            set_cache(query, articles, category, total=total_results)
        
        logger.info(f"✓ Search: {len(articles)} returned, {total_results} total")
        
        # 🔹 Сохраняем в историю (если пользователь авторизован)
        if current_user:
            try:
                from models import SearchHistory
                search_record = SearchHistory(
                    user_id=current_user.id,
                    query=query,
                    category=category,
                    results_count=len(articles),
                    created_at=datetime.utcnow()
                )
                db.add(search_record)
                db.commit()
            except Exception as e:
                # Не прерываем ответ, если не удалось сохранить историю
                logger.warning(f"⚠️ Could not save search to history: {e}")
                db.rollback()
        
        return {
            "source": "arxiv",
            "total": total_results,
            "count": len(articles),
            "results": articles
        }
        
    except Exception as e:
        logger.error(f"Search error: {e}")
        raise HTTPException(status_code=502, detail=f"arXiv API error: {str(e)}")


@app.get("/categories", tags=["Search"])
def get_categories():
    """Список доступных категорий arXiv"""
    return {"categories": ARXIV_CATEGORIES}


# =====================
# 💾 LIBRARY (защищено JWT)
# =====================

@app.post("/save", tags=["Library"])
def save_article(
    article_id: str = Query(..., description="arXiv article ID or URL"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Сохранить статью в библиотеку"""
    logger.info(f"💾 Save article {article_id} for user {current_user.email}")
    
    # Проверка на дубликат
    existing = db.query(SavedArticle).filter(
        SavedArticle.user_id == current_user.id,
        SavedArticle.article_id == article_id
    ).first()
    
    if existing:
        return {"message": "Already saved", "saved": True}
    
    # 🔧 Извлекаем чистый arXiv ID
    clean_id = article_id.strip()
    if "arxiv.org" in clean_id:
        if "/abs/" in clean_id:
            clean_id = clean_id.split("/abs/")[-1].split("v")[0]
        elif "/pdf/" in clean_id:
            clean_id = clean_id.split("/pdf/")[-1].replace(".pdf", "").split("v")[0]
    
    # 🔧 Запрашиваем метаданные из arXiv
    article_data = {}
    try:
        import requests
        arxiv_url = f"https://export.arxiv.org/api/query?id_list={clean_id}&max_results=1"
        response = requests.get(arxiv_url, timeout=10, headers={"User-Agent": "AI-Search-Assistant/1.0"})
        
        if response.status_code == 200:
            from arxiv import parse_arxiv
            result = parse_arxiv(response.text)  # 👈 Возвращает кортеж (articles_list, total)
            
            # 👇 Извлекаем первую статью из кортежа
            if isinstance(result, tuple) and len(result) >= 1:
                articles_list = result[0]
                if articles_list and isinstance(articles_list, list) and len(articles_list) > 0:
                    article_data = articles_list[0]  # 👈 Берём dict со статьёй
            elif isinstance(result, list) and len(result) > 0:
                article_data = result[0]  # 👈 fallback, если вернули просто список
                
    except Exception as e:
        logger.warning(f"⚠️ Could not fetch arXiv details: {e}")
    
    # 🔧 Надёжный парсинг даты
    def safe_parse_date(date_str):
        if not date_str or not isinstance(date_str, str):
            return None
        try:
            return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            return None
    
    # 🔧 Формируем строку авторов (с защитой от неправильного типа)
    authors_raw = article_data.get("authors", []) if isinstance(article_data, dict) else []
    authors_str = ",".join(authors_raw) if isinstance(authors_raw, list) and authors_raw else None
    
    # 🔧 Сохраняем в БД
    try:
        saved = SavedArticle(
            user_id=current_user.id,
            article_id=article_id,  # Сохраняем оригинальный ID/URL
            title=article_data.get("title") if isinstance(article_data, dict) else None,
            summary=article_data.get("summary") if isinstance(article_data, dict) else None,
            authors=authors_str,
            published=safe_parse_date(article_data.get("published") if isinstance(article_data, dict) else None),
            pdf=article_data.get("pdf") if isinstance(article_data, dict) else None,
            link=article_data.get("link") if isinstance(article_data, dict) else None,
        )
        db.add(saved)
        db.commit()
        logger.info(f"✓ Article saved: {article_id}")
        return {"message": "Saved successfully", "saved": True}
        
    except Exception as e:
        logger.error(f"❌ DB error: {e}", exc_info=True)
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)[:200]}")


@app.delete("/save/{article_id}", tags=["Library"])
def remove_article(
    article_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Удалить статью из библиотеки"""
    logger.info(f"🗑️ Remove article {article_id} for user {current_user.email}")
    
    saved = db.query(SavedArticle).filter(
        SavedArticle.user_id == current_user.id,
        SavedArticle.article_id == article_id
    ).first()
    
    if not saved:
        raise HTTPException(status_code=404, detail="Article not found in library")
    
    db.delete(saved)
    db.commit()
    
    return {"message": "Removed from library"}


@app.get("/library", tags=["Library"])
def get_library(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Получить список сохранённых статей пользователя"""
    logger.info(f"📚 Fetching library for user {current_user.email}")
    
    saved = db.query(SavedArticle).filter(
        SavedArticle.user_id == current_user.id
    ).all()
    
    # Возвращаем только ID статей (фронтенд может дозагрузить детали)
    return {
        "user": current_user.email,
        "count": len(saved),
        "articles": [{"article_id": s.article_id} for s in saved]
    }


# =====================
# 🧹 ADMIN (опционально)
# =====================

@app.post("/admin/cache/clear", tags=["Admin"])
def clear_cache_endpoint(
    query: Optional[str] = Query(None),
    token_payload: dict = Depends(verify_token)  # Простая защита по токену
):
    """Очистить кэш (для администраторов)"""
    # Здесь можно добавить проверку роли пользователя
    cleared = clear_cache(query)
    return {"message": f"Cleared {cleared} cache entries"}

@app.get("/stats/search", tags=["Statistics"])
def get_search_stats(
    days: int = Query(7, ge=1, le=90, description="Период в днях"),
    limit: int = Query(10, ge=1, le=50, description="Лимит результатов"),
    db: Session = Depends(get_db)
):
    """
    Топ популярных поисковых запросов за период.
    Возвращает пустой список, если таблица ещё не создана или нет данных.
    """
    try:
        since = datetime.utcnow() - timedelta(days=days)
        
        # Запрос к БД: группируем по запросу, считаем количество и среднее число результатов
        stats = (
            db.query(
                SearchStats.query,
                func.count(SearchStats.id).label("count"),
                func.avg(SearchStats.results_count).label("avg_results")
            )
            .filter(SearchStats.created_at >= since)
            .group_by(SearchStats.query)
            .order_by(desc("count"))
            .limit(limit)
            .all()
        )
        
        return {
            "period_days": days,
            "generated_at": datetime.utcnow().isoformat(),
            "top_queries": [
                {
                    "query": q, 
                    "searches": c, 
                    "avg_results": round(ar, 1) if ar is not None else 0
                }
                for q, c, ar in stats
            ]
        }
        
    except Exception as e:
        # Если таблица не создана или другая ошибка — возвращаем мягкий ответ
        logger.warning(f"Stats endpoint error (expected if table not created): {e}")
        return {
            "period_days": days,
            "generated_at": datetime.utcnow().isoformat(),
            "top_queries": [],
            "note": "Statistics not available yet. Perform some searches to populate data."
        }


@app.get("/stats/overview", tags=["Statistics"])
def get_overview_stats(
    db: Session = Depends(get_db)
):
    """Общая статистика системы"""
    try:
        from models import User
        
        total_searches = db.query(func.count(SearchStats.id)).scalar() or 0
        unique_queries = db.query(func.count(func.distinct(SearchStats.query))).scalar() or 0
        total_users = db.query(func.count(User.id)).scalar() or 0
        
        return {
            "total_searches": total_searches,
            "unique_queries": unique_queries,
            "registered_users": total_users,
            "avg_results_per_search": 0,  # Можно доработать при необходимости
        }
    except Exception as e:
        logger.warning(f"Overview stats error: {e}")
        return {
            "total_searches": 0,
            "unique_queries": 0,
            "registered_users": 0,
            "note": "Statistics not initialized",
        }

@app.get("/search/export", tags=["Export"])
def export_search_results(
    query: str = Query(..., min_length=1, description="Поисковый запрос"),  # ← Добавили min_length
    category: Optional[str] = Query(None, description="Категория"),
    limit: int = Query(10, ge=1, le=50, description="Количество статей"),
    current_user: Optional[User] = Depends(lambda: None),
    db: Session = Depends(get_db)
):
    """Экспортирует результаты поиска в PDF"""
    logger.info(f"📄 Export request: query='{query}', limit={limit}")
    
    # 🔹 Валидация: если запрос пустой — возвращаем понятную ошибку
    if not query or not query.strip():
        raise HTTPException(status_code=400, detail="Query parameter is required and cannot be empty")
    
    # Получаем статьи
    try:
        cached = get_cache(query, category)
        if cached:
            articles = cached[:limit]
            source = "cache"
        else:
            xml = fetch_arxiv(query=query, max_results=limit, category=category)
            articles = parse_arxiv(xml)
            source = "arxiv"
            
        # 🔹 Если статей нет — генерируем пустой отчёт, а не падаем
        if not articles:
            logger.warning(f"No articles found for query: '{query}'")
            
    except HTTPException:
        # Перехватываем наши ошибки и пробрасываем дальше
        raise
    except Exception as e:
        logger.error(f"Failed to fetch articles: {e}")
        raise HTTPException(status_code=502, detail=f"Failed to fetch articles: {str(e)}")
    
    # Генерируем PDF
    try:
        from pdf_report import generate_search_report
        user_email = current_user.email if current_user else None
        
        pdf_bytes = generate_search_report(
            query=query,
            articles=articles,  # Может быть пустым списком — функция должна это обработать
            category=category,
            user_email=user_email
        )
        
        # Имя файла
        safe_query = "".join(c if c.isalnum() else "_" for c in query[:30]).strip("_")
        if not safe_query:
            safe_query = "search"
        filename = f"ai-search-report-{safe_query}-{datetime.now().strftime('%Y%m%d')}.pdf"
        
        logger.info(f"✓ PDF generated: {filename} ({len(pdf_bytes)} bytes) from {source}")
        
        return StreamingResponse(
            io.BytesIO(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},  # Поддержка кириллицы
        )
        
    except ImportError as e:
        logger.error(f"Missing dependency: {e}")
        raise HTTPException(status_code=500, detail="PDF generation module not available. Install reportlab.")
    except Exception as e:
        logger.error(f"PDF generation failed: {type(e).__name__}: {e}", exc_info=True)
        # Возвращаем более понятную ошибку для фронтенда
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {str(e)[:200]}")

# backend/main.py (ДОБАВИТЬ ПОСЛЕ СУЩЕСТВУЮЩИХ ENDPOINTS)

# =====================
# 👤 PROFILE & ACCOUNT
# =====================

@app.get("/profile", tags=["Profile"], response_model=UserResponse)
def get_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Получить информацию о профиле пользователя"""
    logger.info(f" Fetching profile for {current_user.email}")
    return current_user


@app.put("/profile", tags=["Profile"], response_model=UserResponse)
def update_profile(
    profile_data: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Обновить профиль (email, пароль)"""
    logger.info(f"🔄 Updating profile for {current_user.email}")
    
    # Обновление email
    if profile_data.email and profile_data.email != current_user.email:
        existing = db.query(User).filter(User.email == profile_data.email).first()
        if existing:
            raise HTTPException(status_code=400, detail="Email already in use")
        current_user.email = profile_data.email
    
    # Обновление пароля
    if profile_data.new_password:
        if not profile_data.current_password:
            raise HTTPException(status_code=400, detail="Current password required")
        
        if not verify_password(profile_data.current_password, current_user.password):
            raise HTTPException(status_code=401, detail="Current password is incorrect")
        
        current_user.password = hash_password(profile_data.new_password)
    
    db.commit()
    db.refresh(current_user)
    
    logger.info(f"✓ Profile updated for {current_user.email}")
    return current_user


# =====================
# 📚 LIBRARY (расширенный)
# =====================

@app.get("/library/articles", tags=["Library"])
def get_library_articles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Получить сохранённые статьи с полной информацией из arXiv"""
    logger.info(f"📚 Fetching library with details for {current_user.email}")
    
    # Получаем сохранённые статьи
    saved = db.query(SavedArticle).filter(
        SavedArticle.user_id == current_user.id
    ).order_by(SavedArticle.created_at.desc()).all()
    
    articles = []
    for s in saved:
        try:
            # 🔧 Извлекаем короткий ID из полного URL
            article_id_short = s.article_id
            if "/" in s.article_id:
                article_id_short = s.article_id.split("/")[-1]
                if "abs" in s.article_id:
                    article_id_short = s.article_id.split("abs/")[-1]
                # Убираем версию, если есть (например, "2103.03874v1" → "2103.03874")
                if 'v' in article_id_short and article_id_short.split('v')[-1].isdigit():
                    article_id_short = article_id_short.split('v')[0]
            
            # 🔧 Запрашиваем arXiv по ID
            arxiv_url = f"https://export.arxiv.org/api/query?id_list={article_id_short}&max_results=1"
            response = requests.get(arxiv_url, timeout=15, headers={"User-Agent": "AI-Search-Assistant/1.0"})
            response.raise_for_status()
            
            # 🔧 Парсим ответ (parse_arxiv возвращает кортеж!)
            from arxiv import parse_arxiv
            result = parse_arxiv(response.text)
            
            article_data = {}
            if isinstance(result, tuple) and len(result) >= 1:
                articles_list = result[0]
                if articles_list and isinstance(articles_list, list) and len(articles_list) > 0:
                    article_data = articles_list[0]  # 👈 Берём dict со статьёй
            elif isinstance(result, list) and len(result) > 0:
                article_data = result[0]  # fallback
            
            if article_data and isinstance(article_data, dict):
                articles.append({
                    "article_id": s.article_id,
                    "saved_at": s.created_at.isoformat() if s.created_at else None,
                    "title": article_data.get("title"),
                    "summary": article_data.get("summary"),
                    "authors": article_data.get("authors", []),
                    "published": article_data.get("published"),
                    "pdf": article_data.get("pdf"),
                    "link": article_data.get("link"),
                })
            else:
                # Статья не найдена в arXiv — возвращаем данные из БД
                articles.append({
                    "article_id": s.article_id,
                    "saved_at": s.created_at.isoformat() if s.created_at else None,
                    "title": s.title or "Article not found on arXiv",
                    "summary": s.summary or "The article may have been removed or the ID is incorrect.",
                    "authors": s.authors.split(",") if s.authors else [],
                    "published": s.published.isoformat() if s.published else None,
                    "pdf": s.pdf,
                    "link": s.link or f"https://arxiv.org/abs/{article_id_short}",
                })
                
        except Exception as e:
            logger.error(f"Failed to fetch article {s.article_id}: {e}")
            # Возвращаем данные из БД при ошибке
            article_id_short = s.article_id.split("/")[-1] if "/" in s.article_id else s.article_id
            articles.append({
                "article_id": s.article_id,
                "saved_at": s.created_at.isoformat() if s.created_at else None,
                "title": s.title or f"Error loading article: {s.article_id}",
                "summary": s.summary or "Could not fetch details from arXiv. Try opening the link directly.",
                "authors": s.authors.split(",") if s.authors else [],
                "published": s.published.isoformat() if s.published else None,
                "pdf": s.pdf,
                "link": s.link or f"https://arxiv.org/abs/{article_id_short}",
            })
    
    return {
        "user": current_user.email,
        "count": len(articles),
        "articles": articles
    }


# =====================
# 🔍 SEARCH HISTORY
# =====================
@app.get("/search/history", tags=["Search History"])
def get_search_history(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),  # 👈 Требует авторизацию
    db: Session = Depends(get_db)
):
    """Получить историю поисковых запросов пользователя"""
    logger.info(f"🔍 Fetching search history for {current_user.email}")
    
    try:
        # Получаем историю с пагинацией
        history = (
            db.query(SearchHistory)
            .filter(SearchHistory.user_id == current_user.id)
            .order_by(SearchHistory.created_at.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        
        # Считаем общее количество
        total = db.query(func.count(SearchHistory.id)).filter(
            SearchHistory.user_id == current_user.id
        ).scalar() or 0
        
        # Форматируем ответ
        return {
            "total": total,
            "queries": [
                {
                    "id": h.id,
                    "query": h.query,
                    "category": h.category,
                    "results_count": h.results_count,
                    "created_at": h.created_at.isoformat() if h.created_at else None
                }
                for h in history
            ]
        }
        
    except Exception as e:
        logger.error(f"❌ Failed to fetch history: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)[:200]}")
    
@app.delete("/search/history", tags=["Search History"])
def clear_search_history(
    current_user: User = Depends(get_current_user),  # 👈 Обязательно!
    db: Session = Depends(get_db)
):
    """Очистить всю историю поиска"""
    logger.info(f"🗑️ Clearing all search history for {current_user.email}")
    
    try:
        deleted_count = db.query(SearchHistory).filter(
            SearchHistory.user_id == current_user.id
        ).delete(synchronize_session=False)  # 👈 Важно для массового удаления
        
        db.commit()
        logger.info(f"✓ Cleared {deleted_count} history records")
        
        return {"message": "History cleared", "deleted": deleted_count}
        
    except Exception as e:
        logger.error(f"❌ Failed to clear history: {e}", exc_info=True)
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)[:200]}")


@app.delete("/search/history/{query_id}", tags=["Search History"])
def delete_search_history_item(
    query_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Удалить элемент из истории поиска"""
    logger.info(f"🗑️ Deleting search history item {query_id} for {current_user.email}")
    
    item = db.query(SearchHistory).filter(
        SearchHistory.id == query_id,
        SearchHistory.user_id == current_user.id
    ).first()
    
    if not item:
        raise HTTPException(status_code=404, detail="History item not found")
    
    db.delete(item)
    db.commit()
    
    return {"message": "Deleted"}


@app.delete("/save", tags=["Library"])
def remove_article(
    article_id: str = Query(..., description="arXiv article ID or URL"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Удалить статью из библиотеки"""
    logger.info(f"🗑️ Remove article {article_id} for user {current_user.email}")
    
    saved = db.query(SavedArticle).filter(
        SavedArticle.user_id == current_user.id,
        SavedArticle.article_id == article_id
    ).first()
    
    if not saved:
        raise HTTPException(status_code=404, detail="Article not found in library")
    
    db.delete(saved)
    db.commit()
    
    return {"message": "Removed from library"}


# =====================
# 💡 RECOMMENDATIONS
# =====================

@app.get("/recommendations", tags=["Recommendations"])
def get_recommendations(
    limit: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Получить рекомендации на основе истории поиска"""
    logger.info(f"💡 Generating recommendations for {current_user.email}")
    
    # Получаем историю поиска пользователя
    history = (
        db.query(SearchHistory)
        .filter(SearchHistory.user_id == current_user.id)
        .order_by(SearchHistory.created_at.desc())
        .limit(100)
        .all()
    )
    
    if not history:
        return {
            "total": 0,
            "recommendations": [],
            "note": "Perform more searches to get personalized recommendations"
        }
    
    # Анализируем запросы
    from collections import Counter
    # 👇 Фильтруем None значения
    query_counter = Counter(h.query for h in history if h.query)
    category_counter = Counter(h.category for h in history if h.category)
    
    # Находим популярные запросы (которые искали несколько раз)
    frequent_queries = [q for q, count in query_counter.most_common(20) if count > 1]
    
    # Находим любимые категории
    favorite_categories = [cat for cat, _ in category_counter.most_common(5)]
    
    # Генерируем рекомендации
    recommendations = []
    
    # 1. Рекомендации на основе частых запросов (уточнённые версии)
    for query in frequent_queries[:5]:
        variations = [
            f"{query} survey",
            f"{query} review",
            f"{query} 2024",
            f"{query} deep learning",
        ]
        for var in variations:
            # 👇 ИСПРАВЛЕНО: r["query"] вместо r.query
            if var not in [r["query"] for r in recommendations]:
                recommendations.append({
                    "query": var,
                    "category": None,
                    "confidence": 0.8,
                    "reason": f"Based on your frequent search: '{query}'",
                    "similar_searches": query_counter[query]
                })
    
    # 2. Рекомендации по любимым категориям
    for category in favorite_categories[:3]:
        category_name = ARXIV_CATEGORIES.get(category, category)
        recommendations.append({
            "query": f"latest in {category_name}",
            "category": category,
            "confidence": 0.7,
            "reason": f"You often search in {category_name}",
            "similar_searches": category_counter[category]
        })
    
    # 3. Трендовые запросы в любимых категориях
    if favorite_categories:
        for cat in favorite_categories[:2]:
            recommendations.append({
                "query": f"trending {cat}",
                "category": cat,
                "confidence": 0.6,
                "reason": f"Trending in {ARXIV_CATEGORIES.get(cat, cat)}",
                "similar_searches": 0
            })
    
    # Сортируем по confidence и ограничиваем
    recommendations.sort(key=lambda x: x["confidence"], reverse=True)
    recommendations = recommendations[:limit]
    
    return {
        "total": len(recommendations),
        "recommendations": recommendations
    }


# =====================
# 📊 USER STATS
# =====================

@app.get("/user/stats", tags=["Statistics"])
def get_user_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Получить статистику пользователя"""
    logger.info(f"📊 Fetching stats for {current_user.email}")
    
    # Всего поисков
    total_searches = db.query(func.count(SearchHistory.id)).filter(
        SearchHistory.user_id == current_user.id
    ).scalar() or 0
    
    # Сохранённых статей
    saved_count = db.query(func.count(SavedArticle.id)).filter(
        SavedArticle.user_id == current_user.id
    ).scalar() or 0
    
    # Любимые категории
    category_stats = (
        db.query(SearchHistory.category, func.count(SearchHistory.id))
        .filter(
            SearchHistory.user_id == current_user.id,
            SearchHistory.category.isnot(None)
        )
        .group_by(SearchHistory.category)
        .order_by(func.count(SearchHistory.id).desc())
        .limit(5)
        .all()
    )
    favorite_categories = [cat for cat, _ in category_stats]
    
    # Самый частый запрос
    most_used = (
        db.query(SearchHistory.query, func.count(SearchHistory.id))
        .filter(SearchHistory.user_id == current_user.id)
        .group_by(SearchHistory.query)
        .order_by(func.count(SearchHistory.id).desc())
        .first()
    )
    most_used_query = most_used[0] if most_used else None
    
    # Последний поиск
    last_search = (
        db.query(SearchHistory.created_at)
        .filter(SearchHistory.user_id == current_user.id)
        .order_by(SearchHistory.created_at.desc())
        .first()
    )
    last_search_date = last_search[0] if last_search else None
    
    return {
        "total_searches": total_searches,
        "saved_articles": saved_count,
        "favorite_categories": favorite_categories,
        "most_used_query": most_used_query,
        "last_search": last_search_date
    }
@app.get("/stats/search-activity", tags=["Statistics"])
def get_search_activity_stats(
    days: int = Query(7, ge=1, le=90, description="Количество дней"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Получить статистику поисковой активности по дням"""
    try:
        from datetime import timedelta, datetime, timezone
        from sqlalchemy import func
        
        # 👇 Используем "чистые" даты без времени для надёжного сравнения
        end_date = datetime.now(timezone.utc).replace(hour=23, minute=59, second=59, microsecond=999999)
        start_date = (end_date - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
        
        # 👇 Запрос: группируем по дате (без времени)
        activity = (
            db.query(
                func.date(SearchHistory.created_at).label('date'),  # 👇 SQLite/PostgreSQL совместимо
                func.count(SearchHistory.id).label('count')
            )
            .filter(
                SearchHistory.user_id == current_user.id,
                SearchHistory.created_at >= start_date,
                SearchHistory.created_at <= end_date
            )
            .group_by(func.date(SearchHistory.created_at))
            .order_by(func.date(SearchHistory.created_at))
            .all()
        )
        
        # 👇 Форматируем результат
        activity_data = [
            {
                "date": str(a.date),  # Будет "2026-04-20"
                "count": a.count
            }
            for a in activity
        ]
        
        # 🔹 Отладка (можно убрать потом)
        logger.info(f"📊 Activity query: user={current_user.id}, days={days}, found={len(activity_data)} days")
        
        return {
            "days": days,
            "activity": activity_data
        }
        
    except Exception as e:
        logger.error(f"Search activity stats error: {e}", exc_info=True)
        return {
            "days": days,
            "activity": []
        }