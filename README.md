# shopify-supplier-import

Turn the messy product CSV you get from a supplier (AliExpress, CJ, 1688 and friends) into a clean file Shopify can import directly.

- **Cleans titles**: strips "HOT SALE", "Free Shipping", bracketed junk and repeated words; fixes casing; keeps acronyms like LED.
- **Prices for you**: cost × markup (+ optional flat add), rounded up to a .99 ending; optional compare-at price.
- **Groups variants**: rows sharing a parent SKU/group (or the same title) become one product with variants.
- **Handles images**: splits image URL lists and adds extra image rows the way Shopify expects.
- **Safe by default**: products import as **drafts** unless you pass `--publish`.
- No dependencies — just Python 3.9+.

## Usage

```bash
python shopify_import.py examples/supplier.csv -o shopify.csv --markup 2.5 --vendor "My Store" --option-name Color
```

Then in Shopify admin: **Products → Import → upload `shopify.csv`**.

Columns are detected automatically from common names (`Product Name`, `Unit Price`, `Item SKU`, `Image URLs`, …). Check what was detected:

```bash
python shopify_import.py supplier.csv --show-mapping
```

If a column isn't found, set it by hand:

```bash
python shopify_import.py supplier.csv --map title="Product Title EN" --map cost="USD Price"
```

Fields you can map: `title, description, cost, sku, group, variant, images, weight, type, tags, stock`.

### Options

| Option | Default | What it does |
|---|---|---|
| `--markup` | 2.0 | Multiply supplier cost by this |
| `--add` | 0 | Flat amount added after markup (e.g. shipping) |
| `--ending` | 0.99 | Round prices up to this ending; `-1` to disable |
| `--compare-at` | off | Compare-at price = price × this |
| `--vendor` | blank | Vendor for every product |
| `--option-name` | Option | Variant option name (Color, Size…) |
| `--stock` | 0 | Inventory qty when the supplier gives none |
| `--publish` | off | Publish instead of importing as drafts |

## Development

```bash
pip install pytest
pytest
```

Issues and pull requests are welcome — especially sample files from suppliers whose columns aren't detected yet.

## License

MIT
