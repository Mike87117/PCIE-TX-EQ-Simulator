"""Turn the parts of a report into one HTML file that needs no other files."""

from base64 import b64encode
from dataclasses import dataclass
from html import escape

__all__ = ["Heading", "Picture", "Table", "Text", "report_html"]

STYLE = """
body { font: 14px/1.5 "Segoe UI", Arial, sans-serif; color: #1f2328; background: #fff;
       max-width: 1000px; margin: 24px auto; padding: 0 16px; }
h1 { font-size: 24px; margin-bottom: 4px; }
h2 { font-size: 18px; margin-top: 32px; border-bottom: 1px solid #d0d7de; padding-bottom: 4px; }
table { border-collapse: collapse; margin: 12px 0; font-variant-numeric: tabular-nums; }
th, td { border: 1px solid #d0d7de; padding: 4px 10px; text-align: left; }
th { background: #f6f8fa; }
tr.best td { background: #d6f0d6; font-weight: 600; }
figure { margin: 12px 0; }
img { max-width: 100%; }
.wide { overflow-x: auto; }
@media print {
  body { margin: 0; max-width: none; font-size: 11px; }
  h2 { break-after: avoid; }
  table { margin: 6px 0; }
  th, td { padding: 1px 8px; }
  h2 { margin-top: 16px; }
  img { max-height: 65mm; }
  figure, tr { break-inside: avoid; }
  th, tr.best td { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
}
"""


@dataclass(frozen=True)
class Heading:
    text: str


@dataclass(frozen=True)
class Text:
    text: str


@dataclass(frozen=True)
class Table:
    """best is the index of the row to highlight. Without headers, the first column names the rows."""
    rows: list
    headers: tuple = ()
    best: int | None = None


@dataclass(frozen=True)
class Picture:
    png: bytes
    description: str


def _table(table):
    head = "".join(f'<th scope="col">{escape(text)}</th>' for text in table.headers)
    lines = [f"<thead><tr>{head}</tr></thead>"] if head else []
    lines.append("<tbody>")
    for index, row in enumerate(table.rows):
        cells = [f"<td>{escape(text)}</td>" for text in row]
        if not head:
            cells[0] = f'<th scope="row">{escape(row[0])}</th>'
        start = '<tr class="best">' if index == table.best else "<tr>"
        lines.append(start + "".join(cells) + "</tr>")
    lines.append("</tbody>")
    return '<div class="wide"><table>\n' + "\n".join(lines) + "\n</table></div>"


def _part(part):
    if isinstance(part, Heading):
        return f"<h2>{escape(part.text)}</h2>"
    if isinstance(part, Text):
        return f"<p>{escape(part.text)}</p>"
    if isinstance(part, Table):
        return _table(part)
    data = b64encode(part.png).decode("ascii")
    return f'<figure><img src="data:image/png;base64,{data}" alt="{escape(part.description)}"></figure>'


def report_html(title, parts):
    """All texts are shown as they are, so a file name cannot add formatting or scripts."""
    body = "\n".join(map(_part, parts))
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n<style>{STYLE}</style>\n</head>\n"
        f"<body>\n<h1>{escape(title)}</h1>\n{body}\n</body>\n</html>\n"
    )
