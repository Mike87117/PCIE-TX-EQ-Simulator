"""
Everything that the web page can ask for.

It uses the calculations of pcie_eq, so that the page shows the same results as the desktop program. The page only
sends changed settings, and draws what it gets back.
"""

import json

import numpy as np

from pcie_eq.help_texts import MENU_TIPS
from pcie_eq.settings_format import FORMAT, VERSION, read_settings, settings_text, stored_limits, units_settings
from webapp import jobs
from webapp.help import HEADER_TIPS, PARTS_HELP, RANGE, bilingual, build_guide
from webapp.history import History
from webapp.report import Report
from webapp.tabs import NrzTab, Pam4Tab
from webapp.windows import CHANNEL, DENSITY, PRESETS, UNITS, PageUnits, make_windows

__all__ = ["PATTERN_SEED", "Simulator"]

PATTERN_SEED = 7
_KEPT_JOBS = 8


class Simulator:
    def __init__(self):
        rng, self.units = np.random.RandomState(PATTERN_SEED), PageUnits()
        self.tabs = {"nrz": NrzTab(rng, self.units), "pam4": Pam4Tab(rng, self.units)}
        self.windows = make_windows(self.tabs, self.units)
        self.history, self.is_density, self._report = History(self.tabs, self.units), False, None
        # The last jobs of all windows, as (number, window, job).
        self._jobs, self._count = [], 0

    def describe(self):
        """Return the controls of the tabs and the windows, and all explanations, as JSON."""
        tabs = {name: tab.describe() for name, tab in self.tabs.items()}
        windows = [
            {
                "name": name, "tip": tip and bilingual(tip), "is_check": name == DENSITY,
                "tabs": {tab: window.describe() for tab, window in self.windows.get(name, {}).items()},
            } for name, tip in (*MENU_TIPS.items(), (CHANNEL, None))  # Without a tip, it is not in the View list.
        ]
        return json.dumps({
            "tabs": tabs, "windows": windows, "guide": build_guide(tabs), "parts": PARTS_HELP, "range": bilingual(RANGE),
            "header": HEADER_TIPS,
        })

    def update(self, tab, changes):
        """
        Apply [name, value] pairs, given as JSON, to a tab, and simulate it.

        All changes with the same number as a third item, while a slider is held, are one step for undo.
        Return the texts and numbers as JSON, and the arrays for the plots. Refused changes are named in "message".
        """
        messages = _apply(json.loads(changes), lambda *change: self._change(tab, *change))
        data, arrays = self.tabs[tab].result(self.is_density)
        others = {"tab": tab, "message": messages, "is_density": self.is_density, "history": self.history.describe()}
        return json.dumps(data | others), arrays

    def _change(self, tab, name, value, drag=None):
        if name == "density":
            self.is_density = bool(value)
            return ""
        message = self.tabs[tab].change(name, value)
        # Buttons, check boxes, files and parts.
        self.history.record(drag, is_new=isinstance(value, (bool, dict)) or name == "tap_count")
        return message

    def step(self, tab, is_redo):
        """Undo or redo. Return the tab to show as JSON, which is tab if nothing in the other one has changed."""
        return json.dumps({"tab": self.history.go(is_redo) or tab})

    def hints(self, tab):
        """Return the Auto buttons of a tab that would now choose something else, with a label and the reason, as JSON."""
        marks = {action: [label, bilingual(reason)] for action, (label, reason) in self.tabs[tab].advice().items()}
        return json.dumps({"tab": tab, "marks": marks})

    # ---------- Files ----------

    def save(self, tab):
        """Return the text of a settings file. tab is the one that is shown."""
        self.history.mark_saved()
        return settings_text({
            "format": FORMAT, "version": VERSION, "active_tab": tab.upper(),
            **units_settings(self.units.swing_mv, self.units.limits),
            **{key: shown.stored() for key, shown in self.tabs.items()},
        })

    def open(self, path, name):
        """Use a settings file. Return the tab to show, or null and a message if nothing was changed, as JSON."""
        try:
            settings = read_settings(path)
        except (OSError, ValueError) as error:
            return json.dumps({"tab": None, "message": f"Could not open {name}. Nothing was changed. {error}"})
        self.units.swing_mv, self.units.limits = settings["tx_swing_mv"], stored_limits(settings)
        for key, tab in self.tabs.items():
            tab.use_stored(settings[key])
        self.history.record(is_new=True)
        self.history.mark_saved()
        return json.dumps({"tab": settings["active_tab"].lower(), "message": ""})

    def report(self, tab):
        """Begin a report. Return the number of its job and its file name as JSON."""
        self._report = report = Report(self.tabs[tab], self.windows[PRESETS][tab].options["target"])
        return json.dumps({"number": self._number(report, report.job), "name": report.name})

    def report_plots(self):
        """After the job, return the plots that the report needs, or an error, as JSON, and their arrays."""
        sheet = self._report.sheet()
        return json.dumps({"plots": sheet.data["plots"], "error": self._report.error}), sheet.arrays

    def report_text(self, pictures):
        """Return the report as HTML. pictures are described in Report.text()."""
        text, self._report = self._report.text(pictures), None
        return text

    # ---------- Windows ----------

    def window(self, name, tab, changes="[]", is_opened=False):
        """
        Apply changes to the options of a window, and return what it shows as JSON, and its arrays.

        "job" is the number of the calculation that is missing, or null. job() returns it.
        """
        window = self.windows[name][tab]
        changes = json.loads(changes)
        if is_opened:
            window.open()
        messages = _apply(changes, window.change)
        is_return = any(change[0] == "return" for change in changes)
        if changes:
            self.history.record(is_new=is_return)
        sheet, job = window.show()
        data = sheet.data | {
            "window": name, "tab": tab, "refused": messages, "job": job and self._number(window, job),
            # These can change the settings of the page.
            "is_page_changed": bool(changes) and (name == UNITS or is_return),
        }
        return json.dumps(data), sheet.arrays

    def _number(self, window, job):
        """Return the number of a job. An equal one of the same window keeps its number."""
        for number, known, other in self._jobs:
            if known is window and other.key == job.key:
                return number
        self._count += 1
        self._jobs = [*self._jobs[1 - _KEPT_JOBS:], (self._count, window, job)]
        return self._count

    def job(self, number):
        """Return a packed job for jobs.run(), which can be in another Python."""
        job = self._find(number)[1]
        return jobs.pack(job.function, job.arguments)

    def finish(self, number, result, error=""):
        """Give the packed result of a job to its window, or the reason why there is none."""
        window, job = self._find(number)
        self._jobs = [entry for entry in self._jobs if entry[0] != number]
        if window is not None:
            window.finish(job, None if error else jobs.unpack(result), error)

    def _find(self, number):
        return next(((window, job) for known, window, job in self._jobs if known == number), (None, None))

    def choose(self, name, tab, index):
        """Use the settings of a row or a point of a window. Return the tab that has them now, as JSON."""
        used, message = self.windows[name][tab].choose(index)
        self.history.record(is_new=True)
        return json.dumps({"tab": used.key, "message": message})


def _apply(changes, change):
    """Make all changes that are possible, and return the messages about the others as one text."""
    messages = []
    for entry in changes:
        try:
            messages.append(change(*entry))
        except (ValueError, OSError) as error:
            messages.append(str(error))
    return " ".join(filter(None, messages))
