"""What the window of the jitter types shows, without the drawing. The desktop program and the web page both use it."""

from pcie_eq.jitter_breakdown import ALL_TYPES, DETERMINISTIC, DUTY_CYCLE, NO_JITTER, RANDOM, total_jitter
from pcie_eq.metrics import has_jitter
from pcie_eq.preset_compare import smallest_opening

__all__ = ["JITTER_HEADERS", "JITTER_ROWS", "NO_JITTER_TEXT", "describe_jitter", "drawn_eye", "jitter_texts"]

# Name, color, whether the line is dashed, and explanation.
JITTER_ROWS = {
    NO_JITTER: ("No jitter", (170, 170, 170), True, "The eye with all other settings, but without any jitter."),
    RANDOM: ("RJ only", (80, 170, 255), False, "Only the random jitter, which is Jitter in the main window."),
    DETERMINISTIC: ("DJ only", (255, 165, 0), False, "Only the deterministic jitter."),
    DUTY_CYCLE: ("DCD only", (90, 200, 90), False, "Only the duty cycle distortion."),
    ALL_TYPES: ("All together", (255, 110, 110), False, "The eye with all of your settings."),
}
JITTER_HEADERS = ("Jitter", "Setting", "Eye Width", "Width Lost")
NO_JITTER_TEXT = "All jitter is 0. Set Jitter, DJ or DCD in the main window."


def jitter_texts(config, eyes, target, units):
    """Return the texts of each row without its name. eyes comes from calculate_jitter_breakdown()."""
    openings = {kind: smallest_opening(eye, target) for kind, eye in eyes.items()}
    widest = openings[NO_JITTER]
    settings = {
        NO_JITTER: "", ALL_TYPES: "", RANDOM: f"{units.time(config.jitter_rms)} RMS",
        DETERMINISTIC: f"{units.time(config.jitter_dj)} p-p", DUTY_CYCLE: f"{units.time(config.jitter_dcd)} p-p",
    }
    rows = {}
    for kind, opening in openings.items():
        lost = ""
        if kind != NO_JITTER and widest.height > 0.0 and opening.height > 0.0:
            lost = units.time(max(widest.width_ui - opening.width_ui, 0.0))
        rows[kind] = [settings[kind], units.time(opening.width_ui) if opening.height > 0.0 else "closed", lost]
    return rows


def drawn_eye(eyes, target):
    """Return the number of the eye for all bathtub curves: for PAM4, the one that is the smallest with all types."""
    everything = eyes[ALL_TYPES]
    found = [everything.opening(index, target) for index in range(len(everything.errors))]
    return min(range(len(found)), key=lambda eye: (found[eye].width_ui, -found[eye].error_rate))


def describe_jitter(config, eyes, stage, target, target_text, units):
    """Return the lines below the plot."""
    lines = [f"Measured after: {stage}, at an error rate of {target_text}"]
    if not has_jitter(config):
        return lines
    total, factor = total_jitter(config, target)
    lines.append(f"Total jitter of the transmitter: TJ = DJ + DCD + {factor:.2f} x RJ = {units.time(total)}")
    before, after = (smallest_opening(eyes[kind], target) for kind in (NO_JITTER, ALL_TYPES))
    if before.height <= 0.0:
        lines.append("The eye is closed even without jitter.")
    elif after.height <= 0.0:
        lines.append("All types together close the eye.")
    else:
        lost = before.width_ui - after.width_ui
        compared = "more" if lost > total else "less"
        lines.append(f"The eye loses {units.time(lost)}, which is {units.time(abs(lost - total))} {compared} than TJ.")
    return lines
