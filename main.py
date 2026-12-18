import subprocess
import sys

try:
    import aiogram  # noqa: F401
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "aiogram>=3.4,<4"])

import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

TOKEN = os.getenv("BOT_TOKEN")

# ===== НАСТРОЙКИ ЦЕН =====
LP_BASE_PRICE = 150  # ₽ за одну игру (Low Priority)
LP_OPTIONS = {
    "double": ("Жетоны двойного рейтинга", 50),
    "duo": ("Игра пати (дуо)", 50),
    "norole": ("Нет жетонов ролевого поиска", 60),
    "hero": ("Определённые персонажи и позиция", 20),
    "smurf": ("Смурфпулл", 70),
}
LP_TROPHY_LIMIT, LP_TROPHY_PERCENT = 40, 13
LP_BEHAVIOR_RULES = [(6000, 20), (8000, 10)]  # сверху вниз, первое сработавшее

MMR_BASE_PRICE = 85  # ₽ за одну игру (Буст MMR)
MMR_OPTIONS = {
    "smurf_pull": ("Смурф-пулл аккаунт", 85),
    "behavior_8000": ("Порядочность/вежливость ниже 8000", 50),
    "behavior_6000": ("Порядочность/вежливость ниже 6000", 70),
    "your_hero": ("Игра на вашем герое", 70),
    "double_token": ("Игра с дабл жетоном", 60),
}
MMR_BEHAVIOR_RULES = [(6000, 70), (8000, 50)]  # не складываются, строгое первое
# =========================

SECTIONS = {
    "lp": {
        "title": "🧮 Расчёт отмыва LP",
        "emoji": "🧮",
        "base": LP_BASE_PRICE,
        "options": LP_OPTIONS,
        "behavior_rules": LP_BEHAVIOR_RULES,
        "trophy": (LP_TROPHY_LIMIT, LP_TROPHY_PERCENT),
        "ask_games": "Сколько игр нужно?",
        "unit": "игр",
    },
    "mmr": {
        "title": "🎮 Расчёт буста MMR",
        "emoji": "🎮",
        "base": MMR_BASE_PRICE,
        "options": MMR_OPTIONS,
        "behavior_rules": MMR_BEHAVIOR_RULES,
        "trophy": None,  # в MMR трофей не спрашиваем
        "ask_games": "Сколько игр нужно?",
        "unit": "игр",
    },
}


class Calc(StatesGroup):
    games = State()
    behavior = State()
    trophy = State()
    options = State()


def round_money(x: float) -> int:
    """Явное округление half-up до 10 ₽."""
    return int(x / 10 + 0.5) * 10


def behavior_percent(score: int, rules: list) -> int:
    for limit, pct in rules:
        if score < limit:
            return pct
    return 0


def calculate(data: dict, section: str) -> dict:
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
    for key in cfg["options"]:
        if key in selected:
            name, pct = cfg["options"][key]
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


# ---------- Клавиатуры ----------

def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🧮 Отмыв Low Priority", callback_data="sec:lp")],
        [InlineKeyboardButton(text="🎮 Буст MMR", callback_data="sec:mmr")],
    ])


def options_kb(section: str, selected: list) -> InlineKeyboardMarkup:
    cfg = SECTIONS[section]
    rows = []
    for key, (name, pct) in cfg["options"].items():
        mark = "✅" if key in selected else "⬜"
        rows.append([InlineKeyboardButton(
            text=f"{mark} {name}  +{pct}%",
            callback_data=f"opt:{key}",
        )])
    rows.append([InlineKeyboardButton(text="💸 Рассчитать", callback_data="done")])
    rows.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_to_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]
    ])


# ---------- Хендлеры ----------

dp = Dispatcher(storage=MemoryStorage())


@dp.message(CommandStart())
async def start(msg: Message, state: FSMContext):
    await state.clear()
    await msg.answer(
        "<b>Привет!</b> 👋\n\n"
        "Выберите раздел, чтобы рассчитать стоимость:",
        reply_markup=main_menu_kb(),
    )


@dp.message(Command("calc"))
async def calc_cmd(msg: Message, state: FSMContext):
    await state.clear()
    await msg.answer(
        "<b>Выберите раздел:</b>",
        reply_markup=main_menu_kb(),
    )


@dp.callback_query(F.data == "menu")
async def back_to_menu(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.message.edit_text(
        "<b>Выберите раздел:</b>",
        reply_markup=main_menu_kb(),
    )
    await cb.answer()


@dp.callback_query(F.data.startswith("sec:"))
async def choose_section(cb: CallbackQuery, state: FSMContext):
    section = cb.data.split(":")[1]
    cfg = SECTIONS.get(section)
    if not cfg:
        await cb.answer("Неизвестный раздел", show_alert=True)
        return
    await state.clear()
    await state.update_data(section=section)
    await state.set_state(Calc.games)
    await cb.message.edit_text(
        f"<b>{cfg['title']}</b>\n\n"
        f"Базовая цена игры: <b>{cfg['base']} ₽</b>\n\n"
        f"{cfg['ask_games']}",
        reply_markup=back_to_menu_kb(),
    )
    await cb.answer()


async def read_int(msg: Message, lo: int, hi: int):
    try:
        v = int((msg.text or "").strip())
    except ValueError:
        await msg.answer("🔢 Нужно число. Попробуйте ещё раз.")
        return None
    if not lo <= v <= hi:
        await msg.answer(f"⚠️ Число должно быть от <b>{lo}</b> до <b>{hi}</b>.")
        return None
    return v


@dp.message(Calc.games)
async def got_games(msg: Message, state: FSMContext):
    v = await read_int(msg, 1, 50)
    if v is None:
        return
    await state.update_data(games=v)
    await state.set_state(Calc.behavior)
    await msg.answer("👤 <b>Порядочность</b> (число от 1 до 10000):")


@dp.message(Calc.behavior)
async def got_behavior(msg: Message, state: FSMContext):
    v = await read_int(msg, 1, 10000)
    if v is None:
        return
    await state.update_data(behavior=v)
    data = await state.get_data()
    cfg = SECTIONS[data["section"]]

    if cfg["trophy"]:
        await state.set_state(Calc.trophy)
        await msg.answer("🏆 <b>Уровень трофея</b> аккаунта:")
    else:
        await state.update_data(trophy=None, selected=[])
        await state.set_state(Calc.options)
        await msg.answer(
            "✨ <b>Отметьте, что подходит:</b>",
            reply_markup=options_kb(data["section"], []),
        )


@dp.message(Calc.trophy)
async def got_trophy(msg: Message, state: FSMContext):
    v = await read_int(msg, 0, 1000)
    if v is None:
        return
    data = await state.get_data()
    await state.update_data(trophy=v, selected=[])
    await state.set_state(Calc.options)
    await msg.answer(
        "✨ <b>Отметьте, что подходит:</b>",
        reply_markup=options_kb(data["section"], []),
    )


@dp.callback_query(Calc.options, F.data.startswith("opt:"))
async def toggle(cb: CallbackQuery, state: FSMContext):
    key = cb.data.split(":")[1]
    data = await state.get_data()
    section = data.get("section")
    if not section or key not in SECTIONS[section]["options"]:
        await cb.answer("Эта опция недоступна", show_alert=False)
        return
    selected = data.get("selected", [])
    if key in selected:
        selected.remove(key)
    else:
        selected.append(key)
    await state.update_data(selected=selected)
    if cb.message:
        await cb.message.edit_reply_markup(reply_markup=options_kb(section, selected))
    await cb.answer()


@dp.callback_query(Calc.options, F.data == "done")
async def done(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    section = data.get("section")
    await state.clear()
    r = calculate(data, section)
    cfg = SECTIONS[section]

    details_lines = "\n".join(
        f"  • {n} — <b>+{p}%</b>" for n, p in r["lines"]
    ) or "  • <i>без надбавок</i>"

    text = (
        f"<b>{cfg['title']}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💵 Базовая цена: <b>{r['base']} ₽</b>\n\n"
        f"<b>Надбавки:</b>\n{details_lines}\n\n"
        f"📈 Итого надбавка: <b>+{r['pct']}%</b>\n"
        f"🏷 Цена за игру: <b>{r['per_game']} ₽</b>\n"
        f"🎯 Игр: <b>{data['games']}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💰 <b>К оплате: {r['total']} ₽</b>\n\n"
        f"<i>Нажмите /calc, чтобы начать заново.</i>"
    )
    await cb.message.answer(text, reply_markup=back_to_menu_kb())
    await cb.answer()


@dp.callback_query(F.data.startswith("opt:") | (F.data == "done"))
async def stale_callback(cb: CallbackQuery):
    """Кнопка нажата после завершения/сброса расчёта."""
    await cb.answer("Расчёт устарел. Нажмите /calc", show_alert=True)


@dp.message(Calc.options)
async def options_text(msg: Message):
    await msg.answer("Пожалуйста, используйте кнопки под сообщением. 👆")


async def main():
    if not TOKEN:
        raise SystemExit("❌ BOT_TOKEN не задан в переменных окружения")
    bot = Bot(TOKEN)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())