"""Plots and tables as JSON-ready values and arrays, which the page can draw."""

import numpy as np

from webapp.help import bilingual, spoken

__all__ = ["Plot", "Sheet", "cell", "color", "picture"]

GRAY = (200, 200, 200)


def color(values):
    return f"rgb({', '.join(map(str, values))})"


def picture(name, levels, stops, place):
    """
    Return the description of an image, and its values by row from the lowest one.

    levels[column, row] are from 0 to 255: 0 is transparent, and the others go through the colors of stops. place has
    the edges in the units of the axes: left, right, bottom, top.
    """
    columns, rows = levels.shape
    described = {"name": name, "columns": columns, "rows": rows, "stops": [list(stop) for stop in stops], "place": list(place)}
    # In one dimension, because the browser would get a list of rows otherwise.
    return described, levels.T.astype(np.uint8).ravel()


class Plot(dict):
    """A plot with its items in drawing order. dash is "", "dash" or "dot"."""

    def __init__(self, sheet, title, x, y, x_label, y_label, **others):
        ends = {name: [float(end) for end in limits] for name, limits in (("x", x), ("y", y))}
        super().__init__(title=title, **ends, x_label=x_label, y_label=y_label, items=[], legend=[], targets=[], **others)
        self._sheet = sheet

    def _add(self, kind, **item):
        self["items"].append({"kind": kind, **item})

    def line(self, x, y, line_color, dash="", width=2, name="", has_points=False):
        self._add(
            "line", x=self._sheet.keep(x), y=self._sheet.keep(y), color=color(line_color), dash=dash, width=width,
            has_points=has_points,
        )
        if name:
            self["legend"].append([name, color(line_color), dash])

    def bars(self, x, heights, width, bar_color, name):
        """Bars from 0 to their height. x has their middles."""
        self._add(
            "bars", x=[float(value) for value in x], y=[float(value) for value in heights], width=width, color=color(bar_color),
        )
        self["legend"].append([name, color(bar_color), ""])

    def segment(self, x1, y1, x2, y2, line_color, width):
        self._add("segment", ends=[float(end) for end in (x1, y1, x2, y2)], color=color(line_color), width=width)

    def mark(self, axis, at, text="", line_color=GRAY, dash="dash", place=0.95):
        """A line across the whole plot at a value of an axis. place is the position of the text along it."""
        self._add("mark", axis=axis, at=float(at), text=text, color=color(line_color), dash=dash, place=place)

    def points(self, x, y, shape, point_color, size, texts=()):
        self._add(
            "points", x=[float(value) for value in x], y=[float(value) for value in y], shape=shape, color=color(point_color),
            size=size, texts=list(texts),
        )

    def image(self, levels, stops, place):
        described, values = picture(f"image{len(self._sheet.arrays)}", levels, stops, place)
        self._sheet.arrays[described["name"]] = values
        self._add("image", image=described)

    def target(self, x, y, text, half=None, choice=None):
        """Text for the mouse at a point, or in a cell with these half sizes. choice makes it clickable."""
        self["targets"].append({
            "x": float(x), "y": float(y), "text": text, "half": half and [float(size) for size in half], "choice": choice,
        })


def cell(text, tip="", background=None, text_color=None):
    """tip can have several lines, which stay lines."""
    return {
        "text": text, "tip": spoken(tip) if tip else None, "background": background and color(background),
        "color": text_color and color(text_color),
    }


class Sheet:
    """What a window shows."""

    def __init__(self):
        self.arrays = {}
        self.data = {
            "plots": [], "is_side_by_side": False, "table": None, "summary": [], "summary_tip": None, "message": None,
            "is_busy": False, "status": "", "steps": [0, 1], "disabled": [],
        }

    def keep(self, values):
        name = f"line{len(self.arrays)}"
        self.arrays[name] = np.ascontiguousarray(values, dtype=np.float32)
        return name

    def plot(self, *arguments, **others):
        plot = Plot(self, *arguments, **others)
        self.data["plots"].append(plot)
        return plot

    def table(self, headers, tips=None):
        """headers are texts, and tips has explanations by the number of the column."""
        columns = [{"text": text, "tip": bilingual(tips[number]) if tips and number in tips else None}
                   for number, text in enumerate(headers)]
        self.data["table"] = {"columns": columns, "rows": []}

    def row(self, cells, tip="", choice=None, is_best=False, is_current=False, is_title=False):
        self.data["table"]["rows"].append({
            "cells": [text if isinstance(text, dict) else cell(text) for text in cells],
            "tip": spoken(tip) if tip else None, "choice": choice, "is_best": is_best, "is_current": is_current,
            "is_title": is_title,
        })

    def say(self, message):
        """Show an explanation above the plots."""
        self.data["message"] = spoken(message) if message else None
