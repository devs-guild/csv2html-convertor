#!/usr/bin/env python3
"""
csv2html.py - Zero-dependency CSV to interactive HTML report generator.

Designed for Linux system administrators running reports via bash / cron.
Uses only Python 3 standard library (3.8+) and loads the sibling `template.html`
so the Python script and HTML/CSS/JS template stay short and easy to edit.

Column selection, filtering, sorting, report stats, and filtered CSV export
are all handled interactively inside the generated HTML report.

Examples:
  python3 csv2html.py inventory.csv -o /var/www/html/inventory.html
  python3 csv2html.py inventory.csv -o report.html --title "Prod Servers" --compress
  cat inventory.csv | python3 csv2html.py - -o report.html --title "Piped Report" -q
"""

import argparse
import base64
import csv
import datetime
import gzip
import html
import io
import json
import os
import re
import socket
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

__version__ = "1.1.0"
DEFAULT_TEMPLATE = Path(__file__).resolve().parent / "template.html"

# Raise CSV field limit safely for wide/verbose sysadmin fields (e.g., command lines, notes)
try:
    csv.field_size_limit(min(sys.maxsize, 50 * 1024 * 1024))
except (OverflowError, ValueError):
    pass


def safe_json_dumps(obj: object) -> str:
    """Serialize JSON safely for direct embedding inside <script> tags."""
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def parse_delimiter_arg(value: str) -> str:
    if value == "auto":
        return "auto"
    if value in ("\\t", "tab", "TAB"):
        return "\t"
    if len(value) != 1:
        raise argparse.ArgumentTypeError(
            "Delimiter must be 'auto', 'tab', '\\t', or a single character."
        )
    return value


def sniff_delimiter(sample_text: str) -> str:
    """Detect CSV delimiter from the first chunk of text, defaulting to comma."""
    candidates = [",", ";", "\t", "|"]
    try:
        dialect = csv.Sniffer().sniff(sample_text, delimiters="".join(candidates))
        if dialect.delimiter in candidates:
            return dialect.delimiter
    except csv.Error:
        pass
    first_line = next((line for line in sample_text.splitlines() if line.strip()), "")
    if not first_line:
        return ","
    counts = {d: first_line.count(d) for d in candidates}
    best = max(counts, key=lambda k: counts[k])
    return best if counts[best] > 0 else ","


def make_unique_headers(headers: Sequence[str]) -> List[str]:
    """Ensure every column header is non-empty and unique."""
    seen: Dict[str, int] = {}
    unique: List[str] = []
    for idx, raw in enumerate(headers):
        base = raw.strip() if raw is not None else ""
        if not base:
            base = f"column_{idx + 1}"
        if base in seen:
            seen[base] += 1
            name = f"{base} ({seen[base]})"
            while name in seen:
                seen[base] += 1
                name = f"{base} ({seen[base]})"
            seen[name] = 1
            unique.append(name)
        else:
            seen[base] = 1
            unique.append(base)
    return unique


def read_csv_data(
    input_path: str,
    delimiter_opt: str,
    encoding: str,
    no_header: bool,
    max_rows: int,
    strict: bool,
) -> Tuple[List[str], List[List[str]], str, bool, str]:
    """Read CSV from file path or stdin ('-')."""
    errors = "strict" if strict else "replace"
    if input_path == "-":
        text = sys.stdin.buffer.read().decode(encoding, errors=errors)
        source_name = "stdin"
    else:
        p = Path(input_path)
        if not p.is_file():
            raise FileNotFoundError(f"Input CSV file not found: {input_path}")
        with p.open("r", encoding=encoding, errors=errors, newline="") as f:
            text = f.read()
        source_name = p.name

    delimiter = sniff_delimiter(text[:8192]) if delimiter_opt == "auto" else delimiter_opt
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)

    raw_headers: Optional[List[str]] = None
    rows: List[List[str]] = []
    truncated = False
    ragged_count = 0

    for line_num, row in enumerate(reader, start=1):
        if not row or (len(row) == 1 and row[0] == ""):
            continue
        if raw_headers is None:
            if no_header:
                raw_headers = [f"column_{i + 1}" for i in range(len(row))]
            else:
                raw_headers = row
                continue

        if max_rows > 0 and len(rows) >= max_rows:
            truncated = True
            break

        if len(row) != len(raw_headers):
            ragged_count += 1
            if strict:
                raise ValueError(
                    f"Row {line_num} has {len(row)} columns, expected {len(raw_headers)} (--strict mode)."
                )
            if len(row) < len(raw_headers):
                row = row + [""] * (len(raw_headers) - len(row))
            else:
                extra = len(row) - len(raw_headers)
                for _ in range(extra):
                    raw_headers.append(f"column_{len(raw_headers) + 1}")
                for prev in rows:
                    prev.extend([""] * extra)

        rows.append(row)

    if raw_headers is None:
        raise ValueError(f"Input CSV is empty: {source_name}")

    if ragged_count and not strict:
        print(
            f"[csv2html] Warning: normalized {ragged_count} row(s) with inconsistent column count.",
            file=sys.stderr,
        )
    return make_unique_headers(raw_headers), rows, delimiter, truncated, source_name


def load_template(template_path: Path) -> str:
    if not template_path.is_file():
        raise FileNotFoundError(
            f"HTML template not found: {template_path}\n"
            f"Keep template.html next to csv2html.py or pass --template /path/to/template.html."
        )
    return template_path.read_text(encoding="utf-8")


def default_title_from_source(source_name: str) -> str:
    if source_name == "stdin":
        return "CSV Report"
    stem = Path(source_name).stem.replace("_", " ").replace("-", " ").strip()
    return stem.title() if stem else "CSV Report"


def build_html(
    template_html: str,
    headers: List[str],
    rows: List[List[str]],
    title: str,
    source_name: str,
    delimiter: str,
    truncated: bool,
    page_size: str,
    theme: str,
    compress: bool,
) -> str:
    now_local = datetime.datetime.now().astimezone()
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    meta = {
        "title": title,
        "generatedAt": now_local.strftime("%Y-%m-%d %H:%M:%S %Z").strip(),
        "generatedIso": now_local.isoformat(timespec="seconds"),
        "generatedUtc": now_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "sourceFile": source_name,
        "sourceHost": socket.gethostname(),
        "delimiter": delimiter,
        "totalRows": len(rows),
        "totalCols": len(headers),
        "truncated": truncated,
        "pageSize": page_size,
        "theme": theme,
        "compressed": compress,
        "version": __version__,
    }

    json_str = safe_json_dumps({"meta": meta, "headers": headers, "rows": rows})

    if compress:
        gz_bytes = gzip.compress(json_str.encode("utf-8"), compresslevel=6)
        b64 = base64.b64encode(gz_bytes).decode("ascii")
        payload_tag = f'<script id="report-data-gz" type="text/plain">{b64}</script>'
    else:
        payload_tag = f'<script id="report-data" type="application/json">{json_str}</script>'

    replacements = {
        "__HTML_TITLE__": html.escape(title, quote=True),
        "__INITIAL_THEME__": theme,
        "__PAYLOAD_TAG__": payload_tag,
    }
    # Single-pass regex substitution prevents embedded data from being re-scanned
    pattern = re.compile("|".join(re.escape(k) for k in replacements))
    return pattern.sub(lambda m: replacements[m.group(0)], template_html)


def atomic_write_text(output_path: str, content: str) -> None:
    """
    Write output atomically via temp file + os.replace() so cron jobs updating
    a live web server path never serve a half-written HTML file.
    Resolves symlinks on the parent directory so temp and target share a mount.
    """
    dest = Path(output_path)
    target_dir = dest.parent.resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / dest.name

    fd, tmp_name = tempfile.mkstemp(
        prefix=".csv2html_",
        suffix=".tmp",
        dir=str(target_dir),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as tmp_file:
            tmp_file.write(content)
        try:
            # Make readable by web servers (unlike mkstemp's default 0600)
            os.chmod(tmp_name, 0o644)
        except OSError:
            pass
        os.replace(tmp_name, str(target_path))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="csv2html.py",
        description=(
            "Convert a CSV file (or stdin) into a self-contained, offline interactive HTML report. "
            "Column selection, filtering, sorting, stats, and filtered CSV export happen in the HTML page."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 csv2html.py servers.csv -o /var/www/html/servers.html\n"
            "  python3 csv2html.py servers.csv -o report.html --title \"Fleet Inventory\" --compress\n"
            "  cat servers.csv | python3 csv2html.py - -o report.html --title \"Piped Report\" -q\n"
        ),
    )
    p.add_argument("input", help="Path to input CSV file, or '-' to read from stdin.")
    p.add_argument(
        "-o", "--output",
        required=True,
        help="Path to output HTML file, or '-' to write HTML to stdout.",
    )
    p.add_argument("-t", "--title", help="Report title (defaults to input filename).")
    p.add_argument(
        "-d", "--delimiter",
        type=parse_delimiter_arg,
        default="auto",
        help="CSV delimiter: auto (default), ',', ';', 'tab'/'\\t', '|', etc.",
    )
    p.add_argument(
        "--encoding",
        default="utf-8-sig",
        help="Input file encoding (default: utf-8-sig, strips Excel BOM).",
    )
    p.add_argument(
        "--template",
        type=Path,
        default=DEFAULT_TEMPLATE,
        help=f"Path to HTML template file (default: {DEFAULT_TEMPLATE.name} beside script).",
    )
    p.add_argument(
        "--page-size",
        choices=["25", "50", "100", "250", "500", "all"],
        default="50",
        help="Default rows per page (default: 50).",
    )
    p.add_argument(
        "--theme",
        choices=["auto", "light", "dark"],
        default="auto",
        help="Initial color theme (default: auto, respects OS preference).",
    )
    p.add_argument(
        "--compress",
        action="store_true",
        help="Gzip+base64 compress embedded data (~75-80%% smaller HTML; modern browsers).",
    )
    p.add_argument(
        "--no-header",
        action="store_true",
        help="Treat first row as data and generate column_1, column_2, ... headers.",
    )
    p.add_argument(
        "--max-rows",
        type=int,
        default=0,
        help="Limit number of rows embedded in report (0 = unlimited).",
    )
    p.add_argument(
        "--strict",
        action="store_true",
        help="Fail on encoding errors or inconsistent column counts.",
    )
    p.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="Suppress summary output (recommended for silent cron jobs).",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        template_html = load_template(args.template)
        headers, rows, delimiter, truncated, source_name = read_csv_data(
            input_path=args.input,
            delimiter_opt=args.delimiter,
            encoding=args.encoding,
            no_header=args.no_header,
            max_rows=args.max_rows,
            strict=args.strict,
        )
        title = args.title or default_title_from_source(source_name)
        html_doc = build_html(
            template_html=template_html,
            headers=headers,
            rows=rows,
            title=title,
            source_name=source_name,
            delimiter=delimiter,
            truncated=truncated,
            page_size=args.page_size,
            theme=args.theme,
            compress=args.compress,
        )

        if args.output == "-":
            sys.stdout.write(html_doc)
        else:
            atomic_write_text(args.output, html_doc)
            if not args.quiet:
                size_kb = len(html_doc.encode("utf-8")) / 1024.0
                print(
                    f"[csv2html] Generated {args.output} "
                    f"({len(rows):,} rows, {len(headers)} cols, "
                    f"{size_kb:,.1f} KB{' [gzip]' if args.compress else ''})"
                )
        return 0
    except Exception as exc:
        print(f"[csv2html] Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
