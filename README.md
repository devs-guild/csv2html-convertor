# csv2html.py

Zero-dependency Python 3 utility that converts any CSV file (or `stdin` pipe) into a self-contained, offline interactive HTML report — built for Linux system administrators running reports via `bash` and `cron`.

- **Zero `pip` packages** (Python 3.8+ standard library only)
- **Zero Node.js / npm / CDN dependencies** (works in air-gapped networks and over `file://`)
- **Clean two-file layout** — short Python script (`csv2html.py`) + editable HTML/CSS/JS template (`template.html`)
- **Fast at 10,000+ rows** (10k rows × 24 cols builds in ~0.4s)

## Files

- `csv2html.py` — Short Python 3 CLI script (CSV parsing, safe JSON embedding, optional gzip, atomic write).
- `template.html` — Standalone HTML/CSS/JS report template loaded automatically from beside `csv2html.py`.

## Features

1. **Dynamic Column Selection & Reordering (in HTML)** — All columns from the CSV are embedded and selectable right inside the report via the **Columns** button (or clicking the **Selected Columns** stat card): search columns, toggle checkboxes, **drag-and-drop** (either table headers or `⋮⋮` handles in the **Columns** menu) or use **↑ / ↓** buttons to rearrange column order, **Select All**, **Hide All**, **Invert**, **Save View** (remembers selected columns *and* order in browser storage across cron refreshes), and **Reset**. Exported CSVs respect your rearranged column order. Click any row number (`#`) to inspect *all* columns (including hidden ones) in a detail modal with Copy as JSON.
2. **Filter & Search Any Column** — Global search (All cols or Visible cols, optional regex), inline per-column filter boxes, auto-detected dropdowns with value counts for low-cardinality columns (`<= 25` distinct values), and a **Filters** drawer to filter **any column (including hidden columns)** with multi-select, numeric/size comparisons, ranges (`8G..64G`), regex, and empty checks. Active filter chips show everything applied.
3. **Export Filtered CSV** — Download only currently **filtered rows** in the **current sort order**, with **selected (visible) columns only** by default (or toggle to include all columns). Includes toggleable Excel formula-injection protection (without altering signed numbers) and optional UTF-8 BOM.
4. **Report Stats Bar** — Displays generated timestamp (hover for UTC), source filename and host, total rows & columns, filtered row count & percentage, selected column count, and active filter count.
5. **Sysadmin-Friendly Extras** — Smart sorting for IPv4 addresses (`10.0.2.1` < `10.0.10.1`), byte sizes (`512M` < `4G` < `1.5T`), numbers/percentages, ISO dates, and natural hostname sort; atomic output writes (`temp -> os.replace` with `0644` permissions so Nginx/Apache never serve half-written files); light/dark theme toggle; print/PDF landscape CSS.

## Quick Start (Linux)

```bash
# Copy both files together to your admin box
sudo mkdir -p /opt/csv2html
sudo cp csv2html.py template.html /opt/csv2html/
sudo chmod +x /opt/csv2html/csv2html.py

# Basic report
python3 /opt/csv2html/csv2html.py /data/servers.csv -o /var/www/html/servers.html

# With title and gzip compression (~75-80% smaller HTML)
python3 /opt/csv2html/csv2html.py /data/servers.csv \
  -o /var/www/html/servers.html \
  --title "Fleet Server Inventory" \
  --compress

# Pipe from stdin silently
cat /data/servers.csv | python3 /opt/csv2html/csv2html.py - -o /var/www/html/servers.html -q
```

## Cron Example

```cron
# Every hour at minute 5, regenerate the live inventory report silently
5 * * * * /usr/bin/python3 /opt/csv2html/csv2html.py /var/lib/inventory/servers.csv -o /var/www/html/inventory.html --title "Linux Server Inventory" -q >> /var/log/csv2html.log 2>&1
```

Or inside a `bash` wrapper script:

```bash
#!/usr/bin/env bash
set -euo pipefail

SRC="/var/lib/inventory/servers.csv"
OUT="/var/www/html/inventory.html"

/usr/bin/python3 /opt/csv2html/csv2html.py "$SRC" \
  -o "$OUT" \
  --title "Linux Server Inventory" \
  --strict \
  -q
```

## Inline Filter Shorthand

In any text/numeric filter box beneath a column header:

| Input | Effect |
| :--- | :--- |
| `prod` | Substring match (case-insensitive) |
| `!decomm` | Exclude rows containing `decomm` |
| `=web-01` | Exact match |
| `>16`, `>=32`, `<20`, `<=8` | Numeric / byte-size / date comparison |
| `8G..64G` or `10..50` | Inclusive range filter |
| `empty` / `!empty` | Match blank or non-blank cells |

## CLI Options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `input` | *(required)* | Input CSV path, or `-` for `stdin` |
| `-o, --output` | *(required)* | Output HTML path, or `-` for `stdout` |
| `-t, --title` | filename | Report heading |
| `-d, --delimiter` | `auto` | Auto-detect `,` `;` `\t` `\|`, or specify explicit char / `tab` |
| `--encoding` | `utf-8-sig` | Input encoding (strips UTF-8 BOM) |
| `--template` | `./template.html` | Path to HTML template file |
| `--page-size` | `50` | Default rows per page (`25`, `50`, `100`, `250`, `500`, `all`) |
| `--theme` | `auto` | Initial theme (`auto`, `light`, `dark`) |
| `--compress` | off | Gzip+base64 payload (decoded natively by modern browsers) |
| `--no-header` | off | Treat first row as data (`column_1`, `column_2`, ...) |
| `--max-rows N` | `0` | Optional row cap (`0` = unlimited) |
| `--strict` | off | Exit non-zero on encoding or column-count errors |
| `-q, --quiet` | off | Suppress summary line on stdout (ideal for cron) |

## Samples & Customization

- Open `samples/servers_sample_report.html` directly in any browser to try the interactive report built from `samples/servers_sample.csv` (120 servers × 24 columns). Use the **Columns** menu inside the report to pick which columns to show and **Save View** if you want the browser to remember them.
- Edit `template.html` directly to customize colors (`:root` and `[data-theme="dark"]` CSS variables), layout, or filter behavior — no rebuild step needed.
- Note on `--compress`: requires a browser supporting `DecompressionStream('gzip')` (Chrome 80+, Edge 80+, Firefox 113+, Safari 16.4+). Omit `--compress` if targeting older browsers.
