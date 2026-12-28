"""The tables of the compared presets and of the best equalizations. The desktop program and the web page both use them."""

from pcie_eq.preset_compare import best_preset
from pcie_eq.result_texts import dfe_taps_text, format_numbers, format_rate

__all__ = [
    "ctle_name", "describe_presets", "describe_search", "opening_tip", "preset_header_tips", "preset_headers", "preset_name",
    "preset_texts", "search_headers", "search_texts",
]


def _is_pam4(result):
    return isinstance(result.preset, str)


def preset_name(result):
    return result.preset if _is_pam4(result) else f"Preset {result.preset}"


def ctle_name(result):
    reference = result.config.reference_ctle
    return f"Boost {result.config.ctle_gain:.1f}" if reference is None else f"Adc {reference.adc_db} dB"


def opening_tip(opening, target, units):
    """Return the tooltip of a height or a width."""
    rate = f"Error rate at the sampling phase: {format_rate(opening.error_rate)}"
    return "\n".join(filter(None, (rate, units.verdict(opening, target))))


def _measured_headers(units):
    return [
        f"Height{units.voltage_unit}", f"Width{units.time_unit}", f"Simulated Eye{units.voltage_unit}", "Errors", "Phase (UI)",
    ]


def _tx_header(is_pam4):
    return "TX Taps (C-2 / C-1 / C+1)" if is_pam4 else "Pre / De (dB)"


def _tx_text(result):
    return format_numbers(result.tx, 3 if _is_pam4(result) else 2)


def _measured_texts(result, height_and_width, units):
    return [
        *height_and_width, units.voltage_cell(result.eye), f"{result.errors} of {result.measured}",
        format_numbers([result.phase / result.config.spb], 3),
        *([dfe_taps_text(result.dfe_taps)] if result.dfe_taps is not None else []),
    ]


# ---------- Compare Presets ----------

def preset_headers(stage, is_pam4, units):
    return ["Preset", _tx_header(is_pam4), *_measured_headers(units), *(["DFE Taps"] if stage == "DFE" else [])]


def preset_header_tips(is_pam4):
    """Return the tooltips of the columns with a height or a width, by their number."""
    smallest = "\nThe smallest of the three eyes counts." if is_pam4 else ""
    return {
        2: f"Statistical eye height at the target error rate.{smallest}",
        3: f"Statistical eye width around the sampling phase, at the target error rate.{smallest}",
        4: f"Measured against the sent symbols. A value of 0 or less means that the eye is closed.{smallest}",
    }


def preset_texts(result, height_and_width, units):
    """Return one row of a table with these headers."""
    return [preset_name(result), _tx_text(result), *_measured_texts(result, height_and_width, units)]


def describe_presets(results, openings, best, target_text, units):
    """Return the lines above the table. An opening is None while it is not calculated. best is the row of the best one."""
    lines = [f"Measured after: {results[0].stage}"]
    if None in openings:
        done = len(openings) - openings.count(None)
        lines.append(f"Calculating height and width... {done} of {len(openings)} presets done")
    elif best is not None:
        found = openings[best]
        lines.append(
            f"Best at {target_text}: {preset_name(results[best])}, "
            f"height {units.voltage(found.height)}, width {units.time(found.width_ui)}"
        )
    else:
        row = min(range(len(openings)), key=lambda index: openings[index].error_rate)
        lines.append(
            f"No preset reaches {target_text}. Lowest error rate: "
            f"{preset_name(results[row])}, {format_rate(openings[row].error_rate)}"
        )
    simulated = best_preset(results)
    lines.append(
        f"In the {results[0].measured} simulated symbols: " + (
            "every eye is closed" if simulated is None
            else f"largest eye {preset_name(simulated)}, {units.voltage(simulated.eye)}"
        )
    )
    return lines


# ---------- Find Best Equalization ----------

def search_headers(is_pam4, units):
    return ["Preset", _tx_header(is_pam4), "CTLE", *_measured_headers(units), "DFE Taps"]


def search_texts(found, units):
    """Return the row of a FoundSetting."""
    result = found.result
    return [
        preset_name(result), _tx_text(result), ctle_name(result),
        *_measured_texts(result, units.opening_cells(found.opening), units),
    ]


def describe_search(best, target_text, units):
    """Return a line about the best FoundSetting."""
    result, opening = best.result, best.opening
    name = f"{preset_name(result)} with {ctle_name(result)}"
    if opening.height <= 0.0:
        return f"Nothing reaches {target_text}. Lowest error rate: {name}, {format_rate(opening.error_rate)}"
    return (
        f"Best at {target_text}: {name}, height {units.voltage(opening.height)}, width {units.time(opening.width_ui)}"
    )
