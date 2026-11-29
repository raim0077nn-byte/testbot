import io, json, os, random, sqlite3, threading
from docparse import parse_docx

c = sqlite3.connect(os.getenv("DB_PATH", "data.db"), check_same_thread=False)
c.row_factory = sqlite3.Row
L = threading.RLock()
c.executescript("""
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS banks(id INTEGER PRIMARY KEY, name TEXT, active INT DEFAULT 1, created TEXT DEFAULT CURRENT_TIMESTAMP, owner INT);
CREATE TABLE IF NOT EXISTS questions(id INTEGER PRIMARY KEY, bank_id INT, text TEXT, o0 TEXT, o1 TEXT, o2 TEXT, o3 TEXT);
CREATE TABLE IF NOT EXISTS users(tg_id INTEGER PRIMARY KEY, name TEXT, username TEXT, joined TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS attempts(id INTEGER PRIMARY KEY, tg_id INT, bank_id INT, total INT, score INT DEFAULT 0, done INT DEFAULT 0, started TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS aq(attempt_id INT, pos INT, qid INT, perm TEXT, chosen INT, PRIMARY KEY(attempt_id, pos));
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
""")
try:
    c.execute("ALTER TABLE banks ADD COLUMN owner INT")  # eski bazalar uchun
except sqlite3.OperationalError:
    pass

def q(sql, *a):
    with L:
        return [dict(r) for r in c.execute(sql, a).fetchall()]

def x(sql, *a):
    with L:
        cur = c.execute(sql, a)
        c.commit()
        return cur.lastrowid

def get(k, d):
    r = q("SELECT v FROM settings WHERE k=?", k)
    return r[0]["v"] if r else d

def put(k, v):
    x("INSERT INTO settings VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, str(v))

def new_attempt(tg, bid, n):
    qs = q("SELECT id FROM questions WHERE bank_id=?", bid)
    random.shuffle(qs)
    qs = qs[: n or len(qs)]
    if not qs:
        return None
    aid = x("INSERT INTO attempts(tg_id,bank_id,total) VALUES(?,?,?)", tg, bid, len(qs))
    rows = []
    for i, r in enumerate(qs):
        p = [0, 1, 2, 3]
        random.shuffle(p)  # o0 = to'g'ri javob; joyi har safar aralashadi
        rows.append((aid, i, r["id"], json.dumps(p)))
    with L:
        c.executemany("INSERT INTO aq(attempt_id,pos,qid,perm) VALUES(?,?,?,?)", rows)
        c.commit()
    return aid

def import_docx(data, name, filename, owner=None):
    if not filename.lower().endswith(".docx"):
        raise ValueError("Faqat .docx fayl qabul qilinadi")
    if len(data) > 5_000_000:
        raise ValueError("Fayl 5 MB dan katta")
    if owner is not None and q("SELECT COUNT(*) n FROM banks WHERE owner=?", owner)[0]["n"] >= 20:
        raise ValueError("20 ta fayl limitiga yetdingiz. Eskisini Mini App ichidan o'chiring")
    try:
        rows, skipped = parse_docx(io.BytesIO(data))
    except Exception:
        raise ValueError("Faylni o'qib bo'lmadi")
    if not rows:
        raise ValueError("Savol topilmadi. Jadval kerak: savol va 4 variant, birinchisi to'g'ri javob")
    bid = x("INSERT INTO banks(name,owner) VALUES(?,?)", ((name or filename.rsplit(".", 1)[0]).strip() or "Test")[:80], owner)
    with L:
        c.executemany("INSERT INTO questions(bank_id,text,o0,o1,o2,o3) VALUES(?,?,?,?,?,?)", [(bid, *r) for r in rows])
        c.commit()
    return bid, len(rows), skipped
