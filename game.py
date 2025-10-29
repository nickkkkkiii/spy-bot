import random
from database import DatabaseManager
import config
from datetime import datetime, timedelta
import logging
from models import Room, Player

logger = logging.getLogger(__name__)

class GameManager:
    def __init__(self):
        self.db_manager = DatabaseManager()
        self.active_games = {}  # room_id: end_time
    
    def get_random_word(self):
        return random.choice(config.WORDS)
    
    def create_room(self, owner_id):
        return self.db_manager.create_room(owner_id)
    
    def join_room(self, user_id, room_code):
        room = self.db_manager.get_room_by_code(room_code)
        if not room:
            return None, "Комната не найдена"
        
        if room.status != "waiting":
            return None, "Игра уже началась"
        
        players = self.db_manager.get_room_players(room.id)
        if len(players) >= config.MAX_PLAYERS:
            return None, "Комната заполнена"
        
        player = self.db_manager.add_player_to_room(user_id, room.id)
        return room, f"Вы присоединились к комнате {room_code}"
    
    def start_game(self, room_id, user_id, round_time=None, spies_count=None):
        if not self.db_manager.is_room_owner(user_id, room_id):
            return False, "Только создатель комнаты может начать игру"
        
        room, players = self.db_manager.get_room_info(room_id)
        
        if len(players) < config.MIN_PLAYERS:
            return False, f"Недостаточно игроков. Минимум: {config.MIN_PLAYERS}"
        
        if room.status != "waiting":
            return False, "Игра уже начата"
        
        # Используем настройки или значения по умолчанию
        actual_round_time = round_time or config.DEFAULT_ROUND_TIME
        actual_spies_count = spies_count or config.DEFAULT_SPIES_COUNT
        
        if actual_spies_count >= len(players):
            return False, "Количество шпионов не может быть больше или равно количеству игроков"
        
        word = self.get_random_word()
        room = self.db_manager.start_game(room_id, word, actual_spies_count)
        
        # Запоминаем время окончания игры
        end_time = datetime.utcnow() + timedelta(seconds=actual_round_time)
        self.active_games[room_id] = end_time
        
        return True, room
    
    def get_player_role_message(self, player):
        if player.is_spy:
            return "🎭 Вы ШПИОН! Ваша задача - вычислить локацию, не раскрыв себя."
        else:
            return f"📍 Локация: **{player.room.current_word}**"
    
    def check_game_time(self, room_id):
        if room_id not in self.active_games:
            return True
        
        return datetime.utcnow() < self.active_games[room_id]
    
    def get_remaining_time(self, room_id):
        if room_id not in self.active_games:
            return 0
        
        remaining = self.active_games[room_id] - datetime.utcnow()
        return max(0, int(remaining.total_seconds()))
    
    def end_game_by_spy(self, room_id, spy_user_id, guessed_word=None):
        """Завершает игру досрочно по инициативе шпиона"""
        try:
            room, players = self.db_manager.get_room_info(room_id)
            if not room or room.status != "active":
                return False, "Игра не активна"
            
            # Проверяем, что пользователь действительно шпион в этой комнате
            spy_player = next((p for p in players if p.user_id == spy_user_id and p.is_spy), None)
            if not spy_player:
                return False, "Вы не шпион в этой игре"
            
            # Завершаем игру
            room = self.db_manager.end_game(room_id)
            if room_id in self.active_games:
                del self.active_games[room_id]
            
            # Определяем результат
            actual_word = room.current_word
            is_correct_guess = guessed_word and guessed_word.lower() == actual_word.lower()
            
            result = {
                "success": True,
                "room": room,
                "players": players,
                "actual_word": actual_word,
                "guessed_word": guessed_word,
                "is_correct_guess": is_correct_guess,
                "spies": [p for p in players if p.is_spy],
                "civilians": [p for p in players if not p.is_spy]
            }
            
            return True, result
            
        except Exception as e:
            logger.error(f"Ошибка завершения игры шпионом: {e}")
            return False, "Произошла ошибка"

    def mark_time_up(self, room_id):
        """Отмечает что время игры вышло, но игра еще не завершена"""
        try:
            room, players = self.db_manager.get_room_info(room_id)
            if not room or room.status != "active":
                return False
            
            room.status = "time_up"
            self.db_manager.db.commit()
            
            # Убираем из активных игр, но игра еще не завершена
            if room_id in self.active_games:
                del self.active_games[room_id]
                
            return True
            
        except Exception as e:
            logger.error(f"Ошибка отметки времени: {e}")
            return False

    def can_spy_guess(self, room_id, user_id):
        """Проверяет может ли шпион отгадать слово в текущий момент"""
        try:
            room, players = self.db_manager.get_room_info(room_id)
            if not room or room.status not in ["active", "time_up"]:
                return False, "Игра не активна или уже завершена"
            
            # Проверяем что пользователь шпион
            spy_player = next((p for p in players if p.user_id == user_id and p.is_spy), None)
            if not spy_player:
                return False, "Вы не шпион в этой игре"
            
            return True, "Можете попробовать отгадать слово"
            
        except Exception as e:
            logger.error(f"Ошибка проверки шпиона: {e}")
            return False, "Произошла ошибка"

    def end_game_after_time(self, room_id, spy_user_id=None, guessed_word=None):
        """Завершает игру после окончания времени с возможностью отгадывания шпиона"""
        try:
            room, players = self.db_manager.get_room_info(room_id)
            if not room or room.status != "time_up":
                return False, "Игра не в состоянии ожидания отгадывания"
            
            # Если шпион пытается отгадать
            is_correct_guess = False
            if spy_user_id and guessed_word:
                spy_player = next((p for p in players if p.user_id == spy_user_id and p.is_spy), None)
                if spy_player:
                    is_correct_guess = guessed_word.lower() == room.current_word.lower()
            
            # Завершаем игру
            room = self.db_manager.end_game(room_id)
            
            result = {
                "success": True,
                "room": room,
                "players": players,
                "actual_word": room.current_word,
                "guessed_word": guessed_word,
                "is_correct_guess": is_correct_guess,
                "spies": [p for p in players if p.is_spy],
                "civilians": [p for p in players if not p.is_spy],
                "time_up": True  # Флаг что время вышло
            }
            
            return True, result
            
        except Exception as e:
            logger.error(f"Ошибка завершения игры после времени: {e}")
            return False, "Произошла ошибка"

    def restart_game(self, room_id, user_id):
        """Перезапускает игру в той же комнате"""
        try:
            if not self.db_manager.is_room_owner(user_id, room_id):
                return False, "Только создатель комнаты может начать новую игру"
            
            room, players = self.db_manager.get_room_info(room_id)
            
            if room.status != "finished":
                return False, "Текущая игра еще не завершена"
            
            # Сбрасываем комнату
            room = self.db_manager.reset_room(room_id)
            
            # Запускаем новую игру
            return self.start_game(room_id, user_id, room.round_time, room.spies_count)
            
        except Exception as e:
            logger.error(f"Ошибка перезапуска игры: {e}")
            return False, "Произошла ошибка при перезапуске игры"

    def get_game_status_info(self, room_id, user_id):
        """Возвращает информацию о статусе игры для конкретного пользователя"""
        try:
            room, players = self.db_manager.get_room_info(room_id)
            if not room:
                return None, "Комната не найдена"
            
            current_player = next((p for p in players if p.user_id == user_id), None)
            if not current_player:
                return None, "Вы не в этой игре"
            
            remaining_time = self.get_remaining_time(room_id)
            time_text = f"⏰ Осталось времени: {remaining_time // 60}:{remaining_time % 60:02d}" if remaining_time > 0 else "⏰ Время вышло!"
            
            status_info = {
                "room": room,
                "players": players,
                "current_player": current_player,
                "remaining_time": remaining_time,
                "time_text": time_text,
                "can_spy_guess": room.status == "time_up" and current_player.is_spy
            }
            
            return status_info, None
            
        except Exception as e:
            logger.error(f"Ошибка получения статуса игры: {e}")
            return None, "Произошла ошибка"

    def get_room_by_id(self, room_id):
        """Получает комнату по ID"""
        return self.db_manager.get_room_by_id(room_id)