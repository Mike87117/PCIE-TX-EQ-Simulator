"""
Explanations of the controls of both tabs, by the name of the setting or action. The desktop program and the web page
show them. Their translations are in help_zh.py.
"""

from pcie_eq.help_texts import DCD_TIP, DJ_TIP
from pcie_eq.reference_ctle import REFERENCE_CTLE_RATES

__all__ = ["COMMON_TIPS", "NRZ_DETAIL", "NRZ_TIPS", "PAM4_DETAIL", "PAM4_TIPS", "PART_COLUMN_TIPS", "PART_TIPS"]

COMMON_TIPS = {
    "reset_channel": (
        "Return to the Low-pass channel with an alpha of 0.08, without noise, jitter and crosstalk."
    ),
    "model": (
        "What the signal goes through between the transmitter and the receiver.\n"
        "Low-pass: a simple filter, set by Low-pass Alpha.\n"
        "Lossless: the signal arrives unchanged.\n"
        "Lossy Line: a line with conductor and dielectric loss, set by its loss in dB.\n"
        "+ Reflection: adds one echo of the signal.\n"
        "Custom Impulse: an impulse response from a CSV file.\n"
        "S-parameters: a measured or simulated channel from a Touchstone file.\n"
        "Cascaded Parts: packages, boards and connectors behind each other."
    ),
    "rate": (
        "Data rate. It sets how much loss of an S-parameter file the signal sees,\n"
        "and which PCIe reference CTLE is used. The other channel models and the simplified CTLE\n"
        "are defined per UI, so the data rate does not change them. A lossy line does if Keep Line is on,\n"
        "and Cascaded Parts always do."
    ),
    "alpha": (
        "Strength of the simple low-pass channel.\n"
        "A smaller value means more loss, and more interference between symbols.\n"
        "Only the Low-pass and Low-pass + Reflection models use it."
    ),
    "loss": (
        "Loss of the line at the Nyquist frequency, which is half of the symbol rate.\n"
        "With Keep Line, this is the loss at the data rate at which it was switched on.\n"
        "Half of it comes from the conductor, and half from the dielectric."
    ),
    "keep_line": (
        "On: the same line is used at every data rate, so a higher rate has more loss.\n"
        "A reflection keeps its time, so it is more UI later at a higher rate.\n"
        "Off: the loss and the delay belong to the selected data rate."
    ),
    "reflection": "Echo size relative to the main signal. Negative values invert the echo.",
    "delay": "How much later than the signal the echo arrives, in UI.",
    "csv": (
        "One column: sample weights spaced 1/32 UI apart.\n"
        "Two columns: time in UI, then the sample weight.\n"
        "The weights add up to the DC gain. The largest one becomes time zero."
    ),
    "s21": (
        "Touchstone file. A .s2p file is used from port 1 to port 2 (S21).\n"
        "A .s4p file is used as a differential pair (SDD21).\n"
        "The source and the load are matched to the file's reference resistance."
    ),
    "port_pairs": (
        "Which input port leads to which output port, first the positive line and then the negative line.\n"
        "It is found from the losses when a file is loaded. Change it if your file is numbered differently."
    ),
    "parts": (
        "Choose the parts of the channel, such as packages, boards, connectors and S-parameter files."
    ),
    "jitter": (
        "Random jitter (RJ): a random timing error of each transmitted edge, limited to 3 times this value.\n"
        "Equal settings always give the same noise and jitter."
    ),
    "dj": DJ_TIP,
    "dcd": DCD_TIP,
    "crosstalk": (
        "A neighboring lane sends its own random data at the same rate. Its transitions couple into this lane.\n"
        "Far-end: the crosstalk travels through the same channel as the signal, which weakens it.\n"
        "Near-end: it enters directly at the receiver, so a channel with more loss suffers more from it."
    ),
    "strength": (
        "Height of the coupled pulse, as a part of the voltage step of the neighboring lane.\n"
        "The time between the lanes is always the worst one for the sampling point.\n"
        "CTLE amplifies crosstalk too, and DFE cannot remove it."
    ),
    "ctle": (
        "Simplified: a boost of high frequencies that you set freely. It does not depend on the data rate.\n"
        "PCIe Reference: the CTLE of the PCIe reference receiver at the data rate chosen above.\n"
        f"It is available for {', '.join(REFERENCE_CTLE_RATES)}."
    ),
    "boost": (
        "Raises high frequencies, which the channel weakens most. Noise and crosstalk are raised too."
    ),
    "adc": (
        "Gain at low frequencies, in steps of 1 dB. The gain near the Nyquist frequency hardly changes,\n"
        "so a lower value boosts high frequencies more, and the signal becomes smaller."
    ),
}

_NRZ_LIMIT = (
    "The sizes of C-1 and C+1 add up to at most 0.49.\n"
    "Going past this limit with one of them also reduces the other."
)
NRZ_TIPS = COMMON_TIPS | {
    "preset": (
        "Ready-made transmitter settings of PCIe Gen1 to Gen5, each with its own C-1 and C+1.\n"
        "Preset 4 has no equalization. Changing C-1 or C+1 by hand switches to Custom."
    ),
    "pattern": (
        "Bits sent by the transmitter. The channel stays the same, so another pattern only shows another side of it.\n"
        "To judge the eye:\n"
        "Random: all kinds of bit sequences. The usual choice.\n"
        "PRBS7: like Random, but always the same bits, which repeat after 127. Good for comparing settings.\n"
        "To see why the eye closes:\n"
        "Alternating: the fastest changes. Shows how much of the high frequencies the channel leaves.\n"
        "Long Run: 8 equal bits in a row. The voltage builds up, so the next change has a longer way to go.\n"
        "Single Bit Pulse: one bit alone. The tail behind it is the interference that the DFE removes.\n"
        "Single Transition: one change. Shows how slowly the channel reacts.\n"
        "The eye of the last four looks better than the worst case, so do not judge a setting by it.\n"
        "Statistical results are for endless random data, so they do not change with the pattern."
    ),
    "new_waveform": "Draws new random bits. Available for the Random pattern only.",
    "reset_transmitter": (
        "Switch the transmitter equalization off, which is Preset 4. The channel and RX EQ stay as they are."
    ),
    "reset_receiver": (
        "Switch CTLE and DFE off, and sample in the middle of the bit. TX EQ and the channel stay as they are."
    ),
    "reset": (
        "Switch TX EQ and RX EQ off, and return to the Low-pass channel and the Random pattern.\n"
        "The PAM4 tab is not changed."
    ),
    "cm1": (
        "Pre-cursor tap. It raises the last bit before a change (preshoot),\n"
        "against interference from the next bit.\n"
        + _NRZ_LIMIT
    ),
    "cp1": (
        "Post-cursor tap. It lowers repeated bits (de-emphasis),\n"
        "against interference from the bit before.\n"
        + _NRZ_LIMIT
    ),
    "noise": (
        "Random noise at the receiver input, before CTLE. The full transmitter level is 1.\n"
        "CTLE amplifies this noise too."
    ),
    "view": (
        "The plot of the eye and its value show the signal after this stage. The analysis windows measure there too.\n"
        "Auto does not depend on it, and always looks at the end of the link.\n"
        "Changing the CTLE or a DFE tap switches to a view that shows its effect."
    ),
    "phase": (
        "When each bit is sampled. 0 is the start of the bit and 0.5 is the middle.\n"
        "A slow channel delays the bit, so the best time can be above 1, after the next bit has started."
    ),
    "auto_phase": (
        "While all DFE taps are 0: find the phase with the largest eye height after CTLE for random bits.\n"
        "Phases with more wrong bits than others are ruled out first.\n"
        "With DFE taps: find the phase with the largest eye height after the DFE, and set the DFE taps for it too.\n"
        "Noise and crosstalk are left out, because they are equal at every phase. With jitter, Auto stays away from the eye's edges.\n"
        "Press again after changing other settings."
    ),
    "auto_ctle": (
        "Find the Adc with the largest statistical eye height at an error rate of 1e-12,\n"
        "after the DFE if it has taps, and after CTLE while all of them are 0.\n"
        "The simulated eye is a short simulation, so it can be larger at another Adc.\n"
        "It also sets the sampling phase, and the DFE taps if there are any, because both depend on Adc.\n"
        "Press again after changing other settings."
    ),
    "auto_dfe": (
        "Set the three DFE taps from the first three post-cursors, fine-tune them for eye height,\n"
        "and show the signal after the DFE. Press again after changing TX EQ, the channel, or CTLE."
    ),
    **{
        f"dfe{number}": (
            f"Subtracts what the bit sent {number} UI earlier leaves behind in the present bit.\n"
            "Unlike CTLE, this does not amplify noise.\n"
            "The tap has the same sign as the interference that it removes."
        ) for number in (1, 2, 3)
    },
}

_PAM4_SHARE = "All taps share the full level, so a larger tap makes the signal itself smaller."
PAM4_TIPS = COMMON_TIPS | {
    "preset": (
        "Ready-made transmitter settings of PCIe Gen6, each with its own C-2, C-1 and C+1.\n"
        "Q0 has no equalization. Changing a tap by hand switches to Custom."
    ),
    "eye_mode": (
        "How the symbols are drawn over each other. The measured values stay the same.\n"
        "Raw Eye: every trace begins at the start of a symbol.\n"
        "Common t_center Eye: the common sampling time of the three eyes is in the middle."
    ),
    "new_waveform": "Draws new random symbols. The settings stay as they are.",
    "reset_transmitter": (
        "Switch the transmitter equalization off, which is Q0. The channel and RX EQ stay as they are."
    ),
    "reset_receiver": (
        "Switch CTLE and DFE off, and return to 3 DFE taps. TX EQ and the channel stay as they are."
    ),
    "cm2": "Second pre-cursor tap. It reduces interference from the symbol after the next one.\n" + _PAM4_SHARE,
    "cm1": "First pre-cursor tap. It reduces interference from the next symbol.\n" + _PAM4_SHARE,
    "cp1": "Post-cursor tap. It reduces interference from the symbol before.\n" + _PAM4_SHARE,
    "noise": (
        "Random noise at the receiver input, before CTLE. The full transmitter level is 1,\n"
        "and each PAM4 eye has at most one third of the NRZ eye height."
    ),
    "view": (
        "The eye, its values, and the errors are measured after this stage.\n"
        "Changing the CTLE or a DFE tap switches to a view that shows its effect.\n"
        "The DFE view can have another sampling phase, the best one for a DFE."
    ),
    "auto_ctle": (
        "Find the Adc with the largest statistical eye height at an error rate of 1e-6,\n"
        "after the DFE where the DFE is measured, and after CTLE otherwise. The smallest of the three eyes counts.\n"
        "The eye in this window is a short simulation, so it can be larger at another Adc.\n"
        "With the DFE it also sets the DFE taps, because they depend on Adc.\n"
        "Press again after changing other settings."
    ),
    "tap_count": (
        "3 taps remove what the last three symbols leave behind, and 16 taps also later reflections.\n"
        "With 16, taps 4 to 16 are set automatically now and by Auto DFE. Auto DFE then also keeps the limits\n"
        "of the PCIe 6.0 reference receiver, which can leave a part of a strong reflection."
    ),
    "auto_dfe": (
        "Set all DFE taps from the first post-cursors, and show the signal after the DFE.\n"
        "Press again after changing TX EQ, the channel, or CTLE."
    ),
    **{
        f"dfe{number}": (
            f"Subtracts what the symbol sent {number} UI earlier leaves behind in the present symbol.\n"
            "It uses the decided level of that symbol, and does not amplify noise.\n"
            "Large taps let one wrong decision cause more errors."
        ) for number in (1, 2, 3)
    },
}

# The table of Cascaded Parts: its columns from the name to the loss, and its other controls.
PART_COLUMN_TIPS = (
    "Any name, from the transmitter at the top to the receiver at the bottom.",
    "Loss of the part alone, at the frequency in Loss Given at. Half comes from the conductor, and half from the dielectric.",
    "Differential impedance of the part. A change between parts reflects the signal.",
    "Time the signal needs through the part, one way. It decides when echoes arrive.",
    "Capacitance from each line to ground at the input of the part, such as a die pad or a via.",
    "Capacitance from each line to ground at the output of the part, such as a die pad or a via.",
    "Loss of the part alone at the Nyquist frequency of the selected data rate.",
)
PART_TIPS = {
    "loss_frequency_ghz": (
        "Frequency that the losses in the table belong to. The loss at other frequencies follows from it."
    ),
    "termination_ohm": (
        "Differential resistance of the transmitter and of the receiver. Another impedance next to them reflects."
    ),
    "add": "Add a line behind the selected part.",
    "file": "Use a .s2p or .s4p file for the selected part, instead of its loss, impedance and delay.",
    "line": "Use loss, impedance and delay for the selected part again.",
    "up": "Move the selected part towards the transmitter.",
    "down": "Move the selected part towards the receiver.",
    "delete": "Delete the selected part.",
}

# What the tabs simulate, and where the model is simplified.
NRZ_DETAIL = (
    "Teaching Focus:\n"
    "- NRZ waveform uses a measurement-like Va/Vb/Vc level model.\n"
    "- User directly controls C-1 and C+1.\n"
    "- C-1 controls Preshoot and raises Vc relative to Vb. It ends at 6 dB of Preshoot.\n"
    "- C+1 controls De-emphasis and lowers Vb relative to Va.\n"
    "- Preshoot dB and De-emphasis dB are displayed as derived measurement values, not direct UI controls.\n"
    "- Va is the first bit after transition.\n"
    "- Vb is the repeated / de-emphasized level.\n"
    "- Vc is the last bit before transition / preshoot level.\n"
    "- tx_fir() is kept only as an ideal FIR reference, not as the default NRZ waveform display.\n"
    "- This is a teaching simulator, not a PCIe compliance calculator.\n\n"
    "Channel & RX EQ:\n"
    "- Low-pass Alpha is a simplified ISI model, not a real PCIe channel.\n"
    "- Lossless passes the TX waveform through unchanged.\n"
    "- Low-pass + Reflection adds one delayed echo of the low-pass output.\n"
    "- Lossy Line is a uniform line with conductor and dielectric loss, set by its loss in dB.\n"
    "- Lossy Line + Reflection adds one delayed echo of the line's output.\n"
    "- Custom Impulse uses an impulse response loaded from a CSV file.\n"
    "- S-parameters uses a measured or simulated channel from a .s2p or .s4p file.\n"
    "- Cascaded Parts joins packages, boards and connectors, with the reflections between them.\n"
    "- Noise is white and Gaussian, and is added at the receiver input. Jitter moves each transmitted edge.\n"
    "- Crosstalk is what the transitions of one neighboring lane add. CTLE amplifies it, and DFE cannot remove it.\n"
    "- Errors are counted in one short bit sequence. They do not give a bit error rate.\n"
    "- The simplified CTLE provides high-frequency boost. The PCIe reference CTLE uses published poles and zeros.\n"
    "- DFE operates at symbol rate. It uses previous slicer decisions to subtract post-cursor ISI.\n"
    "- DFE sign convention: corrected[n] = sample[n] - tap * decision[n-1].\n\n"
    "Note:\n"
    "- This is a teaching simulator, not a PCIe compliance tool."
)
PAM4_DETAIL = (
    "Teaching Focus:\n"
    "- PAM4 uses four levels and three eyes.\n"
    "- This tab uses a simplified 4-tap FIR concept.\n"
    "- C0 is calculated from C-2 / C-1 / C+1.\n"
    "- Levels: Va, Vb, Vc1, Vc2, Vd.\n"
    "- Ratios: Va/Vd, Vb/Vd, Vc1/Vd, Vc2/Vd.\n"
    "- Metrics: De-emphasis, Preshoot 1, Preshoot 2, Boost.\n\n"
    "Eye Modes:\n"
    "- Raw Eye: Superimposes traces directly.\n"
    "- Common t_center Eye: Estimates one shared sampling phase that maximizes the minimum upper/middle/lower eye opening among the phases with the fewest wrong symbols, then slices the 2 UI eye around that shared t_center. It does not independently align each PAM4 eye.\n\n"
    "Receiver EQ:\n"
    "- CTLE raises high frequencies, and the noise and crosstalk with them.\n"
    "- DFE subtracts what the last 3 or 16 decided levels add to the current symbol. "
    "A wrong decision can therefore cause more errors.\n"
    "- The simplified CTLE is weaker than the CTLE of PCIe 6.0. The PCIe reference CTLE uses published poles and zeros.\n"
    "- PCIe 6.0 uses 16 DFE taps. Its limits keep one wrong decision from causing many more: "
    "the first tap stays below 0.55 of the main cursor, and a weighted sum of all taps below 0.85.\n\n"
    "Noise, Jitter, Crosstalk and Errors:\n"
    "- Noise is white and Gaussian, and is added at the receiver input. Jitter moves each transmitted edge.\n"
    "- Crosstalk is what the transitions of one neighboring lane add. DFE cannot remove it.\n"
    "- The sampling phase and the three slicer thresholds are set without the noise and the crosstalk.\n"
    "- The sampling phase is the best one after CTLE, or in the DFE view after a DFE with the best taps for each phase. "
    "It does not follow the DFE taps in use.\n"
    "- Errors are wrong symbols and wrong Gray-coded bits in one short sequence. They do not give an error rate, and there is no FEC.\n\n"
    "This is simplified visualization only. This is not a PCIe compliance calculator."
)
