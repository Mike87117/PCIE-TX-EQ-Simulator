"""The examples and the lessons of the NRZ tab. Without an interface."""

from collections.abc import Callable
from dataclasses import dataclass

from pcie_eq.channel_models import LINE_REFLECTION, LOSSY_LINE

__all__ = ["EXAMPLES", "LESSONS", "START", "Lesson", "Setup", "Situation"]


@dataclass(frozen=True)
class Setup:
    """The settings with which an example or a lesson begins. Everything else is at its usual value, or off."""
    preset: int = 4
    model: str = LOSSY_LINE
    loss_db: float = 20.0
    reflection: float = 0.0
    delay_ui: float = 1.0
    noise_rms: float = 0.0
    adc_db: int | None = None  # None: the CTLE is off.
    has_dfe: bool = False  # With automatic taps.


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
        "Repeated bits are sent smaller, so a single bit crosses the middle. But the whole signal shrinks, and the eye stays too small.",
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
