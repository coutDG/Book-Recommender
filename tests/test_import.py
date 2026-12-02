from scripts.build_store import structured


def test_catalogue_text_fields_parse():
    assert structured("{'fiction': 555, 'romance': 23}", {}) == {"fiction": 555, "romance": 23}
    assert structured("[{'name': 'Jennifer Weiner'}]", []) == [{"name": "Jennifer Weiner"}]
    assert structured("", []) == []
