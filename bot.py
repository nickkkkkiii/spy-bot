import logging
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes, MessageHandler, filters
from game import GameManager
from database import DatabaseManager
from models import Player, Room
import config
from init_db import init_database
from datetime import datetime

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO,
    handlers=[
        logging.FileHandler('/app/logs/bot.log'),
        logging.StreamHandler()
    ]
)

class SpyBot:
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.application = None
        self.game_manager = None
        self.db_manager = None
    
    def initialize(self):
        """Синхронная инициализация"""
        try:
            # Инициализируем базу данных
            if not init_database():
                raise Exception("Не удалось инициализировать базу данных")
            
            # Создаем менеджеры
            self.game_manager = GameManager()
            self.db_manager = DatabaseManager()
            
            # Создаем приложение бота
            self.application = Application.builder().token(config.BOT_TOKEN).build()
            self.setup_handlers()
            
            self.logger.info("✅ Бот успешно инициализирован")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ Ошибка инициализации бота: {e}")
            return False
    
    def setup_handlers(self):
        # Команды
        self.application.add_handler(CommandHandler("start", self.start))
        self.application.add_handler(CommandHandler("create", self.create_room))
        self.application.add_handler(CommandHandler("join", self.join_room))
        self.application.add_handler(CommandHandler("settings", self.settings))
        self.application.add_handler(CommandHandler("help", self.help_command))
        
        # Обработчики сообщений
        self.application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message))
        
        # Обработчики callback'ов
        self.application.add_handler(CallbackQueryHandler(self.button_handler))
    
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            user = update.effective_user
            db_user = self.db_manager.get_or_create_user(
                user.id, user.username, user.first_name, user.last_name
            )
            
            welcome_text = f"""
👋 Привет, {user.first_name}!

Добро пожаловать в игру "Шпион"!

🎮 <b>Правила игры:</b>
- Создайте комнату или присоединитесь к существующей
- Все игроки получают слово (локацию), кроме шпионов
- Шпион должен догадаться, какое слово у других
- Игроки пытаются вычислить шпиона
- Шпион может досрочно завершить игру, отгадав слово
- После времени у шпиона есть последний шанс

📋 <b>Команды:</b>
/create - создать комнату
/join - присоединиться к комнате  
/settings - настройки игры
/help - помощь

🚀 <b>Начните с создания комнаты:</b> /create
            """
            
            await update.message.reply_text(welcome_text, parse_mode='HTML')
            
        except Exception as e:
            self.logger.error(f"Ошибка в команде /start: {e}")
            await update.message.reply_text("❌ Произошла ошибка. Попробуйте позже.")
    
    async def create_room(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            user = update.effective_user
            db_user = self.db_manager.get_or_create_user(
                user.id, user.username, user.first_name, user.last_name
            )
            
            room = self.game_manager.create_room(db_user.id)
            
            # Динамическая клавиатура в зависимости от владельца
            keyboard = []
            if self.db_manager.is_room_owner(db_user.id, room.id):
                keyboard.append([InlineKeyboardButton("🎮 Начать игру", callback_data=f"start_{room.id}")])
                keyboard.append([InlineKeyboardButton("⚙️ Настройки", callback_data=f"settings_{room.id}")])
            
            keyboard.append([InlineKeyboardButton("📊 Статус", callback_data=f"status_{room.id}")])
            
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await update.message.reply_text(
                f"🎪 <b>Комната создана!</b>\n\n"
                f"🔑 <b>Код комнаты:</b> `{room.room_code}`\n"
                f"👤 <b>Игроки:</b> 1/{config.MAX_PLAYERS}\n\n"
                f"Поделитесь кодом с друзьями!\n"
                f"Для присоединения: `/join {room.room_code}`",
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            
        except Exception as e:
            self.logger.error(f"Ошибка создания комнаты: {e}")
            await update.message.reply_text("❌ Не удалось создать комнату. Попробуйте позже.")
    
    async def join_room(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            if not context.args:
                await update.message.reply_text("❌ Использование: `/join <код_комнаты>`", parse_mode='Markdown')
                return
            
            room_code = context.args[0].upper()
            user = update.effective_user
            db_user = self.db_manager.get_or_create_user(
                user.id, user.username, user.first_name, user.last_name
            )
            
            room, message = self.game_manager.join_room(db_user.id, room_code)
            
            if room:
                room, players = self.db_manager.get_room_info(room.id)
                
                # Динамическая клавиатура в зависимости от владельца
                keyboard = []
                if self.db_manager.is_room_owner(db_user.id, room.id):
                    keyboard.append([InlineKeyboardButton("🎮 Начать игру", callback_data=f"start_{room.id}")])
                    keyboard.append([InlineKeyboardButton("⚙️ Настройки", callback_data=f"settings_{room.id}")])
                
                keyboard.append([InlineKeyboardButton("📊 Статус", callback_data=f"status_{room.id}")])
                
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                players_text = "\n".join([f"• {player.user.first_name or player.user.username}" for player in players])
                
                await update.message.reply_text(
                    f"✅ <b>{message}</b>\n\n"
                    f"🔑 <b>Код комнаты:</b> `{room.room_code}`\n"
                    f"👥 <b>Игроки в комнате ({len(players)}/{config.MAX_PLAYERS}):</b>\n{players_text}",
                    reply_markup=reply_markup,
                    parse_mode='HTML'
                )
            else:
                await update.message.reply_text(f"❌ {message}")
                
        except Exception as e:
            self.logger.error(f"Ошибка присоединения к комнате: {e}")
            await update.message.reply_text("❌ Не удалось присоединиться к комнате. Попробуйте позже.")
    
    async def settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        settings_text = f"""
⚙️ <b>Настройки игры</b>

<b>По умолчанию:</b>
⏰ Время раунда: {config.DEFAULT_ROUND_TIME // 60} минут
🎭 Количество шпионов: {config.DEFAULT_SPIES_COUNT}
👥 Минимальное количество игроков: {config.MIN_PLAYERS}
👥 Максимальное количество игроков: {config.MAX_PLAYERS}

<b>Для изменения настроек:</b>
1. Создайте комнату: /create
2. Нажмите "⚙️ Настройки"
3. Выберите нужные параметры
        """
        
        await update.message.reply_text(settings_text, parse_mode='HTML')
    
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        help_text = """
🆘 <b>Помощь по игре "Шпион"</b>

<b>Основные команды:</b>
/start - начать работу с ботом
/create - создать новую комнату
/join <код> - присоединиться к комнате
/settings - настройки игры
/help - эта справка

<b>Как играть:</b>
1. Создайте комнату командой /create
2. Поделитесь кодом комнаты с друзьями
3. Друзья присоединяются через /join <код>
4. Настройте параметры игры
5. Начните игру когда все готовы

<b>Правила:</b>
- Все игроки видят локацию, кроме шпиона
- Шпион должен угадать локацию
- Игроки пытаются вычислить шпиона
- Игра длится ограниченное время
- Шпион может досрочно завершить игру, отгадав слово
- После времени у шпиона есть последний шанс
        """
        
        await update.message.reply_text(help_text, parse_mode='HTML')
    
    async def check_expired_games(self, context: ContextTypes.DEFAULT_TYPE):
        """Фоновая задача для отметки просроченных игр"""
        try:
            current_time = datetime.utcnow()
            expired_rooms = []
            
            # Находим игры, у которых время вышло
            for room_id, end_time in self.game_manager.active_games.items():
                if current_time >= end_time:
                    expired_rooms.append(room_id)
            
            # Отмечаем что время вышло, но не завершаем игру
            for room_id in expired_rooms:
                try:
                    if self.game_manager.mark_time_up(room_id):
                        # Отправляем уведомление всем игрокам
                        room, players = self.db_manager.get_room_info(room_id)
                        
                        for player in players:
                            try:
                                if player.is_spy:
                                    message = (
                                        f"⏰ <b>Время вышло!*</b>\n\n"
                                        f"🕵️‍♂️ У вас есть последний шанс отгадать слово!\n"
                                        f"Нажмите кнопку ниже чтобы попробовать."
                                    )
                                    
                                    keyboard = [
                                        [InlineKeyboardButton("🕵️‍♂️ Попробовать отгадать", callback_data=f"spy_guess_{room_id}")]                                    ]
                                else:
                                    message = (
                                        f"⏰ <b>Время вышло!</b>\n\n"
                                        f"Ожидаем последнюю попытку шпиона...\n"
                                        f"Игра скоро завершится."
                                    )
                                    
                                    keyboard = [
                                        [InlineKeyboardButton("📊 Статус", callback_data=f"game_status_{room_id}")]
                                    ]
                                
                                reply_markup = InlineKeyboardMarkup(keyboard)
                                
                                await context.bot.send_message(
                                    chat_id=player.user.telegram_id,
                                    text=message,
                                    reply_markup=reply_markup,
                                    parse_mode='HTML'
                                )
                                
                            except Exception as e:
                                self.logger.error(f"Не удалось отправить уведомление игроку {player.user.telegram_id}: {e}")
                        
                        self.logger.info(f"Время вышло в комнате {room_id}, ожидаем отгадывание шпиона")
                        
                except Exception as e:
                    self.logger.error(f"Ошибка обработки просроченной игры {room_id}: {e}")
                    
        except Exception as e:
            self.logger.error(f"Ошибка в фоновой задаче проверки игр: {e}")
    
    async def button_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            query = update.callback_query
            await query.answer()
            
            data = query.data
            user = query.from_user
            db_user = self.db_manager.get_or_create_user(
                user.id, user.username, user.first_name, user.last_name
            )
            
            if data.startswith("start_"):
                room_id = int(data.split("_")[1])
                success, result = self.game_manager.start_game(room_id, db_user.id)
                
                if success:
                    room = result
                    players = self.db_manager.get_room_players(room_id)
                    
                    # Отправляем роли каждому игроку
                    for player in players:
                        role_message = self.game_manager.get_player_role_message(player)
                        
                        # Добавляем кнопки в зависимости от роли
                        if player.is_spy:
                            keyboard = [
                                [InlineKeyboardButton("🕵️‍♂️ Я отгадал слово", callback_data=f"spy_guess_{room_id}")],
                                [InlineKeyboardButton("📊 Статус игры", callback_data=f"game_status_{room_id}")]
                            ]
                            reply_markup = InlineKeyboardMarkup(keyboard)
                        else:
                            keyboard = [
                                [InlineKeyboardButton("📊 Статус игры", callback_data=f"game_status_{room_id}")]
                            ]
                            reply_markup = InlineKeyboardMarkup(keyboard)
                        
                        try:
                            await context.bot.send_message(
                                chat_id=player.user.telegram_id,
                                text=role_message,
                                reply_markup=reply_markup,
                                parse_mode='HTML'
                            )
                        except Exception as e:
                            self.logger.error(f"Не удалось отправить сообщение игроку {player.user.telegram_id}: {e}")
                    
                    # Обновляем сообщение в комнате
                    spies_count = sum(1 for p in players if p.is_spy)
                    await query.edit_message_text(
                        f"🎮 <b>Игра началась!</b>\n\n"
                        f"📍 Слово распределено\n"
                        f"🎭 Шпионов: {spies_count}\n"
                        f"⏰ Время: {room.round_time // 60} минут\n"
                        f"👥 Игроков: {len(players)}\n\n"
                        f"Удачи! 🕵️‍♂️", parse_mode = 'HTML'
                    )
                else:
                    await query.edit_message_text(f"❌ {result}", parse_mode='HTML')
            
            elif data.startswith("spy_guess_"):
                room_id = int(data.split("_")[2])
                
                # ПРОВЕРЯЕМ МОЖЕТ ЛИ ШПИОН ОТГАДЫВАТЬ (во время игры или после времени)
                can_guess, message = self.game_manager.can_spy_guess(room_id, db_user.id)
                
                if not can_guess:
                    await query.edit_message_text(f"❌ {message}")
                    return
                
                # Запрашиваем у шпиона слово
                await query.edit_message_text(
                    "🕵️‍♂️ **Попробуйте отгадать слово!**\n\n"
                    "Введите загаданное слово:",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Отмена", callback_data=f"cancel_guess_{room_id}")]])
                )
                
                # Сохраняем состояние для этого пользователя
                context.user_data['waiting_for_spy_guess'] = True
                context.user_data['guess_room_id'] = room_id
            
            elif data.startswith("cancel_guess_"):
              room_id = int(data.split("_")[2])
              
              # Очищаем состояние отгадывания
              context.user_data['waiting_for_spy_guess'] = False
              context.user_data['guess_room_id'] = None
              
              await self.return_to_game_interface(query, room_id, db_user, context)
            
            elif data.startswith("game_status_"):
                room_id = int(data.split("_")[2])
                
                # Используем метод для получения информации о статусе
                status_info, error = self.game_manager.get_game_status_info(room_id, db_user.id)
                
                if error:
                    await query.edit_message_text(f"❌ {error}")
                    return
                
                room = status_info["room"]
                players = status_info["players"]
                current_player = status_info["current_player"]
                
                players_text = "\n".join([f"• {player.user.first_name or player.user.username}" for player in players])
                
                # Создаем клавиатуру в зависимости от роли и статуса
                if current_player.is_spy:
                    if room.status == "time_up":
                        # Шпион в режиме последней попытки
                        keyboard = [
                            [InlineKeyboardButton("🕵️‍♂️ Попробовать отгадать", callback_data=f"spy_guess_{room_id}")],
                            [InlineKeyboardButton("🔙 Назад", callback_data=f"back_to_game_{room_id}")]
                        ]
                    else:
                        # Обычный шпион
                        keyboard = [
                            [InlineKeyboardButton("🕵️‍♂️ Я отгадал слово", callback_data=f"spy_guess_{room_id}")],
                            [InlineKeyboardButton("🔙 Назад", callback_data=f"back_to_game_{room_id}")]
                        ]
                else:
                    # Мирный игрок
                    keyboard = [
                        [InlineKeyboardButton("🔙 Назад", callback_data=f"back_to_game_{room_id}")]
                    ]
                
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await query.edit_message_text(
                    f"📊 **Статус игры**\n\n"
                    f"👥 Игроков: {len(players)}\n"
                    f"{status_info['time_text']}\n"
                    f"🔄 Статус: {room.status}\n\n"
                    f"**Игроки:**\n{players_text}",
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
            
            elif data.startswith("back_to_game_"):
                room_id = int(data.split("_")[3])
                await self.return_to_game_interface(query, room_id, db_user, context)
            
            elif data.startswith("restart_"):
                room_id = int(data.split("_")[1])
                success, result = self.game_manager.restart_game(room_id, db_user.id)
                
                if success:
                    room = result
                    players = self.db_manager.get_room_players(room_id)
                    
                    # Отправляем роли каждому игроку
                    for player in players:
                        role_message = self.game_manager.get_player_role_message(player)
                        
                        # Добавляем кнопки в зависимости от роли
                        if player.is_spy:
                            keyboard = [
                                [InlineKeyboardButton("🕵️‍♂️ Я отгадал слово", callback_data=f"spy_guess_{room_id}")],
                                [InlineKeyboardButton("📊 Статус игры", callback_data=f"game_status_{room_id}")]
                            ]
                            reply_markup = InlineKeyboardMarkup(keyboard)
                        else:
                            keyboard = [
                                [InlineKeyboardButton("📊 Статус игры", callback_data=f"game_status_{room_id}")]
                            ]
                            reply_markup = InlineKeyboardMarkup(keyboard)
                        
                        try:
                            await context.bot.send_message(
                                chat_id=player.user.telegram_id,
                                text=role_message,
                                reply_markup=reply_markup,
                                parse_mode='Markdown'
                            )
                        except Exception as e:
                            self.logger.error(f"Не удалось отправить сообщение игроку {player.user.telegram_id}: {e}")
                    
                    await query.edit_message_text(
                        f"🔄 **Новая игра началась!**\n\n"
                        f"📍 Новое слово распределено\n"
                        f"🎭 Шпионов: {room.spies_count}\n"
                        f"⏰ Время: {room.round_time // 60} минут\n"
                        f"👥 Игроков: {len(players)}\n\n"
                        f"Удачи! 🕵️‍♂️"
                    )
                else:
                    await query.edit_message_text(f"❌ {result}")
            
            elif data.startswith("settings_"):
                room_id = int(data.split("_")[1])
                
                # ПРОВЕРЯЕМ ЯВЛЯЕТСЯ ЛИ ПОЛЬЗОВАТЕЛЬ ВЛАДЕЛЬЦЕМ
                if not self.db_manager.is_room_owner(db_user.id, room_id):
                    await query.edit_message_text("❌ Только создатель комнаты может изменять настройки")
                    return
                
                keyboard = [
                    [
                        InlineKeyboardButton("⏰ 5 мин", callback_data=f"time_{room_id}_300"),
                        InlineKeyboardButton("⏰ 8 мин", callback_data=f"time_{room_id}_480"),
                        InlineKeyboardButton("⏰ 10 мин", callback_data=f"time_{room_id}_600")
                    ],
                    [
                        InlineKeyboardButton("🎭 1 шпион", callback_data=f"spies_{room_id}_1"),
                        InlineKeyboardButton("🎭 2 шпиона", callback_data=f"spies_{room_id}_2"),
                        InlineKeyboardButton("🎭 3 шпиона", callback_data=f"spies_{room_id}_3")
                    ],
                    [InlineKeyboardButton("🔙 Назад", callback_data=f"back_{room_id}")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await query.edit_message_text(
                    "⚙️ **Настройки комнаты**\n\n"
                    "Выберите параметры игры:",
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
            
            elif data.startswith("status_"):
                room_id = int(data.split("_")[1])
                room, players = self.db_manager.get_room_info(room_id)
                
                players_text = "\n".join([f"• {player.user.first_name or player.user.username}" for player in players])
                
                # РАЗНЫЕ КНОПКИ В ЗАВИСИМОСТИ ОТ СТАТУСА КОМНАТЫ
                keyboard = []
                if room.status == "finished":
                    if self.db_manager.is_room_owner(db_user.id, room_id):
                        keyboard = [
                            [InlineKeyboardButton("🔄 Новая игра", callback_data=f"restart_{room.id}")],
                            [InlineKeyboardButton("⚙️ Настройки", callback_data=f"settings_{room.id}")],
                            [InlineKeyboardButton("🔙 Назад", callback_data=f"back_{room.id}")]
                        ]
                    else:
                        keyboard = [
                            [InlineKeyboardButton("🔙 Назад", callback_data=f"back_{room.id}")]
                        ]
                else:
                    keyboard = [
                        [InlineKeyboardButton("🔙 Назад", callback_data=f"back_{room.id}")]
                    ]
                
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                status_emoji = "🎮" if room.status == "active" else "⏳" if room.status == "waiting" else "⏰" if room.status == "time_up" else "✅"
                
                await query.edit_message_text(
                    f"📊 **Статус комнаты**\n\n"
                    f"🔑 Код: `{room.room_code}`\n"
                    f"👥 Игроков: {len(players)}/{config.MAX_PLAYERS}\n"
                    f"🔄 Статус: {status_emoji} {room.status}\n\n"
                    f"**Игроки:**\n{players_text}",
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
            
            elif data.startswith("back_"):
                room_id = int(data.split("_")[1])
                room, players = self.db_manager.get_room_info(room_id)
                
                # Вместо возврата к "Управление комнатой" возвращаем к оригинальному сообщению
                keyboard = []
                if self.db_manager.is_room_owner(db_user.id, room_id):
                    keyboard.append([InlineKeyboardButton("🎮 Начать игру", callback_data=f"start_{room.id}")])
                    keyboard.append([InlineKeyboardButton("⚙️ Настройки", callback_data=f"settings_{room.id}")])
                
                keyboard.append([InlineKeyboardButton("📊 Статус", callback_data=f"status_{room.id}")])
                
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                # Оригинальное сообщение как при создании/присоединении
                if self.db_manager.is_room_owner(db_user.id, room_id):
                    message_text = (
                        f"🎪 **Комната создана!**\n\n"
                        f"🔑 **Код комнаты:** `{room.room_code}`\n"
                        f"👥 **Игроки:** {len(players)}/{config.MAX_PLAYERS}\n\n"
                        f"Поделитесь кодом с друзьями!\n"
                        f"Для присоединения: `/join {room.room_code}`"
                    )
                else:
                    message_text = (
                        f"✅ **Вы присоединились к комнате!**\n\n"
                        f"🔑 **Код комнаты:** `{room.room_code}`\n"
                        f"👥 **Игроки в комнате ({len(players)}/{config.MAX_PLAYERS}):**\n"
                        f"{chr(10).join([f'• {player.user.first_name or player.user.username}' for player in players])}"
                    )
                
                await query.edit_message_text(
                    message_text,
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
                
        except Exception as e:
            self.logger.error(f"Ошибка в обработчике кнопок: {e}")
            try:
                await query.edit_message_text("❌ Произошла ошибка. Попробуйте позже.")
            except:
                pass
    
    async def return_to_game_interface(self, query, room_id, db_user, context):
        """Возвращает пользователя к интерфейсу игры с сохранением роли"""
        try:
            room, players = self.db_manager.get_room_info(room_id)
            current_player = next((p for p in players if p.user_id == db_user.id), None)
            
            if not current_player:
                await query.edit_message_text("❌ Вы не в этой игре")
                return
            
            # Проверяем, не находится ли пользователь в процессе отгадывания
            is_guessing = context.user_data.get('waiting_for_spy_guess', False)
            
            # Определяем роль и создаем соответствующее сообщение
            if room.status == "active" or room.status == "time_up":
                if current_player.is_spy:
                    if room.status == "time_up":
                        role_message = "⏰ **Время вышло!**\n\n🎭 Вы ШПИОН! У вас есть последний шанс отгадать слово!"
                        # Если в процессе отгадывания - показываем только кнопку отгадывания
                        if is_guessing:
                            keyboard = [
                                [InlineKeyboardButton("🕵️‍♂️ Попробовать отгадать", callback_data=f"spy_guess_{room_id}")]
                            ]
                        else:
                            keyboard = [
                                [InlineKeyboardButton("🕵️‍♂️ Попробовать отгадать", callback_data=f"spy_guess_{room_id}")],
                                [InlineKeyboardButton("📊 Статус игры", callback_data=f"game_status_{room_id}")]
                            ]
                    else:
                        role_message = "🎭 Вы ШПИОН! Ваша задача - вычислить локацию, не раскрыв себя."
                        # Если в процессе отгадывания - показываем только кнопку отгадывания
                        if is_guessing:
                            keyboard = [
                                [InlineKeyboardButton("🕵️‍♂️ Я отгадал слово", callback_data=f"spy_guess_{room_id}")]
                            ]
                        else:
                            keyboard = [
                                [InlineKeyboardButton("🕵️‍♂️ Я отгадал слово", callback_data=f"spy_guess_{room_id}")],
                                [InlineKeyboardButton("📊 Статус игры", callback_data=f"game_status_{room_id}")]
                            ]
                else:
                    role_message = f"📍 Локация: **{room.current_word}**"
                    if room.status == "time_up":
                        role_message = f"⏰ **Время вышло!**\n\n{role_message}\n\nОжидаем последнюю попытку шпиона..."
                    
                    keyboard = [
                        [InlineKeyboardButton("📊 Статус игры", callback_data=f"game_status_{room_id}")]
                    ]
                
                reply_markup = InlineKeyboardMarkup(keyboard)
                
                await query.edit_message_text(
                    role_message,
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
            else:
                # Если игра не активна, возвращаем к основному меню
                await self.return_to_main_menu(query, room_id, db_user)
                    
        except Exception as e:
            self.logger.error(f"Ошибка возврата к игре: {e}")
            await query.edit_message_text("❌ Произошла ошибка")
    
    async def return_to_main_menu(self, query, room_id, db_user):
        """Возвращает к главному меню комнаты"""
        room, players = self.db_manager.get_room_info(room_id)
        
        keyboard = []
        if self.db_manager.is_room_owner(db_user.id, room_id):
            keyboard.append([InlineKeyboardButton("🎮 Начать игру", callback_data=f"start_{room.id}")])
            keyboard.append([InlineKeyboardButton("⚙️ Настройки", callback_data=f"settings_{room.id}")])
        
        keyboard.append([InlineKeyboardButton("📊 Статус", callback_data=f"status_{room.id}")])
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        players_list = "\n".join([f"• {player.user.first_name or player.user.username}" for player in players])
        status_text = "активна" if room.status == "active" else "ожидает игроков" if room.status == "waiting" else "время вышло" if room.status == "time_up" else "завершена"
        
        await query.edit_message_text(
            f"🎪 **Управление комнатой**\n\n"
            f"🔑 Код: `{room.room_code}`\n"
            f"👥 Игроков: {len(players)}/{config.MAX_PLAYERS}\n"
            f"🔄 Статус: {status_text}\n\n"
            f"**Игроки в комнате:**\n{players_list}\n\n"
            f"Выберите действие:",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
    
    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            user = update.effective_user
            message_text = update.message.text
            
            # Проверяем, не ждем ли мы слово от шпиона
            if context.user_data.get('waiting_for_spy_guess'):
                room_id = context.user_data.get('guess_room_id')
                db_user = self.db_manager.get_or_create_user(
                    user.id, user.username, user.first_name, user.last_name
                )
                
                # ПОЛУЧАЕМ ИНФОРМАЦИЮ О КОМНАТЕ ДЛЯ ПРОВЕРКИ СТАТУСА
                room, players = self.db_manager.get_room_info(room_id)
                
                # ВЫБИРАЕМ ПРАВИЛЬНЫЙ МЕТОД В ЗАВИСИМОСТИ ОТ СТАТУСА
                if room.status == "time_up":
                    # Игра уже в состоянии "время вышло" - используем специальный метод
                    success, result = self.game_manager.end_game_after_time(room_id, db_user.id, message_text)
                else:
                    # Обычное завершение во время активной игры
                    success, result = self.game_manager.end_game_by_spy(room_id, db_user.id, message_text)
                
                if success:
                    # Рассылаем результаты всем игрокам
                    await self.send_game_results(context, result)
                    
                    # Очищаем состояние
                    context.user_data['waiting_for_spy_guess'] = False
                    context.user_data['guess_room_id'] = None
                else:
                    await update.message.reply_text(f"❌ {result}")
                
                return
            
            # Обычная обработка сообщений (обсуждение в чате)
            await update.message.reply_text("💬 Идет обсуждение... Продолжайте!")
            
        except Exception as e:
            self.logger.error(f"Ошибка обработки сообщения: {e}")
    
    async def send_game_results(self, context, result):
        """Рассылает результаты игры всем игрокам"""
        try:
            room = result["room"]
            players = result["players"]
            actual_word = result["actual_word"]
            guessed_word = result["guessed_word"]
            is_correct_guess = result["is_correct_guess"]
            spies = result["spies"]
            civilians = result["civilians"]
            
            # Проверяем было ли это отгадывание после времени
            time_up = result.get("time_up", False)
            
            spy_names = ", ".join([spy.user.first_name for spy in spies])
            
            for player in players:
                try:
                    if player.is_spy:
                        if is_correct_guess:
                            message = (
                                f"🎉 **ПОБЕДА ШПИОНОВ!**\n\n"
                                f"🕵️‍♂️ Вы правильно отгадали слово!\n"
                                f"📍 Загаданное слово: **{actual_word}**\n"
                                f"💬 Ваш ответ: **{guessed_word}**\n"
                                f"👥 Всего шпионов: {len(spies)}\n\n"
                                f"Поздравляем! 🎊"
                            )
                            # ДОБАВЛЯЕМ СООБЩЕНИЕ ЕСЛИ ВРЕМЯ ВЫШЛО
                            if time_up:
                                message += "\n\n🎉 Вы успели в последний момент!"
                        else:
                            message = (
                                f"❌ **ШПИОНЫ ПРОИГРАЛИ**\n\n"
                                f"🕵️‍♂️ Вы не угадали слово\n"
                                f"📍 Загаданное слово: **{actual_word}**\n"
                                f"💬 Ваш ответ: **{guessed_word}**\n"
                                f"👥 Всего шпионов: {len(spies)}\n\n"
                                f"В следующий раз повезет! 💪"
                            )
                            # ДОБАВЛЯЕМ СООБЩЕНИЕ ЕСЛИ ВРЕМЯ ВЫШЛО
                            if time_up:
                                message += "\n\n⏰ К сожалению, время не помогло."
                    else:
                        if is_correct_guess:
                            message = (
                                f"❌ **МИРНЫЕ ПРОИГРАЛИ**\n\n"
                                f"🎭 Шпион(ы) угадал(и) слово!\n"
                                f"📍 Загаданное слово: **{actual_word}**\n"
                                f"🕵️‍♂️ Шпион(ы): {spy_names}\n"
                                f"💬 Ответ шпиона: **{guessed_word}**\n\n"
                                f"Будьте внимательнее в следующий раз! 👀"
                            )
                            # ДОБАВЛЯЕМ СООБЩЕНИЕ ЕСЛИ ВРЕМЯ ВЫШЛО
                            if time_up:
                                message += "\n\n⏰ Шпион успел в последний момент!"
                        else:
                            message = (
                                f"🎉 **ПОБЕДА МИРНЫХ!**\n\n"
                                f"🎭 Шпион(ы) не угадал(и) слово!\n"
                                f"📍 Загаданное слово: **{actual_word}**\n"
                                f"🕵️‍♂️ Шпион(ы): {spy_names}\n"
                                f"💬 Ответ шпиона: **{guessed_word}**\n\n"
                                f"Поздравляем! 🎊"
                            )
                            # ДОБАВЛЯЕМ СООБЩЕНИЕ ЕСЛИ ВРЕМЯ ВЫШЛО
                            if time_up:
                                message += "\n\n✅ Шпион не успел отгадать!"
                    
                    # РАСШИРЕННОЕ МЕНЮ ДЛЯ ВЛАДЕЛЬЦА КОМНАТЫ
                    keyboard = []
                    if player.user_id == room.owner_id:
                        keyboard = [
                            [InlineKeyboardButton("🔄 Новая игра", callback_data=f"restart_{room.id}")],
                            [InlineKeyboardButton("⚙️ Настройки", callback_data=f"settings_{room.id}")],
                            [InlineKeyboardButton("📊 Статус комнаты", callback_data=f"status_{room.id}")]
                        ]
                    else:
                        # Для обычных игроков показываем только статус
                        keyboard = [
                            [InlineKeyboardButton("📊 Статус комнаты", callback_data=f"status_{room.id}")]
                        ]
                    
                    reply_markup = InlineKeyboardMarkup(keyboard)
                    
                    await context.bot.send_message(
                        chat_id=player.user.telegram_id,
                        text=message,
                        reply_markup=reply_markup
                    )
                    
                except Exception as e:
                    self.logger.error(f"Не удалось отправить результаты игроку {player.user.telegram_id}: {e}")
                    
        except Exception as e:
            self.logger.error(f"Ошибка рассылки результатов: {e}")
    
    def run(self):
        """Запуск бота"""
        try:
            if self.initialize():
                self.logger.info("🚀 Запускаем бота...")
                
                # Запускаем фоновую задачу для проверки времени
                self.application.job_queue.run_repeating(
                    self.check_expired_games,
                    interval=30,  # Проверяем каждые 30 секунд
                    first=10      # Первая проверка через 10 секунд после старта
                )
                
                self.application.run_polling()
            else:
                self.logger.error("❌ Не удалось инициализировать бота")
        except Exception as e:
            self.logger.error(f"❌ Критическая ошибка: {e}")

if __name__ == "__main__":
    bot = SpyBot()
    bot.run()