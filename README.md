# Vinted drop bot

Checks UK vintage wholesalers (Shopify stores) for outdoor and workwear bundles coming back in stock, and sends a Telegram alert with a one-tap checkout button.

- Stores and buying rules: `config.json` (max price per piece per brand, exclusions).
- Runs on GitHub Actions on a schedule (`.github/workflows/watch.yml`).
- Alert priority: `urgent` when the bundle is under the max price per piece, `default` otherwise.
- Phone setup: create a bot with @BotFather, store its token as the `TELEGRAM_TOKEN` repo secret, open the bot and press Start. The first private chat to press Start is locked in (or set `TELEGRAM_CHAT_ID`).
- Test: Actions tab, "Watch for bundle drops", Run workflow, tick "Send a test notification".

The bot only reads public product feeds (`/products.json`) every 30 minutes and never adds to basket or buys.
