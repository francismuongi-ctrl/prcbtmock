import json
import os
import random
import re
import string
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, jsonify, request, session

app = Flask(__name__)
app.secret_key = "mock-secret-key-change-in-prod"

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "password123"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STORE_FILE = os.path.join(BASE_DIR, "mock_store.json")
WATCHLIST_FILE = os.path.join(BASE_DIR, "watchlist.json")
LOG_FILE = os.path.join(BASE_DIR, "sales_log.json")

def load_json(filepath, default):
    if not os.path.exists(filepath):
        return default
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read().strip()
            return json.loads(content) if content else default
    except json.JSONDecodeError:
        return default

def save_json(filepath, data):
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def log_event(event_type, message, amount=0):
    logs = load_json(LOG_FILE, [])
    logs.insert(0, {
        "time": datetime.now().strftime("%H:%M:%S"),
        "type": event_type,
        "message": message,
        "amount": amount
    })
    save_json(LOG_FILE, logs[:15])

def generate_mpesa_code():
    chars = string.ascii_uppercase + string.digits
    return "SL" + "".join(random.choices(chars, k=8))

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("is_admin"):
            return jsonify({"status": "error", "message": "Admin login required"}), 403
        return f(*args, **kwargs)
    return decorated

@app.route("/")
def index():
    return render_template("dashboard.html")

@app.route("/api/login", methods=["POST"])
def login():
    data = request.json or {}
    if data.get("username") == ADMIN_USERNAME and data.get("password") == ADMIN_PASSWORD:
        session["is_admin"] = True
        log_event("restock", "🔐 Admin logged in")
        return jsonify({"status": "ok"})
    return jsonify({"status": "error", "message": "Invalid username or password"}), 401

@app.route("/api/logout", methods=["POST"])
def logout():
    session.pop("is_admin", None)
    log_event("restock", "🔒 Admin logged out")
    return jsonify({"status": "ok"})

@app.route("/api/cart-checkout", methods=["POST"])
def cart_checkout():
    data = request.json or {}
    method = data.get("method", "mpesa")
    cart_items = data.get("items", [])

    if not cart_items:
        return jsonify({"message": "Your cart is empty"}), 400

    if method == "mpesa" and len(str(data.get("phone", "")).strip()) < 9:
        return jsonify({"message": "Enter a valid M-Pesa phone number"}), 400
    if method == "cashia" and not str(data.get("cashia_id", "")).strip():
        return jsonify({"message": "Enter your Cashia account ID or email"}), 400

    store_items = load_json(STORE_FILE, [])
    item_map = {item["id"]: item for item in store_items}

    total_paid = 0
    total_qty = 0

    for entry in cart_items:
        prod = item_map.get(entry.get("id"))
        qty = int(entry.get("qty", 1))
        if not prod or qty <= 0:
            return jsonify({"message": "Invalid item in cart"}), 400
        if prod.get("stock_count", 0) < qty:
            return jsonify({"message": f"Not enough stock for {prod['product_name']}"}), 400

    for entry in cart_items:
        prod = item_map[entry["id"]]
        qty = int(entry["qty"])
        prod["stock_count"] -= qty
        prod["units_sold"] = prod.get("units_sold", 0) + qty
        total_paid += prod["price"] * qty
        total_qty += qty

    save_json(STORE_FILE, store_items)
    tx_code = "".join(random.choices(string.ascii_uppercase + string.digits, k=10))
    log_event("sale", f"[Shopper] Cart checkout via {method.upper()}: {total_qty} items (KES {total_paid:,}) - Ref {tx_code}")

    return jsonify({
        "status": "ok",
        "tx_code": tx_code,
        "total_paid": total_paid,
        "item_count": total_qty
    })

@app.route("/api/mpesa-checkout", methods=["POST"])
def mpesa_checkout():
    if session.get("is_admin"):
        return jsonify({"status": "error", "message": "Switch to Shopper View to place orders"}), 403

    data = request.json or {}
    item_id = data.get("id")
    phone = str(data.get("phone", "")).strip()
    qty = int(data.get("qty", 1))
    if qty <= 0:
        return jsonify({"status": "error", "message": "Quantity must be greater than zero"}), 400

    items = load_json(STORE_FILE, [])
    for item in items:
        if item["id"] == item_id:
            stock = item.get("stock_count", 0)
            if qty > stock:
                return jsonify({"status": "error", "message": "Requested quantity exceeds available stock"}), 400

            name = item["product_name"]
            total_paid = item["price"] * qty
            mpesa_code = generate_mpesa_code()

            item["stock_count"] = stock - qty
            item["units_sold"] = item.get("units_sold", 0) + qty

            masked_phone = phone[:4] + "***" + phone[-3:]
            log_event(
                "sale",
                f"📱 M-Pesa ({mpesa_code}) from {masked_phone}: {qty}x {name} — KES {total_paid:,} ({item['stock_count']} left)",
                total_paid
            )
            if item["stock_count"] == 0:
                log_event("sold_out", f"⚠️ {name} just SOLD OUT!")

            save_json(STORE_FILE, items)
            return jsonify({
                "status": "ok",
                "mpesa_code": mpesa_code,
                "total_paid": total_paid,
                "product_name": name,
                "qty": qty,
                "phone": masked_phone
            })

    return jsonify({"status": "error", "message": "Product not found"}), 404
@app.route("/api/cashia-checkout", methods=["POST"])
def cashia_checkout():
    """Processes mock Cashia wallet checkout and updates stock/sales."""
    if session.get("is_admin"):
        return jsonify({"status": "error", "message": "Switch to Shopper View to place orders"}), 403

    data = request.json or {}
    item_id = data.get("id")
    cashia_id = str(data.get("cashia_id", "")).strip()
    qty = int(data.get("qty", 1))

    if not cashia_id or len(cashia_id) < 4:
        return jsonify({"status": "error", "message": "Enter a valid Cashia Tag, Email, or Phone"}), 400

    items = load_json(STORE_FILE, [])
    for item in items:
        if item["id"] == item_id:
            stock = item.get("stock_count", 0)
            if stock < qty or qty < 1:
                return jsonify({"status": "error", "message": "Requested quantity exceeds available stock"}), 400

            name = item["product_name"]
            total_paid = item["price"] * qty
            tx_code = "CSH-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=7))

            item["stock_count"] = stock - qty
            item["units_sold"] = item.get("units_sold", 0) + qty

            masked_id = cashia_id[:3] + "***" + cashia_id[-2:] if len(cashia_id) >= 6 else cashia_id[:2] + "***"
            log_event(
                "sale",
                f"💳 Cashia ({tx_code}) by {masked_id}: {qty}x {name} — KES {total_paid:,} ({item['stock_count']} left)",
                total_paid
            )
            if item["stock_count"] == 0:
                log_event("sold_out", f"⚠️ {name} just SOLD OUT!")

            save_json(STORE_FILE, items)
            return jsonify({
                "status": "ok",
                "tx_code": tx_code,
                "total_paid": total_paid,
                "product_name": name,
                "qty": qty,
                "account": masked_id
            })

    return jsonify({"status": "error", "message": "Product not found"}), 404


@app.route("/api/admin-action", methods=["POST"])
@admin_required
def admin_action():
    data = request.json or {}
    item_id = data.get("id")
    action = data.get("action")

    items = load_json(STORE_FILE, [])
    watchlist = load_json(WATCHLIST_FILE, {})

    if action == "delete":
        target_item = next((i for i in items if i["id"] == item_id), None)
        if target_item:
            items = [i for i in items if i["id"] != item_id]
            watchlist.pop(item_id, None)
            save_json(STORE_FILE, items)
            save_json(WATCHLIST_FILE, watchlist)
            log_event("sold_out", f"🗑️ [Admin] Deleted product: {target_item['product_name']}")
        return jsonify({"status": "ok"})

    for item in items:
        if item["id"] == item_id:
            name = item["product_name"]
            if "original_price" not in item:
                item["original_price"] = item["price"]

            if action == "restock":
                item["stock_count"] = item.get("stock_count", 0) + 5
                log_event("restock", f"[Admin] Approved +5 restock for {name} (Now {item['stock_count']} in stock)")
            elif action == "discount":
                old_price = item["price"]
                item["price"] = max(100, round(old_price * 0.9))
                log_event("restock", f"[Admin] Applied 10% discount on {name}: KES {old_price:,} → KES {item['price']:,}")
            elif action == "reset_price":
                item["price"] = item["original_price"]
                log_event("restock", f"[Admin] Reset {name} price back to KES {item['price']:,}")
            elif action == "toggle_suspend":
                item["suspended"] = not item.get("suspended", False)
                state_word = "Suspended from Shopper View" if item["suspended"] else "Restored to Shopper View"
                log_event("sold_out" if item["suspended"] else "restock", f"⏸️ [Admin] {name}: {state_word}")
            break

    save_json(STORE_FILE, items)
    return jsonify({"status": "ok"})

@app.route("/api/add-product", methods=["POST"])
@admin_required
def add_product():
    data = request.json or {}
    name = str(data.get("name", "")).strip()
    category = str(data.get("category", "Accessories")).strip() or "Accessories"

    try:
        price = int(float(data.get("price") or 0))
        orig_raw = data.get("original_price")
        original_price = int(float(orig_raw)) if orig_raw else price
        stock_raw = data.get("stock_count")
        stock_count = int(float(stock_raw)) if stock_raw not in (None, "") else 5
        target_raw = data.get("target_price")
        target_price = int(float(target_raw)) if target_raw else price
    except (ValueError, TypeError):
        return jsonify({"status": "error", "message": "Prices and stock must be valid numbers"}), 400

    if not name or price <= 0 or stock_count < 0:
        return jsonify({"status": "error", "message": "Enter a valid product name and selling price"}), 400

    base_id = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "item"
    items = load_json(STORE_FILE, [])
    existing_ids = {item["id"] for item in items}

    item_id = base_id
    counter = 2
    while item_id in existing_ids:
        item_id = f"{base_id}-{counter}"
        counter += 1

    items.append({
        "id": item_id,
        "category": category,
        "product_name": name,
        "original_price": max(original_price, price),
        "price": price,
        "stock_count": stock_count,
        "units_sold": 0
    })
    save_json(STORE_FILE, items)

    watchlist = load_json(WATCHLIST_FILE, {})
    watchlist[item_id] = {
        "label": name,
        "target_price": target_price,
        "active": True
    }
    save_json(WATCHLIST_FILE, watchlist)

    log_event("restock", f"[Admin] Added new product: {name} (KES {price:,}, {stock_count} in stock)")
    return jsonify({"status": "ok", "id": item_id})

@app.route("/api/live-data")
def live_data():
    store_items = load_json(STORE_FILE, [])
    watchlist = load_json(WATCHLIST_FILE, {})
    logs = load_json(LOG_FILE, [])
    is_admin = bool(session.get("is_admin"))

    dashboard_items = []
    for item in store_items:
        is_suspended = bool(item.get("suspended", False))

        # Hide suspended items from Shopper View completely
        if is_suspended and not is_admin:
            continue

        item_id = item["id"]
        config = watchlist.get(item_id, {})
        price = item["price"]
        original_price = item.get("original_price", price)
        cost_price = item.get("cost_price", round(original_price * 0.70))
        target = config.get("target_price", price)
        stock_count = item.get("stock_count", 0)
        in_stock = stock_count > 0
        active = config.get("active", True)

        discount_pct = 0
        if original_price > price:
            discount_pct = round(((original_price - price) / original_price) * 100)

        if is_suspended:
            status_label, badge_color = "Suspended", "gray"
        elif not active:
            status_label, badge_color = "Paused", "gray"
        elif in_stock and price <= target:
            status_label, badge_color = "Deal Alert!", "green"
        elif not in_stock:
            status_label, badge_color = "Out of Stock", "red"
        else:
            status_label, badge_color = "Watching", "blue"

        dashboard_items.append({
            "id": item_id,
            "category": item.get("category", "Accessories"),
            "label": config.get("label", item["product_name"]),
            "store_name": item["product_name"],
            "price": price,
            "original_price": original_price,
            "cost_price": cost_price,
            "discount_pct": discount_pct,
            "target": target, 
            "stock_count": stock_count,
            "units_sold": item.get("units_sold", 0),
            "suspended": is_suspended,
            "status_label": status_label,
            "badge_color": badge_color
        })

    store_items = load_json(STORE_FILE, [])
    watchlist = load_json(WATCHLIST_FILE, {})
    logs = load_json(LOG_FILE, [])
    is_admin = bool(session.get("is_admin"))

    total_revenue = sum(item["price"] * item.get("units_sold", 0) for item in store_items)
    total_sold = sum(item.get("units_sold", 0) for item in store_items)
    total_stock = sum(item.get("stock_count", 0) for item in store_items)
    cost_price = item.get("cost_price", round(original_price * 0.70))

    return jsonify({
        "is_admin": is_admin,
        "kpis": {
            "revenue": total_revenue,
            "sold": total_sold,
            "stock": total_stock
        },
        "items": dashboard_items,
        "logs": logs
    })

if __name__ == "__main__":
    print("🌐 Storefront & Admin Dashboard running at http://127.0.0.1:5000")
    app.run(debug=True, port=5000)
