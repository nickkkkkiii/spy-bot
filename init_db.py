#!/usr/bin/env python3
import time
import logging
from models import create_tables, engine
from sqlalchemy import text

def init_database():
    max_retries = 5
    retry_delay = 5
    
    for attempt in range(max_retries):
        try:
            # Проверяем подключение к БД
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            
            # Создаем таблицы
            create_tables()
            print("✅ Таблицы успешно созданы!")
            return True
            
        except Exception as e:
            print(f"❌ Попытка {attempt + 1}/{max_retries} не удалась: {e}")
            if attempt < max_retries - 1:
                print(f"⏳ Ожидание {retry_delay} секунд перед повторной попыткой...")
                time.sleep(retry_delay)
    
    print("❌ Не удалось подключиться к базе данных после всех попыток")
    return False

if __name__ == "__main__":
    init_database()