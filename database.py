from sqlalchemy.orm import Session
from models import User, Room, Player, SessionLocal
import random
import string
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

class DatabaseManager:
    def __init__(self):
        self.db = SessionLocal()
    
    def get_or_create_user(self, telegram_id, username, first_name, last_name):
        try:
            user = self.db.query(User).filter(User.telegram_id == telegram_id).first()
            if not user:
                user = User(
                    telegram_id=telegram_id,
                    username=username,
                    first_name=first_name,
                    last_name=last_name
                )
                self.db.add(user)
                self.db.commit()
                self.db.refresh(user)
            return user
        except Exception as e:
            logger.error(f"Ошибка создания пользователя: {e}")
            self.db.rollback()
            raise
    
    def create_room(self, owner_id):
        try:
            # Генерируем уникальный код комнаты
            while True:
                room_code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
                if not self.db.query(Room).filter(Room.room_code == room_code).first():
                    break
            
            room = Room(
                room_code=room_code,
                owner_id=owner_id
            )
            self.db.add(room)
            self.db.commit()
            self.db.refresh(room)
            
            # Добавляем владельца в комнату как игрока
            self.add_player_to_room(owner_id, room.id)
            
            return room
        except Exception as e:
            logger.error(f"Ошибка создания комнаты: {e}")
            self.db.rollback()
            raise
    
    def add_player_to_room(self, user_id, room_id):
        try:
            # Проверяем, не находится ли игрок уже в комнате
            existing_player = self.db.query(Player).filter(
                Player.user_id == user_id,
                Player.room_id == room_id
            ).first()
            
            if existing_player:
                return existing_player
            
            player = Player(
                user_id=user_id,
                room_id=room_id
            )
            self.db.add(player)
            self.db.commit()
            self.db.refresh(player)
            return player
        except Exception as e:
            logger.error(f"Ошибка добавления игрока в комнату: {e}")
            self.db.rollback()
            raise

    def get_room_by_code(self, room_code):
        """Находит комнату по коду"""
        return self.db.query(Room).filter(Room.room_code == room_code).first()
    
    def get_room_players(self, room_id):
        """Возвращает всех игроков в комнате"""
        return self.db.query(Player).filter(Player.room_id == room_id).all()
    
    def get_room_info(self, room_id):
        """Возвращает комнату и ее игроков"""
        room = self.db.query(Room).filter(Room.id == room_id).first()
        players = self.get_room_players(room_id)
        return room, players
    
    def start_game(self, room_id, word, spies_count):
        """Начинает игру в комнате"""
        room = self.db.query(Room).filter(Room.id == room_id).first()
        if not room:
            return None
        
        room.status = "active"
        room.current_word = word
        room.started_at = datetime.utcnow()
        room.spies_count = spies_count
        
        # Выбираем шпионов
        players = self.get_room_players(room_id)
        player_ids = [player.id for player in players]
        
        # Случайно выбираем шпионов
        spies = random.sample(player_ids, min(spies_count, len(player_ids)))
        
        for player in players:
            player.is_spy = (player.id in spies)
            player.is_alive = True
        
        self.db.commit()
        return room
    
    def end_game(self, room_id):
        """Завершает игру в комнате"""
        room = self.db.query(Room).filter(Room.id == room_id).first()
        if room:
            room.status = "finished"
            self.db.commit()
        return room
    
    def is_user_in_room(self, user_id, room_id):
        """Проверяет находится ли пользователь в комнате"""
        return self.db.query(Player).filter(
            Player.user_id == user_id,
            Player.room_id == room_id
        ).first() is not None
    
    def is_room_owner(self, user_id, room_id):
        """Проверяет является ли пользователь владельцем комнаты"""
        room = self.db.query(Room).filter(Room.id == room_id).first()
        return room and room.owner_id == user_id
    
    def update_room_settings(self, room_id, round_time=None, spies_count=None):
        """Обновляет настройки комнаты"""
        room = self.db.query(Room).filter(Room.id == room_id).first()
        if not room:
            return None
        
        if round_time is not None:
            room.round_time = round_time
        if spies_count is not None:
            room.spies_count = spies_count
        
        self.db.commit()
        return room
    
    def get_user_by_telegram_id(self, telegram_id):
        """Находит пользователя по Telegram ID"""
        return self.db.query(User).filter(User.telegram_id == telegram_id).first()
    
    def delete_room(self, room_id):
        """Удаляет комнату и всех игроков"""
        try:
            # Удаляем игроков
            self.db.query(Player).filter(Player.room_id == room_id).delete()
            # Удаляем комнату
            self.db.query(Room).filter(Room.id == room_id).delete()
            self.db.commit()
            return True
        except Exception as e:
            logger.error(f"Ошибка удаления комнаты: {e}")
            self.db.rollback()
            return False

    def reset_room(self, room_id):
        """Сбрасывает комнату для новой игры"""
        try:
            room = self.db.query(Room).filter(Room.id == room_id).first()
            if not room:
                return None
            
            # Сбрасываем статус комнаты
            room.status = "waiting"
            room.current_word = None
            room.started_at = None
            
            # Сбрасываем всех игроков
            players = self.get_room_players(room_id)
            for player in players:
                player.is_spy = False
                player.is_alive = True
            
            self.db.commit()
            return room
            
        except Exception as e:
            logger.error(f"Ошибка сброса комнаты: {e}")
            self.db.rollback()
            raise

    def get_room_by_id(self, room_id):
        """Находит комнату по ID"""
        return self.db.query(Room).filter(Room.id == room_id).first()