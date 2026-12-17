import csv
import io

import shopify_import as si


def test_clean_title_removes_junk_and_dupes():
    raw = "【HOT SALE】 2025 New Arrival men shirt shirt cotton LED Free Shipping"
    assert si.clean_title(raw) == "Men Shirt Cotton LED"


def test_clean_title_trims_long_titles_on_word_boundary():
    title = si.clean_title("word " * 40, max_len=20)
    assert len(title) <= 20
    assert not title.endswith(" ")


def test_retail_price_rounds_to_ending():
    assert si.retail_price(4.20, markup=2.5) == 10.99
    assert si.retail_price(4.00, markup=2.0, ending=None) == 8.0
    assert si.retail_price(5.00, markup=2.0) == 10.99


def test_parse_money():
    assert si.parse_money("$12.50") == 12.5
    assert si.parse_money("US $1,299.00") == 1299.0
    assert si.parse_money("") is None


def test_find_columns_with_aliases_and_override():
    headers = ["Product Name", "Unit Price", "Item SKU", "Photo"]
    mapping = si.find_columns(headers, {"images": "Photo"})
    assert mapping["title"] == "Product Name"
    assert mapping["cost"] == "Unit Price"
    assert mapping["images"] == "Photo"


def test_convert_groups_variants_and_images():
    rows = [
        {"title": "Cotton Tee", "price": "3", "sku": "T-R", "group": "T1", "color": "Red",
         "images": "https://a/1.jpg https://a/2.jpg"},
        {"title": "Cotton Tee", "price": "3", "sku": "T-B", "group": "T1", "color": "Blue",
         "images": "https://a/3.jpg"},
        {"title": "Mug", "price": "2", "sku": "M1", "group": "", "color": "", "images": ""},
    ]
    mapping = si.find_columns(list(rows[0].keys()))
    out = list(si.convert(rows, mapping, markup=3, option_name="Color", vendor="Shop"))
    tee = [r for r in out if r["Handle"] == "cotton-tee"]
    assert len(tee) == 3  # 2 variants + 1 extra image row
    assert tee[0]["Title"] == "Cotton Tee" and tee[1]["Title"] == ""
    assert [r["Option1 Value"] for r in tee[:2]] == ["Red", "Blue"]
    assert tee[0]["Variant Price"] == 9.99
    assert tee[2]["Image Src"] == "https://a/3.jpg"
    mug = [r for r in out if r["Handle"] == "mug"][0]
    assert mug["Option1 Name"] == "Title" and mug["Option1 Value"] == "Default Title"
    assert mug["Status"] == "draft"


def test_duplicate_handles_get_suffix():
    rows = [{"title": "Mug", "group": "A"}, {"title": "Mug", "group": "B"}]
    out = list(si.convert(rows, si.find_columns(["title", "group"])))
    assert [r["Handle"] for r in out] == ["mug", "mug-2"]


def test_main_writes_csv(tmp_path):
    src = tmp_path / "in.csv"
    src.write_text("Product Name,Price\nsteel water bottle,4.5\n", encoding="utf-8")
    dest = tmp_path / "out.csv"
    assert si.main([str(src), "-o", str(dest), "--markup", "2"]) == 0
    rows = list(csv.DictReader(io.StringIO(dest.read_text(encoding="utf-8"))))
    assert rows[0]["Title"] == "Steel Water Bottle"
    assert rows[0]["Variant Price"] == "9.99"
