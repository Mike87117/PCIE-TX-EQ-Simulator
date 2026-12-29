# Impedance Profile (TDR)

**View > Impedance Profile (TDR)** (Ctrl+P) shows the impedance along an S-parameter channel, or along [cascaded parts](CASCADED_PARTS.md) with their names. `pcie_eq/tdr.py` calculates it from the reflections in the file, as a time domain reflectometer (TDR) would measure it: a fast edge goes in, and each change of the impedance sends a part of it back.

## Method

1. The reflections S11 and S22 are read from the file. For a four-port file they are SDD11 and SDD22 of the port pairs in use, for example SDD11 = (S11 - S13 - S31 + S33) / 2 with the inputs 1 and 3.
2. If the file has no 0 Hz point, the value there is extrapolated from the first points. The real part of a reflection is an even function of frequency, so it is continued as a polynomial of the squared frequency.
3. The reflections are interpolated onto even frequency steps and multiplied by the spectrum of a Gaussian edge with the chosen rise time. A part of a slow edge that would not fit into one period is added after the transformation, with enough room on both sides.
4. An inverse Fourier transform and a running sum give the reflected voltage of a step, ρ(t).
5. The impedance is Z = Zref · (1 + ρ) / (1 - ρ). Zref is the resistance in the option line or in `[Reference]`. It is twice that value for a four-port file, because the two lines of a pair are in series.
6. The edge passes each place on its way there and back, so the position is half of the time. The delay of the whole channel comes from S21. The curve from the output is drawn backwards, so that both curves show the same place at the same position.

The lowest and the highest impedance use, for each half of the channel, the curve from the closer end. The edges at both ends are left out.

## Rise time

The rise time is given from 20% to 80%. The fastest one depends on the highest frequency in the file, at which the spectrum of the edge has fallen to 2%: 0.75 / frequency, so 18.8 ps for 40 GHz and 15 ps for 50 GHz. A faster edge would need data that the file does not have.

A part of the channel that is much shorter than the edge looks smaller than it is. For example, 62 Ω over 9 ps shows as 74.5 Ω in a line of 85 Ω with a rise time of 18.8 ps.

## Accuracy

These checks run as tests in `tests/test_tdr.py`, with channels calculated from chain matrices:

| Channel | Result |
|---|---|
| Uniform 85 Ω line, 100 Ω reference | Within 0.05 Ω |
| 100 Ω, 70 Ω and 110 Ω in a row, no loss | First part from each end within 0.05 Ω, second within 0.5 Ω, third within 1.5 Ω |
| The same with 10 dB/ns of loss at 16 GHz | First part from each end within 1 Ω |
| Regular, offset, coarse and logarithmic frequency points, with and without 0 Hz | The same limits |

## Limits

- Only the usual formula is used, which takes everything that comes back as the first reflection. Parts behind a large change are less accurate, because a part of the signal is already gone and echoes arrive late. There is no peeling algorithm, which would correct this only for lines without loss.
- Loss lets the curve drift, usually upwards, with the distance from its end. This is not a change of the line.
- The frequency step must be small enough: one period (1 / step) has to be at least 2.5 times the channel's delay. The first frequency must be at most 0.075 / delay, for example 75 MHz for 1 ns.
- Conversion between differential and common mode is not shown.
- The window changes nothing in the simulation. The eye uses only S21 or SDD21 of the whole channel, with a source and a load that match the reference resistance.
- Settings files from before version 15 have no reflections. The S-parameter file has to be loaded again.

## Sources

- Rohde & Schwarz, [Time Domain Measurements using Vector Network Analyzer ZVR (1EZ44)](https://cdn.rohde-schwarz.com/pws/dl_downloads/dl_application/application_notes/1ez44/1ez44_0e.pdf): impedance from the reflection, and the step response as the integral of the impulse response.
- Keysight, [Time Domain Analysis Using a Network Analyzer (5989-5723EN)](https://literature.cdn.keysight.com/litweb/pdf/5989-5723EN.pdf): time response from frequency data.
- Polar Instruments, [AP8506](https://polarinstruments.com/support/cits/AP8506.html): the upward slope that resistance adds to a TDR trace.
- Keysight, [TDR Peeling Operator](https://helpfiles.keysight.com/scopes/FlexDCA-UG/Content/Topics/Signal-Processing/Signal-Processing-Operators/tdr_peeling.htm): accuracy falls with the distance, and peeling assumes a line without loss.
