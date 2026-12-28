"""Descriptions of the controls, from which the page builds them."""

from webapp.help import bilingual

__all__ = ["buttons", "check", "choice", "explain", "file", "grid", "group", "note", "number", "slider", "window"]


def group(title, *rows):
    return {"title": title, "rows": rows}


def slider(name, label, low, high, step, digits, auto=None):
    """A slider with a box for typing. auto is the action of an Auto button next to it."""
    return {
        "kind": "slider", "name": name, "label": label, "low": low, "high": high, "step": step, "digits": digits,
        "auto": auto,
    }


def number(name, label, low, high, digits):
    """A box for typing, without a slider."""
    return {"kind": "number", "name": name, "label": label, "low": low, "high": high, "digits": digits}


def grid(name, heading, rows, columns):
    """
    A table of boxes. rows are names, and columns are (label, low, high, digits).

    The value is a list of rows, and a change is sent as [name of the row, number of the column, value].
    """
    return {"kind": "grid", "name": name, "label": heading, "rows": rows, "columns": columns}


def choice(name, label, options):
    return {"kind": "choice", "name": name, "label": label, "options": list(options)}


def check(name, label):
    return {"kind": "check", "name": name, "label": label}


def file(name, label, accept):
    return {"kind": "file", "name": name, "label": label, "accept": accept}


def window(name, label):
    """A button that opens the window with the name of its label."""
    return {"kind": "window", "name": name, "label": label}


def note(name):
    """A line of text that comes with each result."""
    return {"kind": "note", "name": name}


def buttons(*actions):
    """Pairs of an action and its label."""
    return {"kind": "buttons", "name": actions[0][0], "actions": actions}


def explain(tips, groups):
    """Add the explanations to the rows of the groups. tips has them by the name of a setting or action."""
    for row in (row for shown in groups for row in shown["rows"]):
        row["tip"] = bilingual(tips[row["name"]]) if row["kind"] not in ("buttons", "note") else None
        if row["kind"] == "buttons":
            row["actions"] = [(action, label, bilingual(tips[action])) for action, label in row["actions"]]
        if row.get("auto"):
            row["auto_tip"] = bilingual(tips[row["auto"]])
    return groups
