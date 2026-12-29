"""
Write the manual and the teaching guide as one HTML file each, so that they can be given to others without a folder.

    python docs/build_manual.py

The files contain their pictures. They are written into dist. Building the program with PyInstaller writes them too.
"""

import base64
import re
from html import escape
from pathlib import Path

DOCS = Path(__file__).resolve().parent
MANUAL, GUIDE = DOCS / "MANUAL_zh-TW.html", DOCS / "USER_GUIDE_zh-TW.md"
MANUAL_NAME, GUIDE_NAME = "PCIE-TX-EQ-Simulator_使用說明.html", "PCIE-TX-EQ-Simulator_教學指南.html"
GITHUB = "https://github.com/Mike87117/PCIE-TX-EQ-Simulator/blob/main/docs/"
_TYPES = {".png": "image/png", ".svg": "image/svg+xml"}


def _embed_pictures(page):
    def embed(match):
        path = DOCS / match[1]
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        return f'src="data:{_TYPES[path.suffix]};base64,{data}"'

    return re.sub(r'src="(images/[^"]+)"', embed, page)


# ---------- The guide ----------
# It is written in Markdown, and uses only a few kinds of it. Anything else raises ValueError.

def _link(match):
    text, target = match.groups()
    # The manual is given away next to the guide. The other documents are only on GitHub.
    return f'<a href="{MANUAL_NAME if target == MANUAL.name else GITHUB + target}">{text}</a>'


def _inline(text):
    """Return the HTML of a text with **bold**, `code` and [links](target)."""
    parts = re.split(r"`([^`]+)`", text)
    for index, part in enumerate(parts):
        part = escape(part, quote=False)
        if index % 2:
            tag = "kbd" if re.fullmatch(r"F1|Ctrl\+[A-Z]", part) else "code"
            parts[index] = f"<{tag}>{part}</{tag}>"
        else:
            parts[index] = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _link, re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", part))
    return "".join(parts)


def _join(lines):
    """Join the lines of a paragraph. There is no space between Chinese characters."""
    text = lines[0]
    for line in lines[1:]:
        text += (" " if text[-1].isascii() and line[0].isascii() else "") + line
    return text


def _table(lines):
    rows = [[_inline(cell.strip()) for cell in line.strip().strip("|").split("|")] for line in lines]
    if len({len(row) for row in rows}) != 1 or not re.fullmatch(r"[|-]+", lines[1]):
        raise ValueError(f"Not a table: {lines[0]}")
    head, body = "".join(f"<th>{cell}</th>" for cell in rows[0]), "".join(
        f"<tr>{''.join(f'<td>{cell}</td>' for cell in row)}</tr>\n" for row in rows[2:]
    )
    return f'<div class="wide"><table>\n<thead><tr>{head}</tr></thead>\n<tbody>\n{body}</tbody>\n</table></div>'


def _block(text):
    """Return the HTML of the lines between two empty lines."""
    lines = text.split("\n")
    if text.startswith("```"):
        return f"<pre><code>{escape(_code(lines), quote=False)}</code></pre>"
    if text.startswith("### "):
        return f"<h3>{_inline(text[4:])}</h3>"
    if picture := re.fullmatch(r"!\[([^\]]+)\]\((images/[^)]+)\)", text):
        name = escape(picture[1])
        return f'<figure><img class="shot" src="{picture[2]}" alt="{name}"><figcaption>{name}</figcaption></figure>'
    if text.startswith("|"):
        return _table(lines)
    for pattern, tag in ((r"- (.+)", "ul"), (r"\d+\. (.+)", 'ol class="steps"')):
        items = [re.fullmatch(pattern, line) for line in lines]
        if all(items):
            return f"<{tag}>\n" + "".join(f"<li>{_inline(item[1])}</li>\n" for item in items) + f"</{tag[:2]}>"
    if re.match(r"[-#>!]|\d+\. |\s", text) or any(line.startswith((" ", "- ", "|", "```")) for line in lines):
        raise ValueError(f"The page cannot show this part of the guide: {text[:80]}")
    return f"<p>{_inline(_join(lines))}</p>"


def _code(lines):
    if len(lines) < 3 or lines[-1] != "```" or "```" in "".join(lines[1:-1]):
        raise ValueError(f"Not a block of code: {lines[0]}")
    return "\n".join(lines[1:-1])


def _blocks(text):
    return "\n".join(_block(part) for part in re.split(r"\n\n+", text.strip()))


def guide_page():
    """Return the guide as a page that looks like the manual."""
    beginning, *chapters = re.split(r"^## ", GUIDE.read_text(encoding="utf-8"), flags=re.M)
    title, first, rest = beginning.strip().split("\n\n", 2)
    manual = MANUAL.read_text(encoding="utf-8")
    style, script = (re.search(f"<{tag}>.*?</{tag}>", manual, re.S)[0] for tag in ("style", "script"))
    names, sections = zip(*(chapter.split("\n", 1) for chapter in chapters))
    contents = "\n".join(f'<a href="#part{number}">{_inline(name)}</a>' for number, name in enumerate(names))
    main = "\n".join(
        f'<section id="part{number}">\n<h2>{_inline(name)}</h2>\n{_blocks(section)}\n</section>'
        for number, (name, section) in enumerate(zip(names, sections))
    )
    name = _inline(title.removeprefix("# "))
    return f"""<!DOCTYPE html>
<html lang="zh-Hant-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} | PCIe TX/RX EQ 教學模擬器</title>
{style}
</head>
<body>
<header><div class="top">
<h1>{name}</h1>
{_block(first)}
</div></header>
<div class="page">
<nav aria-label="目錄">
{contents}
</nav>
<main>
<section>
{_blocks(rest)}
</section>
{main}
</main>
</div>
{script}
</body>
</html>
"""


# ---------- Files ----------

def build_documents(folder):
    """Write both files into a folder and return their paths."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    pages = {MANUAL_NAME: MANUAL.read_text(encoding="utf-8"), GUIDE_NAME: guide_page()}
    for name, page in pages.items():
        (folder / name).write_text(_embed_pictures(page), encoding="utf-8")
    return [folder / name for name in pages]


if __name__ == "__main__":
    print(*build_documents(DOCS.parent / "dist"), sep="\n")
