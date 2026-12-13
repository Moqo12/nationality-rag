"""HTML -> Markdown conversion that keeps tables intact (rowspan/colspan flattened into a
regular grid rather than dropped).

Ported from the proxy-rag project. GOV.UK content is modern, semantic HTML with real
<h1>-<h6> tags, so the bold-paragraph-to-heading promotion below is mostly a no-op here -
it's kept because it's harmless (bails out immediately when no inline font-size styles are
present) and some older GOV.UK pages / copy-pasted Whitehall content still rely on it.

Nested tables inside a single cell are not handled; such a cell's text is taken as plain text.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, NavigableString, Tag

_HEADING_RE = re.compile(r"^h([1-6])$")

_DISPLAY_NONE_RE = re.compile(r"display\s*:\s*none", re.IGNORECASE)
_FONT_SIZE_RE = re.compile(r"font(?:-size)?:\s*(\d+)pt", re.IGNORECASE)
_MAX_HEADING_LEN = 120


def html_to_markdown(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "head"]):
        tag.decompose()
    for tag in soup.find_all(style=_DISPLAY_NONE_RE):
        tag.decompose()
    _promote_bold_paragraphs_to_headings(soup)
    text = _walk(soup.body or soup)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def _promote_bold_paragraphs_to_headings(soup: BeautifulSoup) -> None:
    all_sizes: list[int] = [
        int(m.group(1))
        for el in soup.find_all(style=True)
        if (m := _FONT_SIZE_RE.search(el["style"]))
    ]
    if not all_sizes:
        return
    body_size = max(set(all_sizes), key=all_sizes.count)  # the most common font size = body text

    candidates: list[tuple[Tag, int]] = []
    for p in soup.find_all("p"):
        text = p.get_text(" ", strip=True)
        if not text or len(text) > _MAX_HEADING_LEN or p.find("table"):
            continue
        bold_text = " ".join(b.get_text(" ", strip=True) for b in p.find_all(["b", "strong"]))
        if bold_text != text:
            continue  # paragraph isn't entirely bold - a heading has no non-bold content
        size = next(
            (
                int(m.group(1))
                for el in (p, *p.find_all(True))
                if (m := _FONT_SIZE_RE.search(el.get("style", "")))
            ),
            None,
        )
        if size is not None and size > body_size:
            candidates.append((p, size))

    distinct_sizes = sorted({size for _, size in candidates}, reverse=True)
    level_by_size = {size: min(i + 1, 6) for i, size in enumerate(distinct_sizes)}
    for p, size in candidates:
        heading = soup.new_tag(f"h{level_by_size[size]}")
        heading.string = p.get_text(" ", strip=True)
        p.replace_with(heading)


def _walk(node) -> str:
    if isinstance(node, NavigableString):
        return str(node)
    if not isinstance(node, Tag):
        return ""

    name = node.name
    heading_match = _HEADING_RE.match(name or "")
    if heading_match:
        text = node.get_text(" ", strip=True)
        return f"\n\n{'#' * int(heading_match.group(1))} {text}\n\n" if text else ""

    if name == "table":
        markdown_table = _grid_to_markdown(_flatten_table(node))
        return f"\n\n{markdown_table}\n\n" if markdown_table else ""

    if name in ("ul", "ol"):
        items = [
            f"{'-' if name == 'ul' else f'{i}.'} {li.get_text(' ', strip=True)}"
            for i, li in enumerate(node.find_all("li", recursive=False), start=1)
            if li.get_text(strip=True)
        ]
        return "\n" + "\n".join(items) + "\n" if items else ""

    if name == "br":
        return "\n"

    if name in ("p", "div"):
        inner = "".join(_walk(child) for child in node.children).strip()
        return f"\n\n{inner}\n\n" if inner else ""

    return "".join(_walk(child) for child in node.children)


def _flatten_table(table: Tag) -> list[list[str]]:
    """Expand rowspan/colspan into a plain grid by repeating the spanned cell's text."""
    grid: list[list[str]] = []
    pending: dict[int, list] = {}  # col -> [rows_remaining, text]

    for tr in table.find_all("tr"):
        cells = tr.find_all(["td", "th"], recursive=False)
        row: list[str] = []
        col = 0
        cell_idx = 0
        while cell_idx < len(cells) or col in pending:
            if col in pending:
                remaining, text = pending[col]
                row.append(text)
                if remaining <= 1:
                    del pending[col]
                else:
                    pending[col][0] = remaining - 1
                col += 1
                continue
            cell = cells[cell_idx]
            cell_idx += 1
            text = cell.get_text(" ", strip=True)
            colspan = _safe_int(cell.get("colspan"), 1)
            rowspan = _safe_int(cell.get("rowspan"), 1)
            for offset in range(colspan):
                row.append(text)
                if rowspan > 1:
                    pending[col + offset] = [rowspan - 1, text]
            col += colspan
        if row:
            grid.append(row)
    return grid


def _safe_int(value: str | None, default: int) -> int:
    try:
        return max(1, int(value)) if value else default
    except ValueError:
        return default


def _grid_to_markdown(grid: list[list[str]]) -> str:
    if not grid:
        return ""
    width = max(len(row) for row in grid)
    padded = [row + [""] * (width - len(row)) for row in grid]

    def esc(cell: str) -> str:
        return cell.replace("|", "\\|").replace("\n", " ").strip()

    lines = [
        "| " + " | ".join(esc(c) for c in padded[0]) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    lines.extend("| " + " | ".join(esc(c) for c in row) + " |" for row in padded[1:])
    return "\n".join(lines)
