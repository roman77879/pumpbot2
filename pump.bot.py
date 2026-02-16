import asyncio
import json
import logging
import websockets
import aiohttp
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

# 🔑 Токен бота
TOKEN = "8208269176:AAEZagQe332mN8XlxTNRtcsmx_a0DX8M_hg"

# ID администратора
ADMIN_ID = 7293425606  # <- твой Telegram ID

# JSON-файл для настроек
SETTINGS_FILE = "user_settings.json"

# Настройки пользователей
user_settings = {}

# Список монет (глобально сохраняем)
ALL_PAIRS = []

# Логирование
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# Главное меню
main_menu = ReplyKeyboardMarkup(
[
["⚙️ Настройки", "💎 Подписка"],
["🔔 Уведомления"],
["Доступ"]],
resize_keyboard=True
)

# Меню настроек
settings_menu = ReplyKeyboardMarkup(
    [["Период лонг", "Период шорт"],
     ["Процент лонг", "Процент шорт"],
     ["🏠 Главное меню"]],
    resize_keyboard=True
)

# ---------------- JSON LOAD/SAVE ----------------
def load_settings():
    global user_settings
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            user_settings = json.load(f)
        logging.info("✅ Настройки пользователей загружены")
    except (FileNotFoundError, json.JSONDecodeError):
        user_settings = {}
        logging.info("ℹ️ Настройки не найдены, создаём пустые")


def save_settings():
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(user_settings, f, ensure_ascii=False, indent=2)


# ---------------- ОБРАБОТЧИКИ ----------------
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Игнорим чаты, не являющиеся приватными
    if update.effective_chat.type != "private":
        return

    user_id = str(update.effective_user.id)
    display_name = update.effective_user.first_name or "трейдер"

    if user_id not in user_settings:
        # создаём профиль с разумными значениями; coins может быть заполнен позже, когда ALL_PAIRS загружены
        user_settings[user_id] = {
            "threshold": 10.0,
            "coins": [],
            "enabled": True,
            "subscribed": False,
            "window": 60,
            "long_period": 60,
            "short_period": 60,
            "long_percent": 5.0,
            "short_percent": 5.0
        }
        save_settings()

    greeting_text = (
        f"🚨 Доступ закончился и я больше не могу присылать тебе сигналы о пампах.{display_name}!нам нужно это исправить! \n\n"
        f"📈 Каждый день рынок накачивает разные монеты, и человек просто не способен за всем уследить!\n"
        f"🤖 Я способен! Каждую секунду я сканирую более 500 торговых пар и вижу абсолютно всё. Со мной ты точно не пропустишь ни одно резкое движение! \n\n"
        f"✅ Продли доступ по кнопке ниже и разреши мне помочь тебе заработать, как я уже помогаю другим трейдерам."
    )

    await update.message.reply_text(greeting_text, reply_markup=main_menu)


# ---------------- Вспомогательная функция для страниц монет ----------------
async def send_coins_page(update: Update, context: ContextTypes.DEFAULT_TYPE):
    page = context.user_data.get("coins_page", 0)
    chunks = context.user_data.get("coins_chunks", [])
    if not chunks:
        await update.message.reply_text("⚠️ Нет доступных монет.", reply_markup=main_menu)
        return

    chunk = chunks[page]
    user_id = str(update.effective_user.id)
    s = user_settings.get(user_id, {})

    text_lines = []
    for coin in chunk:
        if coin in s.get("coins", []):
            text_lines.append(f"✅ {coin}")
        else:
            text_lines.append(f"❌ {coin}")

    navigation = []
    if page > 0:
        navigation.append("⬅️ Назад")
    if page < len(chunks) - 1:
        navigation.append("➡️ Далее")

    # Разбиваем кнопки по 5 в строке
    rows = [text_lines[i:i + 5] for i in range(0, len(text_lines), 5)]
    if navigation:
        rows.append(navigation)
    rows.append(["🏠 Главное меню"])

    reply_markup = ReplyKeyboardMarkup(rows, resize_keyboard=True)

    await update.message.reply_text(
        f"📌 Монеты {page + 1}/{len(chunks)}\nВыберите монету или вернитесь в меню:",
        reply_markup=reply_markup
    )


# ---------------- ОБРАБОТКА ТЕКСТА ----------------
async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        return

    user_id = str(update.effective_user.id)
    text = update.message.text.strip()

    # Создаём пользователя если нет
    if user_id not in user_settings:
        user_settings[user_id] = {
            "threshold": 10.0,
            "coins": [],
            "enabled": True,
            "subscribed": False,
            "window": 60,
            "long_period": 60,
            "short_period": 60,
            "long_percent": 5.0,
            "short_percent": 5.0
        }
        save_settings()

    s = user_settings[user_id]

    # ---------------- Настройки уведомлений ----------------
    if text == "🔔 Уведомления":
        s["enabled"] = not s.get("enabled", True)
        save_settings()
        await update.message.reply_text(f"🔔 Уведомления {'включены' if s['enabled'] else 'выключены'}", reply_markup=main_menu)
        return

    # ---------------- Выбор монет ----------------
    if text == "📌 Монеты":
        if not ALL_PAIRS:
            await update.message.reply_text("⚠️ Список монет ещё не загружен. Подождите пару секунд.", reply_markup=main_menu)
            return
        chunk_size = 50
        chunks = [ALL_PAIRS[i:i + chunk_size] for i in range(0, len(ALL_PAIRS), chunk_size)]
        context.user_data["coins_page"] = 0
        context.user_data["coins_chunks"] = chunks
        # Если пользователь ещё не имеет списка монет — по умолчанию даём все
        if not s.get("coins"):
            s["coins"] = ALL_PAIRS.copy()
            save_settings()
        await send_coins_page(update, context)
        return

    # Навигация по страницам
    if text.startswith("➡️") or text.startswith("⬅️"):
        if "coins_chunks" not in context.user_data:
            return
        if text.startswith("➡️"):
            context.user_data["coins_page"] = min(context.user_data["coins_page"] + 1, len(context.user_data["coins_chunks"]) - 1)
        else:
            context.user_data["coins_page"] = max(context.user_data["coins_page"] - 1, 0)
        await send_coins_page(update, context)
        return

    # Выбор/отмена монеты
    if text.startswith("✅ ") or text.startswith("❌ "):
        coin = text[2:].strip()
        if coin in s["coins"]:
            s["coins"].remove(coin)
        else:
            s["coins"].append(coin)
        save_settings()
        await send_coins_page(update, context)
        return

    # ---------------- Настройки меню ----------------
    if text == "⚙️ Настройки":
        await update.message.reply_text(
            f"⚙️ Текущие настройки:\n"
            f"Период лонг: {s.get('long_period', 60)} сек\n"
            f"Период шорт: {s.get('short_period', 60)} сек\n"
            f"Процент лонг: {s.get('long_percent', 5.0)}%\n"
            f"Процент шорт: {s.get('short_percent', 5.0)}%\n\n"
            f"Пример: Период лонг = 60, Процент лонг = 5% — сигнал, если за 60 сек рост >=5%",
            reply_markup=settings_menu
        )
        return

    # Обработка пунктов настроек
    if text == "Период лонг":
        context.user_data["awaiting"] = "long_period"
        await update.message.reply_text("Введите период (в секундах) для лонгов:", reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню"]], resize_keyboard=True))
        return

    if text == "Период шорт":
        context.user_data["awaiting"] = "short_period"
        await update.message.reply_text("Введите период (в секундах) для шортов:", reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню"]], resize_keyboard=True))
        return

    if text == "Процент лонг":
        context.user_data["awaiting"] = "long_percent"
        await update.message.reply_text("Введите процент для лонгов (например: 5):", reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню"]], resize_keyboard=True))
        return

    if text == "Процент шорт":
        context.user_data["awaiting"] = "short_percent"
        await update.message.reply_text("Введите процент для шортов (например: 7.5):", reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню"]], resize_keyboard=True))
        return

    # Обработка вводимых чисел для настроек
    if context.user_data.get("awaiting") == "long_period":
        try:
            val = int(text)
            s["long_period"] = val
            save_settings()
            await update.message.reply_text(f"✅ Период лонг установлен: {val} сек", reply_markup=settings_menu)
        except Exception:
            await update.message.reply_text("❌ Введите число", reply_markup=settings_menu)
        context.user_data["awaiting"] = None
        return

    if context.user_data.get("awaiting") == "short_period":
        try:
            val = int(text)
            s["short_period"] = val
            save_settings()
            await update.message.reply_text(f"✅ Период шорт установлен: {val} сек", reply_markup=settings_menu)
        except Exception:
            await update.message.reply_text("❌ Введите число", reply_markup=settings_menu)
        context.user_data["awaiting"] = None
        return

    if context.user_data.get("awaiting") == "long_percent":
        try:
            val = float(text.replace(",", "."))
            s["long_percent"] = val
            save_settings()
            await update.message.reply_text(f"✅ Процент лонг установлен: {val}%", reply_markup=settings_menu)
        except Exception:
            await update.message.reply_text("❌ Введите число", reply_markup=settings_menu)
        context.user_data["awaiting"] = None
        return

    if context.user_data.get("awaiting") == "short_percent":
        try:
            val = float(text.replace(",", "."))
            s["short_percent"] = val
            save_settings()
            await update.message.reply_text(f"✅ Процент шорт установлен: {val}%", reply_markup=settings_menu)
        except Exception:
            await update.message.reply_text("❌ Введите число", reply_markup=settings_menu)
        context.user_data["awaiting"] = None
        return

    # ---------------- Главное меню ----------------
    if text == "🏠 Главное меню":
        context.user_data.pop("coins_chunks", None)
        context.user_data.pop("coins_page", None)
        context.user_data["awaiting"] = None
        await update.message.reply_text("🏠 Главное меню", reply_markup=main_menu)
        return

    # ---------------- Оплата ----------------
    if text == "💳 Оплата":
        await update.message.reply_text("Для оплаты свяжитесь с администратором: @pump_dump_supportt", reply_markup=main_menu)
        return

    # ---------------- Доступ ----------------
    if text == "Доступ":
        if s.get("subscribed", False):
            await update.message.reply_text(
                "✅ У вас активна подписка!\n📊 Вы получаете уведомления о пампах и дампах в выбранных монетах.",
                reply_markup=main_menu
            )
        else:
            subscription_keyboard = ReplyKeyboardMarkup(
                [["💳 Оплата"], ["🏠 Главное меню"]],
                resize_keyboard=True
            )
            await update.message.reply_text(
                "🚫 Доступ к сигналам закрыт.\nПродлите подписку, чтобы снова получать сигналы 🚀📉",
                reply_markup=subscription_keyboard
            )
        return

    # ---------------- Подписка ----------------
    if text == "💎 Подписка":
        subscription_keyboard = ReplyKeyboardMarkup([["💳 Оплата"], ["🏠 Главное меню"]], resize_keyboard=True)
        await update.message.reply_text(
            f"💎 Подписка на сигналинг пампов:\n\n"
            f"🚀 1 месяц — 70$\n"
            f"🚀 6 месяцев — 140$\n"
            f"🚀 12 месяцев — 250$\n\n"
            f"⚡ Ежедневный мониторинг >500 торговых пар.\n"
            f"📈 Не пропускай резкие движения!",
            reply_markup=subscription_keyboard
        )
        return

    # ---------------- Мои настройки ----------------
    if text == "📊 Мои настройки":
        await update.message.reply_text(
            f"⚙️ Настройки:\n"
            f"• Порог: {s['threshold']}%\n"
            f"• Уведомления: {'вкл' if s['enabled'] else 'выкл'}\n"
            f"• Монеты: {', '.join(s.get('coins', []))}\n"
            f"• Подписка: {'✅ есть' if s.get('subscribed', False) else '❌ нет'}\n"
            f"• Окно расчета: {s.get('window', 60)} сек",
            reply_markup=main_menu
        )
        return

    # ---------------- Неизвестная команда ----------------
    await update.message.reply_text("Неизвестная команда. Используй меню.", reply_markup=main_menu)


# ---------------- Команда /activate ----------------
async def activate_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("❌ Только админ может активировать подписку.")
        return

    if len(context.args) == 0:
        await update.message.reply_text("❌ Укажи ID пользователя: /activate <user_id>")
        return

    user_id = str(context.args[0])
    if user_id not in user_settings:
        user_settings[user_id] = {"threshold": 10.0, "coins": ALL_PAIRS.copy(), "enabled": True, "subscribed": True, "window": 60, "long_period":60, "short_period":60, "long_percent":5.0, "short_percent":5.0}
    else:
        user_settings[user_id]["subscribed"] = True
    save_settings()
    await update.message.reply_text(f"✅ Пользователь {user_id} активирован.")


# ---------------- BINANCE ----------------
# ---------------- BINANCE ----------------
async def get_usdt_pairs():
    url = "https://api.binance.com/api/v3/exchangeInfo"
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as resp:
            data = await resp.json()
            symbols = [s["symbol"] for s in data["symbols"] if s["quoteAsset"] == "USDT" and s["status"] == "TRADING"]
            return symbols


async def monitor_binance(app: Application):
    global ALL_PAIRS
    ALL_PAIRS = await get_usdt_pairs()
    logging.info(f"Найдено {len(ALL_PAIRS)} USDT-пар")

    # История цен для каждой монеты у каждого пользователя
    price_history = {symbol: {} for symbol in ALL_PAIRS}

    async def connect_chunk(chunk):
        import websockets
        import asyncio

        streams = "/".join([f"{c.lower()}@trade" for c in chunk])
        url = f"wss://stream.binance.com:9443/stream?streams={streams}"

        while True:
            try:
                async with websockets.connect(url, ping_interval=15, ping_timeout=10) as ws:
                    logging.info(f"✅ Подключились к чанку {chunk[0]}-{chunk[-1]}")
                    async for msg in ws:
                        data = json.loads(msg)
                        payload = data.get("data", {})
                        symbol = payload.get("s")
                        price_str = payload.get("p")
                        if not symbol or not price_str:
                            continue
                        try:
                            price = float(price_str)
                        except ValueError:
                            continue

                        now = asyncio.get_event_loop().time()

                        # Обновляем цену для всех пользователей
                        for uid, s in user_settings.items():
                            if not s.get("enabled", True) or not s.get("subscribed", False):
                                continue

                            # Все монеты отслеживаются
                            if symbol not in price_history:
                                price_history[symbol] = {}
                            if uid not in price_history[symbol]:
                                price_history[symbol][uid] = []

                            long_period = s.get("long_period", 60)
                            short_period = s.get("short_period", 60)
                            long_percent = s.get("long_percent", 5.0)
                            short_percent = s.get("short_percent", 5.0)

                            # Добавляем цену
                            price_history[symbol][uid].append((now, price))

                            # Срезаем историю по максимальному периоду
                            max_window = max(long_period, short_period)
                            price_history[symbol][uid] = [
                                (t, p) for t, p in price_history[symbol][uid] if t >= now - max_window
                            ]

                            # Проверка лонг
                            hist_long = [(t, p) for t, p in price_history[symbol][uid] if t >= now - long_period]
                            if len(hist_long) >= 2:
                                old_price = hist_long[0][1]
                                change = (price - old_price) / old_price * 100
                                if change >= long_percent:
                                    try:
                                        await app.bot.send_message(
                                            chat_id=uid,
                                            text=(
                                                f"🚀🔥 <b>{symbol}</b>\n"
                                                f"РЫВОК ВВЕРХ!\n"
                                                f"💵 Цена: <b>{price:.4f} USDT</b>\n"
                                                f"📈 Изменение: <b>{change:.2f}%</b>"
                                            ),
                                            parse_mode="HTML"
                                        )
                                        # Очищаем историю после сигнала
                                        price_history[symbol][uid] = [(now, price)]
                                    except Exception as e:
                                        logging.warning(f"Не удалось отправить сообщение {uid}: {e}")

                            # Проверка шорт
                            hist_short = [(t, p) for t, p in price_history[symbol][uid] if t >= now - short_period]
                            if len(hist_short) >= 2:
                                old_price = hist_short[0][1]
                                change = (price - old_price) / old_price * 100
                                if change <= -short_percent:
                                    try:
                                        await app.bot.send_message(
                                            chat_id=uid,
                                            text=(
                                                f"📉💀 <b>{symbol}</b>\n"
                                                f"ПАДЕНИЕ!\n"
                                                f"💵 Цена: <b>{price:.4f} USDT</b>\n"
                                                f"📊 Изменение: <b>{change:.2f}%</b>"
                                            ),
                                            parse_mode="HTML"
                                        )
                                        price_history[symbol][uid] = [(now, price)]
                                    except Exception as e:
                                        logging.warning(f"Не удалось отправить сообщение {uid}: {e}")

            except websockets.exceptions.ConnectionClosedError as e:
                logging.warning(f"WebSocket закрыт: {e}. Переподключение через 5 сек...")
                await asyncio.sleep(5)
            except Exception as e:
                logging.error(f"WebSocket ошибка: {e}. Переподключение через 5 сек...")
                await asyncio.sleep(5)

    # Разбиваем пары на чанки по 100 для параллельного подключения
    chunk_size = 100
    chunks = [ALL_PAIRS[i:i + chunk_size] for i in range(0, len(ALL_PAIRS), chunk_size)]
    for chunk in chunks:
        asyncio.create_task(connect_chunk(chunk))


# ---------------- MAIN ----------------
load_settings()
app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start_cmd))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
app.add_handler(CommandHandler("activate", activate_cmd))

# Запускаем мониторинг (будет использовать ALL_PAIRS после загрузки)
# Создаём задачу в текущем цикле — при запуске run_polling цикл будет запущен и задача выполнится корректно
asyncio.get_event_loop().create_task(monitor_binance(app))

logging.info("Бот запущен")
app.run_polling()
