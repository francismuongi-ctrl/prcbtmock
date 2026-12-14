import json
import time
import random
import os
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STORE_FILE = os.path.join(BASE_DIR, "mock_store.json")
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
    save_json(LOG_FILE, logs[:15])  # Keep only the 15 most recent events

def simulate_activity():
    print("🏪 Store Simulator running! Simulating live sales & restocks...\n")
    while True:
        time.sleep(random.randint(4, 8))
        items = load_json(STORE_FILE, [])
        if not items:
            continue

        item = random.choice(items)
        name = item["product_name"]

        # If in stock, 75% chance a customer buys 1 unit
        if item["stock_count"] > 0 and random.random() < 0.75:
            item["stock_count"] -= 1
            item["units_sold"] += 1
            msg = f"Sold 1x {name} (KES {item['price']:,}) — {item['stock_count']} left"
            print(f"💰 {msg}")
            log_event("sale", msg, item["price"])

            if item["stock_count"] == 0:
                alert_msg = f"⚠️ {name} just SOLD OUT!"
                print(alert_msg)
                log_event("sold_out", alert_msg)

        # If out of stock (or low), restock 3–6 units
        else:
            added = random.randint(3, 6)
            item["stock_count"] += added
            msg = f"Restocked +{added} units of {name} (Now {item['stock_count']} in stock)"
            print(f"📦 {msg}")
            log_event("restock", msg)

        save_json(STORE_FILE, items)

if __name__ == "__main__":
    simulate_activity()
