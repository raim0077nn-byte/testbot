import asyncio, hmac, io, os, secrets
from contextlib import asynccontextmanager
from aiogram import Bot, Dispatcher
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
import bot as botmod
import db
from docparse import parse_docx

TOKENS = set()
bot = Bot(os.environ["BOT_TOKEN"]) if os.getenv("BOT_TOKEN") else None

@asynccontextmanager
async def life(_):
    task = None
    if bot:
        dp = Dispatcher()
        dp.include_router(botmod.r)
        # Set menu button
        url = os.getenv("WEBAPP_URL", "")
        if url.startswith("https"):
            from aiogram.types import MenuButtonWebApp, WebAppInfo
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text="Testni ochish", web_app=WebAppInfo(url=url.rstrip("/") + "/app"))
            )
        task = asyncio.create_task(dp.start_polling(bot))
    yield
    if task:
        task.cancel()

app = FastAPI(lifespan=life)

def auth(x_token: str = Header("")):
    if x_token not in TOKENS:
        raise HTTPException(401)

A = [Depends(auth)]

class Login(BaseModel): password: str
class Qn(BaseModel): text: str; o0: str; o1: str; o2: str; o3: str
class BankPatch(BaseModel): name: str | None = None; active: int | None = None
class Settings(BaseModel): default_count: int
class Msg(BaseModel): text: str

@app.get("/")
def index():
    return FileResponse("admin.html")

@app.post("/api/login")
def login(b: Login):
    pw = os.getenv("ADMIN_PASSWORD", "")
    if not pw or not hmac.compare_digest(b.password, pw):
        raise HTTPException(401)
    t = secrets.token_hex(16)
    TOKENS.add(t)
    return {"token": t}

@app.get("/api/stats", dependencies=A)
def stats():
    return db.q("""SELECT (SELECT COUNT(*) FROM users) users, (SELECT COUNT(*) FROM banks) banks,
      (SELECT COUNT(*) FROM questions) questions, (SELECT COUNT(*) FROM attempts WHERE done=1) attempts,
      (SELECT ROUND(AVG(100.0*score/total)) FROM attempts WHERE done=1) avg""")[0]

@app.get("/api/banks", dependencies=A)
def banks():
    return db.q("SELECT b.*, COUNT(q.id) n FROM banks b LEFT JOIN questions q ON q.bank_id=b.id WHERE b.owner IS NULL GROUP BY b.id ORDER BY b.id DESC")

@app.post("/api/banks", dependencies=A)
async def upload(name: str = Form(""), file: UploadFile = File(...)):
    try:
        bid, n, skipped = db.import_docx(await file.read(), name, file.filename)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"id": bid, "added": n, "skipped": skipped}

@app.patch("/api/banks/{i}", dependencies=A)
def patch_bank(i: int, b: BankPatch):
    if b.name is not None:
        db.x("UPDATE banks SET name=%s WHERE id=%s", b.name, i)
    if b.active is not None:
        db.x("UPDATE banks SET active=%s WHERE id=%s", b.active, i)
    return {}

@app.delete("/api/banks/{i}", dependencies=A)
def del_bank(i: int):
    db.x("DELETE FROM questions WHERE bank_id=%s", i)
    db.x("DELETE FROM banks WHERE id=%s", i)
    return {}

@app.get("/api/banks/{i}/questions", dependencies=A)
def questions(i: int):
    return db.q("SELECT * FROM questions WHERE bank_id=%s ORDER BY id", i)

@app.put("/api/questions/{i}", dependencies=A)
def put_q(i: int, b: Qn):
    db.x("UPDATE questions SET text=%s, o0=%s, o1=%s, o2=%s, o3=%s WHERE id=%s", b.text, b.o0, b.o1, b.o2, b.o3, i)
    return {}

@app.delete("/api/questions/{i}", dependencies=A)
def del_q(i: int):
    db.x("DELETE FROM questions WHERE id=%s", i)
    return {}

@app.get("/api/users", dependencies=A)
def users():
    return db.q("""SELECT u.*, COUNT(a.id) tests, ROUND(AVG(100.0*a.score/a.total)) avg FROM users u
      LEFT JOIN attempts a ON a.tg_id=u.tg_id AND a.done=1 GROUP BY u.tg_id ORDER BY u.joined DESC""")

@app.get("/api/settings", dependencies=A)
def get_settings():
    return {"default_count": int(db.get("default_count", 20))}

@app.put("/api/settings", dependencies=A)
def put_settings(s: Settings):
    db.put("default_count", max(1, s.default_count))
    return {}

@app.post("/api/broadcast", dependencies=A)
async def broadcast(m: Msg):
    if not bot:
        raise HTTPException(400, "BOT_TOKEN sozlanmagan")
    sent = 0
    for u in db.q("SELECT tg_id FROM users"):
        try:
            await bot.send_message(u["tg_id"], m.text)
            sent += 1
        except Exception:
            pass
        await asyncio.sleep(0.05)
    return {"sent": sent}

import userapi
app.include_router(userapi.r)

@app.get("/app")
def user_page():
    return FileResponse("user.html")
