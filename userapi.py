import hashlib, hmac, json, os, time
from urllib.parse import parse_qsl
from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from pydantic import BaseModel
import db

r = APIRouter(prefix="/u")

def user(x_init: str = Header("")):
    """Telegram initData imzosini tekshiradi (DEV=1 bo'lsa 'dev:<id>' ruxsat)."""
    if os.getenv("DEV") and x_init.startswith("dev:"):
        return {"id": int(x_init[4:]), "first_name": "Dev"}
    d = dict(parse_qsl(x_init))
    h = d.pop("hash", "")
    key = hmac.new(b"WebAppData", os.getenv("BOT_TOKEN", "").encode(), hashlib.sha256).digest()
    s = "\n".join(f"{k}={v}" for k, v in sorted(d.items()))
    ok = h and hmac.compare_digest(hmac.new(key, s.encode(), hashlib.sha256).hexdigest(), h)
    if not ok or time.time() - int(d.get("auth_date", 0)) > 86400 or "user" not in d:
        raise HTTPException(401)
    return json.loads(d["user"])

def own(aid, u):
    a = db.q("SELECT * FROM attempts WHERE id=%s AND tg_id=%s", aid, u["id"])
    if not a:
        raise HTTPException(404)
    return a[0]

class Start(BaseModel): bank_id: int; n: int = 0
class Ans(BaseModel): aid: int; pos: int; i: int

@r.get("/banks")
async def banks(u=Depends(user)):
    name = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip()
    db.x("INSERT INTO users(tg_id,name,username) VALUES(%s,%s,%s) ON CONFLICT(tg_id) DO UPDATE SET name=excluded.name, username=excluded.username",
         u["id"], name, u.get("username"))
    return {"default": int(db.get("default_count", 20)),
            "banks": db.q("SELECT b.id, b.name, b.owner IS NOT NULL AS mine, COUNT(q.id) n FROM banks b JOIN questions q ON q.bank_id=b.id WHERE b.owner=%s OR (b.owner IS NULL AND b.active=1) GROUP BY b.id ORDER BY mine DESC, b.id DESC", u["id"]),
            "history": db.q("SELECT score, total FROM attempts WHERE tg_id=%s AND done=1 ORDER BY id DESC LIMIT 5", u["id"]),
            "stats": db.q("SELECT COUNT(*) tests, ROUND(AVG(100.0*score/total)) avg FROM attempts WHERE tg_id=%s AND done=1", u["id"])[0]}

@r.post("/start")
async def start(b: Start, u=Depends(user)):
    if not db.q("SELECT 1 FROM banks WHERE id=%s AND (owner=%s OR (owner IS NULL AND active=1))", b.bank_id, u["id"]):
        raise HTTPException(404, "Bank topilmadi")
    aid = db.new_attempt(u["id"], b.bank_id, max(0, b.n))
    if not aid:
        raise HTTPException(404, "Savollar yo'q")
    return {"aid": aid}

@r.get("/q/{aid}/{pos}")
async def question(aid: int, pos: int, u=Depends(user)):
    a = own(aid, u)
    row = db.q("SELECT q.*, aq.perm FROM aq JOIN questions q ON q.id=aq.qid WHERE aq.attempt_id=%s AND aq.pos=%s", aid, pos)
    if not row:
        raise HTTPException(404)
    p = json.loads(row[0]["perm"])
    ch = db.q("SELECT chosen FROM aq WHERE attempt_id=%s AND pos=%s", aid, pos)[0]["chosen"]
    out = {"total": a["total"], "text": row[0]["text"], "options": [row[0]["o%d" % k] for k in p], "chosen": None, "right": None}
    if ch is not None:  # oldin javob berilgan bo'lsa, orqaga qaytganda holatni qaytaramiz
        out["chosen"], out["right"] = p.index(ch), p.index(0)
    return out

@r.get("/quiz/{aid}")
async def quiz(aid: int, u=Depends(user)):
    """Butun testni bitta so'rovda beradi (tez ishlashi uchun). To'g'ri javob faqat javob berilgan savollar uchun qaytadi."""
    a = own(aid, u)
    rows = db.q("SELECT q.text, q.o0, q.o1, q.o2, q.o3, aq.perm, aq.chosen FROM aq JOIN questions q ON q.id=aq.qid WHERE aq.attempt_id=%s ORDER BY aq.pos", aid)
    out = []
    for w in rows:
        p = json.loads(w["perm"])
        d = {"text": w["text"], "options": [w["o%d" % k] for k in p], "chosen": None, "right": None}
        if w["chosen"] is not None:
            d["chosen"], d["right"] = p.index(w["chosen"]), p.index(0)
        out.append(d)
    return {"total": a["total"], "q": out}

@r.post("/a")
async def answer(b: Ans, u=Depends(user)):
    own(b.aid, u)
    row = db.q("SELECT perm, chosen FROM aq WHERE attempt_id=%s AND pos=%s", b.aid, b.pos)
    if not row or row[0]["chosen"] is not None or not 0 <= b.i <= 3:
        raise HTTPException(400)
    p = json.loads(row[0]["perm"])
    db.x("UPDATE aq SET chosen=%s WHERE attempt_id=%s AND pos=%s", p[b.i], b.aid, b.pos)
    if p[b.i] == 0:
        db.x("UPDATE attempts SET score=score+1 WHERE id=%s", b.aid)
    return {"right": p.index(0)}

@r.get("/result/{aid}")
async def result(aid: int, u=Depends(user)):
    a = own(aid, u)
    db.x("UPDATE attempts SET done=1 WHERE id=%s", aid)
    wrong = db.q("SELECT q.text, q.o0 AS correct, (aq.chosen IS NULL) AS skipped FROM aq JOIN questions q ON q.id=aq.qid WHERE aq.attempt_id=%s AND (aq.chosen IS NULL OR aq.chosen!=0) ORDER BY aq.pos", aid)
    return {"score": a["score"], "total": a["total"], "wrong": wrong, "skipped": sum(1 for w in wrong if w["skipped"])}

@r.post("/upload")
async def upload(file: UploadFile = File(...), u=Depends(user)):
    try:
        bid, n, _ = db.import_docx(await file.read(), "", file.filename, u["id"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"id": bid, "n": n}

@r.delete("/banks/{bid}")
async def delete_bank(bid: int, u=Depends(user)):
    if db.q("SELECT 1 FROM banks WHERE id=%s AND owner=%s", bid, u["id"]):
        db.x("DELETE FROM questions WHERE bank_id=%s", bid)
        db.x("DELETE FROM banks WHERE id=%s", bid)
    return {}
