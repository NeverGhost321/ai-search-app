# backend/generate_test_data.py
from database import SessionLocal
from models import SearchHistory, User
from datetime import datetime, timedelta, timezone
import random

def generate_test_search_activity(user_email: str, days: int = 30):
    """Генерирует тестовые поисковые запросы для пользователя"""
    db = SessionLocal()
    
    try:
        user = db.query(User).filter(User.email == user_email).first()
        if not user:
            print(f"❌ Пользователь {user_email} не найден")
            # Покажем всех пользователей для отладки
            all_users = db.query(User).all()
            if all_users:
                print("📋 Доступные пользователи:")
                for u in all_users:
                    print(f"  - ID: {u.id}, Email: {u.email}")
            return
        
        print(f"✅ Найден пользователь: {user.email} (ID: {user.id})")
        
        queries = [
            "machine learning", "artificial intelligence", "deep learning",
            "neural networks", "computer vision", "NLP", "reinforcement learning", "data science"
        ]
        categories = ["cs.AI", "cs.LG", "cs.CV", "cs.CL", None]
        
        records = []
        base_date = datetime.now(timezone.utc)  # 👈 Используем UTC
        
        for day_offset in range(days):
            num_searches = random.randint(0, 5)
            for _ in range(num_searches):
                search_time = base_date - timedelta(days=day_offset)
                search_time = search_time.replace(
                    hour=random.randint(0, 23),
                    minute=random.randint(0, 59),
                    second=random.randint(0, 59)
                )
                
                record = SearchHistory(
                    user_id=user.id,  # 👈 Явно указываем ID
                    query=random.choice(queries),
                    category=random.choice(categories),
                    results_count=random.randint(10, 100),
                    created_at=search_time
                )
                records.append(record)
        
        db.bulk_save_objects(records)
        db.commit()
        
        print(f"✅ Сгенерировано {len(records)} тестовых запросов")
        print(f"📅 Период: последние {days} дней")
        
    except Exception as e:
        print(f"❌ Ошибка: {e}")
        db.rollback()
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    USER_EMAIL = "WWW@mail.ru"  # 👈 Замените на ваш точный email
    DAYS = 30
    print(f"🔄 Генерация тестовых данных для {USER_EMAIL}...")
    generate_test_search_activity(USER_EMAIL, DAYS)