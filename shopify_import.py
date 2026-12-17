#!/usr/bin/env python3
"""Turn a supplier product CSV into a Shopify-ready product import CSV.

Usage:
    python shopify_import.py supplier.csv -o shopify.csv --markup 2.5 --vendor "My Store"

Only uses the Python standard library.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import OrderedDict

SHOPIFY_COLUMNS = [
    "Handle", "Title", "Body (HTML)", "Vendor", "Type", "Tags", "Published",
    "Option1 Name", "Option1 Value", "Variant SKU", "Variant Grams",
    "Variant Inventory Tracker", "Variant Inventory Qty", "Variant Inventory Policy",
    "Variant Fulfillment Service", "Variant Price", "Variant Compare At Price",
    "Variant Requires Shipping", "Variant Taxable", "Image Src", "Image Position",
    "Image Alt Text", "Status",
]

# Common supplier column names, lowercased, for each field we need.
DEFAULT_ALIASES = {
    "title": ["title", "product name", "product title", "name", "item name"],
    "description": ["description", "body", "product description", "details"],
    "cost": ["cost", "price", "unit price", "wholesale price", "supplier price"],
    "sku": ["sku", "item sku", "product id", "item id", "spu"],
    "group": ["group", "parent sku", "parent id", "product group", "spu id"],
    "variant": ["variant", "option", "color", "size", "variation", "option value"],
    "images": ["images", "image", "image url", "image urls", "main image", "pictures"],
    "weight": ["weight", "weight (g)", "weight g", "grams"],
    "type": ["type", "category", "product type"],
    "tags": ["tags", "keywords"],
    "stock": ["stock", "inventory", "qty", "quantity"],
}

# Words suppliers stuff into titles that look spammy on a storefront.
JUNK_WORDS = [
    "hot sale", "new arrival", "free shipping", "dropshipping", "dropship",
    "wholesale", "2023", "2024", "2025", "2026", "best seller", "high quality",
    "factory direct", "cheap", "hot", "new",
]

SMALL_WORDS = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to", "with"}


def find_columns(headers, overrides=None):
    """Map our field names to the supplier's actual column headers."""
    lookup = {h.strip().lower(): h for h in headers}
    mapping = {}
    for field, aliases in DEFAULT_ALIASES.items():
        for alias in aliases:
            if alias in lookup:
                mapping[field] = lookup[alias]
                break
    for field, column in (overrides or {}).items():
        if column not in headers:
            raise ValueError(f"Column '{column}' for '{field}' is not in the file. Columns: {headers}")
        mapping[field] = column
    if "title" not in mapping:
        raise ValueError(f"Could not find a title column. Use --map title=\"Your Column\". Columns: {headers}")
    return mapping


def clean_title(raw: str, max_len: int = 70) -> str:
    """Remove supplier junk, fix casing, and trim to a readable length."""
    text = re.sub(r"[\[\(【].*?[\]\)】]", " ", raw or "")  # drop bracketed noise
    text = re.sub(r"[|/_*#~]+", " ", text)
    for word in sorted(JUNK_WORDS, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(word)}\b", " ", text, flags=re.IGNORECASE)
    words = text.split()
    # drop repeated words ("Shirt Shirt Men Shirt")
    seen, kept = set(), []
    for w in words:
        if w.lower() not in seen:
            seen.add(w.lower())
            kept.append(w)
    titled = []
    for i, w in enumerate(kept):
        if w.isupper() and len(w) <= 4:  # keep acronyms like LED, USB
            titled.append(w)
        elif i > 0 and w.lower() in SMALL_WORDS:
            titled.append(w.lower())
        else:
            titled.append(w[:1].upper() + w[1:].lower())
    title = " ".join(titled).strip(" -,")
    if len(title) > max_len:
        title = title[:max_len].rsplit(" ", 1)[0]
    return title


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "product"


def parse_money(value) -> float | None:
    if value is None:
        return None
    match = re.search(r"\d+(?:[.,]\d+)?", str(value).replace(",", ""))
    return float(match.group().replace(",", ".")) if match else None


def retail_price(cost: float, markup: float = 2.0, add: float = 0.0, ending: float | None = 0.99) -> float:
    """cost * markup + add, rounded up to a price ending like .99."""
    price = cost * markup + add
    if ending is None:
        return round(price, 2)
    whole = math.floor(price)
    candidate = whole + ending
    if candidate < price:
        candidate += 1
    return round(candidate, 2)


def split_images(value: str) -> list[str]:
    parts = re.split(r"[\s,;|]+", value or "")
    return [p for p in parts if p.startswith("http")]


def convert(rows, mapping, *, markup=2.0, add=0.0, ending=0.99, compare_at=None,
            vendor="", option_name="Option", publish=False, default_stock=0):
    """Yield Shopify rows. Rows sharing a group (or title) become variants of one product."""
    products: "OrderedDict[str, list]" = OrderedDict()
    for row in rows:
        title = clean_title(row.get(mapping["title"], ""))
        if not title:
            continue
        key = row.get(mapping.get("group", ""), "").strip() or title.lower()
        products.setdefault(key, []).append((title, row))

    used_handles = set()
    for _, items in products.items():
        title, first = items[0]
        handle = slugify(title)
        base, n = handle, 2
        while handle in used_handles:
            handle, n = f"{base}-{n}", n + 1
        used_handles.add(handle)

        has_variants = len(items) > 1 or bool(first.get(mapping.get("variant", ""), "").strip())
        images = []
        for _, r in items:
            for url in split_images(r.get(mapping.get("images", ""), "")):
                if url not in images:
                    images.append(url)

        for i, (_, r) in enumerate(items):
            cost = parse_money(r.get(mapping.get("cost", ""), ""))
            price = retail_price(cost, markup, add, ending) if cost is not None else ""
            stock = r.get(mapping.get("stock", ""), "") or default_stock
            out = {c: "" for c in SHOPIFY_COLUMNS}
            out.update({
                "Handle": handle,
                "Option1 Name": option_name if has_variants else "Title",
                "Option1 Value": (r.get(mapping.get("variant", ""), "").strip() or f"Option {i + 1}") if has_variants else "Default Title",
                "Variant SKU": r.get(mapping.get("sku", ""), "").strip(),
                "Variant Grams": int(parse_money(r.get(mapping.get("weight", ""), "")) or 0),
                "Variant Inventory Tracker": "shopify",
                "Variant Inventory Qty": int(parse_money(stock) or 0),
                "Variant Inventory Policy": "deny",
                "Variant Fulfillment Service": "manual",
                "Variant Price": price,
                "Variant Compare At Price": round(price * compare_at, 2) if (compare_at and price != "") else "",
                "Variant Requires Shipping": "TRUE",
                "Variant Taxable": "TRUE",
            })
            if i == 0:
                tags = r.get(mapping.get("tags", ""), "")
                out.update({
                    "Title": title,
                    "Body (HTML)": to_html(r.get(mapping.get("description", ""), "")),
                    "Vendor": vendor,
                    "Type": r.get(mapping.get("type", ""), "").strip(),
                    "Tags": ", ".join(t.strip() for t in re.split(r"[,;|]", tags) if t.strip()),
                    "Published": "TRUE" if publish else "FALSE",
                    "Status": "active" if publish else "draft",
                })
            if i < len(images):
                out.update({"Image Src": images[i], "Image Position": i + 1, "Image Alt Text": title})
            yield out
        # extra images beyond the number of variants get their own rows
        for j in range(len(items), len(images)):
            extra = {c: "" for c in SHOPIFY_COLUMNS}
            extra.update({"Handle": handle, "Image Src": images[j], "Image Position": j + 1, "Image Alt Text": title})
            yield extra


def to_html(text: str) -> str:
    text = (text or "").strip()
    if not text or text.lstrip().startswith("<"):
        return text
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\r\n\r\n", text) if p.strip()]
    return "".join(f"<p>{p.replace(chr(10), '<br>')}</p>" for p in paragraphs)


def parse_maps(pairs):
    result = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise ValueError(f"--map needs field=Column, got '{pair}'")
        field, column = pair.split("=", 1)
        if field not in DEFAULT_ALIASES:
            raise ValueError(f"Unknown field '{field}'. Choose from: {', '.join(DEFAULT_ALIASES)}")
        result[field] = column
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description="Convert a supplier product CSV into a Shopify import CSV.")
    p.add_argument("input", help="supplier CSV file")
    p.add_argument("-o", "--output", default="-", help="output CSV (default: stdout)")
    p.add_argument("--markup", type=float, default=2.0, help="multiply cost by this (default 2.0)")
    p.add_argument("--add", type=float, default=0.0, help="flat amount added after markup")
    p.add_argument("--ending", type=float, default=0.99, help="price ending, e.g. 0.99 or 0.95; -1 to disable")
    p.add_argument("--compare-at", type=float, help="set compare-at price = price x this (e.g. 1.3)")
    p.add_argument("--vendor", default="", help="vendor name for every product")
    p.add_argument("--option-name", default="Option", help="name for the variant option (e.g. Color, Size)")
    p.add_argument("--publish", action="store_true", help="publish products (default: import as drafts)")
    p.add_argument("--stock", type=int, default=0, help="inventory qty when the supplier gives none")
    p.add_argument("--map", action="append", metavar="FIELD=COLUMN", help="set a column by hand, e.g. --map title=\"Product Name EN\"")
    p.add_argument("--show-mapping", action="store_true", help="print which columns were detected and exit")
    args = p.parse_args(argv)

    with open(args.input, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        headers = reader.fieldnames or []
    try:
        mapping = find_columns(headers, parse_maps(args.map))
    except ValueError as e:
        p.error(str(e))
    if args.show_mapping:
        print(json.dumps(mapping, indent=2))
        return 0

    out_rows = list(convert(
        rows, mapping, markup=args.markup, add=args.add,
        ending=None if args.ending < 0 else args.ending, compare_at=args.compare_at,
        vendor=args.vendor, option_name=args.option_name, publish=args.publish,
        default_stock=args.stock,
    ))
    out = sys.stdout if args.output == "-" else open(args.output, "w", newline="", encoding="utf-8")
    try:
        writer = csv.DictWriter(out, fieldnames=SHOPIFY_COLUMNS)
        writer.writeheader()
        writer.writerows(out_rows)
    finally:
        if out is not sys.stdout:
            out.close()
    products = len({r["Handle"] for r in out_rows})
    print(f"Wrote {products} products ({len(out_rows)} rows).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
