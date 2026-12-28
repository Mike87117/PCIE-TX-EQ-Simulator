"""
The windows of the View list. They show the same results as those of the desktop program.

A window takes the settings of its tab, and shows its last result. If that does not belong to the settings, it names a
Job, which the page runs in another worker. The page sends the result back, and then asks the window again.
"""

from collections import namedtuple
from dataclasses import replace

import numpy as np

from pcie_eq.burst_view import (
    BURST_AXIS, BURST_HEADERS, BURST_PLOTS, COUNTS, COUNT_TIP, RECEIVERS, at_least, burst_range, burst_rows, describe_bursts,
)
from pcie_eq.channel_view import (
    CTLE_COLOR, CURSORS, CURSOR_TITLE, GAIN_TITLE, IMPULSE_LABEL, IMPULSE_TITLE, MAX_FREQUENCY, STAGE_COLORS, cursor_name,
    take_channel_view,
)
from pcie_eq.compare_view import changed_settings, result_rows
from pcie_eq.error_bursts import burst_key, calculate_error_bursts
from pcie_eq.eq_search import search_equalization, search_key
from pcie_eq.eye_units import (
    DEFAULT_LIMITS, DEFAULT_SWING_MV, MAX_HEIGHT_MV, MAX_WIDTH_UI, NO_LIMIT, RATES, SWING_LIMITS_MV, UNIT_NAMES, EyeUnits,
)
from pcie_eq.help_texts import CURSOR_TIP, MENU_TIPS, WINDOW_SETUP
from pcie_eq.jitter_breakdown import ALL_TYPES, breakdown_key, calculate_jitter_breakdown
from pcie_eq.jitter_view import JITTER_HEADERS, JITTER_ROWS, NO_JITTER_TEXT, describe_jitter, drawn_eye, jitter_texts
from pcie_eq.metrics import has_jitter
from pcie_eq.preset_compare import best_opening
from pcie_eq.preset_view import (
    describe_presets, describe_search, opening_tip, preset_header_tips, preset_headers, preset_name, preset_texts,
    search_headers, search_texts,
)
from pcie_eq.rate_view import (
    BELOW_LIMITS, CLOSED, KEEP_JITTER_TIP, KEEP_NOISE_TIP, NO_LINE, OPEN, can_apply, describe_rates, describe_tab, make_cases,
    rate_headers, rate_row,
)
from pcie_eq.result_texts import NRZ_EYES, OPENING_TIP, PAM4_EYES, TARGET_TIP, TARGETS, TIME_LABEL, format_numbers, target_name
from pcie_eq.statistical_eye import FLOOR
from pcie_eq.statistical_view import density_levels, describe_eye, limit_bars, voltage_end
from pcie_eq.sweep import CTLE, SWEEPS, calculate_sweep, make_sweep, sweep_key
from pcie_eq.sweep_view import AUTO_CTLE_TIP, AUTO_TIPS, MISSING, SETTING_TIP, SWEEP_NAMES, SweepView, sweep_stage
from pcie_eq.tap_map import MAP_STEP, calculate_tap_map, tap_map_key
from pcie_eq.tap_map_view import BEST_COLOR, CLOSED_COLOR, CURRENT_COLOR, HEIGHT_COLORS, TapMapView
from pcie_eq.tdr_view import (
    RISE_TIMES_PS, RISE_TIP, describe_reflection, describe_tdr, impedance_range, reflection_range, reflection_sizes, take_tdr,
)
from webapp import jobs
from webapp.controls import buttons, check, choice, explain, grid, group, number
from webapp.drawing import Sheet, cell
from webapp.help import bilingual

__all__ = ["CHANNEL", "DENSITY", "PRESETS", "UNITS", "Job", "PageUnits", "draw_statistical_eye", "make_windows"]

DENSITY, PRESETS, UNITS, CHANNEL = "Density Eye", "Compare Presets", "Units and Eye Limits", "View Channel"
WHITE = (255, 255, 255)
# The same as in the desktop program. tests/test_web.py compares them.
PASSED_COLOR, FAILED_COLOR = (90, 220, 90), (255, 80, 80)
REFERENCE_COLOR, SWEEP_COLOR, LIMIT_COLOR = (255, 90, 200), (80, 170, 255), (255, 120, 120)
INPUT_COLOR, OUTPUT_COLOR, PART_COLOR, NYQUIST_COLOR = (80, 170, 255), (255, 165, 0), (150, 200, 150), (255, 255, 0)
BETTER, WORSE, BELOW_LIMITS_TEXT = (214, 240, 214), (250, 220, 215), (198, 40, 40)
RATE_COLORS = {OPEN: (214, 240, 214), BELOW_LIMITS: (255, 236, 179), CLOSED: (250, 218, 218)}

# key is equal for all settings with the same result, and extra is what the drawing needs besides.
Job = namedtuple("Job", "key function arguments extra", defaults=(None,))


class PageUnits:
    """The unit, the transmitter swing and the limits, which both tabs share. A settings file has the last two."""

    def __init__(self):
        self.is_physical = True
        self.restore_defaults()

    def restore_defaults(self):
        self.swing_mv = DEFAULT_SWING_MV
        self.limits = {rate: DEFAULT_LIMITS.get(rate, NO_LIMIT) for rate in RATES}

    def at(self, rate):
        return EyeUnits(rate, self.is_physical, self.swing_mv, *self.limits[rate])


# ---------- What the windows have in common ----------

class _Window:
    """
    One window of one tab. options are its own settings, which are changed by name.

    A subclass describes its controls in _rows(), returns a Job for the present settings in _wanted(), and draws
    result, which belongs to job, in _draw(). A window without a Job draws the present settings.
    """

    name = ""
    tips = {}
    has_target = True

    def __init__(self, tabs, tab, units):
        self.tabs, self.tab, self.page_units = tabs, tab, units
        self.is_pam4 = tab.key == "pam4"
        self.options = {"target": target_name(tab.target)} if self.has_target else {}
        self.job = self.result = self.error = None
        self.title = self._title()

    def _title(self):
        return f"{self.tab.name}: {self.name}"

    @property
    def units(self):
        return self.tab.units

    @property
    def target(self):
        return TARGETS[self.options["target"]]

    # ---------- Controls ----------

    def describe(self):
        rows = [*self._rows(), *([choice("target", "Target Error Rate", TARGETS)] if self.has_target else [])]
        return {
            "title": self.title, "setup": bilingual(WINDOW_SETUP[self.name]) if self.name in WINDOW_SETUP else None,
            "groups": explain({"target": TARGET_TIP, **self.tips}, [group("", *rows)]),
        }

    def _rows(self):
        return []

    def change(self, name, value):
        allowed = {row["name"]: row.get("options") for row in self._rows()} | {"target": TARGETS}
        if name not in self.options or (allowed[name] is not None and value not in allowed[name]):
            raise ValueError(f"Unknown {name}: {value}")
        self.options[name] = value

    def _hidden(self):
        return []

    # ---------- Results ----------

    def open(self):
        """Called when the window or its tab is shown."""

    def _wanted(self):
        return None

    def finish(self, job, result, error=""):
        """Take the result of a job, or the reason why there is none."""
        self.job, self.result, self.error = job, result, error

    def is_up_to_date(self, job):
        return self.job is not None and self.job.key == job.key and not self.error

    def show(self):
        """Return a Sheet, and the Job that is missing, or None."""
        sheet, wanted = Sheet(), self._wanted()
        is_known = wanted is None or (self.job is not None and self.job.key == wanted.key)
        self._draw(sheet, wanted)
        sheet.data |= {"settings": dict(self.options), "hidden": self._hidden(), "ranges": {}, "unavailable": {}, "notes": {}}
        if is_known and self.error:
            sheet.data["status"] = self.error
        sheet.data["is_busy"] = not is_known
        return sheet, None if is_known else wanted

    def _draw(self, sheet, wanted):
        raise NotImplementedError

    def choose(self, index):
        """Use the settings of a row or a point. Return the tab that has them now, and a message."""
        return self.tab, ""


def _bars(plot, eye, index, target, units):
    """Show the limits as bars that are as long as the smallest height and width."""
    if units.is_checked(target):
        opening = eye.opening(index, target)
        (x1, x2, x3, x4), (y1, y2, y3, y4) = limit_bars(opening, units)
        across, up = units.time_scale, units.voltage_scale
        bar_color = PASSED_COLOR if units.passes(opening) else FAILED_COLOR
        plot.segment(x1 * across, y1 * up, x2 * across, y2 * up, bar_color, 4)
        plot.segment(x3 * across, y3 * up, x4 * across, y4 * up, bar_color, 4)


def _eye_plot(sheet, title, eye, eyes, target, units, end=None, **others):
    """Draw a StatisticalEye. end is the largest voltage that is shown, as a part of the full level."""
    across, up = units.time_scale, units.voltage_scale
    end = voltage_end(eye, target) if end is None else end
    offset, voltage = eye.offset_ui, eye.voltage
    plot = sheet.plot(
        title, (offset[0] * across, offset[-1] * across), (-end * up, end * up), TIME_LABEL + units.time_unit,
        f"Voltage{units.voltage_unit}", **others,
    )
    levels, (lowest, highest) = density_levels(eye, target)
    kept = np.abs(voltage) <= end
    time_step, volt_step = offset[1] - offset[0], voltage[1] - voltage[0]
    plot.image(
        np.rint(255 * np.clip((levels[:, kept] - lowest) / (highest - lowest), 0.0, 1.0)).astype(np.uint8),
        ((0, 0, 0), (235, 235, 235)),
        ((offset[0] - time_step / 2) * across, (offset[-1] + time_step / 2) * across,
         (voltage[kept][0] - volt_step / 2) * up, (voltage[kept][-1] + volt_step / 2) * up),
    )
    for index, (_, line_color, is_dashed) in enumerate(eyes):
        times, voltages = eye.contour(index, target)
        plot.line(times * across, voltages * up, line_color, "dash" if is_dashed else "")
        _bars(plot, eye, index, target, units)
    plot.mark("x", 0.0, dash="dot")
    return plot


def _bathtub_plot(sheet, title, offset, units, highest, **others):
    plot = sheet.plot(
        title, (offset[0] * units.time_scale, offset[-1] * units.time_scale), (np.log10(FLOOR), highest),
        TIME_LABEL + units.time_unit, "Error Rate (power of 10)", **others,
    )
    plot.mark("x", 0.0, dash="dot")
    return plot


def draw_statistical_eye(sheet, eye, eyes, target, units):
    _eye_plot(sheet, "Statistical Eye (brighter is more likely, logarithmic)", eye, eyes, target, units, weight=3)
    plot = _bathtub_plot(sheet, "Bathtub Curve", eye.offset_ui, units, 0.0, weight=2)
    for index, (name, line_color, is_dashed) in enumerate(eyes):
        plot.line(
            eye.offset_ui * units.time_scale, np.log10(eye.bathtub(index)), line_color, "dash" if is_dashed else "", name=name,
        )
    plot.mark("y", np.log10(target), "Target", place=0.05)


# ---------- Windows ----------

class _Presets(_Window):
    name = PRESETS

    def _wanted(self):
        config, stage = self.tab.config(), self.tab.stage
        # The transmitter does not count, so that using a preset changes nothing here.
        base = replace(config, cm2=0.0) if self.is_pam4 else config
        return Job(tap_map_key(base, stage), jobs.compare_presets, (config, stage, tuple(TARGETS.values())))

    def _draw(self, sheet, wanted):
        if self.result is None:
            return
        (results, measured), units, target = self.result, self.units, self.target
        openings = [opening[target] for opening in measured]
        best = best_opening(openings)
        sheet.table(preset_headers(results[0].stage, self.is_pam4, units), preset_header_tips(self.is_pam4))
        for row, (result, opening) in enumerate(zip(results, openings)):
            texts = preset_texts(result, units.opening_cells(opening), units)
            if row == best:
                texts[0] += " (best)"
            sheet.row(
                _opening_cells(texts, 2, opening, target, units, result.dfe_taps), choice=row, is_best=row == best,
                is_current=preset_name(result) == self.tab.values["preset"],
            )
        sheet.data["summary"] = describe_presets(results, openings, best, self.options["target"], units)

    def choose(self, index):
        if self.is_up_to_date(self._wanted()):
            self.tab.use_result(self.result[0][index])
        return self.tab, ""


def _opening_cells(texts, column, opening, target, units, taps):
    """Explain the height and the width, which begin at a column, and show them in red below the limits."""
    tip = opening_tip(opening, target, units)
    text_color = BELOW_LIMITS_TEXT if units.is_below_limits(opening, target) else None
    cells = [cell(text, tip, text_color=text_color) if number in (column, column + 1) else cell(text)
             for number, text in enumerate(texts)]
    if taps is not None:
        cells[-1] = cell(texts[-1], format_numbers(taps, 3))
    return cells


class _Search(_Window):
    """A search starts when the window opens, and again with the button or a new target."""

    name = "Find Best Equalization"
    tips = {"search": "Search again with the present settings."}

    def __init__(self, *arguments):
        super().__init__(*arguments)
        self._searched = None

    def _rows(self):
        return [buttons(("search", "Search Again"))]

    def _present(self):
        config = self.tab.config()
        return Job(search_key(config, self.target), search_equalization, (config, self.target))

    def open(self):
        present = self._present()
        if not self.is_up_to_date(present):
            self._searched = present.key

    def change(self, name, value):
        if name != "search":
            super().change(name, value)
        self._searched, self.job, self.result, self.error = self._present().key, None, None, None

    def _wanted(self):
        present = self._present()
        if self._searched != present.key:
            self._searched = None  # The search would be for other settings.
        return present if self._searched is not None else None

    def finish(self, job, result, error=""):
        if self._searched is None or job.key != self._searched:
            return
        super().finish(job, result, error)

    def _draw(self, sheet, wanted):
        units, found = self.units, self.result or []
        is_valid = bool(found) and self.is_up_to_date(self._present())
        sheet.table(search_headers(self.is_pam4, units))
        for row, setting in enumerate(found):
            texts = search_texts(setting, units)
            sheet.row(
                _opening_cells(texts, 3, setting.opening, self.job.arguments[1], units, setting.result.dfe_taps),
                choice=row if is_valid else None, is_best=row == 0 and setting.opening.height > 0.0,
                is_current=self.tab.is_in_use(setting.result),
            )
        lines = ["Measured after: DFE"]
        if is_valid:
            lines.append(describe_search(found[0], self.options["target"], units))
        elif wanted is not None and not self.error:
            lines.append("Searching...")
        elif not self.error:
            sheet.say("The settings have changed. Press Search Again.")
        sheet.data["summary"] = lines

    def choose(self, index):
        if self.is_up_to_date(self._present()):
            self.tab.use_result(self.result[index].result, with_ctle=True)
        return self.tab, ""


class _Statistical(_Window):
    name = "Statistical Eye"

    def _wanted(self):
        config, stage = self.tab.config(), self.tab.stage
        return Job(breakdown_key(config, stage), jobs.statistical_eye, (config, stage))

    def _draw(self, sheet, wanted):
        if self.result is None:
            return
        eye, target, units = self.result, self.target, self.units
        eyes = PAM4_EYES if self.is_pam4 else NRZ_EYES
        draw_statistical_eye(sheet, eye, eyes, target, units)
        sheet.data |= {
            "summary": describe_eye(eye, eyes, self.job.arguments[1], target, self.options["target"], units),
            "summary_tip": bilingual(OPENING_TIP),
        }


class _Compare(_Window):
    """The settings at the first opening become the reference. It stays until another one is kept."""

    name = "Compare with Reference"
    tips = {
        "keep": "Compare with the current settings from now on.",
        "return": "Use the settings of the reference again. Undo (Ctrl+Z) brings the current ones back.",
    }
    # texts are the settings as (name, value) pairs, and state returns to them.
    _Settings = namedtuple("_Settings", "config texts state units")

    def __init__(self, *arguments):
        super().__init__(*arguments)
        self.reference = None   # (settings, Measured)

    def _rows(self):
        return [buttons(("keep", "Keep Current as Reference"), ("return", "Return to Reference"))]

    def _wanted(self):
        config, stage = self.tab.config(), self.tab.stage
        texts = ("Measured After", stage), *self.tab.describe_settings(config)
        settings = self._Settings(config, texts, self.tab.state(), self.units)
        return Job(breakdown_key(config, stage), jobs.compare_settings, (config, stage), settings)

    def finish(self, job, result, error=""):
        super().finish(job, result, error)
        if self.reference is None and result is not None:
            self.reference = job.extra, result

    def change(self, name, value):
        if name not in self.tips:
            super().change(name, value)
            return
        present = self._wanted()
        if not self.is_up_to_date(present):
            return
        if name == "keep":
            self.reference = present.extra, self.result
        else:
            settings = self.reference[0]
            self.tab.restore(settings.state)
            self.page_units.swing_mv = settings.units.swing_mv

    def _draw(self, sheet, wanted):
        is_current = self.is_up_to_date(wanted)
        if self.reference is None or self.result is None:
            sheet.data["disabled"] = list(self.tips)
            return
        # The settings that do not change the result can be newer than the result.
        current = wanted.extra if is_current else self.job.extra
        (settings, measured), target, new = self.reference, self.target, self.units
        changes = changed_settings(settings, current)
        sheet.data |= {"is_side_by_side": True, "disabled": [] if is_current and changes else list(self.tips)}
        # The reference keeps its own data rate and swing, but both eyes have to reach the present limits.
        rate = settings.units.rate
        old = EyeUnits(rate, new.is_physical, settings.units.swing_mv, *self.page_units.limits[rate])
        eyes = PAM4_EYES if self.is_pam4 else NRZ_EYES
        scales = old.voltage_scale, new.voltage_scale
        end = max(voltage_end(eye, target) * scale for eye, scale in zip((measured.eye, self.result.eye), scales))
        _eye_plot(sheet, "Reference", measured.eye, eyes, target, old, end / scales[0])
        plot = _eye_plot(
            sheet, "Current (pink: contour of the reference)", self.result.eye, eyes, target, new, end / scales[1]
        )
        for index in range(len(eyes)):
            times, voltages = measured.eye.contour(index, target)
            plot.line(times * old.time_scale, voltages * old.voltage_scale, REFERENCE_COLOR, "dot")
        sheet.table(["", "Reference", "Current", "Difference"])
        for row, (*texts, verdict) in enumerate(result_rows(measured, self.result, target, self.is_pam4, old, new)):
            background = {1: BETTER, -1: WORSE}.get(verdict)
            sheet.row([cell(texts[0], OPENING_TIP if row < 2 else ""), *texts[1:3], cell(texts[3], background=background)])
        sheet.row(["Changed Settings", "" if changes else "None"], is_title=True)
        for texts in changes:
            sheet.row([*texts, ""])


class _Sweep(_Window):
    name = "Parameter Sweep"

    def __init__(self, *arguments):
        super().__init__(*arguments)
        self.options = {"setting": SWEEP_NAMES[SWEEPS[0]], "automatic": True, "auto_ctle": False, **self.options}
        self.tips = {"setting": SETTING_TIP, "automatic": AUTO_TIPS[self.is_pam4][1], "auto_ctle": AUTO_CTLE_TIP}

    def _rows(self):
        return [
            choice("setting", "Setting", [SWEEP_NAMES[setting] for setting in SWEEPS]),
            check("automatic", AUTO_TIPS[self.is_pam4][0]), check("auto_ctle", "Auto CTLE"),
        ]

    @property
    def _setting(self):
        return next(setting for setting, name in SWEEP_NAMES.items() if name == self.options["setting"])

    def _hidden(self):
        # The sweep of the CTLE sets it to every value.
        return ["auto_ctle"] if self._setting == CTLE else []

    def _wanted(self):
        config, setting, line = self.tab.config(), self._setting, self.tab.channel
        is_automatic, is_auto_ctle = self.options["automatic"], setting != CTLE and self.options["auto_ctle"]
        stage = sweep_stage(setting, self.tab.stage, is_auto_ctle)
        sweep = make_sweep(setting, config, line.channel_config, line.line_loss_db, line.line_channel)
        if sweep is None:
            return None
        return Job(
            (setting, *sweep_key(sweep, stage, is_automatic, is_auto_ctle)), _sweep,
            (sweep, stage, is_automatic, tuple(TARGETS.values()), is_auto_ctle), (setting, sweep, stage, line.line_rate),
        )

    def _draw(self, sheet, wanted):
        if wanted is None:
            sheet.say(MISSING[self._setting])
            return
        if self.result is None:
            return
        setting, sweep, stage, line_rate = self.job.extra
        # While other settings are being calculated, the old result keeps its own value.
        current = sweep.current
        if wanted.key == self.job.key:
            current, line_rate = wanted.extra[1].current, wanted.extra[3]
        points, units, target = self.result[self.target], self.units, self.target
        view = SweepView(setting, sweep, units)
        smallest = "Smallest " if self.is_pam4 else ""
        for name, unit, scale, limit, sizes in (
            ("Height", units.voltage_unit, units.voltage_scale, units.limit_level, [point.opening.height for point in points]),
            ("Width", units.time_unit, units.time_scale, units.limit_ui, [point.opening.width_ui for point in points]),
        ):
            values = sweep.values
            margin = 0.02 * (values[-1] - values[0])
            plot = sheet.plot(
                f"{smallest}Eye {name}", (values[0] - margin, values[-1] + margin),
                (0.0, 1.1 * max(*sizes, 0.1) * scale), view.axis(line_rate), name + unit,
            )
            plot.line(values, np.multiply(sizes, scale), SWEEP_COLOR, has_points=True)
            for value, size, point in zip(values, sizes, points):
                plot.target(value, size * scale, view.point_tip(value, size, point.ctle, is_width=name == "Width"))
            plot.mark("x", current, "Current")
            if limit > 0.0 and units.is_checked(target):
                plot.mark("y", limit * scale, "Limit", LIMIT_COLOR, place=0.03)
        sheet.data |= {
            "summary": view.describe(points, current, stage, target, self.options["target"]),
            "summary_tip": bilingual(OPENING_TIP),
        }


def _sweep(sweep, stage, is_automatic, targets, is_auto_ctle, report):
    return calculate_sweep(sweep, stage, is_automatic, targets, report, is_auto_ctle)


class _Rates(_Window):
    """
    The missing rows are calculated when the window opens, and with the button.

    The line comes from the tab of this window, but every row belongs to the tab of its modulation. Both windows
    share the results.
    """

    name = "Compare Data Rates"
    tips = {
        "calculate": "Calculate the rows that do not fit the present settings any more.", "noise": KEEP_NOISE_TIP,
        "jitter": KEEP_JITTER_TIP,
    }
    has_target = False

    def __init__(self, tabs, tab, units, found):
        super().__init__(tabs, tab, units)
        self.options = {"noise": False, "jitter": False}
        self._found = found     # The key and the best FoundSetting, for each data rate with each choice of the options.
        self._running = None    # The keys of all rows, and the data rates that were missing at the start.

    def _title(self):
        return f"Compare Data Rates of the {self._tab_name} Line"

    @property
    def _tab_name(self):
        return "PAM4" if self.is_pam4 else "NRZ"

    def _rows(self):
        return [
            check("noise", "Keep Noise Density"), check("jitter", "Keep Jitter in Time"), buttons(("calculate", "Calculate")),
        ]

    def _cases(self):
        tabs = [(name, tab.config(), tab.channel.rate) for name, tab in zip(("NRZ", "PAM4"), self.tabs.values())]
        return make_cases(self.tab.channel, tabs, self.options["noise"], self.options["jitter"]), tabs

    def _best(self, case):
        """Return the best setting, or None if there is none for the present settings."""
        results = (stored for (rate, *_), stored in self._found.items() if rate == case.rate)
        return next((found for key, found in results if key == case.key), None)

    def _missing(self, cases):
        return [case for case in cases if case.can_be_searched and self._best(case) is None]

    def _start(self):
        cases = self._cases()[0]
        self._running, self.error = ([case.key for case in cases], [case.rate for case in self._missing(cases)]), ""

    def open(self):
        self._start()

    def change(self, name, value):
        if name != "calculate":
            super().change(name, value)
        self._start()

    def finish(self, job, result, error=""):
        self.job, self.error = job, f"{job.extra[0]}: {error}" if error else ""
        if error:
            self._running = None
        else:
            self._found[job.extra] = job.key, result

    def show(self):
        cases, tabs = self._cases()
        if self._running is not None and self._running[0] != [case.key for case in cases]:
            self._running = None
        missing = self._missing(cases)
        wanted, sheet, units = missing[0] if missing and self._running else None, Sheet(), self.units
        sheet.table(rate_headers(units))
        for row, case in enumerate(cases):
            found, tab = self._best(case), self.tabs["pam4" if case.is_pam4 else "nrz"]
            is_in_use = found is not None and tab.is_in_use(found.result)
            texts, tip, state = rate_row(case, found, self.page_units.at(case.rate), is_in_use, self.tab.channel)
            sheet.row(
                [*texts[:-1], cell(texts[-1], background=RATE_COLORS.get(state))], tip, is_current=is_in_use,
                choice=row if found is not None and can_apply(case) else None,
            )
        lines, status = [], ""
        if not cases:
            sheet.say(NO_LINE.format(self._tab_name))
        else:
            lines.append(f"Line of the {self._tab_name} tab: {self.tab.channel.describe_line()}")
            if wanted is not None:
                rates = self._running[1]
                done = rates.index(wanted.rate) if wanted.rate in rates else 0
                status = f"Searching at {wanted.rate} ({done + 1} of {len(rates)})..."
                sheet.data["steps"] = [done, len(rates)]
            elif missing:
                sheet.say("The settings have changed. Press Calculate.")
            else:
                lines += describe_rates(cases, {case.rate: self._best(case) for case in cases}, self.page_units.at)
            lines += [describe_tab(*tab, units.level_mv) for tab in tabs]
        sheet.data |= {
            "settings": dict(self.options), "hidden": [], "ranges": {}, "unavailable": {}, "notes": {}, "summary": lines,
            "status": status or self.error or "", "is_busy": wanted is not None,
            "disabled": [] if missing and wanted is None else ["calculate"],
        }
        slot = wanted and (wanted.rate, self.options["noise"], self.options["jitter"])
        return sheet, wanted and Job(wanted.key, jobs.find_best, (wanted.config, wanted.target), slot)

    def choose(self, index):
        cases = self._cases()[0]
        case = cases[index] if index < len(cases) else None
        found = case and self._best(case)
        if found is None or not can_apply(case):
            return self.tab, ""
        tab = self.tabs["pam4" if case.is_pam4 else "nrz"]
        return tab, tab.use_rate(found.result, case.rate, self.tab.channel)


class _TapMap(_Window):
    name = "TX Tap Map"
    tips = {"target": TARGET_TIP.replace("Height and width are", "The height is")}

    def _wanted(self):
        config, stage = self.tab.config(), self.tab.stage
        return Job(tap_map_key(config, stage), calculate_tap_map, (config, stage, tuple(TARGETS.values())))

    def _draw(self, sheet, wanted):
        if self.result is None:
            return
        units = self.units
        view, current = TapMapView(self.result, self.target, units), [self.tab.values[tap] for tap in ("cm1", "cp1")]
        heights = view.heights()
        highest, (columns, rows) = view.largest(heights), heights.shape
        # The taps are negative. No equalization is in the lower left corner.
        ends = [MAP_STEP * (0.5 - size) for size in (columns, rows)]
        plot = sheet.plot(
            "Smallest Eye Height" if self.is_pam4 else "Eye Height", (MAP_STEP / 2, ends[0]), (MAP_STEP / 2, ends[1]),
            "C-1", "C+1", bar={
                "stops": HEIGHT_COLORS, "ends": [0.0, float(highest)], "label": f"Height{units.voltage_unit}",
            },
        )
        place = MAP_STEP / 2, ends[0], MAP_STEP / 2, ends[1]
        is_open = np.nan_to_num(heights) > 0.0
        levels = np.where(is_open, np.maximum(1.0, 255 * np.nan_to_num(heights) / highest), 0.0)
        plot.image(np.rint(levels).astype(np.uint8), HEIGHT_COLORS, place)
        plot.image(np.where(heights == 0.0, 255, 0).astype(np.uint8), (CLOSED_COLOR, CLOSED_COLOR), place)
        plot["legend"] += [
            [name, f"rgb{mark_color}", ""] for name, mark_color in (
                ("Current", CURRENT_COLOR), ("Largest", BEST_COLOR), ("Preset", WHITE), ("Closed", CLOSED_COLOR),
            )
        ]
        names = [view.preset_name(preset) for preset in view.presets]
        plot.points([preset.cm1 for preset in view.presets], [preset.cp1 for preset in view.presets], "ring", WHITE, 9, names)
        if view.height(view.best) > 0.0:
            plot.points([view.best.cm1], [view.best.cp1], "square", BEST_COLOR, 20)
        plot.points(*([tap] for tap in current), "plus", CURRENT_COLOR, 16)
        can_choose = self.is_up_to_date(wanted)
        for index, measured in enumerate(self.result):
            plot.target(
                measured.cm1, measured.cp1, view.point_text(measured), choice=index if can_choose else None,
                half=None if measured.preset is not None else (MAP_STEP / 2, MAP_STEP / 2),
            )
        config, stage, _ = self.job.arguments
        sheet.data["summary"] = view.describe(config, stage, self.options["target"], current)

    def choose(self, index):
        # The receiver settings of an old map do not fit the present settings.
        if self.is_up_to_date(self._wanted()):
            self.tab.use_map(self.result[index])
        return self.tab, ""


class _Bursts(_Window):
    """Belongs to the PAM4 tab."""

    name = "PAM4 Error Bursts"
    tips = {"count": COUNT_TIP}
    has_target = False

    def __init__(self, *arguments):
        super().__init__(*arguments)
        self.options = {"count": list(COUNTS)[1]}

    def _title(self):
        return self.name

    def _rows(self):
        return [choice("count", "Symbols", COUNTS)]

    def _wanted(self):
        config, count = self.tab.config(), COUNTS[self.options["count"]]
        return Job(burst_key(config, count), calculate_error_bursts, (config, count))

    def _draw(self, sheet, wanted):
        result = self.result
        sheet.data["is_side_by_side"] = True
        sheet.table(BURST_HEADERS)
        for (_, name, _, _, tip), texts in zip(RECEIVERS, burst_rows(result)):
            sheet.row([name, *texts], tip)
        if result is None:
            return
        for title, axis, attribute in BURST_PLOTS:
            plot = sheet.plot(title, *burst_range(result, attribute), axis, BURST_AXIS)
            for receiver, name, line_color, is_dashed, _ in RECEIVERS:
                plot.line(
                    *at_least(getattr(getattr(result, receiver), attribute), result.symbols), line_color,
                    "dash" if is_dashed else "", name=name, has_points=True,
                )
        sheet.data["summary"] = describe_bursts(result, self.job.arguments[1])


class _Jitter(_Window):
    name = "Jitter Breakdown"

    def _wanted(self):
        config, stage = self.tab.config(), self.tab.stage
        return Job(breakdown_key(config, stage), calculate_jitter_breakdown, (config, stage, tuple(TARGETS.values())))

    def _draw(self, sheet, wanted):
        eyes, target, units = self.result, self.target, self.units
        texts = None
        if eyes is not None:
            config, stage, _ = self.job.arguments
            texts = jitter_texts(config, eyes, target, units)
        sheet.table(JITTER_HEADERS)
        for kind, (name, *_, tip) in JITTER_ROWS.items():
            sheet.row([name, *(texts[kind] if texts else [""] * 3)], tip)
        if eyes is None:
            return
        if not has_jitter(config):
            sheet.say(NO_JITTER_TEXT)
        index = drawn_eye(eyes, target)
        title = "Smallest Eye: Bathtub Curves" if self.is_pam4 else "Bathtub Curves"
        plot = _bathtub_plot(sheet, title, eyes[ALL_TYPES].offset_ui, units, 0.0)
        for kind, (name, line_color, is_dashed, _) in JITTER_ROWS.items():
            plot.line(
                eyes[kind].offset_ui * units.time_scale, np.log10(eyes[kind].bathtub(index)), line_color,
                "dash" if is_dashed else "", name=name,
            )
        plot.mark("y", np.log10(target), "Target", place=0.05)
        sheet.data["summary"] = describe_jitter(config, eyes, stage, target, self.options["target"], units)


class _Tdr(_Window):
    name = "Impedance Profile (TDR)"
    tips = {"rise": RISE_TIP}
    has_target = False

    def __init__(self, *arguments):
        super().__init__(*arguments)
        self.options = {"rise": RISE_TIMES_PS[0]}
        self._known = None  # The data, the rise time and the result.

    def _rows(self):
        return [choice("rise", "Rise Time (ps)", RISE_TIMES_PS)]

    def _take(self, data):
        chosen = self.options["rise"]
        if self._known is None or self._known[0] is not data or self._known[1] != chosen:
            self._known = data, chosen, take_tdr(data, chosen)
        return self._known[2]

    def _draw(self, sheet, wanted):
        channel = self.tab.channel
        data, name = channel.s_parameters or (None, "")
        result, message = self._take(data)
        sheet.say(message)
        if data is None or data.reflection is None:
            return
        if result is not None:
            self._draw_impedance(sheet, data, result, channel.part_ends)
        nyquist, frequency, sizes = channel.symbol_rate / 2, data.frequency_hz / 1e9, reflection_sizes(data)
        plot = sheet.plot(
            "Reflection (return loss is the drop below 0 dB)", (0.0, frequency[-1]), reflection_range(sizes),
            "Frequency (GHz)", "Reflected (dB)", weight=2,
        )
        for size, (end, line_color, dash) in zip(sizes, _ENDS):
            plot.line(frequency, size, line_color, dash, name=end)
        plot.mark("x", nyquist / 1e9, "Nyquist", NYQUIST_COLOR, place=0.9)
        sheet.data["summary"] = [
            *describe_tdr(data, name, result, self.options["rise"]), describe_reflection(data, sizes, nyquist),
        ]

    @staticmethod
    def _draw_impedance(sheet, data, result, ends):
        position, delay = result.position_s * 1e12, result.delay_s * 1e12
        plot = sheet.plot(
            "Impedance along the Channel", (position[0], position[-1]), impedance_range(result, data.reference_ohm),
            "Delay from the Input, One Way (ps)", "Impedance (Ω)", weight=3,
        )
        plot.mark("y", data.reference_ohm)
        for index, (part, start) in enumerate(zip(ends, [0.0, *(end for _, end in ends)])):
            # Two heights keep the names of short parts apart.
            plot.mark("x", start * delay, part[0], PART_COLOR, "dot", place=0.19 - 0.06 * (index % 2))
        plot.mark("x", 0.0, "Input", place=0.06)
        plot.mark("x", delay, "Output", place=0.06)
        for ohm, (end, line_color, dash) in zip((result.near_ohm, result.far_ohm), _ENDS):
            plot.line(position, ohm, line_color, dash, name=end)


_ENDS = ("From input", INPUT_COLOR, ""), ("From output", OUTPUT_COLOR, "dash")


class _Units(_Window):
    """Every change is used at once, in both tabs."""

    name = UNITS
    has_target = False
    tips = {
        "unit": (
            "Relative: voltages are parts of the full transmitter level, and times are parts of a UI.\n"
            "mV and ps: as on an oscilloscope."
        ),
        "swing": "Differential, peak to peak. PCIe transmitters use about 800 to 1200 mV.",
        "limits": "0 means no limit.",
        "defaults": "Use a swing of 800 mV and the published limits again. The unit stays.",
    }

    def _title(self):
        return self.name

    def _rows(self):
        fields = [("Min. Eye Height (mV)", 0.0, MAX_HEIGHT_MV, 1), ("Min. Eye Width (UI)", 0.0, MAX_WIDTH_UI, 3)]
        return [
            choice("unit", "Units", UNIT_NAMES), number("swing", "TX Swing (mV)", *SWING_LIMITS_MV, 0),
            grid("limits", "Data Rate", list(RATES), fields), buttons(("defaults", "Reset to Defaults")),
        ]

    def change(self, name, value):
        units = self.page_units
        if name == "unit" and value in UNIT_NAMES:
            units.is_physical = value == UNIT_NAMES[1]
        elif name == "swing":
            units.swing_mv = float(np.clip(float(value), *SWING_LIMITS_MV))
        elif name == "defaults":
            units.restore_defaults()
        elif name == "limits":
            rate, column, size = value
            limits = list(units.limits[rate])
            limits[column] = float(np.clip(float(size), 0.0, (MAX_HEIGHT_MV, MAX_WIDTH_UI)[column]))
            units.limits = {**units.limits, rate: tuple(limits)}
        else:
            raise ValueError(f"Unknown {name}: {value}")

    def _draw(self, sheet, wanted):
        units = self.page_units
        self.options = {
            "unit": UNIT_NAMES[units.is_physical], "swing": units.swing_mv,
            "limits": [list(units.limits[rate]) for rate in RATES],
        }


class _Channel(_Window):
    """Not in the View list. A button next to the channel model opens it."""

    name = CHANNEL
    has_target = False

    def _draw(self, sheet, wanted):
        channel, config, alpha = self.tab.channel, self.tab.config(), self.tab.values["alpha"]
        view = take_channel_view(channel.active_config(alpha), config, self.tab.phase(config))
        time, weights = view.impulse
        plot = sheet.plot(IMPULSE_TITLE, (time[0], time[-1]), _around(weights), "Time (UI)", IMPULSE_LABEL, is_half=True)
        plot.line(time, weights, STAGE_COLORS[0])

        frequency, gains = view.gains
        plot = sheet.plot(
            GAIN_TITLE, (0.0, MAX_FREQUENCY), view.gain_range, "Frequency / Symbol Rate", "Gain (dB)", is_half=True
        )
        for (name, line_color, dash), gain in zip(_GAINS, gains):
            plot.line(frequency, gain, line_color, dash, name=name if len(gains) > 1 else "")
        plot.mark("x", 0.5, "Nyquist", NYQUIST_COLOR, place=0.9)

        bars = view.bars()
        plot = sheet.plot(
            CURSOR_TITLE, (CURSORS[0] - 0.6, CURSORS[-1] + 0.6), _around([height for bar in bars for height in bar[2]]), "",
            "Amplitude", x_ticks=[(k, cursor_name(k)) for k in CURSORS],
        )
        for bar_color, (name, x, heights, width) in zip(STAGE_COLORS, bars):
            plot.bars(x, heights, width, bar_color, name)
        sheet.data |= {
            "summary": [view.describe(channel.describe(alpha)), *view.describe_cursors()], "summary_tip": bilingual(CURSOR_TIP),
        }


_GAINS = ("Channel", STAGE_COLORS[0], ""), ("CTLE", CTLE_COLOR, "dash"), ("Channel + CTLE", STAGE_COLORS[1], "")


def _around(values):
    """Return the range of an axis that shows 0 and all values, with some room."""
    low, high = min(0.0, np.min(values)), max(0.0, np.max(values))
    room = 0.05 * (high - low) or 1.0
    return low - room, high + room


_KINDS = (_Presets, _Search, _Statistical, _Compare, _Sweep, _Rates, _TapMap, _Bursts, _Jitter, _Tdr, _Units)


def make_windows(tabs, units):
    """Return the windows of both tabs, by their name and the key of the tab. The last one is not in the View list."""
    found, windows = {}, {}
    for kind in _KINDS:
        if kind is _Units:
            shared = kind(tabs, tabs["nrz"], units)
            windows[kind.name] = dict.fromkeys(tabs, shared)
        elif kind is _Bursts:
            windows[kind.name] = {"pam4": kind(tabs, tabs["pam4"], units)}
        else:
            others = (found,) if kind is _Rates else ()
            windows[kind.name] = {key: kind(tabs, tab, units, *others) for key, tab in tabs.items()}
    assert [DENSITY, *windows] == list(MENU_TIPS)
    return windows | {CHANNEL: {key: _Channel(tabs, tab, units) for key, tab in tabs.items()}}
