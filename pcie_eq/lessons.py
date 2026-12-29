"""The examples and the lessons of both tabs. Without an interface."""

from collections.abc import Callable
from dataclasses import dataclass

from pcie_eq.cascade import Cascade, Part
from pcie_eq.channel_models import CASCADE, LINE_REFLECTION, LOSSY_LINE

__all__ = [
    "EXAMPLES", "LESSONS", "PAM4_EXAMPLES", "PAM4_LESSONS", "PAM4_START", "START", "WINDOW_EXAMPLES", "Lesson", "Setup",
    "Situation",
]


@dataclass(frozen=True)
class Setup:
    """The settings with which an example or a lesson begins. Everything else is at its usual value, or off."""
    preset: int = 4  # P4 of NRZ. For PAM4, 0 is Q0.
    model: str = LOSSY_LINE
    loss_db: float = 20.0
    reflection: float = 0.0
    delay_ui: float = 1.0
    noise_rms: float = 0.0
    adc_db: int | None = None  # None: the CTLE is off.
    has_dfe: bool = False  # With automatic taps.
    jitter_rms: float = 0.0
    dj: float = 0.0
    dcd: float = 0.0
    cascade: Cascade | None = None  # The parts of the model Cascaded Parts.


@dataclass(frozen=True)
class Situation:
    """What a lesson needs to know to see whether its task is done."""
    height: float
    needed: float
    preset: str
    has_ctle: bool
    has_dfe: bool

    @property
    def is_open(self):
        return self.height > 0.0 and self.height >= self.needed


@dataclass(frozen=True)
class Lesson:
    """task: one thing to do. result: what it shows, when it is done."""
    title: str
    task: str
    result: str
    setup: Setup
    is_done: Callable[[Situation], bool]


START = Setup()

EXAMPLES = (
    ("Lossy Line, 20 dB", START),
    ("Easy Line, 8 dB", Setup(loss_db=8.0)),
    ("Line with a Reflection", Setup(model=LINE_REFLECTION, loss_db=10.0, reflection=0.25, delay_ui=3.0)),
)

LESSONS = (
    Lesson(
        "The eye is closed.",
        "Move Loss to the left until the result is green (Open).",
        "After several equal bits, a single other bit has too little time to cross the middle. Less loss gives it more reach.",
        START, lambda now: now.is_open,
    ),
    Lesson(
        "Help in the transmitter.",
        "Choose P10 at TX EQ.",
        "Repeated bits are sent smaller, so single bits cross the middle. But the signal shrinks, and the eye stays too small.",
        START, lambda now: now.preset == "Preset 10",
    ),
    Lesson(
        "Repair it in the receiver.",
        "Press Auto at the CTLE.",
        "The CTLE makes long runs smaller. A single bit now gets almost as far as the others.",
        START, lambda now: now.has_ctle and now.is_open,
    ),
    Lesson(
        "Subtract what is left.",
        "Press Auto at the DFE.",
        "The DFE knows the past bits, and moves each dot by what they left behind: the orange lines.",
        Setup(adc_db=-9), lambda now: now.has_dfe,
    ),
    Lesson(
        "Noise is different.",
        "Move Noise to the right until the result is no longer green.",
        "Noise moves every dot at random. Equalization can only repair what follows from the other bits.",
        Setup(adc_db=-9, has_dfe=True), lambda now: not now.is_open,
    ),
    Lesson(
        "Tune everything together.",
        "Press Find Best Equalization, wait, and click the first row.",
        "P10 was best without CTLE and DFE. With them, a larger signal from the transmitter leaves a larger eye.",
        Setup(preset=10, noise_rms=0.005, adc_db=-9, has_dfe=True),
        lambda now: now.preset not in ("Preset 10", "Custom") and now.has_ctle and now.has_dfe and now.is_open,
    ),
)

# Almost no loss, so that one first sees what the four levels are.
PAM4_START = Setup(preset=0, loss_db=3.0)

PAM4_EXAMPLES = (
    ("Easy Line, 3 dB", PAM4_START),
    ("Lossy Line, 20 dB", Setup(preset=0)),
    ("Line with a Reflection", Setup(preset=0, model=LINE_REFLECTION, loss_db=10.0, reflection=0.15, delay_ui=6.0)),
)

PAM4_LESSONS = (
    Lesson(
        "One symbol is two bits: four levels, three eyes.",
        "Move Loss to the right until the result is no longer green.",
        "About 6 dB is too much. Levels are a third as far apart as in NRZ, which is fine at 10 dB.",
        PAM4_START, lambda now: not now.is_open,
    ),
    Lesson(
        "Help in the transmitter.",
        "Choose Q4 at TX EQ.",
        "Repeated symbols are sent smaller, so the others get far enough. All three eyes are open again.",
        Setup(preset=0, loss_db=8.0), lambda now: now.preset == "Q4" and now.is_open,
    ),
    Lesson(
        "The CTLE alone is not enough.",
        "Press Auto at the CTLE.",
        "Much better, but many dots are still close to a limit. For NRZ, this was enough at the same loss.",
        Setup(preset=0), lambda now: now.has_ctle,
    ),
    Lesson(
        "Subtract what is left.",
        "Press Auto at the DFE.",
        "The DFE knows the past symbols, and moves each dot by what they left behind. Now all three eyes open.",
        Setup(preset=0, adc_db=-10), lambda now: now.has_dfe and now.is_open,
    ),
    Lesson(
        "Noise hurts more.",
        "Move Noise to the right until the result is no longer green.",
        "The dots spread as much as with NRZ, but the limits are only a third as far away.",
        Setup(preset=0, adc_db=-10, has_dfe=True), lambda now: not now.is_open,
    ),
    Lesson(
        "Tune everything together.",
        "Press Find Best Equalization, wait, and click the first row.",
        "Q4 was best without a CTLE and a DFE. With them, a larger signal from the transmitter leaves larger eyes.",
        Setup(preset=4, noise_rms=0.002, adc_db=-10, has_dfe=True),
        lambda now: now.preset not in ("Q4", "Custom") and now.has_ctle and now.has_dfe and now.is_open,
    ),
)

# A short link whose connector does not fit to the rest, which is easy to see.
_BAD_CONNECTOR = Cascade((
    Part("Package", 2.0, 87.5, 180.0),
    Part("Board", 5.0, 85.0, 900.0),
    Part("Connector", 1.0, 60.0, 120.0),
    Part("Card", 3.0, 85.0, 600.0),
), 16.0)
# Something to see in the analysis windows that are empty with simple settings, for the NRZ and the PAM4 tab.
WINDOW_EXAMPLES = {
    "Jitter Breakdown": (
        Setup(adc_db=-9, has_dfe=True, jitter_rms=0.01, dj=0.08, dcd=0.03),
        Setup(preset=0, loss_db=10.0, adc_db=-9, has_dfe=True, jitter_rms=0.004, dj=0.02, dcd=0.01),
    ),
    "Impedance Profile (TDR)": (
        Setup(model=CASCADE, cascade=_BAD_CONNECTOR, adc_db=-9, has_dfe=True),
        Setup(preset=0, model=CASCADE, cascade=_BAD_CONNECTOR, adc_db=-9, has_dfe=True),
    ),
    "PAM4 Error Bursts": (None, Setup(preset=0, loss_db=28.0, adc_db=-9, has_dfe=True, noise_rms=0.04)),
}
