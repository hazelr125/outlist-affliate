# Outist affiliate link tracker

Create affiliate links for products in a proposal's packing list, track every click, and see estimated earnings.

## Run
```
pip install -r requirements.txt
uvicorn main:app --reload
```
Open http://127.0.0.1:8000 . Demo data is created on first run (delete `outist.db` to reset). API docs: /docs

## How it works
- `POST /api/links` builds the destination: product URL + affiliate tag (`TAG` in main.py) + a sub-ID equal to the link's short code.
- `GET /r/{code}` logs the click (device, source, hashed visitor, bot flag) and redirects with a 302 so every click reaches the server.
- Bots and link previews (WhatsApp, Slack, etc.) are flagged and excluded from counts. Visitors are a daily-rotating hash; no raw IPs stored.
- Clicks are measured here. Purchases are only known to the merchant; the sub-ID on each link lets a merchant report row be matched back to its link.
- "Estimated earnings" = clicks × assumed 3% purchase rate × commission rate. It is an estimate, labelled as such.
- Products tab: add a product (`POST /api/products`) or delete one (`DELETE /api/products/{id}`, which also removes its links and click history).

## Before going live
Replace `TAG` with the real Associates/network ID, check each merchant's tracking window and commission schedule, and use the network's report or postback to track sales.

## Demo flow
1. Analytics: stat cards, 14-day chart, live feed. Press **Simulate a click** and watch it update.
2. Create link: pick proposal + product, copy the short link.
3. Links: **Open** a link (302 to the merchant with tag and sub-ID), switch one off, reopen to see the 404.
4. Products tab: add a product, then delete it.

## Deploy on Vercel
1. Push this folder to GitHub (repo root = this folder; `main.py` must be at the root).
2. vercel.com → Add New → Project → import the repo → Deploy (no settings needed).
3. Caveat: SQLite lives in `/tmp` on Vercel, so data resets on cold starts and isn't shared between instances. Fine for a demo; for real use switch to a hosted DB (Neon/Supabase Postgres, Turso).

The UI lives in `page.py` (HTML as a Python string) so it is always bundled with the serverless function. Vercel auto-detects `main.py` and its `app` — no vercel.json needed.
