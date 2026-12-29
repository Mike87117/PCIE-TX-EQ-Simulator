"""Explanations of things that have no tooltip of their own, or whose meaning changes with the view."""

__all__ = [
    "CHANNEL_CHART_TIP", "CURSOR_TIP", "DCD_TIP", "DJ_TIP", "EDIT_TIPS", "FILE_TIPS", "INTRODUCTION", "MENU_DETAILS",
    "LINK_EYE_TIP", "LINK_TIPS", "MENU_TIPS", "NRZ_STATUS_TIPS", "PAM4_MIN_EYE_TIP", "PAM4_STATUS_TIPS", "PAM4_TIME_TIP", "PARTS_DETAILS",
    "PARTS_SETUP", "PIN_TIP", "PLOT_TEXTS", "RESET_TIP", "STAGE_PLOT_TIP", "STAGE_TIPS", "TABS_TIP", "WAVEFORM_TIP", "WINDOW_SETUP",
]

INTRODUCTION = (
    "Open a group on the left and choose a function to see its explanation here.\n"
    "Keep the mouse over a control or its name in the main window to see the same explanation."
)
TABS_TIP = (
    "NRZ (PCIe Gen1 to Gen5): two levels, so one bit with each symbol, and one eye.\n"
    "PAM4 (PCIe Gen6): four levels, so two bits with each symbol, and three smaller eyes.\n"
    "Each tab has its own settings."
)
# (name, text) of the plots.
PLOT_TEXTS = (
    ("Waveform", "White: what the transmitter sends. Blue: after the channel. Green: after CTLE."),
    ("Eye Diagram", (
        "Many symbols drawn over each other. The larger the gap in the middle, the easier the levels are told apart.\n"
        "The title says in red when an eye is closed."
    )),
    ("DFE View", (
        "Earlier symbols leave a part of their voltage behind. The DFE knows which symbols these were, and removes it.\n"
        "Left: a part of the waveform. White circles are the samples before the DFE, blue dots after it.\n"
        "An orange line shows how far the DFE moves a sample. The number below is the symbol that the receiver decides.\n"
        "Right: all samples, before and after the DFE. The gap in the middle should become larger.\n"
        "The dots of one symbol should come closer together. Their largest distance is the spread, which is "
        "written below them. It comes from ISI, which the DFE reduces, and from noise, which it cannot reduce.\n"
        "Move a DFE tap to see how the orange lines change. A red X is a wrong decision."
    )),
    ("Reset Zoom", (
        "Turn the mouse wheel over a plot to zoom, and drag to move it. The range is then kept while settings change.\n"
        "This button in the corner of the plot returns to the automatic range."
    )),
    ("Auto !", (
        "A yellow Auto button means that other settings have changed, and that Auto would now choose something else.\n"
        "Keep the mouse over it to see the reason."
    )),
)

_EYE_HEIGHT_TIP = (
    "The gap between the samples of sent ones and sent zeros at the sampling phase. 0 or less means that the eye is closed.\n"
    "It leaves out the worst 5% of each group, so an open eye can still have a few wrong bits."
)
_SPREAD_TIP = "Range of all samples at the sampling time, from the lowest to the highest."
PAM4_TIME_TIP = (
    "Common sampling time of all three eyes, from the start of the symbol.\n"
    "Above 1 UI, the channel delays the symbol so much that the largest eye comes after its end."
)
PAM4_MIN_EYE_TIP = "The smallest of the upper, middle and lower eye. 0 or less means that it is closed."

# The results of the NRZ tab, and the labels of the PAM4 status panel.
NRZ_STATUS_TIPS = {
    "Eye Height": _EYE_HEIGHT_TIP,
    "Center Spread": _SPREAD_TIP,
    "Wrong Bits": "Wrong bits in one short sequence. This is not an error rate.",
    "Pre / De": "Preshoot and de-emphasis in dB, which follow from C-1 and C+1.",
    "C0": "Main tap: what the other taps leave of the full level.",
}
# The panel of the whole link.
LINK_EYE_TIP = (
    "Eye height at the end of the link, whatever RX Eye/Wave View shows: after the last stage that is switched on.\n"
    "It is calculated for endless random data, at the error rate in its name. Red means closed or below the limit.\n"
    "The small number is the difference that your last change made. Undo goes back to the value before it.\n"
    "This is a teaching model and not a compliance result. Statistical Eye also shows the width."
)
LINK_TIPS = {
    "Simulated Eye": _EYE_HEIGHT_TIP,
    "Center Spread": _SPREAD_TIP,
    "Wrong Bits": NRZ_STATUS_TIPS["Wrong Bits"],
}
PAM4_STATUS_TIPS = {
    "Preset:": "TX preset in use. Custom means that the taps were set by hand.",
    "Sym / Bit Errors:": "Wrong symbols and wrong bits in one short sequence. These are not error rates.",
    "CH:": "Channel model in use, with its main setting.",
    "tC:": PAM4_TIME_TIP,
    "Taps:": "C-2 / C-1 / C0 / C+1 in use.",
    "U/M/L:": "Heights of the upper, middle and lower eye at the sampling time.",
    "Min Eye:": PAM4_MIN_EYE_TIP,
    "Spread:": _SPREAD_TIP,
}

# The signal chain at the top of the NRZ tab.
STAGE_TIPS = {
    "TX EQ": "The transmitter: which bits it sends, and how it prepares them for the channel.",
    "Channel": "What the signal goes through on its way to the receiver, and at which data rate.",
    "Noise / Jitter": "What disturbs the signal: noise, timing errors and crosstalk. They are off at the start.",
    "CTLE": "The first part of the receiver. It raises the high frequencies, which the channel weakens most.",
    "Sampling / DFE": (
        "The last part of the receiver: when each bit is sampled, and the DFE, which removes what earlier bits left behind.\n"
        "A yellow mark means that an Auto button here would now choose something better."
    ),
}
PIN_TIP = "Keep these controls visible while another stage is selected. It is kept for the next start."
STAGE_PLOT_TIP = (
    "What the selected stage does to the signal, before and after it.\n"
    "It is one single bit. The dot at 0 UI is its own sample, and should be high. The other dots are the "
    "samples of the bits around it, and should be close to zero: what is left there disturbs those bits.\n"
    "Noise / Jitter shows the same bit as it arrives at many different times. The wider the curves spread, the less "
    "certain is each sample.\n"
    "Sampling / DFE shows with orange lines what the DFE removes.\n"
    "The plot is hidden when there is not enough space next to the controls."
)
RESET_TIP = "Reset the transmitter, the channel, the receiver, or everything on this tab."
WAVEFORM_TIP = "Show the waveform above the eye. Without it, the eye is larger. It is kept for the next start."

DJ_TIP = (
    "Deterministic jitter (DJ), peak to peak: every transmitted edge is either early or late by half of this value.\n"
    "Measurement reports call it DJ(dd). If theirs contains the DCD, subtract the DCD here."
)
DCD_TIP = (
    "Duty cycle distortion (DCD), peak to peak: the edges are early and late in turn, by half of this value.\n"
    "Long and short symbols then follow each other. It is also called even-odd jitter."
)
# The entries of the File and the Edit menu.
FILE_TIPS = {
    "Open Settings": "Load the settings of both tabs from a file.",
    "Save Settings": "Save the settings of both tabs in one file, with the random patterns and the loaded channels.",
    "Export Report": (
        "Save the settings, plots and results of the shown tab as a web page (HTML). It cannot be loaded again."
    ),
}
EDIT_TIPS = {
    "Undo": "Take back the last change of a setting, in either tab.",
    "Redo": "Repeat the change that was taken back last.",
}
# The button of the channel, and the values below the pulse cursors in its window.
CHANNEL_CHART_TIP = "Show the impulse response, the gain against frequency, and the pulse cursors"
CURSOR_TIP = (
    "ISI sum adds the size of every cursor except Main. Smaller is better.\n"
    "The DFE stage assumes that all earlier decisions are correct.\n"
    "NRZ TX EQ is not a linear filter, so NRZ cursors use its best linear fit for random bits."
)
# The entries of the View menu.
MENU_TIPS = {
    "Density Eye": (
        "Color both eye diagrams by how often the signal passes each point.\n"
        "Brighter means more often, on a logarithmic scale. The signal after the DFE is not affected."
    ),
    "Compare Presets": (
        "Measure every TX preset of the shown tab with its current channel, noise, jitter and crosstalk."
    ),
    "Find Best Equalization": (
        "Try every TX preset of the shown tab with every CTLE setting, and list the largest eyes."
    ),
    "Statistical Eye": "Calculate the eye of the shown tab at error rates that no short simulation can reach.",
    "Compare with Reference": (
        "Keep the results of the shown tab as a reference, and compare them with the settings you try next."
    ),
    "Parameter Sweep": "Try many values of one setting, to find where the eye is largest and where it closes.",
    "Compare Data Rates": "Show how fast the same line can run: 8, 16, 32 or 64 GT/s.",
    "TX Tap Map": "Show the statistical eye height of the shown tab for every combination of C-1 and C+1.",
    "PAM4 Error Bursts": (
        "Simulate millions of PAM4 symbols, to show how a wrong DFE decision causes more errors, and what "
        "precoding changes."
    ),
    "Jitter Breakdown": "Show how much of the eye width of the shown tab each type of jitter takes.",
    "Impedance Profile (TDR)": (
        "Show the impedance along the channel of the shown tab, to find where the signal is reflected."
    ),
    "Units and Eye Limits": "Show results in mV and ps, and choose how large the eye must be at each data rate.",
}
# What to select for a window of the View menu. Only this is shown in the window itself.
WINDOW_SETUP = {
    "Compare Presets": (
        "Choose in RX Eye/Wave View of the main window where to measure (PAM4 only: NRZ is measured at the end of the link). Click a row to use its preset."
    ),
    "Find Best Equalization": (
        "Choose the CTLE Type in the main window, then press Search Again. Click a row to use its settings."
    ),
    "Statistical Eye": (
        "Choose in RX Eye/Wave View of the main window where to measure (PAM4 only: NRZ is measured at the end of the link), and here the Target Error Rate."
    ),
    "Compare with Reference": (
        "Change a setting in the main window to compare it. For a new reference, press Keep Current as Reference."
    ),
    "Parameter Sweep": (
        "Choose what to try in Setting. Line Loss needs Lossy Line as the Channel Model in the main window."
    ),
    "Compare Data Rates": (
        "First choose Lossy Line as the Channel Model in the main window, and set its Loss and Data rate there."
    ),
    "TX Tap Map": (
        "Choose in RX Eye/Wave View of the main window where to measure (PAM4 only: NRZ is measured at the end of the link). Click the map to use the taps at that "
        "point."
    ),
    "PAM4 Error Bursts": (
        "Set the noise and the DFE taps in the PAM4 tab, for example with Auto DFE, and here the number of "
        "Symbols."
    ),
    "Jitter Breakdown": (
        "Set Jitter, DJ and DCD in the main window, and choose in its RX Eye/Wave View where to measure (PAM4 only: NRZ is measured at the end of the link)."
    ),
    "Impedance Profile (TDR)": (
        "Load an S-parameter file or choose Cascaded Parts in the main window, and choose here how fast the test edge "
        "rises."
    ),
    "Units and Eye Limits": (
        "Choose the unit, and enter how large the eye must be. Every window and the report then use it."
    ),
}
# The same for the window of Cascaded Parts, which opens from the channel menu.
PARTS_SETUP = "List the parts from the transmitter (top) to the receiver (bottom). Click a cell twice to change it."
PARTS_DETAILS = "\n".join((
    "Puts the packages, boards and connectors of a link behind each other, to see how much each one adds to the loss and "
    "what the whole link does to the eye.",
    "How to use it: choose Cascaded Parts as the Channel Model and press Edit Parts. Start with Load Example, then enter "
    "the loss, impedance and delay of your own parts. A part can also be a .s2p or .s4p file.",
    "How to read it: the last column is the loss of each part at the selected data rate. The line below adds them up. What "
    "is left over comes from reflections between the parts and from capacitances.",
    "To see where the signal is reflected, open View > Impedance Profile (TDR).",
    "The examples have the largest loss that PCIe 3.0, 4.0 and 5.0 allow for each part. Their impedances, delays and "
    "capacitances are only typical values, so enter your own.",
    "The parts keep their length when the data rate changes, so a higher rate has more loss.",
))
_ENDLESS = (
    "Calculated for endless random data, so the test pattern has no influence. Jitter is not limited here, "
    "and all earlier DFE decisions count as correct. This is a teaching model and not a compliance result."
)
_SHORT_SEQUENCE = (
    "Height and Width are calculated for endless random data. Simulated Eye and Errors come from one short "
    "sequence."
)
_SIMPLE_MODEL = (
    "This is a simplified model: small differences are not meaningful, and these are not recommended settings "
    "for real hardware."
)
# How to use and read these windows. This follows the tip of the menu entry in the Feature Guide.
MENU_DETAILS = {
    "Compare Presets": "\n".join((
        "How to use it: set the channel in the main window, and choose in RX Eye/Wave View where to measure (PAM4 only: NRZ is measured at the end of the link). "
        "Click a row to use its preset.",
        "How to read it: each row is one preset. The green row has the largest eye height at the target error "
        "rate. The selected row is the preset in use.",
        "In the NRZ tab, every preset gets its own Auto sampling phase. In the DFE view, it also gets its own "
        "Auto DFE taps. A click applies them too.",
        _SHORT_SEQUENCE,
        _SIMPLE_MODEL,
    )),
    "Find Best Equalization": "\n".join((
        "How to use it: choose the CTLE Type in the main window. The search starts by itself. After a change in "
        "the main window, press Search Again. Click a row to use its settings.",
        "How to read it: each row is one TX preset with one CTLE setting, and the first row is the best. It is "
        "green if its eye is open. The selected row is the setting in use.",
        "Each combination uses its own Auto sampling phase and Auto DFE taps, and is measured after the DFE.",
        _SHORT_SEQUENCE,
        _SIMPLE_MODEL,
    )),
    "Statistical Eye": "\n".join((
        "How to use it: choose in RX Eye/Wave View of the main window where to measure (PAM4 only: NRZ is measured at the end of the link). A lower Target Error Rate "
        "is stricter, so the eye gets smaller.",
        "Upper plot: inside the colored outline, decisions are wrong at most as often as the target. The larger "
        "this area, the better.",
        "Lower plot: the error rate for each sampling time. Where the curve is below the dashed line, the target "
        "is reached.",
        "Thick bars: the limits of View > Units and Eye Limits, for height and width. Green bars fit into the eye, "
        "red bars do not.",
        _ENDLESS,
    )),
    "Compare with Reference": "\n".join((
        "How to use it: the settings at the first opening become the reference. Then change something in the main "
        "window. Return to Reference brings the old settings back.",
        "How to read it: Difference is green if the current settings are better, and red if they are worse. "
        "Changed Settings lists what you have changed. The pink dotted line is the eye of the reference.",
        "The statistical values are calculated for endless random data. The simulated eye and the errors come "
        "from one short sequence. This is a simplified model: small differences are not meaningful.",
    )),
    "Parameter Sweep": "\n".join((
        "How to use it: choose the Setting. The others stay as in the main window, except for those with a "
        "checked Auto box.",
        "How to read it: each point is one value that was tried. At 0, the eye is closed. The upright dashed line "
        "is your present value, and the level one is the limit of View > Units and Eye Limits.",
        "The result is written below the plots. For example, Line Loss shows how much more loss the line can "
        "have.",
        _ENDLESS,
    )),
    "Compare Data Rates": "\n".join((
        "How to use it: first choose Lossy Line as the Channel Model in the main window. The calculation can take "
        "a minute.",
        "How to read it: each row is one data rate with the best settings found for it. Green is an open eye, "
        "yellow one below the limits of View > Units and Eye Limits, and red a closed one.",
        "Click a row to use its line and all of its settings in the main window. A bold row is in use there.",
        "Each data rate uses the same line, so a higher rate has more loss. It gets the best TX preset and the "
        "best Adc of its PCIe reference CTLE, with Auto sampling phase and Auto DFE taps, and is measured after "
        "the DFE. Other data rates have no reference CTLE here.",
        "Noise, jitter, crosstalk and the number of DFE taps come from the tab of the same modulation. They do "
        "not change with the data rate, except the noise with Keep Noise Density and the jitter with Keep Jitter "
        "in Time.",
        "Calculated for endless random data. This is a teaching model and not a compliance result.",
    )),
    "TX Tap Map": "\n".join((
        "How to use it: choose in RX Eye/Wave View of the main window where to measure (PAM4 only: NRZ is measured at the end of the link). Click a cell or a preset "
        "to use its taps.",
        "How to read it: the lighter the blue, the larger the eye height. Gray is a closed eye. The orange cross "
        "is your present setting, the green square is the largest height, and circles are presets.",
        "A click also uses the Auto sampling phase of the NRZ tab, and the Auto DFE taps if the eye is measured "
        "after the DFE.",
        _ENDLESS,
    )),
    "PAM4 Error Bursts": "\n".join((
        "How to use it: set the noise and the DFE taps in the PAM4 tab, for example with Auto DFE. More Symbols "
        "show rarer errors, but take longer.",
        "How to read it: compare the three rows. Correct feedback: as if the DFE never used a wrong decision. "
        "Real feedback: a wrong decision disturbs the next symbols, so one error becomes a burst.",
        "Precoding: errors in a burst that alternate between too high and too low cancel, but its end becomes a "
        "new error.",
        "The plots show how often a burst has at least this many wrong symbols, and at least this length.",
        "Always measured after the DFE with its current taps, for random symbols, at the sampling phase for "
        "the DFE. A burst ends after as many correct symbols as the DFE has taps, so it can contain correct "
        "symbols. There is no error correction. This is a teaching model and not a compliance result.",
    )),
    "Jitter Breakdown": "\n".join((
        "Jitter means that an edge comes too early or too late, which makes the eye narrower. Its types have different "
        "causes, so it helps to know which one takes the most width.",
        "RJ, random jitter: comes from noise in the clock. The rarer the errors that count, the more width it takes. Set "
        "it with Jitter, as an RMS value.",
        "DJ, deterministic jitter: has a largest value, for example from power supply noise. It takes the same width at "
        "every error rate.",
        "DCD, duty cycle distortion: long and short symbols follow each other, because the clock is high for longer than "
        "it is low, or the other way round.",
        "How to use it: enter the three values of your transmitter from a measurement report. Use those of the "
        "transmitter alone, because the program already simulates the jitter that the channel adds.",
        "How to read it: each row has only one type of jitter. Width Lost is what it takes from the eye without jitter. "
        "Reduce the type with the largest value first. The lost widths do not add up exactly.",
        "In the plot, DJ and DCD move the walls of the eye inwards, and RJ makes them less steep.",
        "TJ is the total jitter of the transmitter at the target error rate, by the usual dual-Dirac formula. The eye can "
        "lose more than TJ, because a lossy channel makes jitter larger. With noise it can also lose less, because noise and "
        "RJ are rarely large at the same time.",
        _ENDLESS,
    )),
    "Impedance Profile (TDR)": "\n".join((
        "A fast edge is sent into the channel. Wherever the impedance changes, a part of it comes back. Its time shows "
        "where that is, and its size shows the impedance. This is called time domain reflectometry (TDR).",
        "How to use it: load an S-parameter file in the main window, or choose Cascaded Parts there. A slower Rise "
        "Time hides short parts of the channel, just as a slower signal hardly notices them.",
        "How to read it: a flat part of the curve is a line with one impedance. A short dip is a place with too much "
        "capacitance, and a short peak one with too much inductance. A via or a connector can cause either.",
        "Blue is measured from the input, orange from the output. Trust the curve whose end is closer: loss lets a "
        "curve drift, and earlier reflections disturb what lies behind them.",
        "Lower plot: how much is reflected at each frequency. The lower, the better.",
        "The dashed level line is the reference resistance of the file, or the termination of Cascaded Parts. It is not "
        "the target of your design.",
        "This window changes nothing in the simulation. The eye uses only what passes through the channel, with a "
        "transmitter and a receiver that match the reference resistance.",
    )),
    "Units and Eye Limits": "\n".join((
        "How to use it: enter the TX swing of your transmitter, and for each data rate the smallest height and width "
        "that you accept. 0 means no limit.",
        "TX Swing is the full signal from lowest to highest, so half of it is the full level of 1. It only converts "
        "results into mV, and changes no result.",
        "The limits are compared with the smallest statistical eye, at an error rate of 1e-12 for NRZ and 1e-6 for "
        "PAM4. Simulated eyes are not compared.",
        "They are meant for the eye after the equalization of the receiver, at the end of the link.",
        "The limits at the start come from published receiver tests: 15 mV and 0.3 UI at 16 and 32 GT/s, 6 mV and "
        "0.1 UI at 64 GT/s. No reliable values were found for the other data rates.",
        "The swing and the limits are saved in the settings file. The unit is kept for the next start.",
        "This is a teaching model. An eye that passes here can still fail a real compliance test.",
    )),
}
