"""Build the KJV-only data/bible.db from a multi-translation database.

    python tools/make_kjv_db.py SOURCE.db data/bible.db

Keeps the KJV verses, the book list and the KJV translation row. There is no
full-text index: Android's SQLite lacks FTS5, so the app searches with LIKE and
regular expressions instead (see bible_app/db.py).
"""
import sqlite3
import sys
from pathlib import Path


def main(src, dst):
    dst = Path(dst)
    if dst.exists():
        dst.unlink()
    out = sqlite3.connect(dst)
    out.execute("ATTACH DATABASE ? AS src", (str(src),))
    kjv = out.execute("SELECT id FROM src.translations WHERE code='KJV'").fetchone()
    if not kjv:
        sys.exit("source database has no KJV translation")
    out.executescript("""
    CREATE TABLE canonical_books(
        book_number INTEGER PRIMARY KEY,
        testament TEXT NOT NULL,
        name TEXT NOT NULL UNIQUE
    );
    CREATE TABLE translation(
        code TEXT NOT NULL, name TEXT NOT NULL, rights TEXT, source_filename TEXT
    );
    CREATE TABLE verses(
        id INTEGER PRIMARY KEY,
        book_number INTEGER NOT NULL REFERENCES canonical_books(book_number),
        chapter INTEGER NOT NULL,
        verse INTEGER NOT NULL,
        text TEXT NOT NULL,
        UNIQUE(book_number, chapter, verse)
    );
    """)
    out.execute("INSERT INTO canonical_books SELECT book_number, testament, name FROM src.canonical_books")
    out.execute("""INSERT INTO translation SELECT code, name, rights, source_filename
                   FROM src.translations WHERE id=?""", kjv)
    out.execute("""INSERT INTO verses(book_number, chapter, verse, text)
                   SELECT book_number, chapter, verse, text_clean FROM src.verses
                   WHERE translation_id=? ORDER BY book_number, chapter, verse""", kjv)
    out.commit()
    out.execute("DETACH DATABASE src")
    out.execute("VACUUM")
    n = out.execute("SELECT count(*) FROM verses").fetchone()[0]
    out.close()
    print(f"{dst}: {n} verses, {dst.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
