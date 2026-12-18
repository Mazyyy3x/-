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

MMR_BASE_PRICE = 100
MMR_PRICE_TIERS = {
    "0_2000": ("0–2000 MMR", 100),
    "2000_3000": ("2000–3000 MMR", 180),
}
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
    mmr_tier = State()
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
        lines.append((f"Порядочность {data.get('behavior_label', data['behavior'])}", bp))
        total_pct += bp

    if cfg["trophy"] and data.get("trophy") is not None:
        limit, pct = cfg["trophy"]
        if data["trophy"] < limit:
            lines.append((f"Трофей: {data.get('trophy_label', data['trophy'])}", pct))
            total_pct += pct

    selected = set(data.get("selected", []))
    for key, (name, pct) in cfg["options"].items():
        if key in selected:
            lines.append((name, pct))
            total_pct += pct

    base_price = data.get("base_price", cfg["base"])
    per_game_raw = base_price * (100 + total_pct) / 100
    per_game = round_money(per_game_raw)

    return {
        "lines": lines,
        "pct": total_pct,
        "per_game": per_game,
        "total": per_game * data["games"],
        "base": base_price,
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


def section_text(section: str, base_price: int | None = None) -> str:
    cfg = SECTIONS[section]
    price = cfg["base"] if base_price is None else base_price
    return (
        f"{cfg['emoji']} <b>{cfg['title']}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 Стоимость одной игры: <b>{price} ₽</b>\n\n"
        "🎯 Выберите количество игр:"
    )


def mmr_tier_prompt() -> str:
    return (
        "🎮 <b>БУСТ MMR</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🏅 <b>Выберите диапазон рейтинга</b>\n\n"
        "От выбранного диапазона зависит базовая цена одной игры."
    )


def behavior_prompt(section: str) -> str:
    cfg = SECTIONS[section]
    return (
        f"{cfg['emoji']} <b>{cfg['title']}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "👤 <b>Порядочность аккаунта</b>\n\n"
        "Выберите диапазон кнопкой ниже."
    )


def trophy_prompt(section: str) -> str:
    cfg = SECTIONS[section]
    return (
        f"{cfg['emoji']} <b>{cfg['title']}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🏆 <b>Уровень трофея</b>\n\n"
        "Выберите подходящий диапазон."
    )


def option_page_text(section: str, option_index: int) -> str:
    cfg = SECTIONS[section]
    options = list(cfg["options"].items())
    key, (name, pct) = options[option_index]
    return (
        f"{cfg['emoji']} <b>{cfg['title']}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"✨ <b>Дополнительное условие {option_index + 1}/{len(options)}</b>\n\n"
        f"Учитывать условие: <b>{name}</b>?\n"
        f"Надбавка к стоимости: <b>+{pct}%</b>"
    )


def option_page_kb(option_index: int, total: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [button("✅ Да", f"option_answer:yes:{option_index}"),
         button("❌ Нет", f"option_answer:no:{option_index}")],
        [button("🏠 Меню", "menu")],
    ])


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
        + (f"▫️ Диапазон MMR: <b>{data.get('mmr_tier_label')}</b>\n" if section == "mmr" else "")
        + f"▫️ Количество игр: <b>{data['games']}</b>\n"
        + f"▫️ Порядочность: <b>{data.get('behavior_label', data['behavior'])}</b>\n"
        + (f"▫️ Трофей: <b>{data.get('trophy_label', data['trophy'])}</b>\n" if cfg["trophy"] else "")
        + "\n📈 <b>Надбавки</b>\n"
        + detail_lines
        + "\n\n━━━━━━━━━━━━━━━━━━━━\n"
        + f"📊 Общая надбавка: <b>+{result['pct']}%</b>\n"
        + f"🏷 Цена за игру: <b>{result['per_game']} ₽</b>\n\n"
        + f"💰 <b>ИТОГО К ОПЛАТЕ: {result['total']} ₽</b>\n"
        + "━━━━━━━━━━━━━━━━━━━━\n"
        + "<i>Спасибо за обращение!</i>"
    )


# -------------------- КЛАВИАТУРЫ --------------------

def button(text: str, callback: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=callback)


def home_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [button("🧮  Отмыв Low Priority", "section:lp")],
        [button("🎮  Буст MMR", "section:mmr")],
    ])


def mmr_tier_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [button("0–2000 MMR · 100 ₽/игра", "mmr_tier:0_2000")],
        [button("2000–3000 MMR · 180 ₽/игра", "mmr_tier:2000_3000")],
        [button("🏠 Главное меню", "menu")],
    ])


def games_kb() -> InlineKeyboardMarkup:
    values = [1, 2, 3, 5, 10, 15, 20, 30, 50]
    rows = []
    for i in range(0, len(values), 3):
        rows.append([
            button(f"{v} игр", f"games:{v}") for v in values[i:i + 3]
        ])
    rows.append([button("⬅️ Главное меню", "menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def behavior_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [button("🔴 1–5 999", "behavior:low")],
        [button("🟡 6 000–7 999", "behavior:mid")],
        [button("🟢 8 000–10 000", "behavior:high")],
        [button("⬅️ Назад", "back:games"), button("🏠 Меню", "menu")],
    ])


def trophy_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [button("🔴 Ниже 40", "trophy:low")],
        [button("🟢 40 и выше", "trophy:high")],
        [button("⬅️ Назад", "back:behavior"), button("🏠 Меню", "menu")],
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

    if section == "mmr":
        await state.set_state(Calc.mmr_tier)
        if call.message:
            await call.message.answer(
                mmr_tier_prompt(),
                reply_markup=mmr_tier_kb(),
            )
    else:
        await state.set_state(Calc.games)
        if call.message:
            await call.message.answer(
                section_text(section),
                reply_markup=games_kb(),
            )
    await call.answer()


async def show_behavior(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await state.set_state(Calc.behavior)
    if call.message:
        await call.message.answer(
            behavior_prompt(data["section"]),
            reply_markup=behavior_kb(),
        )


async def show_options(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    section = data["section"]
    await state.update_data(selected=[], option_index=0)
    await state.set_state(Calc.options)
    if call.message:
        options = list(SECTIONS[section]["options"].items())
        await call.message.answer(
            option_page_text(section, 0),
            reply_markup=option_page_kb(0, len(options)),
        )


@dp.callback_query(Calc.mmr_tier, F.data.startswith("mmr_tier:"))
async def choose_mmr_tier(call: CallbackQuery, state: FSMContext):
    tier_key = call.data.split(":", 1)[1]
    tier = MMR_PRICE_TIERS.get(tier_key)
    if not tier:
        await call.answer("Выберите диапазон кнопкой.", show_alert=True)
        return

    tier_label, base_price = tier
    await state.update_data(
        mmr_tier=tier_key,
        mmr_tier_label=tier_label,
        base_price=base_price,
    )
    await state.set_state(Calc.games)
    if call.message:
        await call.message.answer(
            section_text("mmr", base_price),
            reply_markup=games_kb(),
        )
    await call.answer(f"Выбран тариф: {base_price} ₽ за игру")


@dp.callback_query(Calc.games, F.data.startswith("games:"))
async def choose_games(call: CallbackQuery, state: FSMContext):
    raw = call.data.split(":", 1)[1]
    try:
        games = int(raw)
    except ValueError:
        await call.answer("Выберите количество игр кнопкой.", show_alert=True)
        return
    if not 1 <= games <= 50:
        await call.answer("Недопустимое количество игр.", show_alert=True)
        return

    await state.update_data(games=games)
    await call.answer(f"Выбрано: {games} игр")
    await show_behavior(call, state)


@dp.callback_query(Calc.behavior, F.data.startswith("behavior:"))
async def choose_behavior(call: CallbackQuery, state: FSMContext):
    choice = call.data.split(":", 1)[1]
    values = {
        "low": (5999, "1–5 999"),
        "mid": (6000, "6 000–7 999"),
        "high": (8000, "8 000–10 000"),
    }
    if choice not in values:
        await call.answer("Выберите диапазон кнопкой.", show_alert=True)
        return
    value, label = values[choice]
    await state.update_data(behavior=value, behavior_label=label)
    data = await state.get_data()
    if SECTIONS[data["section"]]["trophy"]:
        await state.set_state(Calc.trophy)
        if call.message:
            await call.message.answer(
                trophy_prompt(data["section"]),
                reply_markup=trophy_kb(),
            )
    else:
        await show_options(call, state)
    await call.answer()


@dp.callback_query(Calc.trophy, F.data.startswith("trophy:"))
async def choose_trophy(call: CallbackQuery, state: FSMContext):
    choice = call.data.split(":", 1)[1]
    values = {"low": (0, "Ниже 40"), "high": (40, "40 и выше")}
    if choice not in values:
        await call.answer("Выберите диапазон кнопкой.", show_alert=True)
        return
    value, label = values[choice]
    await state.update_data(trophy=value, trophy_label=label)
    await show_options(call, state)
    await call.answer()


@dp.callback_query(F.data == "back:games")
async def back_games(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data.get("section"):
        await call.answer("Начните новый расчёт", show_alert=True)
        return
    await state.set_state(Calc.games)
    if call.message:
        await call.message.answer(
            section_text(data["section"], data.get("base_price")),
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
        await call.message.answer(
            behavior_prompt(data["section"]),
            reply_markup=behavior_kb(),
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
        markup = trophy_kb()
    else:
        await state.set_state(Calc.behavior)
        text = behavior_prompt(section)
        markup = behavior_kb()

    if call.message:
        await call.message.answer(text, reply_markup=markup)
    await call.answer()


@dp.callback_query(Calc.options, F.data.startswith("option_answer:"))
async def answer_option(call: CallbackQuery, state: FSMContext):
    try:
        _, answer, raw_index = call.data.split(":", 2)
        index = int(raw_index)
    except (ValueError, TypeError):
        await call.answer("Некорректный выбор", show_alert=True)
        return

    data = await state.get_data()
    section = data.get("section")
    if not section:
        await call.answer("Расчёт уже завершён. Начните заново.", show_alert=True)
        return

    options = list(SECTIONS[section]["options"].items())
    if answer not in {"yes", "no"} or index != data.get("option_index") or index >= len(options):
        await call.answer("Эта страница уже пройдена", show_alert=True)
        return

    selected = list(data.get("selected", []))
    key, _ = options[index]
    if answer == "yes" and key not in selected:
        selected.append(key)
    elif answer == "no" and key in selected:
        selected.remove(key)

    next_index = index + 1
    await state.update_data(selected=selected, option_index=next_index)
    await call.answer("Выбрано" if answer == "yes" else "Пропущено")

    if call.message:
        if next_index < len(options):
            await call.message.answer(
                option_page_text(section, next_index),
                reply_markup=option_page_kb(next_index, len(options)),
            )
        else:
            latest = await state.get_data()
            result = calculate(latest, section)
            await state.clear()
            await call.message.answer(
                result_text(section, latest, result),
                reply_markup=result_kb(),
            )


@dp.callback_query(F.data.startswith("option_answer:"))
async def stale_option_callback(call: CallbackQuery):
    await call.answer("Этот расчёт уже завершён. Нажмите «Новый расчёт».", show_alert=True)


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
