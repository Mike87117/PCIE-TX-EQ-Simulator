# Lossy line

This note describes `pcie_eq/lossy_line.py`: the model, where its parts come from, and what it leaves out. It is a
teaching model of a uniform line, and does not represent a specific board or cable. The PCI-SIG specification is
available to members only and was not used. Sources were read on 2026-12-25.

## Model

The only setting is the loss at the Nyquist frequency, from 3 to 40 dB in steps of 0.5 dB. With `x` as the frequency
divided by the Nyquist frequency and `A` as the loss in nepers (dB / 8.686), the gain of the line is:

```text
gain(x) = exp(-A * (0.5 * (1 + j) * sqrt(x)  +  0.5 * (x - j * (2 / pi) * x * ln(x))))
                          conductor                       dielectric
```

| Part | Model | Source |
|---|---|---|
| Conductor loss | Grows with the square root of the frequency (skin effect) | [1] |
| Dielectric loss | Grows with the frequency (constant loss tangent) | [1] |
| Phase of the dielectric | The logarithm belongs to a constant loss tangent. The wideband Debye model in [1] has the same logarithm between its two corner frequencies | [1], and the check below |
| Share of the two parts | Half of the loss at the Nyquist frequency each | A choice of this program |
| Range of the setting | Contains the PCIe loss budgets: about 22 dB at 8 GT/s, 28 dB at 16 GT/s, 36 dB at 32 GT/s, and 32 dB at 64 GT/s | [2], [3] |

- The setting is relative to the Nyquist frequency, so the data rate does not change this channel. It only changes the
  PCIe reference CTLE. A real line loses more at a higher data rate, see **Keep Line** below.
- The phases are necessary. With the loss alone, a part of the signal would arrive before it was sent.
- The delay of the line is left out. Time zero is the largest sample of the impulse response, as for the other channels.
- The response is calculated by an inverse Fourier transform over 4096 UI, and cut off where 0.1% of its size is left or
  after 256 UI. This removes a part of its slow end, so the gain for a constant level is up to 0.65 dB too low.

## Checks

The tests in `tests/test_lossy_line.py` compare the response with separate calculations:

| Check | Largest difference |
|---|---|
| Loss of the finished response from 0.02 to 1 times the Nyquist frequency | 0.05 dB |
| Step response with only conductor loss, against its known solution `erfc(k / (2 * sqrt(t)))` | 0.004 |
| Phase of the dielectric part, against the integral that links loss and phase (Kramers-Kronig) | 0.002 |
| Pulse, against the same line loaded as S-parameters | 0.0006 |

## Effect on the equalization

The low-pass and reflection channels have almost no inter-symbol interference before the main cursor, so preshoot
hardly helps there. A lossy line spreads the pulse to both sides. This is the pulse of one symbol without TX
equalization, at its largest point:

| Loss | One before | Main | 1 after | 2 after | 3 after |
|---:|---:|---:|---:|---:|---:|
| 5 dB | 0.004 | 0.777 | 0.087 | 0.032 | 0.017 |
| 10 dB | 0.018 | 0.555 | 0.159 | 0.063 | 0.035 |
| 20 dB | 0.054 | 0.287 | 0.174 | 0.095 | 0.059 |
| 30 dB | 0.080 | 0.171 | 0.134 | 0.092 | 0.065 |

The presets therefore matter. This is the best preset of **Find Best Equalization** with the statistical eye height
after the DFE. NRZ: 16 GT/s reference CTLE, 3 DFE taps, noise 0.005, jitter 0.005 UI, error rate 1e-12. PAM4: 64 GT/s
reference CTLE, 16 DFE taps, noise 0.001, jitter 0.005 UI, error rate 1e-6.

| Loss | NRZ | Without TX EQ (Preset 4) | PAM4 | Without TX EQ (Q0) |
|---:|---|---:|---|---:|
| 5 dB | Preset 4: 1.137 V | 1.137 V | Q0: 0.543 V | 0.543 V |
| 10 dB | Preset 5: 0.755 V | 0.751 V | Q0: 0.366 V | 0.366 V |
| 20 dB | Preset 5: 0.289 V | 0.279 V | Q1: 0.156 V | 0.145 V |
| 30 dB | Preset 5: 0.098 V | 0.094 V | Q1: 0.058 V | 0.050 V |

Both best presets with TX equalization have only preshoot. The DFE and the CTLE already remove what comes after the main
cursor, but the DFE cannot remove what comes before it.

**View > Parameter Sweep** has the setting **Line Loss**. It shows the eye from 3 to 40 dB with the present settings, and
between which losses it closes. With **Auto CTLE**, the CTLE adapts to each loss. A reflection stays the same at every
loss.

## The same line at another data rate

**Keep Line** keeps the line when the data rate changes. The loss setting then belongs to the data rate at which Keep Line
was switched on. At `r` times this symbol rate, `x` in the formula above is `r` times as large, so the loss at the new
Nyquist frequency is `loss * (0.5 * sqrt(r) + 0.5 * r)`: 15 dB at 16 GT/s are 25.6 dB at 32 GT/s. The dielectric then has a
larger share. A reflection keeps its time, so its delay in UI is `r` times as large. The simulation has only 256 UI, so a
late reflection can lose its end or be left out at a much higher rate. The text next to Keep Line then says `(cut)` or
`(left out)`, and so do the CH value, the report, and the tooltip of the row in Compare Data Rates.

**View > Compare Data Rates** finds the best preset and the best Adc of the reference CTLE for the line of the current tab
at 8, 16, 32 and 64 GT/s, and shows whether the eye is open. It works with and without Keep Line, and needs about half a
minute. These are the eye heights with the noise, the jitter and the DFE of the table above:

| Loss at 16 GT/s | 8 GT/s | 16 GT/s | 32 GT/s | 64 GT/s (PAM4) |
|---:|---:|---:|---:|---:|
| 10 dB | 0.916 V | 0.755 V | 0.499 V | 0.199 V |
| 15 dB | 0.678 V | 0.483 V | 0.246 V | 0.096 V |
| 20 dB | 0.494 V | 0.289 V | 0.127 V | 0.036 V |

- 64 GT/s PAM4 has the same symbol rate as 32 GT/s NRZ, and therefore the same loss.
- A click on a row uses the line at this rate in the tab of its modulation, together with the preset, the CTLE, the
  sampling phase, the DFE taps, and the noise and jitter of the row. The line is kept as with Keep Line, so the other rows
  stay valid. This is one step for Undo.
- The NRZ and PAM4 tabs have separate channels. Compare Data Rates uses one of them for all rates. A click on a row of the
  other modulation gives both tabs the same line. Then the text next to Keep Line names a data rate of the other tab.
- Compare Data Rates takes the noise, the jitter, the crosstalk and the number of DFE taps from the NRZ tab for NRZ, and
  from the PAM4 tab for 64 GT/s. The window lists them.
- The noise stays the same in volts and the jitter in UI, unless **Keep Noise Density** and **Keep Jitter in Time** are on,
  see below. Without them, the higher rates look better than they are.
- The crosstalk stays the same at every rate. Between real lines it grows with the frequency.
- After 256 UI the response is cut off. Above about 70 dB this removes more than a tenth of the gain for a constant level,
  but the eye is closed long before.

### Noise density

The noise of this program is white: it is spread evenly up to half of the sample rate, which is 32 samples per UI. A
receiver for twice the symbol rate therefore has twice the bandwidth, and at the same density `sqrt(2)` times the noise.
With **Keep Noise Density** in Compare Data Rates, the setting of a tab belongs to the data rate that is selected in this
tab, and the noise at another rate is `noise * sqrt(symbol rate / symbol rate of the tab)`. A test checks that the
simulated noise then has the same density in each part of the spectrum. The window also shows the density for the TX
swing of **View > Units and Eye Limits**: with 800 mV, noise of 0.005 at 16 GT/s is 4.0 nV/sqrt(Hz).

These are the NRZ eye heights with a jitter of 0.005 UI at every rate, for the line with 15 dB at 16 GT/s:

| Noise at 16 GT/s | 8 GT/s, same noise | 8 GT/s, same density | 16 GT/s | 32 GT/s, same noise | 32 GT/s, same density |
|---:|---:|---:|---:|---:|---:|
| 0.005 | 0.678 V | 0.681 V | 0.483 V | 0.246 V | 0.244 V |
| 0.010 | 0.672 V | 0.676 V | 0.476 V | 0.239 V | 0.229 V |
| 0.020 | 0.649 V | 0.664 V | 0.454 V | 0.215 V | 0.192 V |
| 0.040 | 0.590 V | 0.625 V | 0.393 V | 0.159 V | 0.105 V |

Little noise hardly matters here. The loss of the line and the jitter in time change the eye much more. A real receiver
can have another noise density at every rate, because it is another design.

### Jitter in time

The random jitter of a clock is a time, not a part of a UI. The same 0.625 ps are 0.01 UI at 16 GT/s and 0.02 UI at
32 GT/s. With **Keep Jitter in Time** in Compare Data Rates, the setting of a tab belongs to the data rate that is selected
in this tab, and the jitter at another rate is `jitter * symbol rate / symbol rate of the tab`. These are the NRZ eye
heights with the noise and the DFE of the table above, for the line with 15 dB at 16 GT/s:

| Jitter at 16 GT/s | 8 GT/s, same UI | 8 GT/s, same time | 16 GT/s | 32 GT/s, same UI | 32 GT/s, same time |
|---:|---:|---:|---:|---:|---:|
| 0.005 UI = 0.3125 ps | 0.678 V | 0.686 V | 0.483 V | 0.246 V | 0.233 V |
| 0.010 UI = 0.625 ps | 0.673 V | 0.678 V | 0.451 V | 0.233 V | 0.179 V |
| 0.020 UI = 1.250 ps | 0.634 V | 0.673 V | 0.387 V | 0.179 V | 0.064 V |

- 64 GT/s uses the jitter of the PAM4 tab. For the same clock in both tabs, set the jitter so that the window lists the
  same time for both. 64 GT/s PAM4 has the same symbol rate as 32 GT/s NRZ.
- The simulation is limited to 0.1 UI of jitter (RMS). There the eye is closed at the error rates of the window even
  without a line, noise and crosstalk. A row with more jitter is therefore shown as closed without a search.
- [DJ and DCD](JITTER.md) keep their time in the same way. Each is limited to 0.2 UI. The eye can still be open there, so a
  row with more is shown as not calculated.
- A real clock also has slow jitter that a receiver follows. This is not in this model.

## Line with a reflection

The channel **Lossy Line + Reflection** adds one weaker and later copy of the received signal:
`h[k] + strength * h[k - delay]`, with the response `h` of the line. This is the same simple echo as in the low-pass
channel with a reflection. The echo has the loss of the line, but no extra loss for its longer way.

The setting is the loss of the line alone. The echo makes the gain rise and fall with the frequency, so **View Channel**
shows another loss at the Nyquist frequency. The echo is added without weakening the direct signal, so the gain for a
constant level can be above 1, which a real passive channel cannot have.

The DFE can cancel an echo only as far as its taps reach. This is the smallest PAM4 eye height after the DFE, with Q1,
Auto CTLE and Auto DFE at 64 GT/s, noise 0.001, jitter 0.005 UI and an error rate of 1e-6:

| Reflection | 10 dB, 3 taps | 10 dB, 16 taps | 20 dB, 3 taps | 20 dB, 16 taps |
|---|---:|---:|---:|---:|
| None | 0.302 | 0.316 | 0.134 | 0.156 |
| 0.1 after 2 UI | 0.299 | 0.310 | 0.132 | 0.155 |
| 0.1 after 5 UI | 0.180 | 0.311 | 0.080 | 0.154 |
| 0.2 after 2 UI | 0.295 | 0.307 | 0.130 | 0.153 |
| 0.2 after 5 UI | 0.051 | 0.307 | 0.022 | 0.154 |
| 0.2 after 14 UI | 0.051 | 0.294 | 0.022 | 0.149 |

## What is left out

- The many reflections of real connectors, vias and packages. There is at most one, and it is the same at every frequency. [Cascaded parts](CASCADED_PARTS.md) include them.
- The conductor loss at very low frequencies, where the current fills the whole conductor.
- Surface roughness, which adds loss at high frequencies.
- The corner frequencies of a real dielectric. The logarithm above has none.

Use **S-parameters** for a measured or simulated channel.

## Sources

1. scikit-rf, transmission line with skin effect and wideband Debye dielectric (Djordjevic-Svensson), source code:
   <https://raw.githubusercontent.com/scikit-rf/scikit-rf/master/skrf/media/definedAEpTandZ0.py>
2. Astera Labs, PCI Express 5.0 Architecture Channel Insertion Loss Budget:
   <https://www.asteralabs.com/insights/pci-express-5-0-architecture-channel-insertion-loss-budget/>
3. Signal Integrity Journal, How to Choose an Interconnect for PCIe 6.0 High-Speed Systems:
   <https://www.signalintegrityjournal.com/articles/2964-how-to-choose-an-interconnect-for-pcie-60-high-speed-systems>
