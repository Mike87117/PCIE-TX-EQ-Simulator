"""Explanations of the overview, the NRZ screen that shows all stages at once. The Chinese ones are in help_zh.py."""

__all__ = [
    "BITS_TIP", "BITS_TITLE", "CAUSE_TIP", "CAUSE_TITLE", "KNOB_TIPS", "LESSON_TIPS", "NARROW_RESULT_TITLES",
    "OFF_TITLE",
    "PLOT_NAMES", "RESET_TIPS", "RESULT_TITLES", "SENTENCES", "STAGES_TIP", "TOOLBAR_TIPS", "VERDICT_TIP",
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
    "The result on the right always belongs to the end of the link, whichever stage is shown."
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
    "target": "Shaded: the dot has to be here",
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
    "left": "Open at 1e-12",
    "needed": "Needed",
}
VERDICT_TIP = (
    "Eye height at the end of the link, calculated for endless random data at this error rate.\nIn the eye of the last stage, it is the thick yellow bar.\n"
    "The thin yellow line is the border of the eye at this error rate. It is smaller than the gap between the traces, "
    "because these show only a few hundred bits, and the worst combinations are rare.\n"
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
    "Examples": "Begin with a line that shows something typical. Undo brings your settings back.",
    "Lesson": "Show or hide the short lesson. It is kept for the next start.",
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
    "Free Mode": "Hide the lesson. The button Lesson shows it again.",
}
