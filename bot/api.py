"""
Фокус — API для телефона, браузерного расширения и админ-сайта.
Живёт рядом с ботом (bot.py) и работает с той же базой (db.py).

Два уровня доступа:
- /api/*   — телефон/браузер, опознаются по токену устройства (его выдаёт
             бот при регистрации по приглашению).
- /admin/* — админ-сайт на компьютере администратора, опознаётся паролем в
             заголовке X-Admin-Password. Здесь можно приглашать людей и
             управлять их бюджетами — то же самое, что умеет бот, но из
             красивого веб-интерфейса.
"""
import os

from flask import Flask, jsonify, request

import db

app = Flask(__name__)
MAX_TICK_SECONDS = 60
ADMIN_PASSWORD = os.environ.get("FOCUS_ADMIN_PASSWORD", "changeme")

db.init()


def _user_or_404(token):
    row = db.user_by_token(token) if token else None
    if row is None:
        return None
    return row


def _require_admin():
    return request.headers.get("X-Admin-Password") == ADMIN_PASSWORD


def _user_to_dict(row):
    return {
        "tg_id": row["tg_id"],
        "name": row["name"],
        "username": row["username"],
        "status": db.status_dict(row),
    }


@app.get("/api/status")
def api_status():
    token = request.args.get("token", "")
    row = _user_or_404(token)
    if row is None:
        return jsonify({"error": "unknown token"}), 404
    return jsonify(db.status_dict(row))


@app.post("/api/tick")
def api_tick():
    payload = request.get_json(silent=True) or {}
    token = payload.get("token", "")
    kind = payload.get("kind", "")
    if kind not in db.KINDS:
        return jsonify({"error": "bad kind"}), 400
    try:
        seconds = int(payload.get("seconds", 0))
    except (TypeError, ValueError):
        seconds = 0
    seconds = max(0, min(seconds, MAX_TICK_SECONDS))

    row = db.add_tick(token, kind, seconds)
    if row is None:
        return jsonify({"error": "unknown token"}), 404
    return jsonify(db.status_dict(row))


@app.post("/api/log")
def api_log():
    """Расширение в браузере присылает сюда переходы на youtube.com — просто
    для истории просмотров конкретного пользователя."""
    payload = request.get_json(silent=True) or {}
    token = payload.get("token", "")
    row = _user_or_404(token)
    if row is None:
        return jsonify({"error": "unknown token"}), 404

    url = payload.get("url")
    if not url:
        return jsonify({"ok": False}), 400

    import json
    from datetime import datetime
    from pathlib import Path

    log_file = Path(__file__).parent / f"activity_{row['tg_id']}.jsonl"
    ts = payload.get("ts") or datetime.now().isoformat()
    lines = log_file.read_text(encoding="utf-8").splitlines() if log_file.exists() else []
    lines.append(json.dumps({"url": url, "ts": ts}, ensure_ascii=False))
    lines = lines[-300:]
    log_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return jsonify({"ok": True})


@app.get("/admin/users")
def admin_users():
    if not _require_admin():
        return jsonify({"error": "forbidden"}), 403
    return jsonify([_user_to_dict(u) for u in db.list_users()])


@app.post("/admin/invite")
def admin_invite():
    if not _require_admin():
        return jsonify({"error": "forbidden"}), 403
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name required"}), 400
    code = db.new_invite(name)
    bot_username = os.environ.get("FOCUS_BOT_USERNAME", "")
    link = f"https://t.me/{bot_username}?start={code}" if bot_username else None
    return jsonify({"code": code, "link": link})


@app.post("/admin/user/<int:tg_id>/budget")
def admin_set_budget(tg_id):
    if not _require_admin():
        return jsonify({"error": "forbidden"}), 403
    payload = request.get_json(silent=True) or {}
    kind = payload.get("kind")
    if kind not in db.KINDS:
        return jsonify({"error": "bad kind"}), 400
    try:
        minutes = max(0, int(payload.get("minutes", 0)))
    except (TypeError, ValueError):
        return jsonify({"error": "bad minutes"}), 400
    db.set_budget(tg_id, kind, minutes)
    row = db.user_by_tg(tg_id)
    if row is None:
        return jsonify({"error": "unknown user"}), 404
    return jsonify(_user_to_dict(row))


@app.post("/admin/user/<int:tg_id>/bonus")
def admin_add_bonus(tg_id):
    if not _require_admin():
        return jsonify({"error": "forbidden"}), 403
    payload = request.get_json(silent=True) or {}
    kind = payload.get("kind")
    if kind not in db.KINDS:
        return jsonify({"error": "bad kind"}), 400
    try:
        minutes = int(payload.get("minutes", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "bad minutes"}), 400
    db.add_bonus(tg_id, kind, minutes)
    row = db.user_by_tg(tg_id)
    if row is None:
        return jsonify({"error": "unknown user"}), 404
    return jsonify(_user_to_dict(row))


@app.post("/admin/user/<int:tg_id>/unlimited")
def admin_set_unlimited(tg_id):
    if not _require_admin():
        return jsonify({"error": "forbidden"}), 403
    payload = request.get_json(silent=True) or {}
    kind = payload.get("kind")
    if kind not in db.KINDS:
        return jsonify({"error": "bad kind"}), 400
    db.set_unlimited(tg_id, kind, bool(payload.get("enabled")))
    row = db.user_by_tg(tg_id)
    if row is None:
        return jsonify({"error": "unknown user"}), 404
    return jsonify(_user_to_dict(row))


@app.post("/admin/user/<int:tg_id>/block")
def admin_set_block(tg_id):
    if not _require_admin():
        return jsonify({"error": "forbidden"}), 403
    payload = request.get_json(silent=True) or {}
    kind = payload.get("kind")
    if kind not in db.KINDS:
        return jsonify({"error": "bad kind"}), 400
    db.set_force_blocked(tg_id, kind, bool(payload.get("enabled")))
    row = db.user_by_tg(tg_id)
    if row is None:
        return jsonify({"error": "unknown user"}), 404
    return jsonify(_user_to_dict(row))


if __name__ == "__main__":
    port = int(os.environ.get("FOCUS_API_PORT", 5000))
    app.run(host="0.0.0.0", port=port)
