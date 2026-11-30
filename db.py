import io, json, os, random
import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

# PostgreSQL connection pool
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/testbot")

try:
    pool = ThreadedConnectionPool(1, 20, DATABASE_URL)
except Exception as e:
    print(f"PostgreSQL connection error: {e}")
    print(f"DATABASE_URL: {DATABASE_URL}")
    raise

def get_conn():
    return pool.getconn()

def put_conn(conn):
    pool.putconn(conn)

# Initialize database schema
def init_db():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS banks(
                    id SERIAL PRIMARY KEY,
                    name TEXT,
                    active INT DEFAULT 1,
                    created TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    owner BIGINT
                );

                CREATE TABLE IF NOT EXISTS questions(
                    id SERIAL PRIMARY KEY,
                    bank_id INT REFERENCES banks(id) ON DELETE CASCADE,
                    text TEXT,
                    o0 TEXT,
                    o1 TEXT,
                    o2 TEXT,
                    o3 TEXT
                );

                CREATE TABLE IF NOT EXISTS users(
                    tg_id BIGINT PRIMARY KEY,
                    name TEXT,
                    username TEXT,
                    joined TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS attempts(
                    id SERIAL PRIMARY KEY,
                    tg_id BIGINT,
                    bank_id INT,
                    total INT,
                    score INT DEFAULT 0,
                    done INT DEFAULT 0,
                    started TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS aq(
                    attempt_id INT REFERENCES attempts(id) ON DELETE CASCADE,
                    pos INT,
                    qid INT,
                    perm TEXT,
                    chosen INT,
                    PRIMARY KEY(attempt_id, pos)
                );

                CREATE TABLE IF NOT EXISTS settings(
                    k TEXT PRIMARY KEY,
                    v TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_questions_bank ON questions(bank_id);
                CREATE INDEX IF NOT EXISTS idx_attempts_tg ON attempts(tg_id);
                CREATE INDEX IF NOT EXISTS idx_banks_owner ON banks(owner);
            """)
            conn.commit()
    finally:
        put_conn(conn)

# Initialize on import
init_db()

def q(sql, *a):
    """SELECT va INSERT ... RETURNING uchun. Natijani qaytaradi va COMMIT qiladi."""
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, a)
            rows = [dict(r) for r in cur.fetchall()] if cur.description else []
        conn.commit()  # avval commit yo'q edi -> INSERT ... RETURNING bekor bo'lib ketardi
        return rows
    except Exception:
        conn.rollback()
        raise
    finally:
        put_conn(conn)

def x(sql, *a):
    """INSERT/UPDATE/DELETE uchun. RETURNING bo'lsa birinchi ustunni qaytaradi."""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, a)
            res = cur.fetchone()[0] if cur.description else None
        conn.commit()
        return res
    except Exception:
        conn.rollback()
        raise
    finally:
        put_conn(conn)

def get(k, d):
    r = q("SELECT v FROM settings WHERE k=%s", k)
    return r[0]["v"] if r else d

def put(k, v):
    x("INSERT INTO settings(k, v) VALUES(%s, %s) ON CONFLICT(k) DO UPDATE SET v=EXCLUDED.v", k, str(v))

def new_attempt(tg, bid, n):
    qs = q("SELECT id FROM questions WHERE bank_id=%s", bid)
    random.shuffle(qs)
    qs = qs[: n or len(qs)]
    if not qs:
        return None
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO attempts(tg_id, bank_id, total) VALUES(%s, %s, %s) RETURNING id", (tg, bid, len(qs)))
            aid = cur.fetchone()[0]
            rows = []
            for i, r in enumerate(qs):
                p = [0, 1, 2, 3]
                random.shuffle(p)
                rows.append((aid, i, r["id"], json.dumps(p)))
            cur.executemany("INSERT INTO aq(attempt_id, pos, qid, perm) VALUES(%s, %s, %s, %s)", rows)
        conn.commit()
        return aid
    except Exception:
        conn.rollback()
        raise
    finally:
        put_conn(conn)

def import_docx(data, name, filename, owner=None):
    from docparse import parse_docx

    if not filename.lower().endswith(".docx"):
        raise ValueError("Faqat .docx fayl qabul qilinadi")
    if len(data) > 5_000_000:
        raise ValueError("Fayl 5 MB dan katta")
    if owner is not None and q("SELECT COUNT(*) as n FROM banks WHERE owner=%s", owner)[0]["n"] >= 20:
        raise ValueError("20 ta fayl limitiga yetdingiz. Eskisini Mini App ichidan o'chiring")
    try:
        rows, skipped = parse_docx(io.BytesIO(data))
    except Exception:
        raise ValueError("Faylni o'qib bo'lmadi")
    if not rows:
        raise ValueError("Savol topilmadi. Jadval kerak: savol va 4 variant, birinchisi to'g'ri javob")

    bank_name = ((name or filename.rsplit(".", 1)[0]).strip() or "Test")[:80]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO banks(name, owner) VALUES(%s, %s) RETURNING id", (bank_name, owner))
            bid = cur.fetchone()[0]
            cur.executemany("INSERT INTO questions(bank_id, text, o0, o1, o2, o3) VALUES(%s, %s, %s, %s, %s, %s)", [(bid, *r) for r in rows])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        put_conn(conn)
    return bid, len(rows), skipped
