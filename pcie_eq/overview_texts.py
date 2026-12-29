"""Explanations of the overview, the screen that shows all stages at once. The Chinese ones are in help_zh.py."""

from dataclasses import dataclass

from pcie_eq.help_texts import STAGE_TIPS

__all__ = [
    "BITS_TIP", "BITS_TITLE", "CAUSE_TIP", "CAUSE_TITLE", "KNOB_TIPS", "LESSON_TIPS", "NARROW_RESULT_TITLES",
    "NRZ_TEXTS", "OFF_TITLE", "OVERVIEW_DETAILS", "OVERVIEW_SETUP", "PAM4_TEXTS", "PLOT_NAMES", "RESET_TIPS", "RESULT_TITLES", "SENTENCES", "STAGES_TIP",
    "TOOLBAR_TIPS", "VERDICT_TIP", "ScreenTexts",
]

# What each stage does, in a few words that are always visible.
SENTENCES = {
    "tx": "Makes bits at a change stand out",
    "channel": "Weakens fast changes the most",
    "ctle": "Weakens slow parts, not fast noise",
    "dfe": "Subtracts the effect of past bits",
}
STAGES_TIP = (
    "The signal goes through these four stages from left to right. Click a picture to show the signal after its stage in "
    "both large plots.\n"
    "A later stage is shown by itself as soon as you change it.\n"
    "The result on the right always belongs to the end of the link, whichever stage is shown.\n"
    "The number in each corner is the height of the eye after this stage, at the moment at which the receiver reads. "
    "Another DFE can move this moment, and with it the numbers of the stages before it."
)
BITS_TITLE = "Bit by bit, after the {}"
OFF_TITLE = "The {} is off and changes nothing"
BITS_TIP = (
    "The signal of a few bits. Each dot is the moment at which the receiver reads a bit.\n"
    "It reads a 1 above the middle, and a 0 below it. So every dot has to be in the shaded half, far from the middle.\n"
    "On the right are the dots of all bits.\n"
    "Keep the mouse over a bit to see its line in the eye. Without the mouse, the worst one of these bits is marked."
)
CAUSE_TITLE = "Why: one bit disturbs the others"
CAUSE_TIP = (
    "One single bit as the receiver sees it. The white bar is its own sample, which should be high.\n"
    "The red bars are what is left of it in the samples of the bits before and after it. They add up, and close the eye.\n"
    "Dotted bars show the size before the DFE."
)
# After a stage of the receiver, and at the transmitter.
RESULT_TITLES = (
    "All bits on top of each other: the eye after the {}", "All bits on top of each other: as sent, before the channel",
)
NARROW_RESULT_TITLES = "Eye after the {}", "As sent, before the channel"
# What the colors in the two large plots mean.
PLOT_NAMES = {
    "target": "The dot belongs here",
    "without_eq": "Without EQ",
    "before_ctle": "Before the CTLE",
    "old": "Before",
    "moved": "Moved by the DFE",
    "new": "After",
    "wrong": "Wrong side",
    "marked": "The marked bit",
    "own": "This bit",
    "other": "What it leaves in other bits",
    "removed": "Before the DFE",
    "traces": "Tried bits",
    "rare": "Rare bits get here",
    "left": "Almost none inside (1e-12)",
    "needed": "Needed",
}
VERDICT_TIP = (
    "Eye height at the end of the link, calculated for endless random data at this error rate.\nIn the eye of the last stage, it is the thick yellow bar.\n"
    "The thin yellow line is the border of the eye at this error rate. It is smaller than the gap between the traces, "
    "because these show only a few hundred bits, and the worst combinations are rare. The colored area between them is "
    "where such rare bits get.\n"
    "The number with a sign is what the last change has added or taken away.\n"
    "After a DFE the traces jump halfway between two samples, because its correction changes there.\n"
    "The white marks show the height that is needed. This is a teaching model and not a compliance result."
)
KNOB_TIPS = {
    "adc": "The gain of the CTLE at low frequencies (A_DC): how much the CTLE weakens the low frequencies. Further to the right is stronger, and the left end is off. All settings are under More.",
    "ctle_auto": "Switch the CTLE on, and choose the Adc with the largest eye.",
    "ctle_off": "Switch the CTLE off.",
    "dfe_auto": (
        "Switch the DFE on with the best taps. While this button is blue, the taps follow every other change.\n"
        "Moving a tap by hand ends this."
    ),
    "dfe_off": "Set all DFE taps to 0.",
    "more": "Show or hide all settings of this stage.",
    "noise_more": "Show or hide all settings of noise, jitter and crosstalk.",
    "close": "Close these settings. They stay in use.",
}
TOOLBAR_TIPS = {
    "Examples": (
        "Begin with a line that shows something typical. Undo brings your settings back.\n"
        "This hides the lesson. The button Lesson starts it again."
    ),
    "Lesson": (
        "Show or hide the short lesson. It is kept for the next start.\n"
        "Opening a settings file also hides it for now. If you have changed settings without the lesson, it begins again "
        "with its own settings."
    ),
    "Analyze": "Windows that examine the link more closely, and other plots.",
}
RESET_TIPS = {
    "channel": "Return to the line of the start: Lossy Line with 20 dB, without noise, jitter and crosstalk.",
    "receiver": "Switch the CTLE and the DFE off. The moment of sampling follows by itself again.",
    "all": "Return to the start: Preset 4, Lossy Line with 20 dB, no noise, and CTLE and DFE off.",
}
LESSON_TIPS = {
    "Back": "Go to the lesson before, with its settings.",
    "Next": "Go to the next lesson, with its settings. Undo brings yours back.",
    "Finish": "Hide the lesson. The button Lesson starts it again.",
    "Free Mode": "Hide the lesson. The button Lesson shows it again, with its settings if you have changed some.",
}

# These screens always measure at the end of the link, so there is no RX Eye/Wave View to choose. Instead of WINDOW_SETUP.
OVERVIEW_SETUP = {
    "Compare Presets": "Click a row to use its preset.",
    "Find Best Equalization": "After a change in the main window, press Search Again. Click a row to use its settings.",
    "Statistical Eye": "Target Error Rate is how rare wrong values have to be.",
    "TX Tap Map": "Click the map to use the taps at that point.",
    "Jitter Breakdown": "Set Jitter (this is RJ), DJ and DCD in the main window, with the button Noise / Jitter at Channel.",
    "Compare Data Rates": "Choose Lossy Line as the Channel Model in the main window. Then click a row to use its settings.",
    "Impedance Profile (TDR)": (
        "Load an S-parameter file or choose Cascaded Parts in the main window. A faster Rise Time also shows short parts of "
        "the line."
    ),
}
# Instead of these lines of MENU_DETAILS, by their number.
OVERVIEW_DETAILS = {
    "Compare Presets": {
        0: "How to use it: set the channel in the main window. Click a row to use its preset.",
        2: (
            "In the NRZ tab, every preset gets its own Auto sampling phase. While the DFE is on, it also gets its own "
            "Auto DFE taps. A click applies them too."
        ),
    },
    "Statistical Eye": {
        0: (
            "How to use it: open it at any time. It is measured at the end of the link. A lower Target Error Rate is "
            "stricter, so the eye gets smaller."
        ),
    },
    "Parameter Sweep": {
        0: (
            "How to use it: choose the Setting. The others stay as in the main window, except for those with a checked "
            "Auto box. While the CTLE is off, CTLE and Auto CTLE try the same CTLE that Auto on the card CTLE would "
            "switch on."
        ),
    },
    "TX Tap Map": {
        0: "How to use it: it is measured at the end of the link. Click a cell or a preset to use its taps.",
    },
}


# Instead of these entries of PLOT_TEXTS.
OVERVIEW_PLOTS = {
    "Eye Diagram": (
        "Many symbols drawn over each other. The larger the gap in the middle, the easier the levels are told apart.\n"
        "The small eyes are the signal after each stage. Closed in red means that no gap is left there."
    ),
    "DFE View": (
        "Earlier symbols leave a part of their voltage behind. The DFE knows which symbols these were, and removes it.\n"
        "Click the plot of the card DFE to see it. White circles are the samples before the DFE, blue dots after it, and an "
        "orange line shows how far the DFE moves a sample. A red dot is a wrong decision.\n"
        "At the right edge are all samples, before and after the DFE. Afterwards, the gap between the groups should be "
        "larger. The DFE removes what earlier symbols left behind, but not the noise.\n"
        "Move Tap 1 to see how the orange lines change."
    ),
}
_KEEP_LINE = "With Keep Line at another data rate, the card also shows the loss at the present one."


@dataclass(frozen=True)
class ScreenTexts:
    """The explanations that are not the same on both tabs."""
    sentences: dict
    tile_tips: dict
    symbol: str  # What the receiver decides at each sample.
    bits_title: str
    bits_tip: str
    cause_title: str
    cause_tip: str
    result_titles: tuple
    narrow_titles: tuple  # Beside the settings of a stage.
    plot_names: dict
    verdict_tip: str
    reset_tips: dict


NRZ_TEXTS = ScreenTexts(
    SENTENCES,
    {"tx": STAGE_TIPS["TX EQ"], "channel": f"{STAGE_TIPS['Channel']}\n{_KEEP_LINE}", "ctle": STAGE_TIPS["CTLE"], "dfe": STAGE_TIPS["Sampling / DFE"]},
    "Bit", BITS_TITLE, BITS_TIP, CAUSE_TITLE, CAUSE_TIP, RESULT_TITLES, NARROW_RESULT_TITLES, PLOT_NAMES, VERDICT_TIP, RESET_TIPS,
)
PAM4_TEXTS = ScreenTexts(
    sentences={
        "tx": "Makes changes stand out",
        "channel": "Weakens fast changes the most",
        "ctle": "Weakens slow parts, not fast noise",
        "dfe": "Subtracts the effect of past symbols",
    },
    tile_tips={
        "tx": (
            "The transmitter: it sends two bits at once, as one of four levels. Such a step is called a symbol.\n"
            "Here it can prepare the symbols for the channel."
        ),
        "channel": f"{STAGE_TIPS['Channel']}\n{_KEEP_LINE}",
        "ctle": STAGE_TIPS["CTLE"],
        "dfe": (
            "The last part of the receiver: it removes what earlier symbols left behind.\n"
            "The moment at which the symbols are read is always chosen automatically."
        ),
    },
    symbol="Symbol",
    bits_title="Symbol by symbol, after the {}",
    bits_tip=(
        "The signal of a few symbols. Each symbol is one of four levels, and carries two bits.\n"
        "Each dot is the moment at which the receiver reads a symbol. The dashed lines are its three limits between the "
        "levels, so every dot has to be in the shaded band of its symbol, far from both limits.\n"
        "The numbers at the right edge are the two bits of each level. Neighboring levels differ in only one bit, so that a "
        "small error makes only one bit wrong. This is why 10 is above 11.\n"
        "On the right are the dots of all symbols.\n"
        "Keep the mouse over a symbol to see its line in the eye. Without the mouse, the worst one of these symbols is marked."
    ),
    cause_title="Why: one symbol disturbs the others",
    cause_tip=(
        "One single symbol as the receiver sees it. The white bar is its own sample, which should be high.\n"
        "The red bars are what is left of it in the samples of the symbols before and after it. They add up, and close the "
        "eyes. The levels are only a third as far apart as those of NRZ, so the same red bars do three times the harm.\n"
        "Dotted bars show the size before the DFE."
    ),
    result_titles=(
        "All symbols on top of each other: the eyes after the {}",
        "All symbols on top of each other: as sent, before the channel",
    ),
    narrow_titles=("The three eyes after the {}", NARROW_RESULT_TITLES[1]),
    plot_names=PLOT_NAMES | {
        "limit": "Limit",
        "wrong": "Wrong level",
        "marked": "The marked symbol",
        "own": "This symbol",
        "other": "What it leaves in other symbols",
        "traces": "Tried symbols",
        "rare": "Rare symbols get here",
        "left": "Almost none inside (1e-6)",
    },
    verdict_tip=(
        "Height of the smallest of the three eyes at the end of the link, calculated for endless random data at this error "
        "rate.\n"
        "The receiver has to tell four levels apart, so all three eyes have to be open. In the eyes of the last stage, the "
        "thick yellow bars are their heights.\n"
        "PCIe allows more errors here than for NRZ, because it corrects them afterwards.\n"
        "The thin yellow lines are the borders of the eyes at this error rate. They are smaller than the gaps between the "
        "traces, because these show only a few hundred symbols, and the worst combinations are rare. The colored area "
        "between them is where such rare symbols get.\n"
        "The number with a sign is what the last change has added or taken away.\n"
        "After a DFE the traces jump halfway between two samples, because its correction changes there.\n"
        "The white marks show the height that is needed. This is a teaching model and not a compliance result."
    ),
    reset_tips={
        "menu": "Reset the transmitter, the channel, the receiver, or everything on this tab.",
        "transmitter": "Switch the transmitter equalization off, which is Q0.",
        "channel": "Return to the line of the start: Lossy Line with 3 dB, without noise, jitter and crosstalk.",
        "receiver": "Switch the CTLE and the DFE off, and return to 3 DFE taps.",
        "all": "Return to the start: Q0, Lossy Line with 3 dB, no noise, and CTLE and DFE off.",
    },
)
