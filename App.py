import json
import os
import time
from datetime import datetime
from flask import Flask, request, jsonify, Response
from flask_cors import CORS
import requests

app = Flask(__name__)
CORS(app)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_KEY = os.environ.get("ADMIN_KEY", "starmine_admin_2026").strip()
TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"
PAYMENTS_FILE = "payments.json"

# Цены строго на сервере (защита от подмены цены в браузере!)
SHOP_ITEMS = {
    "no_ads_lite": {"title": "Пропуск рекламы (30 дней)", "desc": "Забирайте рекламные награды без ожидания.", "price": 49},
    "fuel_pack": {"title": "Цистерна топлива", "desc": "Полный бак + 3 500 золота + 20 крупиц.", "price": 15},
    "drill_license": {"title": "Лицензия PRO-Бурильщика", "desc": "Навсегда +35% к золоту и руде.", "price": 89},
    "turbo_24h": {"title": "Турбо-реактор x2 (24ч)", "desc": "Двойная добыча на сутки.", "price": 35},
    "vip_pass": {"title": "VIP-Контракт навсегда", "desc": "0% комиссия вывода и +25% доход.", "price": 149},
}


def load_payments():
    if os.path.exists(PAYMENTS_FILE):
        try:
            with open(PAYMENTS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []


def save_payment(entry):
    data = load_payments()
    data.append(entry)
    with open(PAYMENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"ok": True, "bot_configured": bool(BOT_TOKEN)})


@app.route("/api/create-invoice", methods=["POST"])
def create_invoice():
    if not BOT_TOKEN:
        return jsonify({"ok": False, "error": "BOT_TOKEN не задан на сервере"}), 500

    body = request.get_json(silent=True) or {}
    item_id = body.get("item_id")
    user_id = body.get("user_id", "unknown")

    item = SHOP_ITEMS.get(item_id)
    if not item:
        return jsonify({"ok": False, "error": "Товар не найден"}), 400

    payload = {
        "title": item["title"],
        "description": item["desc"],
        "payload": f"{item_id}:{user_id}:{int(time.time())}",
        "provider_token": "",
        "currency": "XTR",
        "prices": [{"label": item["title"], "amount": item["price"]}],
    }

    r = requests.post(f"{TG_API}/createInvoiceLink", json=payload, timeout=15)
    data = r.json()
    if not data.get("ok"):
        return jsonify({"ok": False, "error": data.get("description", "Ошибка Telegram API")}), 400

    return jsonify({"ok": True, "invoice_url": data["result"]})


@app.route("/webhook", methods=["POST"])
def webhook():
    update = request.get_json(silent=True) or {}

    # 1. Подтверждаем платёж перед списанием Stars
    pre = update.get("pre_checkout_query")
    if pre:
        requests.post(
            f"{TG_API}/answerPreCheckoutQuery",
            json={"pre_checkout_query_id": pre["id"], "ok": True},
            timeout=10,
        )
        return jsonify({"ok": True})

    # 2. Фиксируем успешную оплату
    msg = update.get("message") or {}
    paid = msg.get("successful_payment")
    if paid:
        sender = msg.get("from") or {}
        save_payment({
            "date": datetime.utcnow().strftime("%d.%m.%Y %H:%M UTC"),
            "user_id": sender.get("id"),
            "username": "@" + sender["username"] if sender.get("username") else sender.get("first_name", "Player"),
            "amount_stars": paid.get("total_amount", 0),
            "payload": paid.get("invoice_payload", ""),
            "charge_id": paid.get("telegram_payment_charge_id", ""),
        })

    return jsonify({"ok": True})


@app.route("/admin/payments", methods=["GET"])
def admin_payments():
    if request.args.get("key") != ADMIN_KEY:
        return Response("Доступ запрещён", status=403)

    rows = load_payments()
    total = sum(int(x.get("amount_stars", 0)) for x in rows)
    tr_html = "".join(
        f"<tr><td>{r.get('date','')}</td><td>{r.get('username','')} ({r.get('user_id','')})</td><td><b>{r.get('amount_stars',0)} ⭐</b></td><td>{r.get('payload','').split(':')[0]}</td></tr>"
        for r in reversed(rows)
    ) or "<tr><td colspan='4' style='text-align:center;color:#94a3b8'>Оплат пока нет</td></tr>"

    html = f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>StarMine Админ — Оплаты Stars</title>
<style>body{{background:#0b1020;color:#f8fafc;font-family:Inter,sans-serif;padding:20px}}
h1{{margin:0 0 8px}}table{{width:100%;border-collapse:collapse;margin-top:16px;background:#131b33;border-radius:12px;overflow:hidden}}
th,td{{padding:10px 12px;border-bottom:1px solid rgba(255,255,255,.08);text-align:left;font-size:14px}}
th{{background:#1e293b;color:#38bdf8}}.sum{{color:#fbbf24;font-size:20px;font-weight:800}}</style></head>
<body><h1>⭐ StarMine — Оплаты Telegram Stars</h1>
<div class="sum">Всего получено: {total} ⭐</div>
<table><tr><th>Дата</th><th>Игрок</th><th>Сумма</th><th>Товар</th></tr>{tr_html}</table>
</body></html>"""
    return Response(html, mimetype="text/html")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)