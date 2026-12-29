"""When an Auto button should be pressed again, and why. Without an interface."""

from dataclasses import replace

from pcie_eq.auto_tune import auto_dfe_taps, training_symbols
from pcie_eq.pipeline import run_simulation
from pcie_eq.result_texts import no_negative_zero

__all__ = ["MARKED_COLOR", "MARKED_DFE", "MARKED_PHASE", "MORE_TAPS_ADVICE", "describe_outdated", "phase_advice"]

# What a marked button shows.
MARKED_COLOR = (255, 213, 79)
MARKED_PHASE, MARKED_DFE = "Auto !", "Auto DFE (outdated)"
MORE_TAPS_ADVICE = (
    "Other settings have changed, and DFE taps 4 to 16 do not fit any more.\n"
    "Click to set all taps, including the first three."
)


def describe_outdated(better, tuned):
    """Explain that Auto would now choose other values than the last time."""
    now, then = (no_negative_zero(" / ".join(f"{x:.3f}" for x in values)) for values in (better, tuned))
    return (
        f"Other settings have changed since the last Auto. It would now choose\n{now} instead of {then}.\n"
        "Click to update."
    )


def phase_advice(config, is_dfe, better):
    """
    Point out an NRZ phase that hides an eye: it shows less than half of the height that Auto would find.

    better is the sampling phase in samples that Auto would choose. Return None if the present one is good enough.
    """
    # Judged for the same bits for which Auto chooses, so the test pattern does not count.
    config = replace(config, symbols=training_symbols("DFE" if is_dfe else "CTLE"), noise_rms=0.0, crosstalk=None)

    def eye(phase):
        tuned = replace(config, sampling_phase=phase)
        if not is_dfe:
            return run_simulation(tuned).ctle_eye_metrics["eye_height"]
        # Only the phase is judged here, so both phases get their best taps.
        return run_simulation(replace(tuned, dfe_taps=auto_dfe_taps(tuned))).dfe_eye_metrics["eye_height"]

    height, best = eye(config.sampling_phase), eye(better)
    if best <= 0.0 or height >= best / 2:
        return None
    return (
        f"The eye height at this phase is only {height:.2f}. Auto would use the phase {better / config.spb:.3f}, "
        f"where it is {best:.2f}.\nBoth are measured after "
        + ("a DFE with Auto taps" if is_dfe else "CTLE") + " and without noise and crosstalk. Click to use it."
    )
