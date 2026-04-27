# backend/models.py
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, func
from sqlalchemy.orm import relationship
from database import Base
from datetime import datetime

# =====================
# 👤 USER
# =====================
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True)
    password = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)


# =====================
# 📄 ARTICLE (кэш)
# =====================
class Article(Base):
    __tablename__ = "articles"

    id = Column(String, primary_key=True)  # arXiv ID
    title = Column(String)
    summary = Column(Text)
    pdf = Column(String)


# =====================
# 💾 SAVED ARTICLE (библиотека)
# =====================
# backend/models.py

class SavedArticle(Base):
    __tablename__ = "saved_articles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    article_id = Column(String)  # arXiv ID
    
    # 🔧 НОВЫЕ ПОЛЯ: храним метаданные сразу при сохранении
    title = Column(String, nullable=True)
    summary = Column(Text, nullable=True)
    authors = Column(String, nullable=True)  # Храним как JSON-строку
    published = Column(DateTime, nullable=True)
    pdf = Column(String, nullable=True)
    link = Column(String, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)
    
    user = relationship("User", backref="saved_articles")


# =====================
# 🗄 CACHE
# =====================
class Cache(Base):
    __tablename__ = "cache"

    query = Column(String, primary_key=True)
    data = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


# =====================
# 📊 SEARCH STATS
# =====================
class SearchStats(Base):
    """Статистика поисковых запросов"""
    __tablename__ = "search_stats"
    
    id = Column(Integer, primary_key=True, index=True)
    query = Column(String, index=True)
    category = Column(String, nullable=True)
    results_count = Column(Integer)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


# =====================
# 🔍 SEARCH HISTORY
# =====================
class SearchHistory(Base):
    """История поисковых запросов пользователей"""
    __tablename__ = "search_history"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    query = Column(String, index=True)
    category = Column(String, nullable=True)
    results_count = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    
    # Связь с пользователем
    user = relationship("User", backref="search_history")