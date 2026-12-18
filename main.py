import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

# ============================================================
# LP PRICE BOT — Telegram inline interface
# ============================================================

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("lp_price_bot")

TOKEN = os.getenv("BOT_TOKEN")

# ===== НАСТРОЙКИ ЦЕН — значения сохранены без изменений =====
LP_BASE_PRICE = 150
LP_OPTIONS = {
    "double": ("Жетоны двойного рейтинга", 50),
    "duo": ("Игра пати (дуо)", 50),
    "norole": ("Нет жетонов ролевого поиска", 60),
    "hero": ("Определённые персонажи и позиция", 20),
    "smurf": ("Смурфпулл", 70),
}
LP_TROPHY_LIMIT, LP_TROPHY_PERCENT = 40, 13
LP_BEHAVIOR_RULES = [(6000, 20), (8000, 10)]

MMR_BASE_PRICE = 85
MMR_OPTIONS = {
    "smurf_pull": ("Смурф-пулл аккаунт", 85),
    "behavior_8000": ("Порядочность/вежливость ниже 8000", 50),
    "behavior_6000": ("Порядочность/вежливость ниже 6000", 70),
    "your_hero": ("Игра на вашем герое", 70),
    "double_token": ("Игра с дабл жетоном", 60),
}
MMR_BEHAVIOR_RULES = [(6000, 70), (8000, 50)]
# ============================================================

SECTIONS = {
    "lp": {
        "title": "ОТМЫВ LOW PRIORITY",
        "short": "Low Priority",
        "emoji": "🧮",
        "base": LP_BASE_PRICE,
        "options": LP_OPTIONS,
        "behavior_rules": LP_BEHAVIOR_RULES,
        "trophy": (LP_TROPHY_LIMIT, LP_TROPHY_PERCENT),
        "unit": "игр",
    },
    "mmr": {
        "title": "БУСТ MMR",
        "short": "MMR Boost",
        "emoji": "🎮",
        "base": MMR_BASE_PRICE,
        "options": MMR_OPTIONS,
        "behavior_rules": MMR_BEHAVIOR_RULES,
        "trophy": None,
        "unit": "игр",
    },
}


class Calc(StatesGroup):
    games = State()
    behavior = State()
    trophy = State()
    options = State()


def round_money(value: float) -> int:
    """Округление half-up до 10 ₽ — исходная логика."""
    return int(value / 10 + 0.5) * 10


def behavior_percent(score: int, rules: list) -> int:
    for limit, percent in rules:
        if score < limit:
            return percent
    return 0


def calculate(data: dict, section: str) -> dict:
    """Расчёт оставлен по исходному алгоритму."""
    cfg = SECTIONS[section]
    lines = []
    total_pct = 0

    bp = behavior_percent(data["behavior"], cfg["behavior_rules"])
    if bp:
        lines.append((f"Порядочность {data['behavior']}", bp))
        total_pct += bp

    if cfg["trophy"] and data.get("trophy") is not None:
        limit, pct = cfg["trophy"]
        if data["trophy"] < limit:
            lines.append((f"Трофей {data['trophy']} ур. (меньше {limit})", pct))
            total_pct += pct

    selected = set(data.get("selected", []))
    for key, (name, pct) in cfg["options"].items():
        if key in selected:
            lines.append((name, pct))
            total_pct += pct

    per_game_raw = cfg["base"] * (100 + total_pct) / 100
    per_game = round_money(per_game_raw)

    return {
        "lines": lines,
        "pct": total_pct,
        "per_game": per_game,
        "total": per_game * data["games"],
        "base": cfg["base"],
    }


# -------------------- ТЕКСТЫ --------------------

def home_text() -> str:
    return (
        "💠 <b>LP PRICE</b>\n"
        "<i>Калькулятор стоимости игровых услуг</i>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Выберите нужный калькулятор:\n\n"
        "🧮 <b>Low Priority</b> — расчёт отмыва LP\n"
        "🎮 <b>MMR Boost</b> — расчёт буста рейтинга\n\n"
        "<i>Быстро • Прозрачно • Без скрытых условий</i>"
    )


def section_text(section: str) -> str:
    cfg = SECTIONS[section]
    return (
        f"{cfg['emoji']} <b>{cfg['title']}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 Стоимость одной игры: <b>{cfg['base']} ₽</b>\n\n"
        "🎯 Выберите количество игр:"
    )


def behavior_prompt(section: str) -> str:
    return (
        f"{SECTIONS[section]['emoji']} <b>{SECTIONS[section]['title']}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "👤 <b>Введите порядочность</b>\n\n"
        "Укажите значение от <b>1 до 10000</b>."
    )


def trophy_prompt(section: str) -> str:
    return (
        f"{SECTIONS[section]['emoji']} <b>{SECTIONS[section]['title']}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🏆 <b>Уровень трофея</b>\n\n"
        "Введите уровень трофея аккаунта."
    )


def options_text(section: str, data: dict) -> str:
    cfg = SECTIONS[section]
    games = data.get("games", 1)
    behavior = data.get("behavior", "—")
    trophy = data.get("trophy")
    trophy_line = f"🏆 Трофей: <b>{trophy}</b>\n" if cfg["trophy"] else ""
    return (
        f"{cfg['emoji']} <b>{cfg['title']}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 Количество игр: <b>{games}</b>\n"
        f"👤 Порядочность: <b>{behavior}</b>\n"
        f"{trophy_line}\n"
        "✨ <b>Дополнительные условия</b>\n"
        "<i>Отметьте все подходящие пункты, затем нажмите «Рассчитать».</i>"
    )


def result_text(section: str, data: dict, result: dict) -> str:
    cfg = SECTIONS[section]
    detail_lines = "\n".join(
        f"▫️ {name} <b>+{percent}%</b>"
        for name, percent in result["lines"]
    ) or "▫️ <i>Без дополнительных надбавок</i>"

    return (
        "💎 <b>ВАШ РАСЧЁТ ГОТОВ</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"{cfg['emoji']} <b>{cfg['title']}</b>\n\n"
        "📋 <b>Детализация заказа</b>\n"
        f"▫️ Базовая цена: <b>{result['base']} ₽</b>\n"
        f"▫️ Количество игр: <b>{data['games']}</b>\n"
        f"▫️ Порядочность: <b>{data['behavior']}</b>\n"
        + (f"▫️ Трофей: <b>{data['trophy']}</b>\n" if cfg["trophy"] else "")
        + "\n📈 <b>Надбавки</b>\n"
        + detail_lines
        + "\n\n━━━━━━━━━━━━━━━━━━━━\n"
        f"📊 Общая надбавка: <b>+{result['pct']}%</b>\n"
        f"🏷 Цена за игру: <b>{result['per_game']} ₽</b>\n\n"
        f"💰 <b>ИТОГО К ОПЛАТЕ: {result['total']} ₽</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "<i>Спасибо за обращение!</i>"
    )


# -------------------- КЛАВИАТУРЫ --------------------

def button(text: str, callback: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=callback)


def home_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [button("🧮  Отмыв Low Priority", "section:lp")],
        [button("🎮  Буст MMR", "section:mmr")],
    ])


def games_kb() -> InlineKeyboardMarkup:
    values = [1, 2, 3, 5, 10, 15, 20, 30, 50]
    rows = []
    for i in range(0, len(values), 3):
        rows.append([
            button(f"{v} игр", f"games:{v}") for v in values[i:i + 3]
        ])
    rows.append([button("✍️ Ввести другое число", "games:custom")])
    rows.append([button("⬅️ Главное меню", "menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def behavior_back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [button("⬅️ Назад к выбору игр", "back:games")],
        [button("🏠 Главное меню", "menu")],
    ])


def trophy_back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [button("⬅️ Назад", "back:behavior")],
        [button("🏠 Главное меню", "menu")],
    ])


def options_kb(section: str, selected: list) -> InlineKeyboardMarkup:
    cfg = SECTIONS[section]
    rows = []
    for key, (name, pct) in cfg["options"].items():
        mark = "✅" if key in selected else "◻️"
        rows.append([button(f"{mark} {name}  ·  +{pct}%", f"option:{key}")])

    rows.append([button("💰  Рассчитать стоимость", "calculate")])
    rows.append([
        button("⬅️ Назад", "back:previous"),
        button("🏠 Меню", "menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def result_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [button("🔄 Новый расчёт", "menu")],
    ])


# -------------------- СОСТОЯНИЕ И ХЕНДЛЕРЫ --------------------

dp = Dispatcher(storage=MemoryStorage())


async def show_home(target, state: FSMContext):
    await state.clear()
    text = home_text()
    if isinstance(target, CallbackQuery):
        if target.message:
            await target.message.edit_text(text, reply_markup=home_kb())
    else:
        await target.answer(text, reply_markup=home_kb())


@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await show_home(message, state)


@dp.message(Command("calc"))
async def calc_command(message: Message, state: FSMContext):
    await show_home(message, state)


@dp.callback_query(F.data == "menu")
async def menu_callback(call: CallbackQuery, state: FSMContext):
    await state.clear()
    if call.message:
        await call.message.edit_text(home_text(), reply_markup=home_kb())
    await call.answer()


@dp.callback_query(F.data.startswith("section:"))
async def choose_section(call: CallbackQuery, state: FSMContext):
    section = call.data.split(":", 1)[1]
    if section not in SECTIONS:
        await call.answer("Раздел не найден", show_alert=True)
        return

    await state.clear()
    await state.update_data(section=section)
    await state.set_state(Calc.games)

    if call.message:
        await call.message.edit_text(
            section_text(section),
            reply_markup=games_kb(),
        )
    await call.answer()


async def parse_int_message(message: Message, minimum: int, maximum: int):
    try:
        value = int((message.text or "").strip())
    except (TypeError, ValueError):
        await message.answer("⚠️ Пожалуйста, отправьте целое число.")
        return None

    if not minimum <= value <= maximum:
        await message.answer(
            f"⚠️ Допустимое значение: от <b>{minimum}</b> до <b>{maximum}</b>."
        )
        return None
    return value


async def ask_behavior(message: Message, state: FSMContext):
    data = await state.get_data()
    await state.set_state(Calc.behavior)
    await message.answer(
        behavior_prompt(data["section"]),
        reply_markup=behavior_back_kb(),
    )


async def ask_next_after_behavior(message: Message, state: FSMContext):
    data = await state.get_data()
    section = data["section"]
    cfg = SECTIONS[section]

    if cfg["trophy"]:
        await state.set_state(Calc.trophy)
        await message.answer(
            trophy_prompt(section),
            reply_markup=trophy_back_kb(),
        )
    else:
        await state.update_data(trophy=None, selected=[])
        await state.set_state(Calc.options)
        latest = await state.get_data()
        await message.answer(
            options_text(section, latest),
            reply_markup=options_kb(section, []),
        )


@dp.callback_query(Calc.games, F.data.startswith("games:"))
async def choose_games(call: CallbackQuery, state: FSMContext):
    raw = call.data.split(":", 1)[1]

    if raw == "custom":
        await call.answer()
        if call.message:
            await call.message.edit_text(
                "🎯 <b>Количество игр</b>\n\n"
                "Введите число от <b>1 до 50</b> сообщением.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [button("⬅️ Назад", "back:games")],
                    [button("🏠 Главное меню", "menu")],
                ]),
            )
        return

    games = int(raw)
    await state.update_data(games=games)
    await call.answer(f"Выбрано: {games} игр")

    data = await state.get_data()
    await state.set_state(Calc.behavior)
    if call.message:
        await call.message.edit_text(
            behavior_prompt(data["section"]),
            reply_markup=behavior_back_kb(),
        )


@dp.message(Calc.games)
async def custom_games(message: Message, state: FSMContext):
    value = await parse_int_message(message, 1, 50)
    if value is None:
        return
    await state.update_data(games=value)
    await ask_behavior(message, state)


@dp.message(Calc.behavior)
async def get_behavior(message: Message, state: FSMContext):
    value = await parse_int_message(message, 1, 10000)
    if value is None:
        return
    await state.update_data(behavior=value)
    await ask_next_after_behavior(message, state)


@dp.message(Calc.trophy)
async def get_trophy(message: Message, state: FSMContext):
    value = await parse_int_message(message, 0, 1000)
    if value is None:
        return
    data = await state.get_data()
    await state.update_data(trophy=value, selected=[])
    await state.set_state(Calc.options)
    latest = await state.get_data()
    await message.answer(
        options_text(data["section"], latest),
        reply_markup=options_kb(data["section"], []),
    )


@dp.callback_query(F.data == "back:games")
async def back_games(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data.get("section"):
        await call.answer("Начните новый расчёт", show_alert=True)
        return
    await state.set_state(Calc.games)
    if call.message:
        await call.message.edit_text(
            section_text(data["section"]),
            reply_markup=games_kb(),
        )
    await call.answer()


@dp.callback_query(F.data == "back:behavior")
async def back_behavior(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data.get("section"):
        await call.answer("Начните новый расчёт", show_alert=True)
        return
    await state.set_state(Calc.behavior)
    if call.message:
        await call.message.edit_text(
            behavior_prompt(data["section"]),
            reply_markup=behavior_back_kb(),
        )
    await call.answer()


@dp.callback_query(F.data == "back:previous")
async def back_previous(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    section = data.get("section")
    if not section:
        await call.answer("Расчёт завершён", show_alert=True)
        return

    cfg = SECTIONS[section]
    if cfg["trophy"]:
        await state.set_state(Calc.trophy)
        text = trophy_prompt(section)
        markup = trophy_back_kb()
    else:
        await state.set_state(Calc.behavior)
        text = behavior_prompt(section)
        markup = behavior_back_kb()

    if call.message:
        await call.message.edit_text(text, reply_markup=markup)
    await call.answer()


@dp.callback_query(Calc.options, F.data.startswith("option:"))
async def toggle_option(call: CallbackQuery, state: FSMContext):
    key = call.data.split(":", 1)[1]
    data = await state.get_data()
    section = data.get("section")

    if not section or key not in SECTIONS[section]["options"]:
        await call.answer("Эта опция недоступна", show_alert=True)
        return

    selected = list(data.get("selected", []))
    if key in selected:
        selected.remove(key)
    else:
        selected.append(key)

    await state.update_data(selected=selected)
    latest = await state.get_data()

    if call.message:
        try:
            await call.message.edit_text(
                options_text(section, latest),
                reply_markup=options_kb(section, selected),
            )
        except Exception as exc:
            # Если Telegram считает разметку неизменной, просто обновим callback.
            log.debug("Не удалось обновить экран опций: %s", exc)

    await call.answer("Условие добавлено" if key in selected else "Условие убрано")


@dp.callback_query(Calc.options, F.data == "calculate")
async def finish_calculation(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    section = data.get("section")

    if not section or "games" not in data or "behavior" not in data:
        await call.answer("Не хватает данных. Начните заново.", show_alert=True)
        return

    result = calculate(data, section)
    await state.clear()

    if call.message:
        await call.message.edit_text(
            result_text(section, data, result),
            reply_markup=result_kb(),
        )
    await call.answer("Расчёт готов!")


@dp.callback_query(F.data.startswith("option:") | (F.data == "calculate"))
async def stale_options_callback(call: CallbackQuery):
    await call.answer("Этот расчёт уже завершён. Нажмите «Новый расчёт».", show_alert=True)


@dp.message(Calc.options)
async def options_text(message: Message):
    await message.answer("✨ Выберите условия кнопками под сообщением.")


@dp.message()
async def fallback(message: Message):
    await message.answer(
        "👋 Чтобы открыть калькулятор, нажмите /start.",
        reply_markup=home_kb(),
    )


async def main():
    if not TOKEN:
        raise SystemExit("BOT_TOKEN не задан в переменных окружения Railway.")

    bot = Bot(
        token=TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    try:
        log.info("LP PRICE BOT запущен")
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
