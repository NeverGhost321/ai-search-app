# backend/schemas.py
from pydantic import BaseModel, EmailStr, ConfigDict  # ← Добавь ConfigDict
from typing import Optional, List
from datetime import datetime

# =====================
# 👤 USER & PROFILE
# =====================

class UserBase(BaseModel):
    email: EmailStr

class UserCreate(UserBase):
    password: str
    
class UserResponse(BaseModel):
    id: int
    email: EmailStr
    created_at: Optional[datetime] = None  # ← теперь опционально
    
    model_config = ConfigDict(from_attributes=True)

class ProfileUpdate(BaseModel):
    """Обновление профиля"""
    email: Optional[EmailStr] = None
    current_password: Optional[str] = None
    new_password: Optional[str] = None

# =====================
# 📚 LIBRARY
# =====================

class SavedArticleBase(BaseModel):
    article_id: str

class SavedArticleResponse(SavedArticleBase):
    id: int
    user_id: int
    saved_at: Optional[datetime] = None  # ← опционально
    
    class Config:
        from_orm = True

class LibraryArticle(BaseModel):
    """Статья с полной информацией из arXiv"""
    article_id: str
    saved_at: datetime
    # Поля из arXiv (заполняются при получении)
    title: Optional[str] = None
    summary: Optional[str] = None
    authors: Optional[List[str]] = None
    published: Optional[datetime] = None
    pdf: Optional[str] = None
    link: Optional[str] = None

# =====================
# 🔍 SEARCH HISTORY
# =====================

class SearchHistoryItem(BaseModel):
    """Элемент истории поиска"""
    id: int
    query: str
    category: Optional[str]
    results_count: int
    created_at: datetime
    
    class Config:
        from_orm = True

class SearchHistoryResponse(BaseModel):
    """Ответ с историей поиска"""
    total: int
    queries: List[SearchHistoryItem]

# =====================
# 💡 RECOMMENDATIONS
# =====================

class RecommendationQuery(BaseModel):
    """Рекомендованный поисковый запрос"""
    query: str
    category: Optional[str]
    confidence: float  # насколько релевантно (0-1)
    reason: str  # почему рекомендуем
    similar_searches: int  # сколько раз искали похожее

class RecommendationsResponse(BaseModel):
    """Ответ с рекомендациями"""
    total: int
    recommendations: List[RecommendationQuery]

# =====================
# 📊 STATS & ANALYTICS
# =====================

class UserStats(BaseModel):
    """Статистика пользователя"""
    total_searches: int
    saved_articles: int
    favorite_categories: List[str]
    most_used_query: Optional[str]
    last_search: Optional[datetime]