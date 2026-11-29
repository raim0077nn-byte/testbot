import io, json, os, random
from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import InlineKeyboardButton as Btn, InlineKeyboardMarkup as KB, WebAppInfo, KeyboardButton, ReplyKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
import db

r = Router()
L = "ABCD"
ADMINS = {int(i) for i in os.getenv("ADMIN_IDS", "").split(",") if i.strip()}

def get_menu_keyboard():
    url = os.getenv("WEBAPP_URL", "")
    if url.startswith("https"):
        return ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="📝 Testni ochish", web_app=WebAppInfo(url=url.rstrip("/") + "/app"))]],
            resize_keyboard=True
        )
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📝 Testni ochish")]],
        resize_keyboard=True
    )

@r.message(CommandStart())
async def start(m):
    reg(m.from_user)
    url = os.getenv("WEBAPP_URL", "")
    menu_kb = get_menu_keyboard()
    if url.startswith("https"):
        return await m.answer(f"Salom, {m.from_user.first_name}! Testni ochish uchun tugmani bosing. Word (.docx) fayl yuborsangiz, u ham testga aylanadi.", reply_markup=menu_kb)
    banks = db.q("SELECT b.id, b.name, COUNT(q.id) n FROM banks b JOIN questions q ON q.bank_id=b.id WHERE b.active=1 AND b.owner IS NULL GROUP BY b.id")
    if not banks:
        return await m.answer("Hozircha testlar yo'q.", reply_markup=menu_kb)
    kb = InlineKeyboardBuilder()
    for b in banks:
        kb.button(text=f"{b['name']} ({b['n']})", callback_data=f"b:{b['id']}")
    await m.answer("Testni tanlang:", reply_markup=kb.adjust(1).as_markup())
    await m.answer("Menyudan ham ochishingiz mumkin 👇", reply_markup=menu_kb)

@r.message(F.text == "📝 Testni ochish")
async def menu_test(m):
    url = os.getenv("WEBAPP_URL", "")
    if url.startswith("https"):
        return
    banks = db.q("SELECT b.id, b.name, COUNT(q.id) n FROM banks b JOIN questions q ON q.bank_id=b.id WHERE b.active=1 AND b.owner IS NULL GROUP BY b.id")
    if not banks:
        return await m.answer("Hozircha testlar yo'q.")
    kb = InlineKeyboardBuilder()
    for b in banks:
        kb.button(text=f"{b['name']} ({b['n']})", callback_data=f"b:{b['id']}")
    await m.answer("Testni tanlang:", reply_markup=kb.adjust(1).as_markup())

@r.message(Command("stats"))
async def stats(m):
    rows = db.q("SELECT score, total FROM attempts WHERE tg_id=? AND done=1 ORDER BY id DESC LIMIT 5", m.from_user.id)
    await m.answer("\n".join(f"{x['score']}/{x['total']} ({round(100 * x['score'] / x['total'])}%)" for x in rows) or "Hali test topshirmagansiz.")

@r.message(Command("admin"))
async def admin(m):
    url = os.getenv("WEBAPP_URL", "")
    if m.from_user.id not in ADMINS:
        return await m.answer("Ruxsat yo'q.")
    if not url.startswith("https"):
        return await m.answer("WEBAPP_URL (https) sozlanmagan.")
    await m.answer("Boshqaruv paneli:", reply_markup=KB(inline_keyboard=[[Btn(text="Ochish", web_app=WebAppInfo(url=url))]]))

@r.callback_query(F.data.startswith("b:"))
async def pick(c):
    bid, d = int(c.data[2:]), int(db.get("default_count", 20))
    kb = InlineKeyboardBuilder()
    for n in sorted({10, d, 50, 0}, key=lambda v: v or 10**9):
        kb.button(text="Hammasi" if n == 0 else str(n), callback_data=f"s:{bid}:{n}")
    await c.message.edit_text("Nechta savol?", reply_markup=kb.adjust(4).as_markup())
    await c.answer()

@r.callback_query(F.data.startswith("s:"))
async def begin(c):
    _, bid, n = c.data.split(":")
    qs = db.q("SELECT id FROM questions WHERE bank_id=?", int(bid))
    random.shuffle(qs)
    qs = qs[: int(n) or len(qs)]
    if not qs:
        return await c.answer("Savollar yo'q", show_alert=True)
    aid = db.x("INSERT INTO attempts(tg_id,bank_id,total) VALUES(?,?,?)", c.from_user.id, int(bid), len(qs))
    for i, qq in enumerate(qs):
        p = [0, 1, 2, 3]
        random.shuffle(p)  # o0 = to'g'ri javob; joyi har safar aralashadi
        db.x("INSERT INTO aq(attempt_id,pos,qid,perm) VALUES(?,?,?,?)", aid, i, qq["id"], json.dumps(p))
    await show(c.message, aid, 0)
    await c.answer()

async def show(msg, aid, pos):
    a = db.q("SELECT total FROM attempts WHERE id=?", aid)[0]
    if pos >= a["total"]:
        return await finish(msg, aid)
    row = db.q("SELECT q.*, aq.perm FROM aq JOIN questions q ON q.id=aq.qid WHERE aq.attempt_id=? AND aq.pos=?", aid, pos)[0]
    p = json.loads(row["perm"])
    text = f"Savol {pos + 1}/{a['total']}\n\n{row['text']}\n\n" + "\n\n".join(f"{L[i]}) {row['o%d' % k]}" for i, k in enumerate(p))
    kb = InlineKeyboardBuilder()
    for i in range(4):
        kb.button(text=L[i], callback_data=f"a:{aid}:{pos}:{i}")
    await msg.edit_text(text, reply_markup=kb.adjust(4).as_markup())

@r.callback_query(F.data.startswith("a:"))
async def answer(c):
    aid, pos, i = map(int, c.data[2:].split(":"))
    row = db.q("SELECT aq.perm, aq.chosen, a.tg_id FROM aq JOIN attempts a ON a.id=aq.attempt_id WHERE aq.attempt_id=? AND aq.pos=?", aid, pos)
    if not row or row[0]["tg_id"] != c.from_user.id or row[0]["chosen"] is not None:
        return await c.answer()
    k = json.loads(row[0]["perm"])[i]
    db.x("UPDATE aq SET chosen=? WHERE attempt_id=? AND pos=?", k, aid, pos)
    if k == 0:
        db.x("UPDATE attempts SET score=score+1 WHERE id=?", aid)
    await c.answer("✅" if k == 0 else "❌")
    await show(c.message, aid, pos + 1)

async def finish(msg, aid):
    a = db.q("SELECT * FROM attempts WHERE id=?", aid)[0]
    db.x("UPDATE attempts SET done=1 WHERE id=?", aid)
    wrong = db.q("SELECT q.text, q.o0 FROM aq JOIN questions q ON q.id=aq.qid WHERE aq.attempt_id=? AND aq.chosen!=0 ORDER BY aq.pos", aid)
    await msg.edit_text(f"Natija: {a['score']}/{a['total']} ({round(100 * a['score'] / a['total'])}%)\nQayta boshlash: /start")
    buf = "Xatolar:\n\n" if wrong else ""
    for w in wrong:
        s = f"❌ {w['text']}\n✅ {w['o0']}\n\n"
        if len(buf) + len(s) > 3800:
            await msg.answer(buf)
            buf = ""
        buf += s
    if buf:
        await msg.answer(buf)

def reg(u):
    db.x("INSERT INTO users(tg_id,name,username) VALUES(?,?,?) ON CONFLICT(tg_id) DO UPDATE SET name=excluded.name, username=excluded.username",
         u.id, u.full_name, u.username)

@r.message(F.document)
async def doc(m):
    d = m.document
    if not (d.file_name or "").lower().endswith(".docx"):
        return await m.answer("Faqat Word (.docx) fayl yuboring.")
    if (d.file_size or 0) > 5_000_000:
        return await m.answer("Fayl 5 MB dan katta.")
    reg(m.from_user)
    buf = io.BytesIO()
    await m.bot.download(d, destination=buf)
    try:
        bid, n, _ = db.import_docx(buf.getvalue(), "", d.file_name, m.from_user.id)
    except ValueError as e:
        return await m.answer(str(e))
    url = os.getenv("WEBAPP_URL", "")
    btn = Btn(text="Testni boshlash", web_app=WebAppInfo(url=f"{url.rstrip('/')}/app?b={bid}")) if url.startswith("https") else Btn(text="Testni boshlash", callback_data=f"b:{bid}")
    await m.answer(f"{n} ta savol topildi. Test tayyor, Mini App ichida ham ko'rinadi.", reply_markup=KB(inline_keyboard=[[btn]]))
