import json

from scripts.dump_web_fixtures import FIXTURES, TEXT_FIXTURES, WEB_FIXTURES_DIR


def test_web_fixtures_match_the_api():
    for name, build in FIXTURES.items():
        on_disk = json.loads((WEB_FIXTURES_DIR / name).read_text(encoding="utf-8"))
        assert on_disk == json.loads(json.dumps(build())), f"{name} is stale: run python -m scripts.dump_web_fixtures"


def test_web_text_fixtures_match_the_generator():
    for name, build in TEXT_FIXTURES.items():
        on_disk = (WEB_FIXTURES_DIR / name).read_text(encoding="utf-8")
        assert on_disk == build(), f"{name} is stale: run python -m scripts.dump_web_fixtures"
