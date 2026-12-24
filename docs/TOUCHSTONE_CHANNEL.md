# S-parameter Channels (.s2p)

`pcie_eq/touchstone.py` reads S21 from a two-port Touchstone file and turns it into an impulse response. The simulation then uses it like a CSV impulse response.

## File rules

Checked against the IBIS Open Forum specifications [1.1](https://www.ibis.org/connector/touchstone_spec11.pdf) and [2.1](https://www.ibis.org/touchstone_ver2.1/touchstone_ver2_1.pdf).

| Item | Rule |
|---|---|
| Option line | `# <unit> <parameter> <format> R <ohms>` in any order and any case. Missing entries mean GHz, S, MA, and 50 ohms. Later option lines are ignored. |
| Two-port order | S11, S21, S12, S22 in version 1 files. Version 2 files state the order in `[Two-Port Data Order]`. |
| Formats | RI (real, imaginary), MA (magnitude, degrees), DB (20 log10 of the magnitude, degrees) |
| Frequencies | Must increase |
| Noise parameters | Ignored |

Not supported: Y, Z, G and H parameters, files with other port counts, mixed-mode files, the Lower and Upper matrix formats, and ports with different reference resistances.

Some tools write version 1 files in the order S11, S12, S21, S22. The file does not show this, but for a passive channel S12 equals S21, so the result is the same.

## Data rate and symbol rate

NRZ sends one bit with each symbol, so 32 GT/s is 32 GBaud. PAM4 sends two bits, so 64 GT/s is also 32 GBaud. The Nyquist frequency is half of the symbol rate: 16 GHz in both cases.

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
| S21 above 1.05 | A passive channel cannot amplify. Usually the format in the option line is wrong. |
| Start above 0.05 times the symbol rate | The behavior at low frequencies would be a guess. |
| End below 0.75 times the symbol rate | Too little of the signal is covered. |
| Frequency step too large | The response would overlap itself. An echo that is later than one full period (1 / step) cannot be detected. |
| Response longer than 256 UI with more than 15% lost | The simulation keeps 8192 samples. |

## Accuracy

These checks run as tests in `tests/test_touchstone.py`:

- A pure delay gives a lossless channel within 0.02 dB up to the Nyquist frequency.
- Lossy lines of 5 to 30 dB follow the file within 0.12 dB, with regular, offset and logarithmic frequency points.
- The waveform matches an independent calculation in the frequency domain within 0.001 of the full level.

A file that ends early makes the eye smaller, because fast edges are missing. This is the channel eye height at 32 GBaud for lines with 3 to 10 dB of loss at 16 GHz:

| End of the file | Eye compared with a 110 GHz file |
|---|---|
| 24 GHz (0.75 times the symbol rate) | 14% to 19% smaller |
| 32 GHz (1 time) | 5% to 9% smaller |
| 40 GHz (1.25 times) | 1% to 5% smaller |

Below 1.25 times the symbol rate, the window shows "limited data" next to the file name.

## Limits

- Source and load are matched to the file's reference resistance. S11 and S22 are not used, so reflections between the channel and a mismatched transmitter or receiver are missing.
- One channel only: no crosstalk, no package model, and no differential pairs. Differential channels are usually `.s4p` files.
- Files are not corrected for causality or passivity.
