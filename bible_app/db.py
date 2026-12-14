"""Scripture (read-only KJV) and user annotations (notes, bookmarks, highlights, recordings, settings)."""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from PySide6.QtCore import QStandardPaths

CHAPTER_NOTE = 0  # verse_start/verse_end value of a note on a whole chapter
EXPORT_FORMAT = "verselens-annotations"
EXPORT_VERSION = 1

_scripture = None
_annotations = None


def bundled_db_path():
    return Path(__file__).resolve().parent.parent / "data" / "bible.db"


def user_db_path():
    base = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    base.mkdir(parents=True, exist_ok=True)
    return base / "annotations.db"


def recordings_dir():
    base = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)) / "recordings"
    base.mkdir(parents=True, exist_ok=True)
    return base


def scripture_conn():
    global _scripture
    if _scripture is None:
        _scripture = sqlite3.connect(f"file:{bundled_db_path()}?mode=ro", uri=True)
        _scripture.row_factory = sqlite3.Row
    return _scripture


def annotations_conn():
    global _annotations
    if _annotations is None:
        c = sqlite3.connect(user_db_path())
        c.row_factory = sqlite3.Row
        _create_annotation_tables(c)
        _migrate(c)
        _annotations = c
    return _annotations


def _create_annotation_tables(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS notes(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      book_number INTEGER NOT NULL, chapter INTEGER NOT NULL,
      verse_start INTEGER NOT NULL, verse_end INTEGER NOT NULL,
      note_text TEXT NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_notes_chapter ON notes(book_number, chapter);
    CREATE TABLE IF NOT EXISTS highlights(
      book_number INTEGER NOT NULL, chapter INTEGER NOT NULL, verse INTEGER NOT NULL,
      color TEXT NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY(book_number, chapter, verse)
    );
    CREATE TABLE IF NOT EXISTS bookmarks(
      book_number INTEGER NOT NULL, chapter INTEGER NOT NULL, verse INTEGER NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY(book_number, chapter, verse)
    );
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS recordings(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      file_name TEXT NOT NULL UNIQUE,          -- inside recordings_dir()
      title TEXT NOT NULL,
      book_number INTEGER, chapter INTEGER,    -- where the reader was when recording started
      duration_ms INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """)
    c.commit()


def _table_exists(c, name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _migrate(c):
    """Fold 0.1.x per-translation annotations (the *_v2 tables) into the KJV-only tables.

    Notes that existed for several translations of one verse are joined into one
    note so nothing is lost. The old tables are kept, untouched, as a fallback.
    """
    if c.execute("SELECT value FROM settings WHERE key='annotations_schema'").fetchone():
        return
    if _table_exists(c, "notes_v2"):
        merged = {}
        for r in c.execute("""SELECT book_number, chapter, verse, translation_code, note_text,
                                     created_at, updated_at FROM notes_v2
                              ORDER BY translation_code IS NOT NULL, translation_code"""):
            key = (r["book_number"], r["chapter"], r["verse"])
            text = r["note_text"].strip()
            if not text:
                continue
            if key in merged:
                m = merged[key]
                if text not in m["text"]:
                    m["text"] += f"\n\n[{r['translation_code']}] {text}"
                m["updated"] = max(m["updated"], r["updated_at"])
            else:
                merged[key] = dict(text=text, created=r["created_at"], updated=r["updated_at"])
        for (b, ch, v), m in merged.items():
            c.execute("""INSERT INTO notes(book_number, chapter, verse_start, verse_end, note_text,
                         created_at, updated_at) VALUES(?,?,?,?,?,?,?)""",
                      (b, ch, v, v, m["text"], m["created"], m["updated"]))
    if _table_exists(c, "highlights_v2"):
        # Prefer the translation-wide colour, then whichever was set last.
        c.execute("""INSERT OR IGNORE INTO highlights(book_number, chapter, verse, color, created_at)
                     SELECT book_number, chapter, verse, color, created_at FROM highlights_v2
                     ORDER BY translation_code IS NOT NULL, created_at DESC""")
    if _table_exists(c, "bookmarks_v2"):
        c.execute("""INSERT OR IGNORE INTO bookmarks(book_number, chapter, verse, created_at)
                     SELECT book_number, chapter, verse, MIN(created_at) FROM bookmarks_v2
                     GROUP BY book_number, chapter, verse""")
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('annotations_schema', '3')")
    c.commit()


# ----- scripture -----

def translation():
    return scripture_conn().execute("SELECT * FROM translation").fetchone()


def get_books():
    return scripture_conn().execute(
        "SELECT book_number, testament, name FROM canonical_books ORDER BY book_number").fetchall()


def book_names():
    return {int(r["book_number"]): r["name"] for r in get_books()}


def get_chapters(book_number):
    return [int(r[0]) for r in scripture_conn().execute(
        "SELECT DISTINCT chapter FROM verses WHERE book_number=? ORDER BY chapter", (book_number,))]


def get_chapter(book_number, chapter):
    return scripture_conn().execute("""
        SELECT v.book_number, v.chapter, v.verse, v.text, b.name AS book
        FROM verses v JOIN canonical_books b ON b.book_number=v.book_number
        WHERE v.book_number=? AND v.chapter=? ORDER BY v.verse
        """, (book_number, chapter)).fetchall()


def get_verses(book_number, chapter, start, end):
    return scripture_conn().execute(
        "SELECT verse, text FROM verses WHERE book_number=? AND chapter=? AND verse BETWEEN ? AND ? ORDER BY verse",
        (book_number, chapter, start, end)).fetchall()


HIT_OPEN, HIT_CLOSE = "\x01", "\x02"


def parse_query(text):
    """Words and "quoted phrases" from what the user typed, as lists of words."""
    terms = []
    for phrase, word in re.findall(r'"([^"]+)"|(\S+)', text):
        words = re.findall(r"\w+", phrase or word)
        if phrase and words:
            terms.append(words)
        else:
            terms.extend([w] for w in words)
    return terms


def _term_regex(words):
    # A single word matches the start of a word ("faith" finds "faithful"); a phrase
    # matches its words in order, the last one also by its start.
    body = r"\W+".join(re.escape(w) for w in words)
    return re.compile(r"\b" + body + r"\w*", re.IGNORECASE)


def _mark_hits(text, regex):
    """Wrap matches in HIT_OPEN/HIT_CLOSE, closing and reopening around the text's marker
    characters ([ ] italics, ‹ › words of Jesus) so the marks never straddle the HTML
    those become."""
    hit = [False] * len(text)
    for m in regex.finditer(text):
        for i in range(m.start(), m.end()):
            hit[i] = text[i] not in "[]‹›¶"
    out, inside = [], False
    for ch, h in zip(text, hit):
        if h != inside:
            out.append(HIT_OPEN if h else HIT_CLOSE)
            inside = h
        out.append(ch)
    if inside:
        out.append(HIT_CLOSE)
    return "".join(out)


def search_verses(text):
    """All verses matching every term, in Bible order; text_hl marks hits with HIT_OPEN/HIT_CLOSE.

    Plain SQL LIKE narrows the candidates, then regular expressions apply the word rules.
    (Android's SQLite has no FTS5, and the whole Bible is small enough to scan.)
    """
    terms = parse_query(text)
    if not terms:
        return []
    where = " AND ".join("v.text LIKE ?" for _ in terms)
    params = [f"%{' '.join(t) if len(t) == 1 else t[0]}%" for t in terms]
    rows = scripture_conn().execute(f"""
        SELECT v.book_number, b.name AS book, v.chapter, v.verse, v.text
        FROM verses v JOIN canonical_books b ON b.book_number=v.book_number
        WHERE {where} ORDER BY v.id
        """, params).fetchall()
    regexes = [_term_regex(t) for t in terms]
    combined = re.compile("|".join(f"(?:{r.pattern})" for r in regexes), re.IGNORECASE)
    results = []
    for r in rows:
        # Brackets mark the translators' added words; match across them as plain text.
        plain = r["text"].replace("[", "").replace("]", "")
        if all(rx.search(plain) for rx in regexes):
            results.append(dict(r) | {"text_hl": _mark_hits(r["text"], combined)})
    return results


# ----- annotations -----

def chapter_annotations(book_number, chapter):
    """Notes, highlights and bookmarks of one chapter.

    Returns (verse_notes, chapter_notes, highlights, bookmarks):
    verse_notes maps verse -> list of note rows covering it.
    """
    c = annotations_conn()
    verse_notes, chapter_notes = {}, []
    for n in c.execute("""SELECT * FROM notes WHERE book_number=? AND chapter=?
                          ORDER BY verse_start, verse_end""", (book_number, chapter)):
        if n["verse_start"] == CHAPTER_NOTE:
            chapter_notes.append(n)
            continue
        for v in range(n["verse_start"], n["verse_end"] + 1):
            verse_notes.setdefault(v, []).append(n)
    highlights = {r["verse"]: r["color"] for r in c.execute(
        "SELECT verse, color FROM highlights WHERE book_number=? AND chapter=?", (book_number, chapter))}
    bookmarks = {r["verse"] for r in c.execute(
        "SELECT verse FROM bookmarks WHERE book_number=? AND chapter=?", (book_number, chapter))}
    return verse_notes, chapter_notes, highlights, bookmarks


def get_note(note_id):
    return annotations_conn().execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()


def save_note(note_id, book_number, chapter, verse_start, verse_end, text):
    """Insert or update a note; an empty text deletes it. Returns the note id (None if deleted)."""
    c = annotations_conn()
    text = text.strip()
    if not text:
        if note_id:
            delete_note(note_id)
        return None
    if note_id:
        c.execute("""UPDATE notes SET book_number=?, chapter=?, verse_start=?, verse_end=?, note_text=?,
                     updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                  (book_number, chapter, verse_start, verse_end, text, note_id))
    else:
        note_id = c.execute("""INSERT INTO notes(book_number, chapter, verse_start, verse_end, note_text)
                               VALUES(?,?,?,?,?)""",
                            (book_number, chapter, verse_start, verse_end, text)).lastrowid
    c.commit()
    return note_id


def delete_note(note_id):
    c = annotations_conn()
    c.execute("DELETE FROM notes WHERE id=?", (note_id,))
    c.commit()


def all_notes():
    """Every note, most recently edited first."""
    return annotations_conn().execute(
        "SELECT * FROM notes ORDER BY updated_at DESC, id DESC").fetchall()


def all_bookmarks():
    return annotations_conn().execute(
        "SELECT * FROM bookmarks ORDER BY created_at DESC").fetchall()


def all_highlights():
    return annotations_conn().execute(
        "SELECT * FROM highlights ORDER BY book_number, chapter, verse").fetchall()


def set_highlight(book_number, chapter, verse, color):
    c = annotations_conn()
    if color:
        c.execute("""INSERT INTO highlights(book_number, chapter, verse, color) VALUES(?,?,?,?)
                     ON CONFLICT(book_number, chapter, verse) DO UPDATE SET color=excluded.color""",
                  (book_number, chapter, verse, color))
    else:
        c.execute("DELETE FROM highlights WHERE book_number=? AND chapter=? AND verse=?",
                  (book_number, chapter, verse))
    c.commit()


def toggle_bookmark(book_number, chapter, verse):
    c = annotations_conn()
    key = (book_number, chapter, verse)
    if c.execute("SELECT 1 FROM bookmarks WHERE book_number=? AND chapter=? AND verse=?", key).fetchone():
        c.execute("DELETE FROM bookmarks WHERE book_number=? AND chapter=? AND verse=?", key)
        result = False
    else:
        c.execute("INSERT INTO bookmarks(book_number, chapter, verse) VALUES(?,?,?)", key)
        result = True
    c.commit()
    return result


def get_setting(key, default=None):
    r = annotations_conn().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_setting(key, value):
    c = annotations_conn()
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)", (key, str(value)))
    c.commit()


# ----- sermon recordings -----

def add_recording(file_name, title, book_number, chapter):
    c = annotations_conn()
    rec_id = c.execute("INSERT INTO recordings(file_name, title, book_number, chapter) VALUES(?,?,?,?)",
                       (file_name, title, book_number, chapter)).lastrowid
    c.commit()
    return rec_id


def update_recording(rec_id, **fields):
    allowed = {"title", "duration_ms", "book_number", "chapter"}
    if not fields or not set(fields) <= allowed:
        raise ValueError(f"unknown recording fields: {set(fields) - allowed}")
    c = annotations_conn()
    c.execute(f"UPDATE recordings SET {', '.join(k + '=?' for k in fields)} WHERE id=?",
              (*fields.values(), rec_id))
    c.commit()


def get_recording(rec_id):
    return annotations_conn().execute("SELECT * FROM recordings WHERE id=?", (rec_id,)).fetchone()


def all_recordings():
    """Every recording whose audio file still exists, newest first."""
    folder = recordings_dir()
    rows = annotations_conn().execute("SELECT * FROM recordings ORDER BY created_at DESC, id DESC").fetchall()
    return [r for r in rows if (folder / r["file_name"]).exists()]


def delete_recording(rec_id):
    c = annotations_conn()
    r = get_recording(rec_id)
    if r:
        (recordings_dir() / r["file_name"]).unlink(missing_ok=True)
        c.execute("DELETE FROM recordings WHERE id=?", (rec_id,))
        c.commit()


# ----- backup and restore -----

def export_annotations():
    """All user data as a JSON-serialisable dict."""
    rows = lambda sql: [dict(r) for r in annotations_conn().execute(sql)]
    return {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "notes": rows("""SELECT book_number, chapter, verse_start, verse_end, note_text, created_at, updated_at
                         FROM notes ORDER BY id"""),
        "bookmarks": rows("SELECT book_number, chapter, verse, created_at FROM bookmarks"),
        "highlights": rows("SELECT book_number, chapter, verse, color, created_at FROM highlights"),
    }


def import_annotations(data):
    """Merge a backup made by export_annotations(). Returns counts of what was added."""
    if not isinstance(data, dict) or data.get("format") != EXPORT_FORMAT:
        raise ValueError("This file is not a VerseLens backup.")
    c = annotations_conn()
    added = {"notes": 0, "bookmarks": 0, "highlights": 0}
    for n in data.get("notes", []):
        key = (int(n["book_number"]), int(n["chapter"]), int(n["verse_start"]), int(n["verse_end"]))
        text = str(n["note_text"]).strip()
        if not text:
            continue
        same = c.execute("""SELECT 1 FROM notes WHERE book_number=? AND chapter=? AND verse_start=?
                            AND verse_end=? AND note_text=?""", key + (text,)).fetchone()
        if same:
            continue
        c.execute("""INSERT INTO notes(book_number, chapter, verse_start, verse_end, note_text, created_at, updated_at)
                     VALUES(?,?,?,?,?,COALESCE(?,CURRENT_TIMESTAMP),COALESCE(?,CURRENT_TIMESTAMP))""",
                  key + (text, n.get("created_at"), n.get("updated_at")))
        added["notes"] += 1
    for b in data.get("bookmarks", []):
        cur = c.execute("""INSERT OR IGNORE INTO bookmarks(book_number, chapter, verse, created_at)
                           VALUES(?,?,?,COALESCE(?,CURRENT_TIMESTAMP))""",
                        (int(b["book_number"]), int(b["chapter"]), int(b["verse"]), b.get("created_at")))
        added["bookmarks"] += cur.rowcount
    for h in data.get("highlights", []):
        cur = c.execute("""INSERT OR IGNORE INTO highlights(book_number, chapter, verse, color, created_at)
                           VALUES(?,?,?,?,COALESCE(?,CURRENT_TIMESTAMP))""",
                        (int(h["book_number"]), int(h["chapter"]), int(h["verse"]), str(h["color"]),
                         h.get("created_at")))
        added["highlights"] += cur.rowcount
    c.commit()
    return added


def export_json():
    return json.dumps(export_annotations(), indent=1, ensure_ascii=False)
