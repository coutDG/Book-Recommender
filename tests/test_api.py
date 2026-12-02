import pytest
from fastapi import HTTPException

import backend.app as api
from src.config import Settings


def test_authentication(monkeypatch):
    monkeypatch.setattr(api, "settings", Settings(backend_api_key="test-key"))
    with pytest.raises(HTTPException) as denied:
        api.authorize("wrong-key")
    assert denied.value.status_code == 401
    assert api.authorize("test-key") is None


def test_open_library_title_match_normalization():
    assert api.normalize_title("The Eyes of the Dragon!") == "the eyes of the dragon"
    assert api.normalize_title("A Different Book") != api.normalize_title("The Eyes of the Dragon")


def test_present_book_cover_fallback():
    book = {"book_id": "1", "work_id": "1", "title": "Example", "image_url": "https://example.org/cover.jpg"}
    result = api.present(book)
    assert result.cover_url == "https://example.org/cover.jpg"
