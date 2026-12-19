"""Watch UK vintage wholesalers (Shopify) for profitable bundles; alert and send a daily digest on Telegram."""
import csv, json, os, re, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
UA = "Mozilla/5.0 (restock-alert; personal use)"
CFG = json.load(open(os.path.join(HERE, "config.json")))

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def fetch_products(base):
    out = []
    for page in range(1, 11):
        prods = get(f"{base}/products.json?limit=250&page={page}").get("products", [])
        out += prods
        if len(prods) < 250:
            break
        time.sleep(1)
    return out

def pieces(title, vtitle):
    for t in (vtitle or "", title):
        m = re.search(r"(\d+)\s*(?:x\b|pcs|pieces|piece)", t, re.I) or re.search(r"\bx\s*(\d+)\b", t, re.I)
        if m and 1 < int(m.group(1)) <= 1000:
            return int(m.group(1))
    return None

def resale(text):
    t = text.lower().replace("\u2019", "'")
    if any(x in t for x in CFG["exclude"]):
        return None, None
    words = set(re.findall(r"[a-z0-9'&/-]+", t)) | set(re.findall(r"[a-z0-9']+", t))
    for kw, price in CFG["resale"]:
        if all(tok in words or tok + "s" in words or tok + "'s" in words for tok in kw.split()):
            return kw, price
    return None, None

def dud_rate(text):
    t = text.lower()
    for g, r in CFG["dud_rate_by_grade"].items():
        if g != "default" and g in t:
            return r
    return CFG["dud_rate_by_grade"]["default"]

def evaluate(store, p, v):
    text = f"{p['title']} {v.get('title') or ''}"
    n = pieces(p["title"], v.get("title"))
    kw, sell = resale(text)
    if not n or not sell:
        return None
    cost = float(v["price"]) * store.get("vat", 1.0)
    d = dud_rate(text)
    c = CFG["costs"]
    revenue = n * sell * ((1 - d) + d * c["dud_value_share"])
    profit = revenue - cost - n * c["packaging_per_item"]
    vt = "" if v.get("title") in (None, "Default Title", "Default") else f" ({v['title']})"
    return {"store": store["name"], "title": p["title"] + vt, "n": n, "cost": cost, "per": cost / n, "sell": sell,
            "profit": profit, "roi": profit / cost if cost else 0, "match": kw,
            "checkout": f"{store['base']}/cart/{v['id']}:1", "page": f"{store['base']}/products/{p['handle']}"}

# ---------- Telegram ----------
def tg(method, **params):
    token = os.environ.get("TELEGRAM_TOKEN")
    if not token:
        return None
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=urllib.parse.urlencode(params).encode())
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def chat_ids(state):
    if not os.environ.get("TELEGRAM_TOKEN"):
        print("TELEGRAM_TOKEN secret is not set.", file=sys.stderr); return []
    try:
        print("Telegram bot:", ((tg("getMe") or {}).get("result") or {}).get("username"))
    except Exception as e:
        print("Telegram token rejected:", e, file=sys.stderr); return []
    if os.environ.get("TELEGRAM_CHAT_ID"):
        return [os.environ["TELEGRAM_CHAT_ID"]]
    if state.get("_chat_id"):
        return [state["_chat_id"]]
    try:
        for u in (tg("getUpdates") or {}).get("result", []):
            chat = (u.get("message") or {}).get("chat") or {}
            if chat.get("type") == "private":
                state["_chat_id"] = str(chat["id"])
                tg("sendMessage", chat_id=state["_chat_id"], text="Connected. You'll get bundle drop alerts and a daily 9am list of the most profitable bundles in stock.")
                return [state["_chat_id"]]
    except Exception as e:
        print("telegram getUpdates failed:", e, file=sys.stderr)
    print("No Telegram chat yet: open the bot and press Start.", file=sys.stderr)
    return []

CHATS = []

def send(text, buttons=None, loud=True):
    print(text, "\n")
    for cid in CHATS:
        params = {"chat_id": cid, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true",
                  "disable_notification": "false" if loud else "true"}
        if buttons:
            params["reply_markup"] = json.dumps({"inline_keyboard": buttons})
        try:
            tg("sendMessage", **params)
        except Exception as e:
            print("telegram send failed:", e, file=sys.stderr)

def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def line(e):
    return (f"<b>{esc(e['title'])}</b>\n{esc(e['store'])} | £{e['cost']:.0f} for {e['n']} = £{e['per']:.2f} each\n"
            f"Sell about £{e['sell']} each | Est. profit <b>£{e['profit']:.0f}</b> ({e['roi']*100:.0f}% return)")

def alert(e, loud):
    head = "🚨 BUY NOW: new drop" if loud else "New drop"
    send(f"{head}\n{line(e)}", [[{"text": "⚡ Checkout (Apple Pay)", "url": e["checkout"]}, {"text": "View bundle", "url": e["page"]}]], loud)

def digest(evals):
    a = CFG["alert"]
    top = sorted([e for e in evals if e["roi"] >= a["digest_min_roi"]], key=lambda e: -e["profit"])[: a["digest_top"]]
    if not top:
        send("Daily list: nothing in stock clears the profit bar today.", loud=False); return
    body = "\n\n".join(f"{i}. {line(e)}" for i, e in enumerate(top, 1))
    btns = [[{"text": f"⚡ {i}. Checkout £{e['cost']:.0f}", "url": e["checkout"]}, {"text": "View", "url": e["page"]}] for i, e in enumerate(top, 1)]
    send(f"📋 <b>Most profitable bundles in stock now</b>\n\n{body}\n\nProfit = estimated Vinted sales minus bundle cost, duds and packaging.", btns, loud=False)

# ---------- main ----------
def main():
    mode = os.environ.get("MODE", "watch")
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    first_run = not any(not k.startswith("_") for k in state)
    CHATS[:] = chat_ids(state)
    new_state = {k: v for k, v in state.items() if k.startswith("_")}
    catalog, evals, alerts = [], [], 0
    a = CFG["alert"]
    for store in CFG["stores"]:
        try:
            prods = fetch_products(store["base"])
        except Exception as e:
            print(f"{store['name']}: fetch failed: {e}", file=sys.stderr)
            new_state.update({k: v for k, v in state.items() if k.startswith(store["base"])})
            continue
        print(f"{store['name']}: {len(prods)} products")
        for p in prods:
            for v in p.get("variants", []):
                key = f"{store['base']}|{v['id']}"
                avail = bool(v.get("available"))
                new_state[key] = avail
                e = evaluate(store, p, v)
                catalog.append([store["name"], p["title"], v.get("title", ""), v["price"], e["n"] if e else "", f"{e['per']:.2f}" if e else "",
                                e["sell"] if e else "", f"{e['profit']:.0f}" if e else "", f"{e['roi']*100:.0f}" if e else "", "yes" if avail else "no", f"{store['base']}/products/{p['handle']}", f"{store['base']}/cart/{v['id']}:1"])
                if not avail or not e:
                    continue
                evals.append(e)
                if mode == "watch" and not first_run and state.get(key) is not True:
                    if e["roi"] >= a["buy_now_min_roi"] and e["profit"] >= a["buy_now_min_profit"]:
                        alert(e, True); alerts += 1
                    elif e["roi"] >= a["quiet_min_roi"]:
                        alert(e, False); alerts += 1
    json.dump(new_state, open(STATE, "w"), indent=0, sort_keys=True)
    with open(os.path.join(HERE, "catalog.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["store", "title", "variant", "price", "pieces", "cost_per_piece", "est_sell_each", "est_profit", "roi_pct", "in_stock", "page", "checkout"])
        w.writerows(sorted(catalog))
    if mode == "digest" or os.environ.get("TEST_ALERT"):
        digest(evals)
    print(f"done, {alerts} alerts" + (" (first run: baseline saved)" if first_run else ""))

if __name__ == "__main__":
    main()
