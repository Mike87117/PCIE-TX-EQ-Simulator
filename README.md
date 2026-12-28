# PCIe TX/RX EQ Teaching Simulator

`PCIe TX/RX EQ Teaching Simulator` is an educational tool designed for exploring and visualizing how transmitter equalization (TX EQ), low-pass channel loss, continuous-time linear equalization (CTLE), decision feedback equalization (DFE), and PAM4 modulation change waveform shapes and eye diagram quality.

This project is for learning core concepts, not for compliance testing, preset coefficient checking, or formal PCIe specification verification.

---

## Key Features

- **PCIe Gen1~5 NRZ TX EQ**: Visualization of Preshoot, De-emphasis, Boost dB, and tap coefficients (`C-1 / C0 / C+1`) with Presets 0~10.
- **NRZ Test Patterns**: Random and PRBS7 for judging the eye, and alternating bits, an 8-bit long run, a single-bit pulse and a single transition for seeing how the channel changes the waveform. The eye values of the last four are better than the worst case. Longer PRBS patterns are not in the menu, because the simulator sends 512 bits, whose eye then looks like that of random bits. Settings files that use PRBS9, 15, 23 or 31 still open and give the same result.
- **Simplified Channel Models**: A lossy line with or without a reflection (the default of NRZ), first-order low-pass (the default of PAM4), lossless, low-pass plus one adjustable reflection, a custom impulse response from a CSV file, S-parameters from a `.s2p` or `.s4p` file, or several parts behind each other, for observing inter-symbol interference (ISI). NRZ and PAM4 have separate channel settings. **View Channel** shows the impulse response, the gain against frequency, the loss at Nyquist, and the pulse cursors.
- **Lossy Line**: A uniform line with conductor and dielectric loss, set only by its loss at the Nyquist frequency from 3 to 40 dB, without a file. It spreads each symbol into the one before it too, so preshoot helps, which the low-pass channels hardly show. One reflection can be added to the line. **Keep Line** uses the same line at every data rate, so a higher rate has more loss. See [the model, its sources and its limits](docs/LOSSY_LINE.md).
- **S-parameter Channels**: Loads a two-port (`.s2p`) or differential four-port (`.s4p`) Touchstone file and uses its transmission at the selected data rate. The port pairs of a `.s4p` file are found from its losses and can be changed. The file must reach at least 0.75 times the symbol rate. See [the conversion notes](docs/TOUCHSTONE_CHANNEL.md).
- **Cascaded Parts**: Joins up to 8 parts, such as packages, boards, connectors and S-parameter files, with the reflections between them. Each line has a loss, an impedance, a delay and pad capacitances. The table shows the loss of each part and of the whole channel. The examples have the loss budgets of PCIe 3.0, 4.0 and 5.0. See [the method, the sources and the limits](docs/CASCADED_PARTS.md).
- **Noise & Jitter**: White Gaussian noise at the receiver input, and random jitter (RJ), deterministic jitter (DJ) and duty cycle distortion (DCD) on the transmitted edges, set separately for NRZ and PAM4 and off by default. Equal settings always give the same result. Errors are counted over one 512-symbol sequence, so they are not an error rate. See [the jitter model](docs/JITTER.md).
- **Crosstalk**: One neighboring lane with its own random data adds far-end crosstalk, which passes through the channel, or near-end crosstalk, which enters directly at the receiver. The strength is adjustable, separately for NRZ and PAM4, and it is off by default. CTLE amplifies crosstalk, and DFE cannot remove it. See [the model, its sources and its limits](docs/CROSSTALK.md).
- **CTLE**: The CTLE of the PCIe reference receiver at 8, 16, 32 and 64 GT/s, or a simplified high-frequency boost. The PAM4 tab starts with the simplified one. The reference CTLE has one setting, Adc, in steps of 1 dB, and **Auto** finds the one with the largest statistical eye height. **View Channel** adds the gain of the CTLE and of the channel with the CTLE. See [the equations and sources](docs/REFERENCE_CTLE.md).
- **NRZ Sampling Phase**: Adjustable from 0 to 1.469 UI. A slow channel delays the bit, so the best phase can be above 1 UI. **Auto** finds the largest eye height after CTLE among the phases with the fewest wrong bits. With DFE taps, it finds the largest eye height after the DFE instead, and sets the taps for this phase too. With jitter, Auto keeps the distance from the eye's edges that an error rate of 1e-12 needs. See [the method](docs/NRZ_SAMPLING_PHASE.md). The eye, DFE, and cursors all use the same phase.
- **NRZ 3-Tap Manual DFE**: Symbol-rate decision feedback equalizer for post-cursor ISI cancellation. **Auto DFE** sets the taps from the first three post-cursors and fine-tunes them for eye height.
- **DFE View**: Shows a part of the waveform with each sample before and after the DFE, and how far the DFE moves it. Next to it, all samples before and after the DFE. The voltage axis follows the size of the signal.
- **PCIe Gen6 PAM4 TX EQ**: 4-tap FIR equalization (`C-2 / C-1 / C0 / C+1`) with Presets Q0~Q9.
- **PAM4 Receiver EQ**: CTLE and a DFE with 3 taps, or 16 as in PCIe 6.0, that feeds back the decided four-level symbols, so that a wrong decision can cause more errors. **Auto DFE** sets the taps from the first post-cursors. With 16 taps, a reflection of 4 to 16 UI can be removed too, within the published limits of the PCIe 6.0 reference receiver. In the DFE view, the sampling phase is the one with the largest eye after a DFE with the best taps for each phase. The view menu selects the stage for the eye values and the symbol and bit errors. See [the model notes](docs/PAM4_RECEIVER.md) for the differences from PCIe 6.0.
- **PAM4 Raw Eye & Common `t_center` Eye**: Real-time 2 UI raw eye folding and common sampling phase alignment. The phase can be above 1 UI, because the channel delays the symbol.
- **Preset Comparison**: **View > Compare Presets** (Ctrl+T) measures every TX preset of the current tab with the same channel, noise, jitter and crosstalk, marks the largest statistical eye height at a target error rate, and applies the preset that you click. The eye and the errors of the short simulation are shown next to it. Each NRZ preset gets its own Auto sampling phase, and its own Auto DFE taps in the DFE view.
- **Find Best Equalization**: **View > Find Best Equalization** (Ctrl+B) tries every TX preset of the current tab with every setting of the selected CTLE type, each with its own Auto sampling phase and Auto DFE taps. It lists the ten largest statistical eye heights at a target error rate, and applies the row that you click.
- **NRZ Signal Chain**: The four stages of the link stand in a row at the top of the NRZ tab: TX EQ, Channel, CTLE and DFE. Each shows its signal, its eye height and its most used controls, and **More** opens all of its settings. A click on a stage shows its signal in two large plots.
- **Bit by Bit and Eye**: The left plot shows a few bits, each with a dot at the moment at which the receiver reads it, and the half where the dot has to be is shaded. The right plot shows all bits on top of each other as an eye. Pointing at a bit marks its line in the eye. **Analyze > Left Plot** shows one single bit or a longer waveform instead.
- **Result**: Next to the plots, the eye height at an error rate of 1e-12 after the last stage in use, in one word and one number, with the height that is needed at this data rate and how much your last change moved it. It does not depend on the stage that is shown. The analysis windows of the NRZ tab measure there too.
- **Lessons and Examples**: Six short lessons in the program lead from a closed eye to the best equalization. **Examples** starts with a typical line.
- **PAM4 Views Follow the Controls**: Changing the CTLE or a DFE tap switches **RX Eye/Wave View** to a stage that shows its effect.
- **Density Eye**: **View > Density Eye** (Ctrl+D) colors both eye diagrams by how often the signal passes each point, on a logarithmic scale. It changes only the drawing, not the measured values.
- **Statistical Eye**: **View > Statistical Eye** (Ctrl+E) calculates the eye height, the eye width and the bathtub curve at an error rate of down to 1e-12, which no short simulation can reach. It follows the current tab. See [the method and its limits](docs/STATISTICAL_EYE.md).
- **Parameter Sweep**: **View > Parameter Sweep** (Ctrl+G) plots the statistical eye height and width of the current tab for many values of the CTLE, the low-pass alpha, the loss of a lossy line, the noise, the types of jitter or the crosstalk strength. It names the largest eye and the values between which the eye closes, and a line marks the current value. Each value gets its own Auto sampling phase and Auto DFE taps, which can be switched off. **Auto CTLE** also chooses the CTLE setting for each value by its statistical eye, which shows what an adapting receiver can reach.
- **Compare Data Rates**: **View > Compare Data Rates** (Ctrl+L) uses the lossy line of the current tab at 8, 16, 32 and 64 GT/s. For each rate it shows the loss, the best TX preset and CTLE setting, the eye height and width, and whether the eye is open. A click on a row uses its line and its settings in the tab. **Keep Noise Density** gives a higher rate more noise, because its receiver has more bandwidth. **Keep Jitter in Time** uses the same jitter in picoseconds at every rate, so it takes a larger part of a UI at a higher rate. See [the lossy line](docs/LOSSY_LINE.md).
- **TX Tap Map**: **View > TX Tap Map** (Ctrl+M) colors the statistical eye height of the current tab for every combination of C-1 and C+1, with marks at the presets, the current taps and the largest height. This shows whether there is something better between the presets, and how much a small deviation costs. Click a cell or a preset to use its taps and the automatic receiver settings it was measured with. The PAM4 map keeps the current C-2.
- **PAM4 Error Bursts**: **View > PAM4 Error Bursts** (Ctrl+U) simulates up to 100 million PAM4 symbols with the current settings. It shows how often a wrong DFE decision causes more errors, how long these bursts are, and what precoding changes. See [the method and its checks](docs/ERROR_BURSTS.md).
- **Compare with Reference**: **View > Compare with Reference** (Ctrl+K) keeps the settings of the current tab as a reference. It then shows the statistical eyes of the reference and of the current settings next to each other, with the difference of every result and a list of the changed settings. **Return to Reference** goes back, and can be undone. The reference is not saved when the program closes.
- **Jitter Breakdown**: **View > Jitter Breakdown** (Ctrl+J) shows how much of the eye width RJ, DJ and DCD each take, their bathtub curves, and the total jitter of the transmitter by the dual-Dirac formula. See [the method, its checks and its limits](docs/JITTER.md).
- **Impedance Profile**: **View > Impedance Profile (TDR)** (Ctrl+P) shows the impedance along an S-parameter channel or along Cascaded Parts, from its input and from its output, with a selectable rise time. Dips and peaks show where vias, connectors or other parts reflect the signal. The reflections against frequency (return loss) are below it. For a single file, the simulation itself does not use them. See [the method, its sources and its limits](docs/TDR.md).
- **Units and Eye Limits**: **View > Units and Eye Limits** (Ctrl+I) shows the results in mV and ps for the TX swing that you enter, and sets the smallest eye height and width that are allowed at each data rate. The Statistical Eye, the tables, the sweep, the TX tap map and the report show whether these limits are reached, and with how much margin. The limits at 16, 32 and 64 GT/s come from published receiver tests. Passing them is not a compliance result. See [the conversion and the sources](docs/EYE_LIMITS.md).
- **Report**: **File > Export Report** (Ctrl+R) saves the settings, the plots, the statistical eye and the preset comparison of the current tab in one HTML file. It opens in any browser, needs no other files, and can be printed to PDF there. It does not replace a settings file, because it cannot be loaded again.
- **Explanations**: Keep the mouse over a control or its name to see what it does. **Help > Feature Guide** (F1) lists every function, and explains the one that you choose. The explanations can be shown in English or Traditional Chinese, which is chosen in the same window. The names of the controls, the results and the reports stay English.
- **Undo and Redo**: **Edit > Undo** (Ctrl+Z) and **Redo** (Ctrl+Y) cover every setting of both tabs, including resets, new random patterns and loaded files. Dragging a slider is one step.
- **Automatic Settings and Hints**: On the NRZ tab, the sampling phase and the taps of the DFE's **Auto** button follow every other change, until you set them by hand. On the PAM4 tab, the Auto buttons are highlighted when other settings have changed and they would now choose different values. PAM4 DFE taps 4 to 16 have no sliders, so **Auto DFE** is highlighted whenever they are outdated. A closed PAM4 eye is named in red above the eye diagram.
- **Zoom**: Zooming into a plot is kept while settings change. **Reset Zoom** in the corner of the plot returns to the automatic range.
- **Mouse Wheel**: The wheel scrolls the controls and does not change menus. It adjusts a slider only after the slider was clicked.
- **Settings Files**: **File > Save Settings** (Ctrl+S) and **Open Settings** (Ctrl+O) store both tabs in one JSON file, including the random patterns and a loaded impulse response. The file gives the same results on another computer. Closing the program with unsaved changes offers to save them, and a failed save keeps the old file.
- **Visualization Metrics**: Approximate visual estimations for NRZ eye opening/height (the same eye height in the Channel, CTLE, and DFE views, measured from every bit after the first 20), and PAM4 Upper/Middle/Lower eye openings.

### Custom Impulse CSV

Choose **Custom Impulse (CSV)** under Channel Model, then **Load CSV...**. A header row is optional.

| Layout | Meaning |
|---|---|
| One column | Sample weights spaced 1/32 UI apart |
| Two columns | Time in UI (even steps, 0.125 UI or less), then the sample weight |

```csv
time_ui,weight
0.00000,0.50
0.03125,0.30
0.06250,0.20
```

- The weights are not normalized. Their sum is the DC gain, so 1 means no loss.
- The largest sample becomes time zero, which removes the propagation delay.
- The response can last up to 256 UI.

---

## Quick Start

### Installation

Install runtime dependencies:

```powershell
pip install -r requirements.txt
```

Run the application:

```powershell
python main.py
```

`python main.py --old` starts the program with the arrangement of the NRZ tab from before the signal chain with four stages. The calculations and the settings files are the same.

---

## Development & Automated Tests

To install development and testing dependencies:

```powershell
pip install -r requirements-dev.txt
```

Run automated baseline test suite:

```powershell
python -m pytest -n auto
```

See [Baseline Smoke Test](docs/BASELINE_SMOKE_TEST.md) for the manual GUI smoke test checklist and verification results.

---

The manual in Traditional Chinese (使用說明) is the web page [docs/MANUAL_zh-TW.html](docs/MANUAL_zh-TW.html). GitHub shows only its source, so open it from a downloaded copy of the project. It explains how to set the channel and the equalization, how to read the results, and what to do about common problems.

---

## Recommended Teaching Flow

The [teaching guide in Traditional Chinese (教學指南)](docs/USER_GUIDE_zh-TW.md) goes through these steps with pictures, the expected numbers, and the reasons behind them. It uses one line with 20 dB of loss from the first step to the last.

1. **No EQ Baseline**: The program starts with Preset 4 and a Lossy Line with 20 dB at 16 GT/s. The eye is closed.
2. **De-emphasis & Preshoot**: Compare the presets, and see how the best one opens the eye by sending repeated bits smaller.
3. **CTLE**: Press the Auto button of the CTLE, and watch the Statistical Eye.
4. **DFE**: Press the Auto button of the DFE to cancel post-cursor ISI, then choose the CTLE again.
5. **Error Rate**: Add noise and jitter, and read the bathtub curve. No errors in a short simulation do not prove a low error rate.
6. **Best Combination**: Search all presets and CTLE settings. With a good receiver, a different preset is the best.
7. **Limits of the Line**: Sweep the line loss to see where the eye closes.
8. **Data Rates**: Compare the same line at 8, 16, 32 and 64 GT/s, with the same noise density and jitter in time.
9. **PAM4**: Click the 64 GT/s row to see its three eyes, then compare 3 and 16 DFE taps.

---

## Educational Scope & Limitations

- **Not a Compliance Tool**: This software does NOT perform PCI-SIG compliance certification, SigTest, or Seasim evaluation.
- **NRZ C-1 Ends at -0.2494**: This gives 6 dB of preshoot, the most that the simulator applies. PAM4 has no such limit, and its C-1 reaches -0.300.
- **Preset 10 Is Clipped**: Its -9.5 dB de-emphasis target exceeds the simulator's 0.3 tap limit, so the waveform uses about -7.96 dB. The TX EQ stage shows both values.
- **Simplified Channel**: The default channel of NRZ is a uniform line that is only described by its loss, and that of PAM4 is a simple first-order low-pass filter. Neither is an empirical loss curve. A loaded `.s2p` or `.s4p` file adds only its transmission (S21 or SDD21): source and load are assumed to be matched. A package is only modeled as one of the Cascaded Parts. Crosstalk is a separate simplified model, and is not read from the file.
- **Teaching CTLE & DFE Models**: The default CTLE of PAM4 is a simplified high-frequency boost model. The PCIe reference CTLE, which NRZ uses first, has poles and zeros from public vendor documents, not from the PCI-SIG specification itself, and does not make the results compliance results. DFE is a manual symbol-rate model (not adaptive LMS).
- **Approximate Visualization Metrics**: Eye height, eye margin, and PAM4 eye openings are visual approximations for learning. Eye heights compare samples grouped by the sent symbols and leave out the worst 5% of each group, so 0 or less means a closed eye, and an open eye can still have a few errors. They do NOT represent compliance-grade Eye Width, Bathtub curves, BER/SER models, or formal PCIe reference receiver metrics.
