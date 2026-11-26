import sqlite3, secrets, hashlib, random, re, os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import RedirectResponse, FileResponse
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from page import HTML

# Vercel's filesystem is read-only except /tmp, so the SQLite file lives there when deployed.
# NOTE: /tmp is ephemeral on serverless (resets on cold start, not shared between instances).
DB = "/tmp/outist.db" if os.environ.get("VERCEL") else os.path.join(os.path.dirname(__file__), "outist.db")
TAG = "outist-21"          # placeholder Associates tag; replace with the real ID from the program
ASSUMED_CONV = 0.03        # assumed share of clicks that become purchases (estimate only)
BOT = re.compile(r"bot|crawl|spider|preview|whatsapp|facebookexternalhit|telegram|slack|curl", re.I)
app = FastAPI(title="Outist Affiliate Tracker")

@app.middleware("http")
async def fix_path(request: Request, call_next):
    # Defensive: if a leftover Vercel rewrite hands us /api/index[/...], map it back to the real path.
    p = request.scope["path"]
    if p == "/api/index": request.scope["path"] = "/"
    elif p.startswith("/api/index/"): request.scope["path"] = p[len("/api/index"):]
    return await call_next(request)

@app.exception_handler(404)
async def not_found(request: Request, exc):
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": getattr(exc, "detail", "Not Found"), "path_seen_by_app": request.scope["path"]}, status_code=404)

def run(sql, args=()):
    c = sqlite3.connect(DB); cur = c.execute(sql, args); c.commit(); i = cur.lastrowid; c.close(); return i

def rows(sql, args=()):
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    r = [dict(x) for x in c.execute(sql, args).fetchall()]; c.close(); return r

def now(): return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

def make_link(product_id, proposal_id, slug=None):
    p = rows("SELECT * FROM products WHERE id=?", (product_id,))
    if not p or not rows("SELECT id FROM proposals WHERE id=?", (proposal_id,)):
        raise HTTPException(400, "Pick a product and a proposal from the lists.")
    p = p[0]
    code = re.sub(r"[^a-z0-9-]", "", (slug or "").lower()) or secrets.token_hex(3)
    if rows("SELECT id FROM links WHERE code=?", (code,)):
        raise HTTPException(409, f"The short code '{code}' is taken. Try another slug.")
    dest = f"{p['url']}?{urlencode({'tag': TAG, 'ascsubtag': code})}"   # sub-ID = our link code
    run("INSERT INTO links(code,product_id,proposal_id,dest,active,created_at) VALUES(?,?,?,?,1,?)",
        (code, product_id, proposal_id, dest, now()))
    return code

def log_click(link_id, ua, ip, referrer, ts=None):
    ts = ts or now()
    device = "tablet" if re.search("ipad|tablet", ua, re.I) else "mobile" if re.search("mobi|android|iphone", ua, re.I) else "desktop"
    visitor = hashlib.sha256(f"{ip}{ua}{ts[:10]}".encode()).hexdigest()[:12]   # hashed, rotates daily, no raw IP stored
    run("INSERT INTO clicks(link_id,ts,device,referrer,visitor,is_bot) VALUES(?,?,?,?,?,?)",
        (link_id, ts, device, referrer or "direct", visitor, 1 if BOT.search(ua) else 0))

REAL = {"Quechua trekking jacket": "https://www.amazon.in/gp/aw/d/B0HNWP8LG5",
        "Wildcraft 60L rucksack": "https://www.amazon.in/Wildcraft-Explorer-Dargk-Green-Rucksack/dp/B0G2M3M7YG",
        "Sunscreen SPF 50": "https://www.amazon.in/Derma-Co-Hyaluronic-Sunscreen-Protection/dp/B095CRM8NF",
        "Merino thermal innerwear": "https://www.amazon.in/Lux-Cottswool-Cotton-Thermal-COTT_Black_FS_RN_TRO_Set_95/dp/B01MSMJKUD",
        "Trekking poles (pair)": "https://www.amazon.in/JAMUNESH-ENTERPRISE-Collapsible-Lightweight-Shock-Absorbent/dp/B0CV14TGHG"}

def migrate():
    """Older databases still hold the demo placeholder products: point them at the real URLs, delete the rest."""
    for p in rows("SELECT * FROM products WHERE lower(url) LIKE '%example%'"):
        if p["name"] in REAL:
            run("UPDATE products SET url=?, merchant='Amazon.in' WHERE id=?", (REAL[p["name"]], p["id"]))
            for l in rows("SELECT id, code FROM links WHERE product_id=?", (p["id"],)):
                run("UPDATE links SET dest=? WHERE id=?", (f"{REAL[p['name']]}?{urlencode({'tag': TAG, 'ascsubtag': l['code']})}", l["id"]))
        else:
            delete_product(p["id"])

def init():
    fresh = not os.path.exists(DB)
    run("""CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT, merchant TEXT, url TEXT, commission_pct REAL, price REAL)""")
    run("""CREATE TABLE IF NOT EXISTS proposals(id INTEGER PRIMARY KEY, title TEXT)""")
    run("""CREATE TABLE IF NOT EXISTS links(id INTEGER PRIMARY KEY, code TEXT UNIQUE, product_id INT, proposal_id INT, dest TEXT, active INT, created_at TEXT)""")
    run("""CREATE TABLE IF NOT EXISTS clicks(id INTEGER PRIMARY KEY, link_id INT, ts TEXT, device TEXT, referrer TEXT, visitor TEXT, is_bot INT)""")
    run("""CREATE TABLE IF NOT EXISTS conversions(id INTEGER PRIMARY KEY, link_id INT, order_value REAL, commission REAL, ts TEXT)""")
    if not fresh: return migrate()
    random.seed(7)
    for n, m, u, c, pr in [
        ("Quechua trekking jacket", "Amazon.in", "https://www.amazon.in/gp/aw/d/B0HNWP8LG5", 7.5, 4999),
        ("Wildcraft 60L rucksack", "Amazon.in", "https://www.amazon.in/Wildcraft-Explorer-Dargk-Green-Rucksack/dp/B0G2M3M7YG", 6, 3499),
        ("Sunscreen SPF 50", "Amazon.in", "https://www.amazon.in/Derma-Co-Hyaluronic-Sunscreen-Protection/dp/B095CRM8NF", 8, 499),
        ("Merino thermal innerwear", "Amazon.in", "https://www.amazon.in/Lux-Cottswool-Cotton-Thermal-COTT_Black_FS_RN_TRO_Set_95/dp/B01MSMJKUD", 5, 1999),
        ("Trekking poles (pair)", "Amazon.in", "https://www.amazon.in/JAMUNESH-ENTERPRISE-Collapsible-Lightweight-Shock-Absorbent/dp/B0CV14TGHG", 5, 1599)]:
        run("INSERT INTO products(name,merchant,url,commission_pct,price) VALUES(?,?,?,?,?)", (n, m, u, c, pr))
    for t in ["Spiti Valley, 7 days", "Ladakh bike trip", "Kedarkantha winter trek"]:
        run("INSERT INTO proposals(title) VALUES(?)", (t,))
    for pid, prop, slug in [(1,1,"spiti-jacket"),(2,1,"spiti-pack"),(3,1,"spiti-sun"),(3,2,"ladakh-sun"),(4,3,"kedar-thermal"),(5,3,"kedar-poles"),(1,3,"kedar-jacket")]:
        code = make_link(pid, prop, slug); lid = rows("SELECT id FROM links WHERE code=?", (code,))[0]["id"]
        for _ in range(random.randint(8, 45)):
            ts = (datetime.now(timezone.utc) - timedelta(days=random.random()*13, minutes=random.randint(0, 600))).strftime("%Y-%m-%dT%H:%M:%S")
            ua = random.choice(["Mozilla/5.0 (iPhone) Mobile", "Mozilla/5.0 (Linux; Android 13) Mobile", "Mozilla/5.0 (Windows NT 10)", "WhatsApp/2.23"])
            log_click(lid, ua + str(random.randint(1, 30)), f"10.0.0.{random.randint(1,60)}", random.choice(["whatsapp", "instagram", "email", "direct"]), ts)

init()   # run at import: serverless hosts like Vercel do not fire startup events

class NewLink(BaseModel): product_id: int; proposal_id: int; slug: str | None = None
class NewProduct(BaseModel): name: str; merchant: str = "Amazon.in"; url: str; commission_pct: float; price: float = 0

@app.get("/")
def home(): return HTMLResponse(HTML)

@app.get("/r/{code}")
def go(code: str, request: Request):
    l = rows("SELECT * FROM links WHERE code=?", (code,))
    if not l or not l[0]["active"]: raise HTTPException(404, "This link doesn't exist or has been switched off.")
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "").split(",")[0].strip()
    log_click(l[0]["id"], request.headers.get("user-agent", ""), ip, request.headers.get("referer"))
    return RedirectResponse(l[0]["dest"], status_code=302)   # 302 so browsers never cache past our server

@app.post("/api/simulate/{code}")
def simulate(code: str):
    l = rows("SELECT id FROM links WHERE code=?", (code,))
    if not l: raise HTTPException(404, "Unknown link")
    log_click(l[0]["id"], random.choice(["Mozilla/5.0 (iPhone) Mobile", "Mozilla/5.0 (Windows NT 10)"]) + str(random.random()),
              f"10.1.{random.randint(0,99)}.{random.randint(0,99)}", random.choice(["whatsapp", "instagram", "email"]))
    return {"ok": True}

@app.get("/api/products")
def products(): return rows("SELECT * FROM products")

@app.post("/api/products")
def add_product(b: NewProduct):
    name, url = b.name.strip(), b.url.strip()
    if not name: raise HTTPException(400, "Give the product a name.")
    if not re.match(r"https?://\S+$", url): raise HTTPException(400, "Enter a full product URL starting with http:// or https://")
    if not 0 <= b.commission_pct <= 100: raise HTTPException(400, "Commission must be between 0 and 100.")
    if b.price < 0: raise HTTPException(400, "Price can't be negative.")
    return {"id": run("INSERT INTO products(name,merchant,url,commission_pct,price) VALUES(?,?,?,?,?)",
                      (name, b.merchant.strip() or "Amazon.in", url, b.commission_pct, b.price))}

@app.delete("/api/products/{pid}")
def delete_product(pid: int):
    if not rows("SELECT id FROM products WHERE id=?", (pid,)): raise HTTPException(404, "No such product.")
    ids = "SELECT id FROM links WHERE product_id=?"      # remove the product's links and their tracking data too
    run(f"DELETE FROM clicks WHERE link_id IN ({ids})", (pid,))
    run(f"DELETE FROM conversions WHERE link_id IN ({ids})", (pid,))
    run("DELETE FROM links WHERE product_id=?", (pid,))
    run("DELETE FROM products WHERE id=?", (pid,))
    return {"ok": True}

@app.get("/api/proposals")
def proposals(): return rows("SELECT * FROM proposals")

@app.post("/api/links")
def create(b: NewLink): return {"code": make_link(b.product_id, b.proposal_id, b.slug)}

@app.post("/api/links/{lid}/toggle")
def toggle(lid: int): run("UPDATE links SET active=1-active WHERE id=?", (lid,)); return {"ok": True}

@app.get("/api/links")
def links():
    return rows("""SELECT l.id,l.code,l.active,l.created_at,p.name product,p.merchant,p.commission_pct,pr.title proposal,
      (SELECT COUNT(*) FROM clicks c WHERE c.link_id=l.id AND c.is_bot=0) clicks,
      (SELECT COUNT(DISTINCT visitor) FROM clicks c WHERE c.link_id=l.id AND c.is_bot=0) uniques,
      (SELECT COUNT(*) FROM conversions v WHERE v.link_id=l.id) orders,
      (SELECT COALESCE(SUM(commission),0) FROM conversions v WHERE v.link_id=l.id) earned
      FROM links l JOIN products p ON p.id=l.product_id JOIN proposals pr ON pr.id=l.proposal_id ORDER BY l.id DESC""")

@app.get("/api/analytics")
def analytics(proposal_id: int | None = None, days: int = 14):
    w = f" AND l.proposal_id={int(proposal_id)}" if proposal_id else ""
    cl = rows("SELECT c.ts,c.device,c.referrer,c.visitor,p.price,p.commission_pct FROM clicks c JOIN links l ON l.id=c.link_id JOIN products p ON p.id=l.product_id WHERE c.is_bot=0" + w)
    cv = rows("SELECT v.commission FROM conversions v JOIN links l ON l.id=v.link_id WHERE 1=1" + w)
    today = datetime.now(timezone.utc).date()
    series = {str(today - timedelta(days=i)): 0 for i in range(days - 1, -1, -1)}
    dev, ref = {}, {}
    for c in cl:
        if c["ts"][:10] in series: series[c["ts"][:10]] += 1
        dev[c["device"]] = dev.get(c["device"], 0) + 1; ref[c["referrer"]] = ref.get(c["referrer"], 0) + 1
    feed = rows("SELECT c.ts,c.device,c.referrer,p.name product,l.code FROM clicks c JOIN links l ON l.id=c.link_id JOIN products p ON p.id=l.product_id WHERE c.is_bot=0" + w + " ORDER BY c.ts DESC LIMIT 8")
    return {"clicks": len(cl), "uniques": len({c["visitor"] for c in cl}), "orders": len(cv),
            "earned": round(sum(x["commission"] for x in cv), 2),
            "estimated": round(sum(c["price"]*c["commission_pct"]/100*ASSUMED_CONV for c in cl), 2),
            "series": [{"d": d, "n": n} for d, n in series.items()], "devices": dev, "referrers": ref, "feed": feed}
