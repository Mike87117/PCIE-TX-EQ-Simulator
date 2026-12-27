# S-parameter Channels (.s2p, .s4p)

`pcie_eq/touchstone.py` reads a two-port or four-port Touchstone file and turns its transmission into an impulse response. The simulation then uses it like a CSV impulse response.

## File rules

Checked against the IBIS Open Forum specifications [1.1](https://www.ibis.org/connector/touchstone_spec11.pdf) and [2.1](https://www.ibis.org/touchstone_ver2.1/touchstone_ver2_1.pdf).

| Item | Rule |
|---|---|
| Option line | `# <unit> <parameter> <format> R <ohms>` in any order and any case. Missing entries mean GHz, S, MA, and 50 ohms. Later option lines are ignored. |
| Two-port order | S11, S21, S12, S22 in version 1 files. Version 2 files state the order in `[Two-Port Data Order]`. |
| Four-port order | A 4 x 4 matrix in rows: S11, S12, S13, S14, then S21 and so on |
| Formats | RI (real, imaginary), MA (magnitude, degrees), DB (20 log10 of the magnitude, degrees) |
| Frequencies | Must increase |
| Noise parameters | Ignored |

Not supported: Y, Z, G and H parameters, files with other port counts, mixed-mode files, the Lower and Upper matrix formats, and ports with different reference resistances.

Some tools write version 1 files in the order S11, S12, S21, S22. The file does not show this, but for a passive channel S12 equals S21, so the result is the same.

## Reflections

S11 and S22, or SDD11 and SDD22, are kept together with the reference resistance for **View > Impedance Profile (TDR)**. See [the method and its limits](TDR.md). They are refused above 1.05, like S21.

## Four-port files

A four-port file is used as a differential pair. The simulation uses SDD21, the differential signal at the output for a differential signal at the input. Each choice of port pairs names the positive line first:

| Port pairs | SDD21 |
|---|---|
| 1→2, 3→4 | (S21 - S23 - S41 + S43) / 2 |
| 1→3, 2→4 | (S31 - S32 - S41 + S42) / 2 |
| 1→4, 2→3 | (S41 - S42 - S31 + S32) / 2 |

Files do not state which numbering they use, and a wrong choice gives wrong results. The program compares |S| below 1 GHz, where little signal crosses to the other line, and selects the pairs that pass the most signal. The window shows the choice, and it can be changed there.

The third choice is the second one with the output ports swapped, so the signal has the opposite sign.

Conversion between differential and common mode is not simulated. Its effect on SDD21, such as the added loss from lines of unequal length, is included.

## Data rate and symbol rate

NRZ sends one bit with each symbol, so 32 GT/s is 32 GBaud. PAM4 sends two bits, so 64 GT/s is also 32 GBaud. The Nyquist frequency is half of the symbol rate: 16 GHz in both cases.

The data rate is chosen next to the channel model. It also selects the [PCIe reference CTLE](REFERENCE_CTLE.md). If a loaded file cannot be used at a new data rate, the rate goes back. If the channel model does not use the file at that moment, the file is unloaded instead.

## Conversion

1. The average delay is removed, so that S21 changes slowly with frequency.
2. If the file has no 0 Hz point, the loss is continued to 0 Hz as a straight line over the square root of frequency. This suits conductor loss. The gain is never set above 1.
3. S21 is interpolated onto even frequency steps from 0 Hz. Points that are already even are not changed.
4. S21 fades out between half of the highest frequency, or the Nyquist frequency if that is higher, and the highest frequency. A sudden end would make the response ring. The loss up to the Nyquist frequency is not changed.
5. An inverse Fourier transform gives 32 samples per symbol. The largest sample becomes time zero, which removes the propagation delay.
6. Both ends of the response are cut where they hold less than 0.1% of its total size.

## Refused files

| Check | Reason |
|---|---|
| S21 or SDD21 above 1.05 | A passive channel cannot amplify. Usually the format in the option line is wrong. |
| More power out than in (four-port files) | The same reason. SDD21 alone does not show it, because wrong values can cancel each other. |
| Start above 0.05 times the symbol rate | The behavior at low frequencies would be a guess. |
| End below 0.75 times the symbol rate | Too little of the signal is covered. |
| Frequency step too large | The response would overlap itself. An echo that is later than one full period (1 / step) cannot be detected. |
| Signal only at single frequencies, or only above those that the data rate uses | The response cannot be calculated. |
| Response longer than 256 UI with more than 15% lost | The simulation keeps 8192 samples. |

## Accuracy

These checks run as tests in `tests/test_touchstone.py`:

- A pure delay gives a lossless channel within 0.02 dB up to the Nyquist frequency.
- Lossy lines of 5 to 30 dB follow the file within 0.12 dB, with regular, offset and logarithmic frequency points.
- SDD21 of random four-port matrices matches the mixed-mode matrix product.
- A strongly coupled pair gives the loss of its odd mode, and the port pairs are found for all three numberings.
- The waveform matches an independent calculation in the frequency domain within 0.001 of the full level.

A file that ends early makes the eye smaller, because fast edges are missing. This is the channel eye height at 32 GBaud for lines with 3 to 10 dB of loss at 16 GHz:

| End of the file | Eye compared with a 110 GHz file |
|---|---|
| 24 GHz (0.75 times the symbol rate) | 14% to 19% smaller |
| 32 GHz (1 time) | 5% to 9% smaller |
| 40 GHz (1.25 times) | 1% to 5% smaller |

Below 1.25 times the symbol rate, the window shows "limited data" next to the file name.

## Limits

- Source and load are matched to the file's reference resistance. The simulation does not use S11 and S22, which only the [impedance profile](TDR.md) shows, so reflections between the channel and a mismatched transmitter or receiver are missing.
- One channel only: no crosstalk from the file. To add packages or other parts to a file, use [cascaded parts](CASCADED_PARTS.md), which also use its reflections.
- Files are not corrected for causality or passivity.
