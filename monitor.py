"""Watch Shopify wholesale stores for outdoor/workwear bundle drops and alert by phone."""
import json, os, re, sys, time, urllib.request, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
UA = "Mozilla/5.0 (restock-alert; personal use, low frequency)"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def fetch_products(base):
    out, page = [], 1
    while page <= 10:
        data = get(f"{base}/products.json?limit=250&page={page}")
        prods = data.get("products", [])
        out += prods
        if len(prods) < 250:
            break
        page += 1
        time.sleep(1)
    return out

def pieces(title, vtitle):
    for t in (vtitle or "", title):
        m = re.search(r"(\d+)\s*(?:x\b|pcs|pieces|piece)", t, re.I) or re.search(r"\bx\s*(\d+)\b", t, re.I)
        if m:
            n = int(m.group(1))
            if 1 < n <= 1000:
                return n
    return None

def match(cfg, text):
    t = text.lower()
    if any(x in t for x in cfg["exclude"]):
        return None
    for r in cfg["rules"]:
        if all(a in t for a in r["all"]) and (not r["any"] or any(a in t for a in r["any"])):
            return r
    return None

def tg(method, **params):
    token = os.environ.get("TELEGRAM_TOKEN")
    if not token:
        return None
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def chat_ids(state):
    """Use TELEGRAM_CHAT_ID if set; otherwise lock onto the first private chat that pressed Start."""
    if not os.environ.get("TELEGRAM_TOKEN"):
        print("TELEGRAM_TOKEN secret is not set.", file=sys.stderr)
        return []
    try:
        me = tg("getMe") or {}
        print("Telegram bot:", (me.get("result") or {}).get("username"))
    except Exception as e:
        print("Telegram token rejected:", e, file=sys.stderr)
        return []
    if os.environ.get("TELEGRAM_CHAT_ID"):
        return [os.environ["TELEGRAM_CHAT_ID"]]
    if state.get("_chat_id"):
        return [state["_chat_id"]]
    try:
        upd = tg("getUpdates") or {}
        for u in upd.get("result", []):
            chat = (u.get("message") or {}).get("chat") or {}
            if chat.get("type") == "private":
                state["_chat_id"] = str(chat["id"])
                return [state["_chat_id"]]
    except Exception as e:
        print("telegram getUpdates failed:", e, file=sys.stderr)
    print("No Telegram chat yet: open your bot and press Start.", file=sys.stderr)
    return []

CHATS = []

def notify(title, body, click, priority):
    text = f"{'🚨 ' if priority == 'urgent' else ''}{title}\n{body}\n{click}"
    for cid in CHATS:
        try:
            tg("sendMessage", chat_id=cid, text=text, disable_notification="false" if priority == "urgent" else "true",
               reply_markup=json.dumps({"inline_keyboard": [[{"text": "Go to checkout", "url": click}]]}))
        except Exception as e:
            print("telegram send failed:", e, file=sys.stderr)
    print(f"ALERT [{priority}] {title}\n{body}\n{click}\n")

def main():
    cfg = json.load(open(os.path.join(HERE, "config.json")))
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    first_run = not any(k for k in state if not k.startswith("_"))
    CHATS[:] = chat_ids(state)
    new_state, alerts = {k: v for k, v in state.items() if k.startswith("_")}, 0
    catalog = []
    for store in cfg["stores"]:
        try:
            prods = fetch_products(store["base"])
        except Exception as e:
            print(f"{store['name']}: fetch failed: {e}", file=sys.stderr)
            # keep old state for this store so a failure doesn't trigger false alerts later
            new_state.update({k: v for k, v in state.items() if k.startswith(store["base"])})
            continue
        print(f"{store['name']}: {len(prods)} products")
        for p in prods:
            text = p["title"] + " " + " ".join(p.get("tags", []) if isinstance(p.get("tags"), list) else [str(p.get("tags", ""))])
            rule = match(cfg, p["title"])
            for v in p.get("variants", []):
                key = f"{store['base']}|{v['id']}"
                avail = bool(v.get("available"))
                new_state[key] = avail
                np_ = pieces(p["title"], v.get("title"))
                catalog.append([store["name"], p["title"], "" if v.get("title") == "Default Title" else v.get("title", ""), v["price"], np_ or "", f"{float(v['price'])/np_:.2f}" if np_ else "", "yes" if avail else "no", p.get("published_at", "")[:10]])
                if not rule or not avail or state.get(key) is True or first_run:
                    continue
                n = pieces(p["title"], v.get("title"))
                price = float(v["price"])
                per = price / n if n else None
                good = per is not None and per <= rule["max_per_piece"]
                buy = f"{store['base']}/cart/{v['id']}:1"
                vt = "" if v.get("title") in (None, "Default Title") else f" ({v['title']})"
                perstr = f"£{per:.2f}/piece" if per else "piece count unknown"
                verdict = f"BUY: under £{rule['max_per_piece']} max" if good else f"CHECK: max is £{rule['max_per_piece']}/piece"
                notify(f"{'BUY NOW' if good else 'Drop'}: {p['title']}{vt}"[:150],
                       f"{store['name']} | £{price:.0f} | {perstr} | {verdict}\nTap Go to checkout and pay with Shop Pay.",
                       buy, "urgent" if good else "default")
                alerts += 1
    json.dump(new_state, open(STATE, "w"), indent=0, sort_keys=True)
    import csv
    with open(os.path.join(HERE, "catalog.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["store", "title", "variant", "price", "pieces", "per_piece", "in_stock", "published"])
        w.writerows(sorted(catalog))
    print(f"done, {alerts} alerts" + (" (first run: baseline saved, no alerts)" if first_run else ""))
    if os.environ.get("TEST_ALERT"):
        notify("Test: drop alerts are working", "You'll get alerts like this when a matching bundle comes in stock.", cfg["stores"][0]["base"], "default")

if __name__ == "__main__":
    main()
