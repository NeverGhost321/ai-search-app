# backend/init_db.py
from database import engine, Base
from models import User, SavedArticle, Cache, SearchStats, SearchHistory

def create_tables():
    """Создать все таблицы"""
    print("Creating database tables...")
    Base.metadata.create_all(bind=engine)
    print("✅ Tables created successfully!")

if __name__ == "__main__":
    create_tables()