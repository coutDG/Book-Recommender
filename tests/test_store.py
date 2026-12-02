import sqlite3

from src.store import search_books


def test_search_escapes_wildcards_and_filters_contributors():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE books (book_id TEXT, work_id TEXT, title TEXT, author_names TEXT, authors TEXT, description TEXT, genres TEXT, isbn10 TEXT, isbn13 TEXT, publication_year INTEGER, average_rating REAL, ratings_count INTEGER, image_url TEXT)")
    db.executemany("INSERT INTO books VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
        ("1", "w1", "100% Dragon", "Alice, Bob", '[{"name":"Alice"},{"name":"Bob"}]', "A story", '["fantasy"]', "", "", 2000, 4.0, 12, ""),
        ("2", "w2", "100 Dragons", "Carol", '[{"name":"Carol"}]', "A story", '["fantasy"]', "", "", 2001, 4.2, 13, ""),
    ])
    count, books = search_books(db, "100%", "fantasy", "Bob", 10, 0)
    assert count == 1
    assert books[0]["book_id"] == "1"
