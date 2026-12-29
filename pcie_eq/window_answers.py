"""
What each analysis window answers, in one sentence. Without an interface.

Every window begins with a question that a beginner could ask, and with its answer for the present settings. The numbers
and the plots below it are the details. The Chinese texts are in help_zh.py.
"""

from dataclasses import dataclass, replace

import numpy as np

from pcie_eq.burst_view import FEW_BURSTS
from pcie_eq.compare_view import changed_settings
from pcie_eq.jitter_breakdown import ALL_TYPES, DETERMINISTIC, DUTY_CYCLE, NO_JITTER, RANDOM
from pcie_eq.preset_compare import smallest_opening
from pcie_eq.preset_view import ctle_name, preset_name
from pcie_eq.result_texts import target_name
from pcie_eq.statistical_eye import FLOOR

__all__ = [
    "BAD", "GOOD", "NO_ANSWER", "OUTDATED", "PLAIN", "QUESTIONS", "READING_CLOSED", "READING_CROSS", "READING_REFERENCE",
    "READING_TOO_SMALL", "READINGS", "WARNING", "Answer", "Phrase", "burst_answer", "compare_answer",
    "is_large_enough", "jitter_answer", "map_answer", "preset_answer", "rate_answer", "search_answer", "statistical_answer", "sweep_answer",
    "tdr_answer", "waiting_answer",
]

# The eye is large enough, too small, or closed. PLAIN: nobody knows how large it has to be, or it is about something else.
GOOD, WARNING, BAD, PLAIN = "good", "warning", "bad", "plain"

QUESTIONS = {
    "Statistical Eye": "How often does the receiver read a wrong value?",
    "Compare Presets": "Which preset of the transmitter gives the largest eye?",
    "Find Best Equalization": "Which preset and which CTLE together give the largest eye?",
    "Compare with Reference": "What did my changes do to the eye?",
    "Parameter Sweep": "How far can one setting go before the eye is too small?",
    "Compare Data Rates": "How fast can this line go?",
    "TX Tap Map": "How strongly should the transmitter prepare the signal?",
    "PAM4 Error Bursts": "Does one wrong symbol cause more of them?",
    "Jitter Breakdown": "Which kind of jitter makes the eye narrower the most?",
    "Impedance Profile (TDR)": "Where in the line does a part of the signal bounce back?",
}
# How to read the picture, in a sentence that is always visible.
READINGS = {
    "Statistical Eye": (
        "Upper plot: inside the colored outline, the receiver reads well enough.\n"
        "Lower plot: the error rate if it reads earlier or later. The wider the valley, the more time there is."
    ),
    "Compare Presets": "Each row is one preset with the same line. The longer the blue bar, the higher the eye.",
    "Find Best Equalization": "Each row is one combination, the best one first. The longer the blue bar, the higher the eye.",
    "Compare with Reference": "Left: the eye as it was. Right: the eye as it is now.",
    "Parameter Sweep": "Each dot is one value that was tried.",
    "Compare Data Rates": (
        "The same line loses more at a higher rate. But 64 GT/s sends 2 bits at a time, so it loses only as much as 32 GT/s."
    ),
    "TX Tap Map": (
        "Each square is one pair of C-1 and C+1. The lighter it is, the higher the eye. The green frame is the highest one. In "
        "the lower left corner, both are off."
    ),
    "PAM4 Error Bursts": (
        "The DFE corrects with the symbols that it has read before. If one of them was wrong, it also disturbs the next "
        "ones.\n"
        "Left plot: how many symbols are wrong each time. Right plot: how far these errors reach."
    ),
    "Jitter Breakdown": (
        "The curves show the error rate without jitter, with only one kind of it, and with all of it. The narrower the valley, "
        "the less time is left to read."
    ),
    "Impedance Profile (TDR)": (
        "Upper plot: from left to right is the way through the line. Blue is measured from the input, and orange from the "
        "output. The one with the nearer end is more exact.\n"
        "Lower plot: how much bounces back at each frequency. The lower, the better."
    ),
}
# More lines for the pictures that have these marks.
READING_CROSS = "The cross is the size that is needed at least. It is green if the eye is large enough, and red if not."
READING_TOO_SMALL = "Both plots are red where the height or the width is not enough."
READING_CLOSED = "Both plots are red where the eye is closed."
READING_REFERENCE = "The pink line on the right is the eye from the left."


@dataclass(frozen=True)
class Phrase:
    """A text with a {} for each part. A part is a Phrase or a text that stays as it is, such as a number."""
    template: str
    parts: tuple = ()

    def text(self, translate=str):
        parts = (part.text(translate) if isinstance(part, Phrase) else str(part) for part in self.parts)
        return translate(self.template).format(*parts) if self.parts else translate(self.template)


@dataclass(frozen=True)
class Answer:
    """state is GOOD, WARNING, BAD or PLAIN. has_nothing: these settings have nothing to show, so an example would help."""
    state: str
    main: Phrase
    notes: tuple = ()
    has_nothing: bool = False


def _say(template, *parts):
    return Phrase(template, parts)


NO_ANSWER = Answer(PLAIN, _say("This could not be calculated"))
OUTDATED = Answer(PLAIN, _say("The settings have changed. Press Search Again."))


def _state(opening, target, units):
    if opening.height <= 0.0:
        return BAD
    if units.is_checked(target):
        return GOOD if units.passes(opening) else WARNING
    # A stricter target must not turn an eye that is too small green.
    return PLAIN if units.has_limits else GOOD


def is_large_enough(opening, target, units):
    """Without limits for this rate and target, every open eye is large enough."""
    return _state(opening, target, units) in (GOOD, PLAIN)


def _size_notes(opening, target, units):
    """Tell what is missing if the eye is open but too small, or that no size is known. The main window only checks the height."""
    state = _state(opening, target, units)
    if state != BAD and not units.has_limits:
        return _say("No size is set for {}, so only open or closed counts here.", units.rate),
    if state == PLAIN:
        return _say("A size is only set for an error rate of {}, so only open or closed counts here.", target_name(units.target)),
    if state != WARNING:
        return ()
    if opening.height >= units.limit_level:
        return _say("It is open and high enough, but too narrow: {} are needed.", units.short_time(units.limit_ui)),
    return _say("It is open, but not high enough: {} are needed.", units.voltage(units.limit_level)),


def waiting_answer(done=None, total=None):
    if not total:
        return Answer(PLAIN, _say("Calculating..."))
    return Answer(PLAIN, _say("Calculating... {} of {}", done, total))


# ---------- Statistical Eye ----------

def _rounded(number):
    """Return a number with two digits that count, and with commas."""
    digits = 1 - int(np.floor(np.log10(number)))
    return f"{round(number, digits):,.0f}" if number >= 10 else f"{number:.1f}".removesuffix(".0")


def _duration(seconds):
    for limit, size, template in ((90, 1, "{} seconds"), (5400, 60, "{} minutes"), (172800, 3600, "{} hours")):
        if seconds < limit:
            return _say(template, _rounded(seconds / size))
    return _say("{} days", _rounded(seconds / 86400))


def _frequency(rate, symbol, units):
    """Tell how often something with this rate for each symbol happens."""
    each_second = rate * 1e12 / units.ui_ps
    if rate >= 1e-5:
        return _say("About 1 of {} {}s is wrong", _rounded(max(1 / rate, 2)), symbol)
    if each_second > 1.0:
        return _say("About {} wrong {}s in a second", _rounded(each_second), symbol)
    return _say("About one wrong {} in {}", symbol, _duration(1 / each_second))


def statistical_answer(eye, is_pam4, target, target_text, units):
    rates = [eye.opening(index, target).error_rate for index in range(len(eye.errors))]
    opening, symbol = smallest_opening(eye, target), "symbol" if is_pam4 else "bit"
    state = _state(opening, target, units)
    # FLOOR is not a result, but the end of what can be calculated.
    known = [rate for rate in rates if rate > FLOOR]
    rare = ()
    if known:
        main = _frequency(min(sum(known), 1.0), symbol, units)
    else:
        main = _say("Almost never")
        time = _duration(units.ui_ps * 1e-12 / sum(rates))
        rare = _say("Less than one wrong {} in {}. Anything rarer cannot be calculated.", symbol, time),
    if state == BAD:
        return Answer(state, main, (_say("The eye is closed: this is more often than {}.", target_text),))
    size = _say("The eye is {} high and {} wide.", units.voltage(opening.height), units.time(opening.width_ui))
    if is_pam4:
        size = _say(
            "The smallest eye is {} high and {} wide.", units.voltage(opening.height), units.time(opening.width_ui)
        )
    corrected = (_say("PCIe corrects rare errors afterwards."),) if is_pam4 else ()
    return Answer(state, main, (*rare, size, *_size_notes(opening, target, units), *corrected))


# ---------- Tables ----------

def preset_answer(results, openings, best, current, target, units):
    """best is the row of the best result. current is the name of the preset in use."""
    if None in openings:
        return waiting_answer(len(openings) - openings.count(None), len(openings))
    if best is None:
        return Answer(BAD, _say("The eye is closed with every preset."), (
            _say("Less loss can help, or a CTLE and a DFE that are still off."),
        ))
    name, state = preset_name(results[best]), _state(openings[best], target, units)
    used = next((row for row, result in enumerate(results) if preset_name(result) == current), None)
    if used == best:
        notes = _say("You are using it already."),
    elif used is None:
        notes = ()
    elif openings[used].height > 0.0:
        notes = _say("Now you have {} with {}.", current, units.voltage(openings[used].height)),
    else:
        notes = _say("Now you have {}, and the eye is closed.", current),
    return Answer(state, _say("{} is the best, with a height of {}", name, units.voltage(openings[best].height)),
                  (*_size_notes(openings[best], target, units), *notes))


def search_answer(best, is_in_use, target, units):
    """best is the first FoundSetting."""
    if best.opening.height <= 0.0:
        return Answer(BAD, _say("The eye stays closed with every combination."), (
            _say("Less loss or less noise can help."),
        ))
    state = _state(best.opening, target, units)
    use = _say("You are using it already.") if is_in_use else _say("Click the green row to use it.")
    return Answer(state, _say(
        "{} with {} is the best, with a height of {}", preset_name(best.result), ctle_name(best.result),
        units.voltage(best.opening.height),
    ), (*_size_notes(best.opening, target, units), use))


def rate_answer(cases, results, units_at):
    """Tell up to which rate the eye is large enough. results holds the FoundSetting or None of each case, by its rate."""
    def is_enough(case):
        found = results[case.rate]
        return found is not None and is_large_enough(found.opening, case.target, units_at(case.rate))

    notes = _say("With the best preset and CTLE for each rate."),
    unknown = [case.rate for case in cases if case.is_beyond_model and not case.is_too_much_jitter]
    known = [case for case in cases if case.rate not in unknown]
    good = [is_enough(case) for case in known]
    is_fair = len({case.config.noise_rms > 0.0 for case in cases}) == 1
    if not is_fair:
        notes += _say("But the noise of NRZ and PAM4 comes from different tabs, and one of them has none. So this is no fair comparison."),
    if unknown:
        notes += _say("Not calculated: {}. The simulation cannot have so much jitter.", ", ".join(unknown)),
    if not known:
        return Answer(PLAIN, NO_ANSWER.main, notes)
    if not any(good):
        main = _say("None of these work: {}", ", ".join(case.rate for case in known)) if unknown else _say(
            "Not even {} works on this line", cases[0].rate)
        return Answer(BAD, main, notes)
    count, state = sum(good), GOOD if is_fair else WARNING
    works = ", ".join(case.rate for case, is_good in zip(known, good) if is_good)
    if unknown:
        return Answer(state, _say("These work: {}", works), notes)
    if count == len(cases):
        return Answer(state, _say("Every rate works, up to {}", cases[-1].rate), notes)
    if all(good[:count]):
        main = _say("Up to {}. {} is too fast for this line", cases[count - 1].rate, cases[count].rate)
    else:
        main = _say("Only these work: {}", works)
    return Answer(state, main, notes)


# ---------- Compare with Reference ----------

# These settings follow the others by themselves.
_FOLLOWING = "Measured After", "Sampling Phase"


def compare_answer(reference, current, target, new):
    """
    Tell what has changed. The color is that of the present eye, as in the other windows.

    reference and current are (settings, measured). new are the EyeUnits of the current settings.
    """
    changed = changed_settings(reference[0], current[0])
    if not changed:
        return Answer(PLAIN, _say("Nothing is changed yet"), (
            _say("Change a setting in the main window. The left eye stays, and the right one follows."),
        ))
    before, after = (smallest_opening(measured.eye, target) for _, measured in (reference, current))
    names = [name for name, *_ in changed]
    names = [name for name in names if name not in _FOLLOWING] or names
    note = _say("You have changed: {}.", ", ".join(names[:3]) + (" ..." if len(names) > 3 else ""))
    # A relative height belongs to the swing of its own settings, as in the table.
    old_height = before.height * (reference[0].units.level_mv / new.level_mv if new.is_physical else 1.0)
    if before.height <= 0.0 and after.height <= 0.0:
        return Answer(BAD, _say("The eye is still closed"), (note,))
    if after.height <= 0.0:
        return Answer(BAD, _say("The eye has closed"), (note,))
    state, notes = _state(after, target, new), (note, *_size_notes(after, target, new))
    if before.height <= 0.0:
        return Answer(state, _say("The eye has opened, to a height of {}", new.voltage(after.height)), notes)
    change = after.height - old_height
    if new.voltage_cell(abs(change)) == new.voltage_cell(0.0):
        return Answer(state, _say("The eye is as high as before"), notes)
    if change > 0.0:
        return Answer(state, _say("The eye is {} higher", new.voltage(change)), notes)
    if not new.is_checked(target):
        state = PLAIN  # Nobody knows whether it is still large enough.
    elif state == GOOD:
        notes += _say("It is still large enough."),
    return Answer(state, _say("The eye is {} lower", new.voltage(-change)), notes)


# ---------- Parameter Sweep ----------

def sweep_answer(view, points, current, target, units):
    """view is the SweepView, points are the SweepPoint of each value, and current is the present value, or None if it is off."""
    openings, values = [point.opening for point in points], view.values
    good = np.array([is_large_enough(opening, target, units) for opening in openings])
    heights = np.array([opening.height for opening in openings])
    best = int(np.argmax(heights))
    now = _say("Now it is off.") if current is None else _say("Now it is at {}.", view.format(current))
    notes = now,
    if heights[best] > 0.0:
        notes = _say("The eye is largest at {}, with {}.", view.format(values[best]), units.voltage(heights[best])), now
    # The nearest point tells how the eye is now.
    state = PLAIN if current is None else _state(
        openings[int(np.argmin(np.abs(np.asarray(values, dtype=float) - current)))], target, units,
    )
    has_size = units.is_checked(target)
    notes += _size_notes(openings[best], target, units) if not has_size else ()
    if good.all():
        every = _say("The eye is large enough at every value") if has_size else _say("The eye is open at every value")
        return Answer(state, every, notes)
    if not good.any():
        if heights[best] <= 0.0:
            return Answer(BAD, _say("The eye is closed at every value"), notes)
        return Answer(state, _say("The eye is too small at every value"), notes)
    first, last = int(np.argmax(good)), len(good) - 1 - int(np.argmax(good[::-1]))
    if not good[first:last + 1].all():
        count = int(good.sum()), len(good)
        some = _say("The eye is large enough at {} of {} values", *count) if has_size else _say("The eye is open at {} of {} values", *count)
        return Answer(state, some, notes)
    start, end = view.format(values[first]), view.format(values[last])
    if first == 0:
        main = _say("The eye is large enough up to {}", end) if has_size else _say("The eye is open up to {}", end)
        return Answer(state, main, notes)
    if last == len(good) - 1:
        main = _say("The eye is large enough from {}", start) if has_size else _say("The eye is open from {}", start)
        return Answer(state, main, notes)
    main = _say("The eye is large enough from {} to {}", start, end) if has_size else _say("The eye is open from {} to {}", start, end)
    return Answer(state, main, notes)


# ---------- TX Tap Map ----------

def map_answer(view, current, target, units):
    """view is the TapMapView, and current are the present C-1 and C+1."""
    if view.height(view.best) <= 0.0:
        return Answer(BAD, _say("The eye is closed everywhere on the map"), (
            _say("Less loss can help, or a CTLE and a DFE that are still off."),
        ))
    here = view.nearest_cell(*current)
    # The map has only the middles of its cells. The eye of a setting between them is a little different.
    is_exact = here is not None and max(abs(here.cm1 - current[0]), abs(here.cp1 - current[1])) < 0.0005
    if here is None:
        note = _say("Your present setting is outside the map.")
    elif here is view.best:
        note = _say("You are there already.") if is_exact else _say("You are right next to it.")
    elif view.height(here) <= 0.0:
        note = _say("At your present setting, the eye is closed.") if is_exact else _say("Next to your present setting, the eye is closed.")
    elif is_exact:
        note = _say("At your present setting, it is {}.", view.height_text(here))
    else:
        note = _say("Next to your present setting, it is {}.", view.height_text(here))
    # The map has only heights. The widths would take much longer.
    opening = replace(view.best.openings[target], width_ui=1.0)
    return Answer(
        _state(opening, target, units), _say("Best at {}, with a height of {}", view.taps_text(view.best), view.height_text(view.best)),
        (*_size_notes(opening, target, units), note),
    )


# ---------- Jitter Breakdown ----------

_JITTER_NAMES = {
    RANDOM: _say("random jitter (RJ)"), DETERMINISTIC: _say("deterministic jitter (DJ)"),
    DUTY_CYCLE: _say("duty cycle distortion (DCD)"),
}


def jitter_answer(config, eyes, target, units):
    """eyes comes from calculate_jitter_breakdown()."""
    if not any((config.jitter_rms, config.jitter_dj, config.jitter_dcd)):
        return Answer(PLAIN, _say("There is no jitter yet"), (
            _say("Jitter means that the edges come a little too early or too late."),
        ), has_nothing=True)
    found = {kind: smallest_opening(eye, target) for kind, eye in eyes.items()}
    before, after = found[NO_JITTER], found[ALL_TYPES]
    if before.height <= 0.0:
        return Answer(BAD, _say("The eye is closed even without jitter"), (
            _say("Open it first, for example with the CTLE or with less loss."),
        ))
    sizes = {RANDOM: config.jitter_rms, DETERMINISTIC: config.jitter_dj, DUTY_CYCLE: config.jitter_dcd}
    lost = {
        kind: before.width_ui - (found[kind].width_ui if found[kind].height > 0.0 else 0.0)
        for kind, size in sizes.items() if size  # A kind that is off takes nothing.
    }
    worst = max(lost, key=lost.get)
    if after.height <= 0.0:
        return Answer(BAD, _say("All jitter together closes the eye. Most of it is {}", _JITTER_NAMES[worst]))
    rest = before.width_ui - after.width_ui
    main = _say(
        "The {} takes the most: {} of {}", _JITTER_NAMES[worst], units.short_time(max(lost[worst], 0.0)),
        units.short_time(before.width_ui),
    )
    note = _say("All jitter together takes {}.", units.short_time(max(rest, 0.0)))
    return Answer(_state(after, target, units), main, (note, *_size_notes(after, target, units)))


# ---------- Impedance Profile (TDR) ----------

# A smaller difference from the reference is normal for a good line.
_EVEN = 0.05


def tdr_answer(result, reference_ohm, part_ends):
    """result is a Tdr, or None if the channel has no reflections. part_ends come from the menu of the channel."""
    if result is None:
        return Answer(PLAIN, _say("This line is the same everywhere, so nothing bounces back"), (
            _say("A real link has connectors, vias and packages."),
        ), has_nothing=True)
    ohm, position = max(result.extremes(), key=lambda found: abs(found[0] - reference_ohm))
    size, time = f"{ohm:.0f} Ω", f"{position * 1e12:.0f} ps"
    note = _say("The dashed line is the reference, {}. The further away the curve is, the more bounces back.", f"{reference_ohm:g} Ω")
    if abs(ohm - reference_ohm) <= _EVEN * reference_ohm:
        return Answer(GOOD, _say("Almost nowhere inside the line: the largest difference is {}", size), (note,))
    part = position / result.delay_s if result.delay_s > 0.0 else 0.0
    name = next((name for name, end in part_ends if part <= end), None)
    if name is None:
        return Answer(WARNING, _say("Mostly {} after the input: {}", time, size), (note,))
    return Answer(WARNING, _say("Mostly in {}, {} after the input: {}", name, time, size), (note,))


# ---------- PAM4 Error Bursts ----------

def burst_answer(result):
    count = result.plain.sizes.size
    if count == 0:
        return Answer(GOOD, _say("Not one of {} symbols was wrong", f"{result.symbols:,}"), (
            _say("There is nothing to compare without errors."),
        ), has_nothing=True)
    plain, precoded, ideal = (
        float(bursts.sizes.mean()) if bursts.sizes.size else 0.0 for bursts in (result.plain, result.precoded, result.ideal)
    )
    # Where errors are frequent, some are close together by chance. Only what the DFE adds is its fault.
    alone = max(ideal, 1.0)
    notes = (
        _say("If the DFE did not pass errors on: {}.", f"{alone:.2f}"),
        _say("With precoding, a code against long bursts: {}.", f"{precoded:.2f}"),
    )
    if count < FEW_BURSTS:
        notes += _say("There were only {} bursts, so this is a rough value.", count),
    if plain < 1.05 * alone:
        return Answer(GOOD, _say("Hardly ever: {} wrong symbols each time, on average", f"{plain:.2f}"), notes)
    return Answer(WARNING, _say("Yes: {} wrong symbols each time, on average", f"{plain:.2f}"), notes)
