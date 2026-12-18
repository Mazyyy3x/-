import subprocess
import sys

try:
    import aiogram  # noqa: F401
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "aiogram>=3.4,<4"])

import asyncio
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

TOKEN = os.getenv("BOT_TOKEN")

# ===== НАСТРОЙКИ ЦЕН =====
BASE_PRICE = 150  # ₽ за одну игру

# Надбавки, которые выбираются кнопками: ключ -> (название, процент)
OPTIONS = {
    "double": ("Жетоны двойного рейтинга", 50),
    "duo": ("Игра пати (дуо)", 50),
    "norole": ("Нет жетонов ролевого поиска", 60),
    "hero": ("Определённые персонажи и позиция", 20),
    "smurf": ("Смурфпулл", 70),
}

TROPHY_LIMIT, TROPHY_PERCENT = 40, 13  # трофей меньше 40 -> +13%

# Порядочность: сначала более строгое условие, срабатывает только одно
BEHAVIOR_RULES = [(6000, 20), (8000, 10)]
# =========================


class Calc(StatesGroup):
    games = State()
    behavior = State()
    trophy = State()
    options = State()


def behavior_percent(score: int) -> int:
    for limit, pct in BEHAVIOR_RULES:
        if score < limit:
            return pct
    return 0


def calculate(data: dict) -> dict:
    lines = []
    total_pct = 0

    bp = behavior_percent(data["behavior"])
    if bp:
        lines.append((f"Порядочность {data['behavior']}", bp))
        total_pct += bp

    if data["trophy"] < TROPHY_LIMIT:
        lines.append((f"Трофей {data['trophy']} уровня (меньше {TROPHY_LIMIT})", TROPHY_PERCENT))
        total_pct += TROPHY_PERCENT

    for key in data.get("selected", []):
        name, pct = OPTIONS[key]
        lines.append((name, pct))
        total_pct += pct

    per_game = BASE_PRICE * (100 + total_pct) / 100
    return {
        "lines": lines,
        "pct": total_pct,
        "per_game": round(per_game / 10) * 10,
        "total": round(per_game / 10) * 10 * data["games"],
    }


def options_kb(selected: list) -> InlineKeyboardMarkup:
    rows = []
    for key, (name, pct) in OPTIONS.items():
        mark = "✅" if key in selected else "⬜"
        rows.append([InlineKeyboardButton(text=f"{mark} {name} +{pct}%", callback_data=f"opt:{key}")])
    rows.append([InlineKeyboardButton(text="Рассчитать", callback_data="done")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


dp = Dispatcher(storage=MemoryStorage())


@dp.message(CommandStart())
@dp.message(Command("calc"))
async def start(msg: Message, state: FSMContext):
    await state.clear()
    await state.set_state(Calc.games)
    await msg.answer(f"Расчёт отмыва ЛП. Базовая цена игры: {BASE_PRICE} ₽.\nСколько игр нужно?")


async def read_int(msg: Message, lo: int, hi: int):
    try:
        v = int((msg.text or "").strip())
    except ValueError:
        await msg.answer("Нужно число. Попробуйте ещё раз.")
        return None
    if not lo <= v <= hi:
        await msg.answer(f"Число должно быть от {lo} до {hi}.")
        return None
    return v


@dp.message(Calc.games)
async def got_games(msg: Message, state: FSMContext):
    v = await read_int(msg, 1, 50)
    if v is None:
        return
    await state.update_data(games=v)
    await state.set_state(Calc.behavior)
    await msg.answer("Порядочность (число от 1 до 10000):")


@dp.message(Calc.behavior)
async def got_behavior(msg: Message, state: FSMContext):
    v = await read_int(msg, 1, 10000)
    if v is None:
        return
    await state.update_data(behavior=v)
    await state.set_state(Calc.trophy)
    await msg.answer("Уровень трофея аккаунта:")


@dp.message(Calc.trophy)
async def got_trophy(msg: Message, state: FSMContext):
    v = await read_int(msg, 0, 1000)
    if v is None:
        return
    await state.update_data(trophy=v, selected=[])
    await state.set_state(Calc.options)
    await msg.answer("Отметьте, что подходит:", reply_markup=options_kb([]))


@dp.callback_query(Calc.options, F.data.startswith("opt:"))
async def toggle(cb: CallbackQuery, state: FSMContext):
    key = cb.data.split(":")[1]
    data = await state.get_data()
    selected = data.get("selected", [])
    if key in selected:
        selected.remove(key)
    else:
        selected.append(key)
    await state.update_data(selected=selected)
    await cb.message.edit_reply_markup(reply_markup=options_kb(selected))
    await cb.answer()


@dp.callback_query(Calc.options, F.data == "done")
async def done(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    r = calculate(data)
    details = "\n".join(f"• {n}: +{p}%" for n, p in r["lines"]) or "• без надбавок"
    await cb.message.answer(
        f"Базовая цена: {BASE_PRICE} ₽\n{details}\n\n"
        f"Итого надбавка: +{r['pct']}%\n"
        f"Цена за игру: {r['per_game']} ₽\n"
        f"Игр: {data['games']}\n\n"
        f"К оплате: {r['total']} ₽\n\nЗаново: /calc"
    )
    await cb.answer()


async def main():
    await dp.start_polling(Bot(TOKEN))


if __name__ == "__main__":
    asyncio.run(main())
