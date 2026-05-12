"""
Telegram-бот для поиска товаров на Prom.ua
Фреймворк:  aiogram 3.x
Транспорт:  Webhook (обязательно для Vercel/serverless)
Поиск:      requests + BeautifulSoup (парсинг Prom.ua)
"""

import logging
import os
import re

import requests
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web
from dotenv import load_dotenv

# ─── Переменные окружения ─────────────────────────────────────────────────────
load_dotenv()

BOT_TOKEN: str    = os.getenv("BOT_TOKEN", "")
WEBHOOK_HOST: str = os.getenv("WEBHOOK_HOST", "")   # https://your-app.vercel.app
WEBHOOK_PATH: str = "/webhook"
WEBHOOK_URL: str  = f"{WEBHOOK_HOST}{WEBHOOK_PATH}"

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN не найден! Проверьте переменные окружения.")

# ─── Логирование ──────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ─── FSM ──────────────────────────────────────────────────────────────────────
class SearchStates(StatesGroup):
    waiting_for_query = State()


# ─── Клавиатуры ───────────────────────────────────────────────────────────────

def kb_start() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Старт", callback_data="start_bot")]
    ])


def kb_main() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔍 Найти товар", callback_data="search"),
            InlineKeyboardButton(text="❌ Закончить",   callback_data="finish"),
        ]
    ])


def kb_after_results() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔍 Найти ещё", callback_data="search"),
            InlineKeyboardButton(text="❌ Закончить",  callback_data="finish"),
        ]
    ])


# ─── Парсинг Prom.ua ──────────────────────────────────────────────────────────

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "uk-UA,uk;q=0.9,ru;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def search_prom_ua(query: str, max_results: int = 5) -> list[dict]:
    """Парсит страницу поиска Prom.ua, возвращает список товаров."""
    from bs4 import BeautifulSoup

    url = f"https://prom.ua/search?search_term={requests.utils.quote(query)}"
    logger.info("Запрос поиска: %s", url)

    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
    except requests.exceptions.Timeout:
        raise ConnectionError("Сервер Prom.ua не отвечает. Попробуйте позже.")
    except requests.exceptions.RequestException as exc:
        raise ConnectionError(f"Ошибка сети: {exc}")

    soup = BeautifulSoup(resp.text, "lxml")
    products: list[dict] = []

    # ── Метод 1: карточки с data-qaid ────────────────────────────────────────
    cards = soup.find_all("div", attrs={"data-qaid": "product_block"})
    logger.info("Карточек (метод 1): %d", len(cards))

    for card in cards[:max_results]:
        try:
            name_tag = (
                card.find("span", attrs={"data-qaid": "product_name"})
                or card.find("a",  attrs={"data-qaid": "product_name"})
            )
            name = name_tag.get_text(strip=True) if name_tag else "Без названия"

            link_tag = (
                card.find("a", attrs={"data-qaid": "product_name"})
                or card.find("a", href=True)
            )
            raw_href = link_tag["href"] if link_tag and link_tag.get("href") else ""
            product_url = raw_href if raw_href.startswith("http") else f"https://prom.ua{raw_href}"

            price_tag = card.find("span", attrs={"data-qaid": "product_price"})
            price = price_tag.get_text(strip=True) if price_tag else "Цена не указана"
            price = re.sub(r"\s+", " ", price).strip()

            shop_tag = (
                card.find("span", attrs={"data-qaid": "company_name"})
                or card.find("a",  attrs={"data-qaid": "company_name"})
            )
            shop = shop_tag.get_text(strip=True) if shop_tag else "Магазин не указан"

            desc_tag = card.find("p", attrs={"data-qaid": "product_description"})
            description = desc_tag.get_text(strip=True) if desc_tag else ""
            if description and len(description) > 120:
                description = description[:117] + "..."

            products.append(dict(
                name=name, price=price, url=product_url,
                shop=shop, description=description,
            ))
        except Exception as exc:
            logger.warning("Ошибка парсинга карточки: %s", exc)

    # ── Метод 2: резервный (article-теги) ────────────────────────────────────
    if not products:
        for article in soup.find_all("article")[:max_results]:
            try:
                a_tag = article.find("a", href=True)
                name = a_tag.get_text(strip=True) if a_tag else "Без названия"
                raw_href = a_tag["href"] if a_tag else ""
                product_url = raw_href if raw_href.startswith("http") else f"https://prom.ua{raw_href}"
                price_node = article.find(string=re.compile(r"\d[\d\s]*(?:грн|₴)"))
                price = price_node.strip() if price_node else "Цена не указана"
                products.append(dict(name=name, price=price, url=product_url,
                                     shop="Prom.ua", description=""))
            except Exception as exc:
                logger.warning("Резервный парсинг: %s", exc)

    logger.info("Итого товаров: %d", len(products))
    return products


def format_product(index: int, p: dict) -> str:
    lines = [
        f"<b>{index}. {p['name']}</b>",
        f"💰 <b>Цена:</b> {p['price']}",
        f"🏪 <b>Магазин:</b> {p['shop']}",
    ]
    if p.get("description"):
        lines.append(f"📄 {p['description']}")
    lines.append(f'🔗 <a href="{p["url"]}">Посмотреть товар</a>')
    return "\n".join(lines)


def get_username(user) -> str:
    return f"@{user.username}" if user.username else (user.full_name or "пользователь")


# ─── Обработчики ──────────────────────────────────────────────────────────────

async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "👋 Привет! Нажмите кнопку <b>Старт</b>, чтобы начать.",
        reply_markup=kb_start(),
    )


async def cb_start_bot(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    username = get_username(callback.from_user)
    await callback.message.edit_text(
        f"Здравствуйте, {username} 👋\n\n"
        "Я бот-помощник для поиска любых товаров на <b>Prom.ua</b>.\n\n"
        "<b>Что я умею:</b>\n"
        "• искать товары по вашему запросу\n"
        "• находить лучшие предложения\n"
        "• помогать быстро находить нужные товары\n"
        "• завершать сессию по вашему запросу",
        reply_markup=kb_main(),
    )
    await callback.answer()


async def cb_search(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SearchStates.waiting_for_query)
    await callback.message.answer(
        "🔍 Введите название товара, который хотите найти на <b>Prom.ua</b>:"
    )
    await callback.answer()


async def cb_finish(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    username = get_username(callback.from_user)
    await callback.message.edit_text(
        f"До свидания, {username} 👋\n\n"
        "Спасибо за использование бота. Возвращайтесь снова! 😊"
    )
    await callback.answer()


async def handle_search_query(message: Message, state: FSMContext) -> None:
    query = (message.text or "").strip()

    if not query:
        await message.answer("⚠️ Запрос не может быть пустым. Введите название товара:")
        return
    if len(query) < 2:
        await message.answer("⚠️ Слишком короткий запрос. Введите хотя бы 2 символа:")
        return

    searching_msg = await message.answer(f"🔎 Ищу <b>{query}</b> на Prom.ua...")

    try:
        products = search_prom_ua(query, max_results=5)
    except ConnectionError as exc:
        await searching_msg.delete()
        await message.answer(
            f"❌ <b>Ошибка подключения:</b> {exc}\n\nПопробуйте позже.",
            reply_markup=kb_after_results(),
        )
        await state.clear()
        return
    except Exception as exc:
        logger.exception("Неожиданная ошибка: %s", exc)
        await searching_msg.delete()
        await message.answer(
            "❌ Непредвиденная ошибка. Попробуйте позже.",
            reply_markup=kb_after_results(),
        )
        await state.clear()
        return

    await searching_msg.delete()

    if not products:
        await message.answer(
            "😔 К сожалению, товар не найден. Попробуйте другой запрос.",
            reply_markup=kb_after_results(),
        )
        await state.clear()
        return

    await message.answer(
        f"✅ По запросу <b>«{query}»</b> найдено {len(products)} товаров:\n"
    )
    for i, product in enumerate(products, start=1):
        await message.answer(format_product(i, product), disable_web_page_preview=True)

    await message.answer("Хотите найти ещё?", reply_markup=kb_after_results())
    await state.clear()


async def handle_unexpected_text(message: Message, state: FSMContext) -> None:
    await message.answer("ℹ️ Используйте команду /start для начала работы.")


# ─── Dispatcher ───────────────────────────────────────────────────────────────

def build_dispatcher() -> Dispatcher:
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.message.register(cmd_start, CommandStart())
    dispatcher.callback_query.register(cb_start_bot, F.data == "start_bot")
    dispatcher.callback_query.register(cb_search,    F.data == "search")
    dispatcher.callback_query.register(cb_finish,    F.data == "finish")
    dispatcher.message.register(handle_search_query, SearchStates.waiting_for_query, F.text)
    dispatcher.message.register(handle_unexpected_text, F.text)
    return dispatcher


# ─── Глобальные объекты (создаются один раз при импорте модуля) ───────────────
bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
dp = build_dispatcher()


# ─── Lifecycle hooks ──────────────────────────────────────────────────────────

async def on_startup(web_app: web.Application) -> None:
    if WEBHOOK_HOST:
        await bot.set_webhook(WEBHOOK_URL)
        logger.info("Webhook установлен: %s", WEBHOOK_URL)
    else:
        logger.warning("WEBHOOK_HOST не задан — webhook не установлен.")


async def on_shutdown(web_app: web.Application) -> None:
    await bot.delete_webhook()
    await bot.session.close()
    logger.info("Бот остановлен.")


# ─── Фабрика aiohttp-приложения ───────────────────────────────────────────────

def create_app() -> web.Application:
    """
    Создаёт и настраивает aiohttp-приложение.
    Vercel ищет переменную `app` на верхнем уровне модуля.
    """
    web_app = web.Application()
    web_app.on_startup.append(on_startup)
    web_app.on_shutdown.append(on_shutdown)

    # Health-check endpoint
    async def health(request: web.Request) -> web.Response:
        return web.json_response({"status": "ok"})

    web_app.router.add_get("/", health)
    web_app.router.add_get("/health", health)

    # Telegram webhook endpoint
    SimpleRequestHandler(dispatcher=dp, bot=bot).register(web_app, path=WEBHOOK_PATH)
    setup_application(web_app, dp, bot=bot)
    return web_app


# ── Переменная `app` — точка входа для Vercel ─────────────────────────────────
app = create_app()


# ── Локальный запуск: python main.py ──────────────────────────────────────────
if __name__ == "__main__":
    web.run_app(app, host="0.0.0.0", port=int(os.getenv("PORT", 8000)))
