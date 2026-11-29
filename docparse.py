import re
import docx

def norm(s):
    for a in "ʼʻ’‘`´":
        s = s.replace(a, "'")
    return re.sub(r"\s+", " ", s.replace("*", "")).strip()

def parse_docx(f):
    """5 ustunli jadval: savol | to'g'ri javob (A) | 3 ta noto'g'ri. -> (qatorlar, o'tkazilgan)"""
    rows, seen, skipped = [], set(), 0
    for t in docx.Document(f).tables:
        for r in t.rows:
            c = [norm(x.text) for x in r.cells][:5]
            if len(c) < 5 or not all(c) or c[0] in seen:
                skipped += 1
                continue
            seen.add(c[0])
            rows.append(tuple(c))
    return rows, skipped
