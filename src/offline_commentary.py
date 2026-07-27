"""Offline, non-repeating selection of pre-generated commentary assets."""

from __future__ import annotations

import json
import secrets
import hashlib
import html
import re
from datetime import datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OFFLINE_ASSETS_DIR = PROJECT_ROOT / "data" / "offline_ai"
MANIFEST_FILE = OFFLINE_ASSETS_DIR / "manifest.json"


class OfflineCommentaryError(RuntimeError):
    """Raised when offline commentary assets cannot be used safely."""


def _project_path(value: str, label: str) -> Path:
    path = (PROJECT_ROOT / value).resolve()
    try:
        path.relative_to(PROJECT_ROOT)
    except ValueError as exc:
        raise OfflineCommentaryError(
            f"The offline commentary manifest has an invalid {label} path."
        ) from exc
    return path


def load_manifest(manifest_path: Path = MANIFEST_FILE) -> dict[str, Any]:
    """Load and validate the offline asset manifest and required directories."""
    if not manifest_path.is_file():
        raise OfflineCommentaryError(
            f"Offline commentary manifest was not found: {manifest_path}"
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise OfflineCommentaryError(
            "The offline commentary manifest could not be read as valid UTF-8 JSON."
        ) from exc

    required = {
        "report_templates_directory",
        "stock_explanations_directory",
        "generated_reports_directory",
        "tickers",
    }
    missing = sorted(required - set(manifest))
    if missing:
        raise OfflineCommentaryError(
            "The offline commentary manifest is missing: " + ", ".join(missing)
        )

    report_dir = _project_path(
        str(manifest["report_templates_directory"]),
        "report template",
    )
    explanation_dir = _project_path(
        str(manifest["stock_explanations_directory"]),
        "stock explanation",
    )
    if not report_dir.is_dir():
        raise OfflineCommentaryError(
            f"Offline report template directory was not found: {report_dir}"
        )
    if not explanation_dir.is_dir():
        raise OfflineCommentaryError(
            f"Offline stock explanation directory was not found: {explanation_dir}"
        )
    if not isinstance(manifest["tickers"], list) or not manifest["tickers"]:
        raise OfflineCommentaryError(
            "The offline commentary manifest does not contain a valid ticker list."
        )
    return manifest


def _same_asset(path: Path, previous: str | Path | None) -> bool:
    if previous is None:
        return False
    try:
        return path.resolve() == Path(previous).resolve()
    except (OSError, TypeError, ValueError):
        return path.name == Path(str(previous)).name


def _choose_non_repeating(
    candidates: list[Path],
    previous: str | Path | None,
    label: str,
) -> Path:
    if not candidates:
        raise OfflineCommentaryError(f"No offline {label} files are available.")
    alternatives = [path for path in candidates if not _same_asset(path, previous)]
    pool = alternatives if alternatives else candidates
    return secrets.choice(pool)


def select_report_template(previous_template: str | Path | None = None) -> Path:
    """Select a report template without repeating the immediately prior one."""
    manifest = load_manifest()
    report_dir = _project_path(
        str(manifest["report_templates_directory"]),
        "report template",
    )
    templates = sorted(report_dir.glob("report_*.md"))
    expected_count = int(manifest.get("report_template_count", len(templates)))
    if len(templates) != expected_count:
        raise OfflineCommentaryError(
            "Offline report template inventory is incomplete: "
            f"expected {expected_count}, found {len(templates)}."
        )
    return _choose_non_repeating(templates, previous_template, "report template")


def read_markdown(path: str | Path) -> str:
    """Read one Markdown asset as UTF-8 with a user-friendly failure."""
    markdown_path = Path(path)
    if not markdown_path.is_file():
        raise OfflineCommentaryError(
            f"Offline Markdown asset was not found: {markdown_path}"
        )
    try:
        return markdown_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise OfflineCommentaryError(
            f"Offline Markdown asset could not be read: {markdown_path.name}"
        ) from exc


def save_selected_report(
    template_path: str | Path,
    generated_at: datetime | None = None,
) -> Path:
    """Copy a template into reports/ without overwriting any existing report."""
    manifest = load_manifest()
    content = read_markdown(template_path)
    reports_dir = _project_path(
        str(manifest["generated_reports_directory"]),
        "generated report",
    )
    reports_dir.mkdir(parents=True, exist_ok=True)
    timestamp = (generated_at or datetime.now()).strftime("%Y%m%d_%H%M%S")
    base_name = f"portfolio_report_{timestamp}"

    for suffix in range(0, 10_000):
        suffix_text = "" if suffix == 0 else f"_{suffix + 1:02d}"
        destination = reports_dir / f"{base_name}{suffix_text}.md"
        try:
            with destination.open("x", encoding="utf-8", newline="") as output:
                output.write(content)
            return destination
        except FileExistsError:
            continue
        except OSError as exc:
            raise OfflineCommentaryError(
                f"Generated report could not be saved in: {reports_dir}"
            ) from exc
    raise OfflineCommentaryError(
        "A unique generated-report filename could not be created."
    )


def generate_html_from_markdown(markdown_path: str | Path) -> Path:
    """Convert one saved report into a matching standalone, styled HTML file."""
    manifest = load_manifest()
    reports_dir = _project_path(
        str(manifest["generated_reports_directory"]),
        "generated report",
    )
    source_path = Path(markdown_path).resolve()
    if source_path.suffix.lower() != ".md" or source_path.parent != reports_dir:
        raise OfflineCommentaryError(
            "HTML can only be generated from a saved Markdown report in reports/."
        )

    markdown_content = read_markdown(source_path)
    if not markdown_content.strip():
        raise OfflineCommentaryError(
            f"The generated Markdown report is empty: {source_path.name}"
        )
    source_hash = hashlib.sha256(markdown_content.encode("utf-8")).hexdigest()

    try:
        import markdown as markdown_library

        body_html = markdown_library.markdown(
            markdown_content,
            extensions=["tables", "sane_lists"],
            output_format="html5",
        )
    except (ImportError, OSError, UnicodeError, ValueError) as exc:
        raise OfflineCommentaryError(
            "The generated Markdown report could not be converted to HTML."
        ) from exc
    if not body_html.strip():
        raise OfflineCommentaryError("Markdown conversion produced an empty HTML report.")

    # Add a responsive wrapper around Markdown tables without changing content.
    body_html = body_html.replace(
        "<table>",
        '<div class="table-scroll"><table>',
    ).replace("</table>", "</table></div>")
    source_name = html.escape(source_path.name, quote=True)
    document = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="source-markdown" content="{source_name}">
  <meta name="source-md-sha256" content="{source_hash}">
  <title>Portfolio Factor Report</title>
  <!-- source-markdown: {source_name} -->
  <!-- source-md-sha256: {source_hash} -->
  <style>
    :root {{
      color-scheme: light dark;
      --page-bg: #f3f5f7;
      --card-bg: #ffffff;
      --text: #17212b;
      --muted: #5d6873;
      --border: #d9dfe5;
      --header-bg: #edf1f4;
      --stripe-bg: #f8fafb;
      --accent: #234a6f;
      --shadow: 0 14px 38px rgba(25, 42, 58, 0.10);
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --page-bg: #11161c;
        --card-bg: #1b222a;
        --text: #eef2f5;
        --muted: #b5bec7;
        --border: #39434d;
        --header-bg: #27313b;
        --stripe-bg: #202933;
        --accent: #86b5dd;
        --shadow: 0 14px 38px rgba(0, 0, 0, 0.30);
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 42px 20px;
      background: var(--page-bg);
      color: var(--text);
      font-family: Inter, ui-sans-serif, -apple-system, BlinkMacSystemFont,
        "Segoe UI", Helvetica, Arial, sans-serif;
      font-size: 16px;
      line-height: 1.68;
    }}
    .report-card {{
      width: min(100%, 980px);
      margin: 0 auto;
      padding: clamp(28px, 5vw, 62px);
      background: var(--card-bg);
      border: 1px solid var(--border);
      border-radius: 14px;
      box-shadow: var(--shadow);
    }}
    h1, h2, h3 {{
      color: var(--text);
      line-height: 1.25;
      letter-spacing: -0.015em;
    }}
    h1 {{
      margin: 0 0 1.35rem;
      padding-bottom: 1rem;
      font-size: clamp(2rem, 5vw, 3rem);
      border-bottom: 3px solid var(--accent);
    }}
    h2 {{
      margin: 2.25rem 0 0.85rem;
      font-size: clamp(1.35rem, 3vw, 1.7rem);
    }}
    h3 {{ margin-top: 1.75rem; font-size: 1.16rem; }}
    p, li {{ max-width: 78ch; }}
    strong {{ color: var(--text); }}
    a {{ color: var(--accent); }}
    hr {{
      margin: 2.4rem 0;
      border: 0;
      border-top: 1px solid var(--border);
    }}
    .table-scroll {{
      width: 100%;
      margin: 1.25rem 0 1.75rem;
      overflow-x: auto;
      border: 1px solid var(--border);
      border-radius: 9px;
    }}
    table {{
      width: 100%;
      min-width: 690px;
      border-collapse: collapse;
      font-variant-numeric: tabular-nums;
    }}
    th, td {{
      padding: 0.72rem 0.8rem;
      border-bottom: 1px solid var(--border);
      text-align: right;
      white-space: nowrap;
    }}
    th {{
      background: var(--header-bg);
      color: var(--text);
      font-size: 0.9rem;
      font-weight: 700;
    }}
    th:nth-child(2), td:nth-child(2) {{ text-align: left; }}
    tbody tr:nth-child(even) {{ background: var(--stripe-bg); }}
    tbody tr:last-child td {{ border-bottom: 0; }}
    em {{ color: var(--muted); }}
    @media (max-width: 640px) {{
      body {{ padding: 14px 8px; font-size: 15px; }}
      .report-card {{ padding: 24px 18px; border-radius: 10px; }}
    }}
    @media print {{
      :root {{ --page-bg: #fff; --card-bg: #fff; --text: #000; }}
      body {{ padding: 0; background: #fff; }}
      .report-card {{
        width: 100%;
        max-width: none;
        padding: 0;
        border: 0;
        box-shadow: none;
      }}
      .table-scroll {{ overflow: visible; }}
    }}
  </style>
</head>
<body>
  <main class="report-card">
{body_html}
  </main>
</body>
</html>
"""
    if not document.strip():
        raise OfflineCommentaryError("HTML report generation produced no content.")

    html_dir = reports_dir / "html"
    try:
        html_dir.mkdir(parents=True, exist_ok=True)
        destination = html_dir / f"{source_path.stem}.html"
        with destination.open("w", encoding="utf-8", newline="") as output:
            output.write(document)
    except OSError as exc:
        raise OfflineCommentaryError(
            f"The HTML report could not be saved in: {html_dir}"
        ) from exc
    return destination


def resolve_html_report(report_identifier: str) -> Path:
    """Resolve a safe generated-report identifier strictly inside reports/html."""
    identifier = str(report_identifier).strip()
    if identifier.endswith(".html"):
        identifier = identifier[:-5]
    if (
        not identifier
        or "/" in identifier
        or "\\" in identifier
        or ".." in identifier
        or re.fullmatch(
            r"portfolio_report_[0-9]{8}_[0-9]{6}(?:_[0-9]{2,})?",
            identifier,
        )
        is None
    ):
        raise OfflineCommentaryError(
            "The requested report identifier is invalid."
        )

    manifest = load_manifest()
    reports_dir = _project_path(
        str(manifest["generated_reports_directory"]),
        "generated report",
    )
    html_dir = (reports_dir / "html").resolve()
    candidate = (html_dir / f"{identifier}.html").resolve()
    if candidate.parent != html_dir:
        raise OfflineCommentaryError(
            "The requested report identifier is outside the approved directory."
        )
    if not candidate.is_file():
        raise OfflineCommentaryError(
            "The requested HTML report does not exist."
        )
    return candidate


def read_html_report(report_identifier: str) -> tuple[Path, str]:
    """Read one validated generated HTML report without generating new content."""
    report_path = resolve_html_report(report_identifier)
    try:
        content = report_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise OfflineCommentaryError(
            "The requested HTML report could not be read."
        ) from exc
    if not content.strip():
        raise OfflineCommentaryError("The requested HTML report is empty.")
    return report_path, content


def select_stock_explanation(
    ticker: str,
    previous_explanation: str | Path | None = None,
) -> Path:
    """Select one ticker explanation without an immediate repeat."""
    manifest = load_manifest()
    normalized_ticker = ticker.strip().upper()
    available_tickers = {str(value).upper() for value in manifest["tickers"]}
    if normalized_ticker not in available_tickers:
        raise OfflineCommentaryError(
            f"No offline explanation is configured for {normalized_ticker}."
        )

    explanation_root = _project_path(
        str(manifest["stock_explanations_directory"]),
        "stock explanation",
    )
    ticker_dir = explanation_root / normalized_ticker
    if not ticker_dir.is_dir():
        raise OfflineCommentaryError(
            f"Offline explanation directory was not found for {normalized_ticker}."
        )
    explanations = sorted(ticker_dir.glob("explanation_*.md"))
    expected_count = int(manifest.get("explanations_per_stock", len(explanations)))
    if len(explanations) != expected_count:
        raise OfflineCommentaryError(
            f"Offline explanation inventory for {normalized_ticker} is incomplete: "
            f"expected {expected_count}, found {len(explanations)}."
        )
    return _choose_non_repeating(
        explanations,
        previous_explanation,
        f"{normalized_ticker} explanation",
    )


def project_relative_path(path: str | Path) -> str:
    """Return a display-safe project-relative path."""
    try:
        return Path(path).resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError as exc:
        raise OfflineCommentaryError(
            "The generated report path is outside the project directory."
        ) from exc
