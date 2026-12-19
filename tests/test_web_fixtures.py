import json

from scripts.dump_web_fixtures import FIXTURES, WEB_FIXTURES_DIR


def test_web_fixtures_match_the_api():
    for name, build in FIXTURES.items():
        on_disk = json.loads((WEB_FIXTURES_DIR / name).read_text(encoding="utf-8"))
        assert on_disk == json.loads(json.dumps(build())), f"{name} is stale: run python -m scripts.dump_web_fixtures"
