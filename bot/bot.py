"""Фокус-бот — управление суточными бюджетами времени (шортсы / обычные
видео) для себя и приглашённых людей. Один бот, владелец — администратор."""
import logging
import os

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, KeyboardButton, Message,
                           ReplyKeyboardMarkup)

import db

TOKEN = os.environ["BOT_TOKEN"]
ADMIN = int(os.environ["ADMIN_ID"])

KIND_LABEL = {"shorts": "🩳 Шортсы", "video": "🎬 Обычные видео"}
BONUS_OPTIONS = (10, 20, 30)

BTN_INVITE, BTN_USERS, BTN_MY_TIME, BTN_MY_CODE = (
    "➕ Пригласить", "👥 Пользователи", "⏱ Моё время", "🔑 Мой код подключения")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("focus-bot")
bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
db.init()


class AdminStates(StatesGroup):
    invite_name = State()
    set_budget = State()


def reply_kb(*rows):
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=t) for t in row] for row in rows],
                                resize_keyboard=True)


def kb(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t, callback_data=d) for t, d in row] for row in rows
    ])


def admin_kb():
    return reply_kb((BTN_INVITE, BTN_USERS), (BTN_MY_TIME,))


def user_kb():
    return reply_kb((BTN_MY_TIME,), (BTN_MY_CODE,))


def fmt_left(left, unlimited):
    if unlimited:
        return "без лимита"
    if left is None:
        return "—"
    m, s = divmod(max(0, left), 60)
    return f"{m} мин {s} сек" if left > 0 else "время закончилось"


def status_text(row, name):
    status = db.status_dict(row)
    lines = [f"<b>{name}</b>"]
    for kind in db.KINDS:
        s = status[kind]
        lines.append(f"{KIND_LABEL[kind]}: осталось {fmt_left(s['remaining_seconds'], s['unlimited'])} "
                     f"(бюджет {s['budget_minutes']} мин/день)")
    return "\n".join(lines)



@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    args = message.text.split(maxsplit=1)
    code = args[1].strip() if len(args) > 1 else None

    if message.from_user.id == ADMIN:
        await message.answer("Вы администратор «Фокуса».", reply_markup=admin_kb())
        return

    row = db.user_by_tg(message.from_user.id)
    if row is not None:
        await message.answer(status_text(row, row["name"]), reply_markup=user_kb())
        return

    if not code:
        await message.answer("Нужно приглашение от администратора, чтобы начать.")
        return

    invite = db.take_invite(code)
    if invite is None:
        await message.answer("Код приглашения не найден или уже использован.")
        return

    token = db.register_user(
        message.from_user.id, invite["name"],
        message.from_user.username, invite["code"]
    )
    await message.answer(
        f"Готово! Вы зарегистрированы как <b>{invite['name']}</b>.\n\n"
        f"Код подключения для приложения «Фокус» на телефоне и расширения в браузере:\n"
        f"<code>{token}</code>\n\n"
        f"Вставьте его в настройках приложения/расширения — так они узнают, что это ваш бюджет времени.",
        reply_markup=user_kb(),
    )


@dp.message(F.text == BTN_MY_TIME)
async def my_time(message: Message):
    row = db.user_by_tg(message.from_user.id)
    if row is None:
        await message.answer("Вы ещё не зарегистрированы — нужно приглашение.")
        return
    await message.answer(status_text(row, row["name"]))


@dp.message(F.text == BTN_MY_CODE)
async def my_code(message: Message):
    row = db.user_by_tg(message.from_user.id)
    if row is None:
        await message.answer("Вы ещё не зарегистрированы — нужно приглашение.")
        return
    await message.answer(f"Код подключения:\n<code>{row['device_token']}</code>")



@dp.message(F.text == BTN_INVITE)
async def invite_start(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN:
        return
    await state.set_state(AdminStates.invite_name)
    await message.answer("Как зовут человека, которого приглашаем?")


@dp.message(AdminStates.invite_name)
async def invite_name(message: Message, state: FSMContext):
    await state.clear()
    name = message.text.strip()
    code = db.new_invite(name)
    bot_user = await bot.get_me()
    link = f"https://t.me/{bot_user.username}?start={code}"
    await message.answer(
        f"Приглашение для <b>{name}</b> готово:\n{link}\n\n"
        f"Или просто код: <code>{code}</code>",
        reply_markup=admin_kb(),
    )



@dp.message(F.text == BTN_USERS)
async def users_list(message: Message):
    if message.from_user.id != ADMIN:
        return
    users = db.list_users()
    if not users:
        await message.answer("Пока никого нет. Пригласите кого-нибудь кнопкой «➕ Пригласить».")
        return
    rows = [[(u["name"], f"u:{u['tg_id']}")] for u in users]
    await message.answer("Пользователи:", reply_markup=kb(*rows))


@dp.callback_query(F.data.startswith("u:"))
async def user_panel(callback: CallbackQuery):
    if callback.from_user.id != ADMIN:
        return
    tg_id = int(callback.data.split(":")[1])
    row = db.user_by_tg(tg_id)
    if row is None:
        await callback.answer("Не найден", show_alert=True)
        return

    rows = []
    for kind in db.KINDS:
        s = db.status_dict(row)[kind]
        unlim_label = "🔓 Снять безлимит" if s["unlimited"] else "♾ Сделать безлимит"
        rows.append([(f"{KIND_LABEL[kind]}: {fmt_left(s['remaining_seconds'], s['unlimited'])}", "noop")])
        rows.append([(f"+{m} мин", f"bonus:{tg_id}:{kind}:{m}") for m in BONUS_OPTIONS])
        rows.append([
            ("✏️ Дневной бюджет", f"setb:{tg_id}:{kind}"),
            (unlim_label, f"unlim:{tg_id}:{kind}"),
        ])
        rows.append([("⛔ Заблокировать до конца дня" if not s["blocked"] or s["unlimited"]
                       else "✅ Снять блокировку", f"block:{tg_id}:{kind}")])
    rows.append([("‹ Назад к списку", "users")])

    await callback.message.edit_text(status_text(row, row["name"]), reply_markup=kb(*rows))
    await callback.answer()


@dp.callback_query(F.data == "users")
async def back_to_users(callback: CallbackQuery):
    if callback.from_user.id != ADMIN:
        return
    users = db.list_users()
    rows = [[(u["name"], f"u:{u['tg_id']}")] for u in users]
    await callback.message.edit_text("Пользователи:", reply_markup=kb(*rows))
    await callback.answer()


@dp.callback_query(F.data.startswith("bonus:"))
async def cb_bonus(callback: CallbackQuery):
    if callback.from_user.id != ADMIN:
        return
    _, tg_id, kind, minutes = callback.data.split(":")
    db.add_bonus(int(tg_id), kind, int(minutes))
    await callback.answer(f"+{minutes} мин добавлено")
    await user_panel(callback)


@dp.callback_query(F.data.startswith("unlim:"))
async def cb_unlim(callback: CallbackQuery):
    if callback.from_user.id != ADMIN:
        return
    _, tg_id, kind = callback.data.split(":")
    row = db.user_by_tg(int(tg_id))
    db.set_unlimited(int(tg_id), kind, not row[f"{kind}_unlimited"])
    await callback.answer()
    await user_panel(callback)


@dp.callback_query(F.data.startswith("block:"))
async def cb_block(callback: CallbackQuery):
    if callback.from_user.id != ADMIN:
        return
    _, tg_id, kind = callback.data.split(":")
    row = db.user_by_tg(int(tg_id))
    db.set_force_blocked(int(tg_id), kind, not row[f"{kind}_force_blocked"])
    await callback.answer()
    await user_panel(callback)


@dp.callback_query(F.data.startswith("setb:"))
async def cb_set_budget(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN:
        return
    _, tg_id, kind = callback.data.split(":")
    await state.set_state(AdminStates.set_budget)
    await state.update_data(tg_id=int(tg_id), kind=kind)
    await callback.message.answer(f"Новый дневной бюджет для «{KIND_LABEL[kind]}», минут:")
    await callback.answer()


@dp.message(AdminStates.set_budget)
async def set_budget_value(message: Message, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    try:
        minutes = max(0, int(message.text.strip()))
    except ValueError:
        await message.answer("Нужно число. Отменено.")
        return
    db.set_budget(data["tg_id"], data["kind"], minutes)
    row = db.user_by_tg(data["tg_id"])
    await message.answer(f"Бюджет обновлён.\n\n{status_text(row, row['name'])}", reply_markup=admin_kb())


@dp.callback_query(F.data == "noop")
async def noop(callback: CallbackQuery):
    await callback.answer()


async def main():
    me = await bot.get_me()
    log.info(f"Фокус-бот запущен: @{me.username}")
    await dp.start_polling(bot)


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
