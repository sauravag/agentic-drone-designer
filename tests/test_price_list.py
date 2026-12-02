"""Price-list schema and loader: the researched files validate; every kind of bad file is refused with file:line."""

import csv
import datetime as dt
import re
from pathlib import Path

import pytest

from src.schemas.price_list import PRICE_FILES, price_columns
from src.tools.cost import CostEstimateError
from src.tools.cost import price_list as price_list_module
from src.tools.cost.price_list import (
    DEFAULT_PRICE_DIR,
    PriceList,
    PriceListError,
    default_price_list,
    load_price_list,
)

GOOD: dict[str, str] = {
    "item_key": "CubePilot Here4", "vendor": "IR-Lock", "product": "Here4", "price_usd": "255.00",
    "currency_original": "USD", "price_original": "255.00", "fx_date": "",
    "source_url": "https://irlock.com/here4", "retrieved": "2026-12-02", "notes": "n", "unit": "each",
    "unit_qty": "1", "vat": "unknown", "rated_range_km": "",
}


def write_prices(tmp_path: Path, rows: list[dict[str, str]], name: str = "avionics.csv") -> Path:
    for other, model in PRICE_FILES.items():  # every price file must exist: fill the rest header-only
        if other != name and not (tmp_path / other).exists():
            (tmp_path / other).write_text(",".join(price_columns(model)) + "\r\n", encoding="utf-8")
    path = tmp_path / name
    cols = price_columns(PRICE_FILES[name])
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols, restval="", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


def row(**over: str) -> dict[str, str]:
    return {**GOOD, **over}


def expect_error(tmp_path: Path, match: str) -> None:
    with pytest.raises(PriceListError, match=match):
        load_price_list(tmp_path)


def test_repo_price_list_loads() -> None:
    prices = load_price_list(DEFAULT_PRICE_DIR)
    assert prices.rows and all(r.source_url.startswith(("https://", "http://")) for r in prices.rows)
    assert prices.oldest() <= prices.newest()
    assert default_price_list().rows == prices.rows


def test_default_price_list_reads_dir_at_call_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_prices(tmp_path, [row()])
    monkeypatch.setattr(price_list_module, "DEFAULT_PRICE_DIR", tmp_path)
    assert len(default_price_list().rows) == 1


def test_cost_error_is_runtime_error() -> None:
    assert issubclass(CostEstimateError, RuntimeError)


@pytest.mark.parametrize("field", ["source_url", "retrieved"])
def test_row_without_source_or_date_is_refused(tmp_path: Path, field: str) -> None:
    write_prices(tmp_path, [row(**{field: ""})])
    expect_error(tmp_path, rf"avionics\.csv:2.*{field}")


def test_source_url_must_be_http(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(source_url="ftp://x")])
    expect_error(tmp_path, r"avionics\.csv:2.*source_url")


def test_non_usd_row_needs_fx_date(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(currency_original="EUR", price_original="230.00", fx_date="")])
    expect_error(tmp_path, r"avionics\.csv:2.*fx_date")


def test_non_usd_row_with_fx_date_loads(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(currency_original="EUR", price_original="230.00", fx_date="2026-12-01")])
    assert load_price_list(tmp_path).rows[0].fx_date == dt.date(2026, 12, 1)


def test_usd_row_price_original_must_equal_price_usd(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(price_original="250.00")])
    expect_error(tmp_path, r"avionics\.csv:2.*price_original")


def test_future_retrieved_date_is_refused(tmp_path: Path) -> None:
    future = (dt.date.today() + dt.timedelta(days=2)).isoformat()
    write_prices(tmp_path, [row(retrieved=future)])
    expect_error(tmp_path, r"avionics\.csv:2.*retrieved")


def test_non_iso_date_is_refused(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(retrieved="02/12/2026")])
    expect_error(tmp_path, r"avionics\.csv:2.*retrieved")


def test_unknown_file_is_refused(tmp_path: Path) -> None:
    (tmp_path / "foo.csv").write_text("a\n1\n", encoding="utf-8")
    expect_error(tmp_path, r"foo\.csv")


def test_unknown_column_is_refused(tmp_path: Path) -> None:
    path = write_prices(tmp_path, [row()])
    path.write_text(path.read_text(encoding="utf-8").replace("rated_range_km", "rated_range_km,extra"), encoding="utf-8")
    expect_error(tmp_path, r"avionics\.csv.*extra")


def test_missing_column_is_refused(tmp_path: Path) -> None:
    path = write_prices(tmp_path, [row()])
    text = path.read_text(encoding="utf-8").replace("source_url,", "", 1)
    path.write_text(text, encoding="utf-8")
    expect_error(tmp_path, r"avionics\.csv.*source_url")


def test_row_with_extra_cells_is_refused(tmp_path: Path) -> None:
    path = write_prices(tmp_path, [row()])
    path.write_text(path.read_text(encoding="utf-8").rstrip("\r\n") + ",oops\r\n", encoding="utf-8")
    expect_error(tmp_path, r"avionics\.csv:2")


def test_column_order_does_not_matter(tmp_path: Path) -> None:
    write_prices(tmp_path, [])
    cols = list(reversed(price_columns(PRICE_FILES["avionics.csv"])))
    with (tmp_path / "avionics.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols, restval="", extrasaction="ignore")
        writer.writeheader()
        writer.writerow(row())
    assert load_price_list(tmp_path).rows[0].vendor == "IR-Lock"


@pytest.mark.parametrize("vat", ["", "VAT", "yes"])
def test_vat_must_be_excl_incl_or_unknown(tmp_path: Path, vat: str) -> None:
    write_prices(tmp_path, [row(vat=vat)])
    expect_error(tmp_path, r"avionics\.csv:2.*vat")


@pytest.mark.parametrize("vat", ["excl", "incl", "unknown"])
def test_vat_values_load(tmp_path: Path, vat: str) -> None:
    write_prices(tmp_path, [row(vat=vat)])
    assert load_price_list(tmp_path).rows[0].vat == vat


def test_comparable_row_needs_its_attributes(tmp_path: Path) -> None:
    write_prices(tmp_path, [{**row(item_key="cmp:motor:x"), }], name="motors.csv")
    expect_error(tmp_path, r"motors\.csv:2.*kv")


def test_comparable_row_with_attributes_loads(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(item_key="cmp:motor:x", kv="980", rated_power_w="412")], name="motors.csv")
    only = load_price_list(tmp_path).rows[0]
    assert only.is_comparable and only.category == "motor" and only.kv == 980.0


def test_comparable_key_needs_category_and_slug(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(item_key="cmp:motor")])
    expect_error(tmp_path, r"avionics\.csv:2.*item_key")


def test_duplicate_item_vendor_product_is_refused(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(), row()])
    expect_error(tmp_path, r"avionics\.csv:3.*duplicate.*avionics\.csv:2")


def test_same_item_from_another_vendor_is_allowed(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(), row(vendor="Other")])
    assert len(load_price_list(tmp_path).rows) == 2


def test_spreadsheet_saved_csv_loads(tmp_path: Path) -> None:
    path = write_prices(tmp_path, [row()])
    body = path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\n", "\r\n")
    path.write_bytes(b"\xef\xbb\xbf" + body.encode("utf-8") + b"\r\n,,,,,\r\n\r\n")
    assert len(load_price_list(tmp_path).rows) == 1


@pytest.mark.parametrize("bad", ["$1,234.00", "1,234.00", "12,5", "1e3", "$5", "nan", "5 USD"])
def test_price_with_symbol_or_separator_is_refused(tmp_path: Path, bad: str) -> None:
    write_prices(tmp_path, [row(price_usd=bad)])
    expect_error(tmp_path, r"avionics\.csv:2.*price_usd")


def test_comma_decimal_in_attribute_is_refused(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(item_key="cmp:motor:x", kv="980,5", rated_power_w="412")], name="motors.csv")
    expect_error(tmp_path, r"motors\.csv:2.*kv")


def test_non_positive_price_or_unit_qty_is_refused(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(unit_qty="0")])
    expect_error(tmp_path, r"avionics\.csv:2.*unit_qty")


def test_unknown_unit_is_refused(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(unit="barrel")])
    expect_error(tmp_path, r"avionics\.csv:2.*unit")


def test_stray_quote_is_refused(tmp_path: Path) -> None:
    path = write_prices(tmp_path, [row()])
    path.write_text(path.read_text(encoding="utf-8").replace("Here4,255", '"Here4,255', 1), encoding="utf-8")
    expect_error(tmp_path, r"avionics\.csv:\d+: unreadable CSV")


def test_stray_quote_reports_its_line(tmp_path: Path) -> None:
    path = write_prices(tmp_path, [row(), row(vendor="B")])
    path.write_bytes(path.read_bytes().replace(b",B,", b',"B,', 1))
    expect_error(tmp_path, r"avionics\.csv:3: unreadable CSV")


def test_non_utf8_file_names_file_and_line(tmp_path: Path) -> None:
    path = write_prices(tmp_path, [row(), row(vendor="B")])
    path.write_bytes(path.read_bytes().replace(b",B,", b",B\xe9,", 1))
    expect_error(tmp_path, r"avionics\.csv:3: not valid UTF-8")


def test_multiline_cell_reports_record_first_line(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(notes="a\nb\nc", source_url="")])
    expect_error(tmp_path, r"avionics\.csv:2: ")


def test_missing_price_file_is_refused(tmp_path: Path) -> None:
    write_prices(tmp_path, [row()])
    (tmp_path / "motors.csv").unlink()
    expect_error(tmp_path, r"motors\.csv.*missing")


def test_empty_dir_is_refused(tmp_path: Path) -> None:
    expect_error(tmp_path, r"missing")


@pytest.mark.parametrize("name", ["prices.CSV", "motors.xlsx", "extra.csv"])
def test_unexpected_file_is_refused(tmp_path: Path, name: str) -> None:
    write_prices(tmp_path, [row()])
    (tmp_path / name).write_text("x", encoding="utf-8")
    expect_error(tmp_path, re.escape(name))


def test_duplicate_keys_compare_case_insensitively(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(), row(vendor="ir-lock")])
    expect_error(tmp_path, r"duplicate")


def test_unknown_comparable_category_is_refused(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(item_key="cmp:mottor:x")], name="motors.csv")
    expect_error(tmp_path, r"motors\.csv:2.*category")


def test_comparable_must_live_in_its_category_file(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(item_key="cmp:datalink:x", rated_range_km="50")], name="motors.csv")
    expect_error(tmp_path, r"motors\.csv:2.*belongs in avionics\.csv")


def test_row_order_is_deterministic(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(vendor="B"), row(vendor="A")])
    write_prices(tmp_path, [row(item_key="cmp:motor:x", kv="980")], name="motors.csv")
    refs = [r.ref for r in load_price_list(tmp_path).rows]
    assert refs == ["motors.csv:2", "avionics.csv:2", "avionics.csv:3"] == [r.ref for r in load_price_list(tmp_path).rows]


def test_price_list_rows_and_files_are_immutable(tmp_path: Path) -> None:
    prices = PriceList(rows=())
    with pytest.raises(Exception):
        prices.rows = ()  # type: ignore[misc]
    with pytest.raises(TypeError):
        PRICE_FILES["x.csv"] = PRICE_FILES["motors.csv"]  # type: ignore[index]


def test_error_line_counts_blank_lines(tmp_path: Path) -> None:
    write_prices(tmp_path, [row()])
    bad = write_prices(tmp_path, [row(source_url="")], name="motors.csv")
    bad.write_bytes(bad.read_bytes().replace(b"\r\n", b"\r\n\r\n", 1))
    expect_error(tmp_path, r"motors\.csv:3.*source_url")


def test_unit_price_divides_by_unit_qty(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(price_usd="10.00", price_original="10.00", unit_qty="5")])
    assert load_price_list(tmp_path).rows[0].unit_price_usd == 2.0


def test_ref_names_file_and_line(tmp_path: Path) -> None:
    write_prices(tmp_path, [row()])
    assert load_price_list(tmp_path).rows[0].ref == "avionics.csv:2"


def test_rows_are_frozen(tmp_path: Path) -> None:
    write_prices(tmp_path, [row()])
    with pytest.raises(Exception):
        load_price_list(tmp_path).rows[0].vendor = "x"  # type: ignore[misc]


def test_exact_and_comparables_lookups(tmp_path: Path) -> None:
    write_prices(tmp_path, [row(), row(vendor="Other", price_usd="260.00", price_original="260.00")])
    write_prices(tmp_path, [row(item_key="cmp:motor:x", kv="980", rated_power_w="412")], name="motors.csv")
    prices = load_price_list(tmp_path)
    assert len(prices.exact("CubePilot Here4")) == 2
    assert prices.exact("nothing") == ()
    assert [r.item_key for r in prices.comparables("motor")] == ["cmp:motor:x"]
    assert prices.comparables("esc") == ()


def test_oldest_newest_and_empty(tmp_path: Path) -> None:
    assert PriceList(rows=()).oldest() is None and PriceList(rows=()).newest() is None
    write_prices(tmp_path, [row(retrieved="2026-01-01"), row(vendor="B", retrieved="2026-06-01")])
    prices = load_price_list(tmp_path)
    assert prices.oldest() == dt.date(2026, 1, 1) and prices.newest() == dt.date(2026, 6, 1)


def test_header_only_files_load_empty(tmp_path: Path) -> None:
    write_prices(tmp_path, [], name="generators.csv")
    assert load_price_list(tmp_path).rows == ()


def test_nonexistent_directory_is_a_readable_error(tmp_path: Path) -> None:
    expect_error(tmp_path / "nope", r"nope.*not found")


def test_utf8_error_line_counts_cr_only_endings(tmp_path: Path) -> None:
    path = write_prices(tmp_path, [row(), row(vendor="B")])
    data = path.read_bytes().replace(b"\r\n", b"\r").replace(b",B,", b",B\xe9,", 1)
    path.write_bytes(data)
    expect_error(tmp_path, r"avionics\.csv:3: not valid UTF-8")
