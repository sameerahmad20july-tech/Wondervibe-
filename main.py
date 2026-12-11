import os, uuid, json, time, sqlite3, hashlib, threading, secrets
import jwt
from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
import agents
load_dotenv()
SECRET = os.getenv("JWT_SECRET", "change-me")
app = FastAPI(title="Wondervibe API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
DB = sqlite3.connect("wv.db", check_same_thread=False); lock = threading.Lock()
def q(sql, a=(), one=False):
    with lock:
        c = DB.execute(sql, a); DB.commit(); r = c.fetchall()
    return (r[0] if r else None) if one else r
q("create table if not exists users(email text primary key, pw text, credits int, yt text)")
q("create table if not exists projects(id text primary key, email text, data text)")

def hp(p, salt="wv"): return hashlib.pbkdf2_hmac("sha256", p.encode(), salt.encode(), 100000).hex()
def token(e): return jwt.encode({"e": e, "x": time.time() + 30*86400}, SECRET, "HS256")
def me(auth):
    try: return jwt.decode((auth or "").replace("Bearer ", ""), SECRET, ["HS256"])["e"]
    except Exception: raise HTTPException(401, "Login karo")

class Cred(BaseModel): email: str; password: str
class NewProject(BaseModel): niche: str; tone: str = "fun"; audience: str = "general"; language: str = "Hindi"

@app.post("/register")
def register(c: Cred):
    if q("select 1 from users where email=?", (c.email,), True): raise HTTPException(400, "Email pehle se hai")
    q("insert into users values(?,?,?,?)", (c.email, hp(c.password), 3, ""))  # 3 free credits
    return {"token": token(c.email)}
@app.post("/login")
def login(c: Cred):
    if not q("select 1 from users where email=? and pw=?", (c.email, hp(c.password)), True): raise HTTPException(401, "Galat email/password")
    return {"token": token(c.email)}
@app.get("/me")
def profile(authorization: str = Header(None)):
    e = me(authorization); u = q("select credits, yt from users where email=?", (e,), True)
    return {"email": e, "credits": u[0], "youtube": bool(u[1])}

def save(p): q("insert or replace into projects values(?,?,?)", (p["id"], p["email"], json.dumps(p)))

def pipeline(p):
    work = f"work/{p['id']}"; os.makedirs(work, exist_ok=True); ctx = p["ctx"]
    for n in agents.ORDER:
        t = p["tasks"][str(n)]; t["status"] = "running"; save(p)
        try: ctx["out"][n] = t["output"] = agents.run(n, ctx, work); t["status"] = "done"
        except Exception as ex:
            if n in (8, 9, 10, 11):  # media fail ho to baaki kaam chalta rahe
                ctx["out"][n] = t["output"] = f"SKIPPED: {ex}"; t["status"] = "done"
            else:
                t["status"] = "error"; t["output"] = str(ex); p["status"] = "error"
                q("update users set credits=credits+1 where email=?", (p["email"],))  # credit wapas
                save(p); return
        save(p)
    p["status"] = "awaiting_approval"; save(p)

@app.post("/projects")
def create(b: NewProject, authorization: str = Header(None)):
    e = me(authorization)
    if q("select credits from users where email=?", (e,), True)[0] < 1: raise HTTPException(402, "Credits khatam")
    q("update users set credits=credits-1 where email=?", (e,))
    pid = uuid.uuid4().hex[:8]
    p = {"id": pid, "email": e, "status": "running",
         "tasks": {str(n): {"name": agents.REGISTRY[n], "status": "pending", "output": ""} for n in agents.ORDER},
         "ctx": {"niche": b.niche, "out": {}, "brand": {"tone": b.tone, "audience": b.audience, "language": b.language}}}
    save(p); threading.Thread(target=pipeline, args=(p,), daemon=True).start(); return {"id": pid}

def load(pid, e):
    r = q("select data from projects where id=? and email=?", (pid, e), True)
    if not r: raise HTTPException(404)
    return json.loads(r[0])
@app.get("/projects/{pid}")
def get(pid: str, authorization: str = Header(None)):
    p = load(pid, me(authorization)); return {"id": pid, "status": p["status"], "tasks": p["tasks"]}

@app.get("/auth/youtube")  # app ye link browser mein kholti hai
def yt_start(t: str):
    from google_auth_oauthlib.flow import Flow
    f = flow(); url, _ = f.authorization_url(access_type="offline", prompt="consent", state=t); return RedirectResponse(url)
def flow():
    from google_auth_oauthlib.flow import Flow
    cfg = {"web": {"client_id": os.getenv("GOOGLE_CLIENT_ID"), "client_secret": os.getenv("GOOGLE_CLIENT_SECRET"),
           "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": "https://oauth2.googleapis.com/token"}}
    return Flow.from_client_config(cfg, ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"], redirect_uri=os.getenv("REDIRECT_URI"))
@app.get("/auth/callback")
def yt_cb(code: str, state: str):
    e = me(state); f = flow(); f.fetch_token(code=code)
    q("update users set yt=? where email=?", (f.credentials.to_json(), e)); return RedirectResponse(os.getenv("APP_URL", "/"))

@app.post("/projects/{pid}/approve")
def approve(pid: str, authorization: str = Header(None)):
    e = me(authorization); p = load(pid, e)
    if p["status"] != "awaiting_approval": raise HTTPException(400, "Abhi approve nahi ho sakta")
    yt = q("select yt from users where email=?", (e,), True)[0]; video = p["ctx"].get("video")
    if not yt: raise HTTPException(400, "Pehle YouTube connect karo")
    if not video: raise HTTPException(400, "Video file nahi bani (media keys check karo)")
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    svc = build("youtube", "v3", credentials=Credentials.from_authorized_user_info(json.loads(yt)))
    meta = str(p["ctx"]["out"].get(12, "")); title = (meta.splitlines() or ["Wondervibe video"])[0][:95] or "Wondervibe video"
    r = svc.videos().insert(part="snippet,status", body={"snippet": {"title": title, "description": meta[:4900]},
        "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False}}, media_body=MediaFileUpload(video)).execute()
    p["status"] = "published"; p["video_id"] = r["id"]; save(p); return {"video_id": r["id"], "privacy": "private"}

import hmac, requests
PLANS = {"starter": (49900, 10), "pro": (129900, 30)}  # (paise, credits) = Rs499/10, Rs1299/30
RZP = lambda: (os.getenv("RAZORPAY_KEY_ID", ""), os.getenv("RAZORPAY_KEY_SECRET", ""))

@app.post("/billing/link/{plan}")  # payment link banata hai, user browser mein pay karta hai
def pay_link(plan: str, authorization: str = Header(None)):
    e = me(authorization)
    if plan not in PLANS: raise HTTPException(400, "Plan galat")
    amt, cr = PLANS[plan]
    r = requests.post("https://api.razorpay.com/v1/payment_links", auth=RZP(), timeout=30, json={
        "amount": amt, "currency": "INR", "description": f"Wondervibe {cr} credits",
        "notes": {"email": e, "credits": str(cr)}, "callback_url": os.getenv("APP_URL", ""), "callback_method": "get"})
    if r.status_code != 200: raise HTTPException(502, "Razorpay error")
    return {"url": r.json()["short_url"]}

@app.post("/billing/webhook")  # Razorpay dashboard mein is URL par webhook lagao (event: payment_link.paid)
async def webhook(request: Request, x_razorpay_signature: str = Header(None)):
    body = await request.body()
    good = hmac.new(os.getenv("RAZORPAY_WEBHOOK_SECRET", "").encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(good, x_razorpay_signature or ""): raise HTTPException(400, "Bad signature")
    ev = json.loads(body)
    if ev.get("event") == "payment_link.paid":
        pl = ev["payload"]["payment_link"]["entity"]; pid = ev["payload"]["payment"]["entity"]["id"]
        if not q("select 1 from projects where id=?", ("pay_" + pid,), True):  # double credit se bachav
            q("insert into projects values(?,?,?)", ("pay_" + pid, "billing", "{}"))
            q("update users set credits=credits+? where email=?", (int(pl["notes"]["credits"]), pl["notes"]["email"]))
    return {"ok": True}

@app.get("/projects/{pid}/stats")  # Agent 15: asli YouTube numbers + AI analysis
def stats(pid: str, authorization: str = Header(None)):
    e = me(authorization); p = load(pid, e)
    if not p.get("video_id"): raise HTTPException(400, "Video abhi publish nahi hui")
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    yt = json.loads(q("select yt from users where email=?", (e,), True)[0])
    svc = build("youtube", "v3", credentials=Credentials.from_authorized_user_info(yt))
    st = svc.videos().list(part="statistics", id=p["video_id"]).execute()["items"][0]["statistics"]
    tip = agents.ask("Tum Wondervibe ka Analytics & Performance Agent ho. Hindi mein 3 chhote sudhar do.", f"Video stats: {st}\nTitle/desc: {str(p['ctx']['out'].get(12,''))[:500]}")
    return {"stats": st, "advice": tip}
