"""
Фокус — сервер на компьютере.

Модель — суточный бюджет минут на шортсы (не просто вкл/выкл). Каждый день
даётся N минут, они тратятся по мере просмотра (клиенты шлют "тики" —
сколько секунд посмотрели), а как только бюджет кончается — блокировка до
полуночи. Изменить бюджет или добавить/забрать время может только тот, кто
знает пароль администратора — через страницу "/".

Телефон и браузерное расширение только читают GET /api/status и шлют
POST /api/tick, когда видят, что человек реально смотрит шортс.
"""
import json
import os
from datetime import date, datetime
from pathlib import Path

from flask import Flask, jsonify, request, render_template, redirect, session

app = Flask(__name__)
app.secret_key = os.environ.get("FOCUS_SECRET_KEY", "focus-dev-secret-change-me")

STATE_FILE = Path(__file__).parent / "state.json"
LOG_FILE = Path(__file__).parent / "activity_log.jsonl"
MAX_LOG_ENTRIES = 300
MAX_TICK_SECONDS = 60  # защита от одного огромного "тика" по ошибке или злому умыслу
ADMIN_PASSWORD = os.environ.get("FOCUS_ADMIN_PASSWORD", "changeme")

DEFAULT_STATE = {
    "date": None,
    "budget_minutes": 30,
    "used_seconds": 0,
    "bonus_seconds": 0,
    "force_blocked": False,
}


def load_state() -> dict:
    state = dict(DEFAULT_STATE)
    if STATE_FILE.exists():
        state.update(json.loads(STATE_FILE.read_text(encoding="utf-8")))

    today = date.today().isoformat()
    if state.get("date") != today:
        state["date"] = today
        state["used_seconds"] = 0
        state["bonus_seconds"] = 0
        state["force_blocked"] = False
        save_state(state)

    return state


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


def remaining_seconds(state: dict) -> int:
    if state.get("force_blocked"):
        return 0
    total = state["budget_minutes"] * 60 + state["bonus_seconds"]
    left = total - state["used_seconds"]
    return max(0, left)


@app.get("/api/status")
def api_status():
    state = load_state()
    left = remaining_seconds(state)
    return jsonify({
        "shorts_blocked": left <= 0,
        "remaining_seconds": left,
        "budget_minutes": state["budget_minutes"],
    })


@app.post("/api/tick")
def api_tick():
    """Клиент шлёт, пока реально видит открытый шортс — сколько секунд
    прошло с прошлого тика. Так бюджет тратится только на настоящий
    просмотр, а не просто на факт, что открыт YouTube."""
    payload = request.get_json(silent=True) or {}
    try:
        seconds = int(payload.get("seconds", 0))
    except (TypeError, ValueError):
        seconds = 0
    seconds = max(0, min(seconds, MAX_TICK_SECONDS))

    state = load_state()
    state["used_seconds"] += seconds
    save_state(state)

    left = remaining_seconds(state)
    return jsonify({
        "shorts_blocked": left <= 0,
        "remaining_seconds": left,
        "budget_minutes": state["budget_minutes"],
    })


@app.post("/api/log")
def api_log():
    """Расширение в браузере присылает сюда каждый переход на youtube.com —
    просто для истории просмотров, без какой-либо блокирующей логики."""
    payload = request.get_json(silent=True) or {}
    url = payload.get("url")
    ts = payload.get("ts") or datetime.now().isoformat()
    if not url:
        return jsonify({"ok": False}), 400

    lines = []
    if LOG_FILE.exists():
        lines = LOG_FILE.read_text(encoding="utf-8").splitlines()
    lines.append(json.dumps({"url": url, "ts": ts}, ensure_ascii=False))
    lines = lines[-MAX_LOG_ENTRIES:]
    LOG_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return jsonify({"ok": True})


def recent_log_entries(limit: int = 20) -> list:
    if not LOG_FILE.exists():
        return []
    lines = LOG_FILE.read_text(encoding="utf-8").splitlines()
    entries = [json.loads(line) for line in lines[-limit:]]
    entries.reverse()
    return entries


def require_login():
    return session.get("logged_in") is True


@app.route("/", methods=["GET", "POST"])
def admin_page():
    error = None
    if request.method == "POST":
        if "password" in request.form:
            if request.form["password"] == ADMIN_PASSWORD:
                session["logged_in"] = True
            else:
                error = "Неверный пароль"
        elif require_login():
            action = request.form.get("action")
            state = load_state()
            if action == "set_budget":
                try:
                    state["budget_minutes"] = max(0, int(request.form.get("budget_minutes", 30)))
                except ValueError:
                    pass
                save_state(state)
            elif action == "add_bonus":
                try:
                    minutes = int(request.form.get("minutes", 15))
                except ValueError:
                    minutes = 0
                state["bonus_seconds"] += minutes * 60
                state["force_blocked"] = False
                save_state(state)
            elif action == "block_now":
                state["force_blocked"] = True
                save_state(state)
            elif action == "unblock_now":
                state["force_blocked"] = False
                save_state(state)
        return redirect("/")

    if not require_login():
        return render_template("login.html", error=error)

    state = load_state()
    left = remaining_seconds(state)
    return render_template(
        "admin.html",
        blocked=left <= 0,
        remaining_minutes=left // 60,
        remaining_seconds_part=left % 60,
        budget_minutes=state["budget_minutes"],
        bonus_minutes=state["bonus_seconds"] // 60,
        force_blocked=state["force_blocked"],
        activity=recent_log_entries(),
    )


@app.get("/logout")
def logout():
    session.clear()
    return redirect("/")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
