# Vinted drop bot

Watches 4 UK vintage wholesalers (Shopify stores) every 5 minutes. For every bundle it estimates Vinted profit (pieces x typical Vinted price, minus bundle cost, duds by grade, packaging) and messages you on Telegram:

- **BUY NOW** (loud): a newly in-stock bundle with 100%+ estimated return and £100+ estimated profit.
- **New drop** (quiet): 60%+ estimated return.
- **Daily list** at about 9am UK: the 8 most profitable bundles in stock right now.

Every message has a **Checkout** button that opens the store's checkout with the bundle already in the basket (guest checkout, Apple Pay where the store offers it).

Edit `config.json` to change stores, typical Vinted prices (`resale`), dud rates or alert thresholds. `catalog.csv` is refreshed every run with every bundle's estimated profit.

Setup: create a bot with @BotFather, save its token as the `TELEGRAM_TOKEN` repo secret, open the bot and press Start.
