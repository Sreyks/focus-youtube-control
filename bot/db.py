"""
База «Фокуса»: пользователи и два отдельных бюджета времени на каждого —
шортсы и обычные видео. У каждого бюджета свой суточный лимит в минутах,
свой счётчик потраченных секунд за сегодня и свой флажок "безлимит".

Один Telegram-бот администрирует всех: администратор (ADMIN_ID в bot.py) создаёт
приглашение, человек по коду регистрируется и получает токен устройства —
этот токен телефон/браузер подставляют в каждый запрос к API, чтобы сервер
понимал, чей это бюджет.
"""
import secrets
import sqlite3
import time
from datetime import date

PATH = "/opt/focus/focus.db"

INVITE_TTL = 7 * 24 * 60 * 60
KINDS = ("shorts", "video")
DEFAULT_BUDGET_MINUTES = {"shorts": 30, "video": 60}


def conn():
    c = sqlite3.connect(PATH)
    c.row_factory = sqlite3.Row
    return c


def init():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS invites(
            code TEXT PRIMARY KEY, name TEXT NOT NULL,
            created_at INTEGER, expires_at INTEGER, used_by INTEGER);
        CREATE TABLE IF NOT EXISTS users(
            tg_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            username TEXT,
            device_token TEXT UNIQUE NOT NULL,
            created_at INTEGER,
            budget_date TEXT,
            shorts_budget_minutes INTEGER DEFAULT 30,
            shorts_used_seconds INTEGER DEFAULT 0,
            shorts_bonus_seconds INTEGER DEFAULT 0,
            shorts_unlimited INTEGER DEFAULT 0,
            shorts_force_blocked INTEGER DEFAULT 0,
            video_budget_minutes INTEGER DEFAULT 60,
            video_used_seconds INTEGER DEFAULT 0,
            video_bonus_seconds INTEGER DEFAULT 0,
            video_unlimited INTEGER DEFAULT 0,
            video_force_blocked INTEGER DEFAULT 0
        );
        """)


def _gen_token():
    return secrets.token_urlsafe(24)



def new_invite(name):
    code = "-".join(secrets.token_hex(3) for _ in range(2))
    now = int(time.time())
    with conn() as c:
        c.execute("INSERT INTO invites(code,name,created_at,expires_at) VALUES(?,?,?,?)",
                  (code, name, now, now + INVITE_TTL))
    return code


def take_invite(code):
    with conn() as c:
        row = c.execute(
            "SELECT * FROM invites WHERE code=? AND used_by IS NULL AND expires_at>?",
            (code.strip().lower(), int(time.time()))
        ).fetchone()
    return row


def mark_invite_used(code, tg_id):
    with conn() as c:
        c.execute("UPDATE invites SET used_by=? WHERE code=?", (tg_id, code))



def register_user(tg_id, name, username, invite_code):
    token = _gen_token()
    today = date.today().isoformat()
    with conn() as c:
        c.execute("""INSERT OR REPLACE INTO users(tg_id, name, username, device_token, created_at, budget_date)
                      VALUES(?,?,?,?,?,?)""",
                  (tg_id, name, username, token, int(time.time()), today))
    mark_invite_used(invite_code, tg_id)
    return token


def user_by_tg(tg_id):
    with conn() as c:
        row = c.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()
    return _roll_day(row) if row else None


def user_by_token(token):
    with conn() as c:
        row = c.execute("SELECT * FROM users WHERE device_token=?", (token,)).fetchone()
    return _roll_day(row) if row else None


def list_users():
    with conn() as c:
        rows = c.execute("SELECT * FROM users ORDER BY created_at").fetchall()
    return [_roll_day(r) for r in rows]


def _roll_day(row):
    """Если наступил новый день — обнуляем потраченное и бонусы, снимаем ручную блокировку."""
    today = date.today().isoformat()
    if row["budget_date"] == today:
        return row
    with conn() as c:
        c.execute("""UPDATE users SET budget_date=?,
                     shorts_used_seconds=0, shorts_bonus_seconds=0, shorts_force_blocked=0,
                     video_used_seconds=0, video_bonus_seconds=0, video_force_blocked=0
                     WHERE tg_id=?""", (today, row["tg_id"]))
        return c.execute("SELECT * FROM users WHERE tg_id=?", (row["tg_id"],)).fetchone()



def remaining_seconds(row, kind):
    """None означает безлимит."""
    if row[f"{kind}_unlimited"]:
        return None
    if row[f"{kind}_force_blocked"]:
        return 0
    total = row[f"{kind}_budget_minutes"] * 60 + row[f"{kind}_bonus_seconds"]
    return max(0, total - row[f"{kind}_used_seconds"])


def status_dict(row):
    result = {}
    for kind in KINDS:
        left = remaining_seconds(row, kind)
        result[kind] = {
            "unlimited": bool(row[f"{kind}_unlimited"]),
            "blocked": (left is not None and left <= 0),
            "remaining_seconds": left,
            "budget_minutes": row[f"{kind}_budget_minutes"],
        }
    return result


def add_tick(token, kind, seconds):
    assert kind in KINDS
    row = user_by_token(token)
    if row is None:
        return None
    with conn() as c:
        c.execute(f"UPDATE users SET {kind}_used_seconds = {kind}_used_seconds + ? WHERE tg_id=?",
                  (seconds, row["tg_id"]))
    return user_by_tg(row["tg_id"])


def set_budget(tg_id, kind, minutes):
    assert kind in KINDS
    with conn() as c:
        c.execute(f"UPDATE users SET {kind}_budget_minutes=? WHERE tg_id=?", (minutes, tg_id))


def set_unlimited(tg_id, kind, flag):
    assert kind in KINDS
    with conn() as c:
        c.execute(f"UPDATE users SET {kind}_unlimited=? WHERE tg_id=?", (1 if flag else 0, tg_id))


def add_bonus(tg_id, kind, minutes):
    assert kind in KINDS
    with conn() as c:
        c.execute(f"UPDATE users SET {kind}_bonus_seconds = {kind}_bonus_seconds + ?, {kind}_force_blocked=0 WHERE tg_id=?",
                  (minutes * 60, tg_id))


def set_force_blocked(tg_id, kind, flag):
    assert kind in KINDS
    with conn() as c:
        c.execute(f"UPDATE users SET {kind}_force_blocked=? WHERE tg_id=?", (1 if flag else 0, tg_id))
