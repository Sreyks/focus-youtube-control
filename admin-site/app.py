"""
Локальный сайт-админка — работает у вас на компьютере, а данные читает и
меняет на удалённом сервере (там же бот и база). Пароль от удалённого API
знает только этот сервер — браузер его никогда не видит, страница ходит
только к своему же localhost, а уже он сам стучится наружу.
"""
import os

import requests
from flask import Flask, jsonify, redirect, render_template, request, session

app = Flask(__name__)
app.secret_key = os.environ.get("FOCUS_ADMIN_SITE_SECRET", "focus-admin-dev-secret")

LOCAL_PASSWORD = os.environ.get("FOCUS_ADMIN_PASSWORD", "changeme")
REMOTE_API_BASE = os.environ.get("FOCUS_API_BASE", "http://127.0.0.1:5050")
REMOTE_ADMIN_PASSWORD = os.environ.get("FOCUS_REMOTE_ADMIN_PASSWORD", LOCAL_PASSWORD)

KIND_LABELS = {"shorts": "Шортсы", "video": "Обычные видео"}


def remote(method, path, **kwargs):
    headers = kwargs.pop("headers", {})
    headers["X-Admin-Password"] = REMOTE_ADMIN_PASSWORD
    url = f"{REMOTE_API_BASE}{path}"
    return requests.request(method, url, headers=headers, timeout=8, **kwargs)


def require_login():
    return session.get("logged_in") is True


@app.route("/", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if request.form.get("password") == LOCAL_PASSWORD:
            session["logged_in"] = True
            return redirect("/dashboard")
        error = "Неверный пароль"
    if require_login():
        return redirect("/dashboard")
    return render_template("login.html", error=error)


@app.get("/logout")
def logout():
    session.clear()
    return redirect("/")


@app.get("/dashboard")
def dashboard():
    if not require_login():
        return redirect("/")
    return render_template("dashboard.html", kind_labels=KIND_LABELS)



@app.get("/api/users")
def api_users():
    if not require_login():
        return jsonify({"error": "forbidden"}), 403
    r = remote("GET", "/admin/users")
    return (r.content, r.status_code, {"Content-Type": "application/json"})


@app.post("/api/invite")
def api_invite():
    if not require_login():
        return jsonify({"error": "forbidden"}), 403
    r = remote("POST", "/admin/invite", json=request.get_json(silent=True) or {})
    return (r.content, r.status_code, {"Content-Type": "application/json"})


@app.post("/api/user/<int:tg_id>/<action>")
def api_user_action(tg_id, action):
    if not require_login():
        return jsonify({"error": "forbidden"}), 403
    if action not in ("budget", "bonus", "unlimited", "block"):
        return jsonify({"error": "bad action"}), 400
    r = remote("POST", f"/admin/user/{tg_id}/{action}", json=request.get_json(silent=True) or {})
    return (r.content, r.status_code, {"Content-Type": "application/json"})


if __name__ == "__main__":
    port = int(os.environ.get("FOCUS_ADMIN_SITE_PORT", 5100))
    app.run(host="127.0.0.1", port=port, debug=True)
