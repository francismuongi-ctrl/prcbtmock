import json
import time
import os

# Automatically find the folder where bot.py is located
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STORE_FILE = os.path.join(BASE_DIR, "mock_store.json")
WATCHLIST_FILE = os.path.join(BASE_DIR, "watchlist.json")
STATE_FILE = os.path.join(BASE_DIR, "last_alerts.json")

def load_json(filepath, default):
    if not os.path.exists(filepath):
        return default
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if not content:
                return default
            return json.loads(content)
    except json.JSONDecodeError:
        return default

def save_json(filepath, data):
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def send_mock_notification(label, store_name, price, target):
    print("\n" + "=" * 52)
    print(f"🚨 DEAL ALERT: {label} ({store_name})")
    print(f"Current Price: KES {price:,} | Your Max Budget: KES {target:,}")
    print("=" * 52 + "\n")

def run_bot():
    print("🤖 Background Tracker Bot started! Monitoring every 5 seconds...\n")

    while True:
        try:
            store_items = load_json(STORE_FILE, [])
            watchlist = load_json(WATCHLIST_FILE, {})
            alert_state = load_json(STATE_FILE, {})
            state_changed = False

            print(f"--- Checking Watchlist ({len(watchlist)} items configured) ---")

            for item in store_items:
                item_id = item["id"]
                
                # 1. Skip items not in watchlist.json
                if item_id not in watchlist:
                    continue

                config = watchlist[item_id]

                # 2. Skip paused items ("active": false)
                if not config.get("active", True):
                    print(f"⏸️  {config.get('label', item_id)}: Paused")
                    continue

                name = item["product_name"]
                price = item["price"]
                in_stock = item["in_stock"]
                target = config["target_price"]
                label = config.get("label", name)
                last_alerted = alert_state.get(item_id)

                status = "In Stock" if in_stock else "Out of Stock"
                print(f"• {label}: KES {price:,} (Target: {target:,}) | {status}")

                # 3. Trigger alert if in stock, at/below target, and not already alerted at this price
                if in_stock and price <= target and price != last_alerted:
                    send_mock_notification(label, name, price, target)
                    alert_state[item_id] = price
                    state_changed = True

                # 4. Clear alert memory if item sells out or price rises above target
                elif (not in_stock or price > target) and item_id in alert_state:
                    del alert_state[item_id]
                    state_changed = True

            # Update last_alerts.json only when alert states change
            if state_changed:
                save_json(STATE_FILE, alert_state)

        except Exception as e:
            print(f"⚠️ Error reading files: {e}")

        time.sleep(5)

if __name__ == "__main__":
    run_bot()
