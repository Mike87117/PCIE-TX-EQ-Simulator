# Statistical eye

This note describes `pcie_eq/statistical_eye.py`: what it calculates, how it was checked, and what it leaves out.
It is a teaching model and not a compliance tool. Sources were read on 2026-12-24.

The eye diagrams of the main window show 512 symbols, so they say nothing about errors that happen once in a million
or in a trillion symbols. The statistical eye calculates how likely each voltage is at each time and needs no long
simulation. This is the usual approach: distributions of the intersymbol interference for each sampling phase, taken
from the response of the channel and combined with noise and jitter by convolution [1].

## Definitions

- **Error rate** of a threshold and a time: how often a slicer decides wrongly between the levels above and below the
  threshold. For PAM4, each of the three eyes has its own rate per symbol, counted over all four levels.
- **Height**: the unbroken range of thresholds at the sampling point whose error rate is at most the target.
- **Width**: the unbroken range of times around the sampling point that reach the target. The threshold is fixed at
  the middle of those with the lowest error rate at the sampling point.
- **Bathtub curve**: the error rate against the time, at the same threshold.
- An eye that misses the target at the sampling point is closed, even if it is open at another time. The window then
  names the nearest time.

The table of **View > Compare Presets** uses the same height and width for every preset, each with its own sampling
phase, and with its own DFE taps if the DFE is in use. For PAM4 it shows the smallest height and the smallest width of the
three eyes. The best preset is the one with the largest height. It can differ from the preset with the largest eye in
the short simulation, because rare noise and jitter count here.

**View > Find Best Equalization** uses the same values to search for the best preset and CTLE setting together:

- It tries all 11 NRZ or 10 PAM4 presets with every Adc of the PCIe reference CTLE, or with boosts of 0 to 1 in steps
  of 0.1 for the simplified CTLE. Each combination has its own sampling phase and DFE taps from the Auto functions.
- The height needs only the sampling point, so it is calculated for every combination and none is left out by an
  estimate. It differed by at most 0.0002 from the whole eye in the cases that were tried. The ten best are then
  calculated completely.
- The largest height wins. The width does not count, and neighboring settings are often nearly equal.
- It is not the best possible receiver: the sampling phase and the DFE taps are those of the Auto functions, which do
  not use the statistical eye. TX taps between the presets are not tried.

**View > Parameter Sweep** calculates the same height and width for up to 21 values of one setting:

- For PAM4, each value is the smallest of the three eyes.
- By default, every value gets its own Auto sampling phase, and its own Auto DFE taps after the DFE. Without this,
  the receiver settings of the main window are used for all values. They fit one value best and make the others look worse.
- The curve can have small steps, because the sampling phase has steps of 1/32 UI.
- The sweep of the CTLE is measured after the CTLE at the earliest.
- With **Auto CTLE**, every value also gets the CTLE setting with the largest height at the target error rate, from the
  same settings that **Find Best Equalization** tries. The **Auto** button of the reference CTLE chooses in the same way,
  at 1e-12 for NRZ and 1e-6 for PAM4.
- The line loss is available with the Lossy Line channel. The preset stays the same at every loss, and so does the CTLE
  without Auto CTLE. The curve then shows how much loss the present settings can stand, not the most that is possible.
- The noise reaches to 0.1 and not to the 0.2 of the main window, because the eye is almost always closed before that.

**View > TX Tap Map** calculates the height for C-1 and C+1 in steps of 0.02, up to the limits of the sliders:

- Every cell gets its own Auto sampling phase, and its own Auto DFE taps after the DFE.
- The presets are calculated separately with their exact taps, because most of them lie between the cells.
- The PAM4 map uses the current C-2, and shows only the presets with this C-2.
- The NRZ map has no cells where the sizes of C-1 and C+1 add up to 0.49 or more, which the sliders do not allow.
- The colors can have small steps, because the sampling phase has steps of 1/32 UI. Where the best phase moves on to
  the next step, the height can even rise a little although the taps get worse.
- After the DFE, the Auto sampling phase is the one with the largest eye after the DFE. See
  [NRZ_SAMPLING_PHASE.md](NRZ_SAMPLING_PHASE.md).

Results can be shown in mV and ps, and compared with the smallest eye that is allowed. See [EYE_LIMITS.md](EYE_LIMITS.md).

The sampling point is the phase of the NRZ tab, or the common t_center of the PAM4 tab.

## Targets

| Signal | Default | Source |
|---|---|---|
| NRZ | 1e-12 | PCIe 5.0 uses this rate [2] |
| PAM4 | 1e-6 | PCIe 6.0 uses this rate, together with error correction and CRC [2]. [3] calls it the first bit error ratio |

The target of 1e-6 is also the default at 128 GT/s, for which no source was checked. The PCI-SIG limits for the height
and width of the eye are not public, so the window shows values and gives no verdict of pass or fail.

## Method

For one time, the voltage is a sum of these parts, and their distributions are combined with Fourier transforms:

| Part | Treatment |
|---|---|
| Symbols | Endless random data. Each symbol adds its level times the response of the channel and the CTLE |
| NRZ transmitter | The level depends on both neighbors, so it is not a linear filter. All neighbors are followed as states |
| PAM4 transmitter | Linear, so its taps are moved into the response and the symbols become independent |
| Jitter | Every edge moves on its own, with a Gaussian distribution and two sides of deterministic jitter. The full curved response is used, not its slope |
| Duty cycle distortion | The average of two eyes, one with a late and one with an early edge at the start of the sampled symbol. See [the jitter notes](JITTER.md) |
| Noise | Gaussian, with the gain of the CTLE for white noise |
| Crosstalk | Endless random data of one neighboring lane, at the worst time between the lanes. See [the crosstalk notes](CROSSTALK.md) |
| DFE | Tap times the earlier symbol, which counts as decided correctly |

With all symbols inverted, every voltage is inverted too. Only half of the states are therefore calculated.

Approximations:

- The voltage has 4096 steps for NRZ and 2048 for PAM4. The time has 1/32 UI, and less only in
  the Jitter Breakdown. A width can therefore be up to 1/16 UI too small.
- The eye is calculated up to 1 UI to each side of the sampling point. No eye is wider than 1 UI, so both of its ends are
  always seen.
- For PAM4 with noise of about 0.004 or more, the voltages of the symbols are not rounded to these steps. The movements by
  jitter always are.
- PAM4 edges with less than 3% of the largest effect of jitter are taken as independent of the symbols next to them.
  Earlier versions did this below 30%. With jitter and TX taps, their error rates were too high, in one
  case by 4000 times, and their heights up to 0.08 too small.
- Symbols that add less than half a voltage step are combined into a small Gaussian part.
- Edges whose jitter moves the voltage by less than half a voltage step are left out. Rounded to the steps, they would
  add nothing.
- Rates below 1e-14 are not calculated and are shown as "below 1e-14".

## Differences from the simulation

- The selected test pattern has no influence.
- The simulation limits jitter to 3 times its RMS value. Here it is not limited, because rare large values decide the
  result at low error rates.
- The simulation feeds back its own decisions, including wrong ones. Here the DFE makes no such mistakes, so the
  result is too good when errors are frequent.
- Every time of the eye has the crosstalk of the worst time between the lanes. In the simulation, only the sampling
  point has it, and the crosstalk is weaker at the other times.
- The heights of the main window come from few symbols and other definitions, so they are larger or smaller than here.

Also not included: sinusoidal jitter, and errors of the receiver clock.

## Checks

| Check | Result |
|---|---|
| Noise only, against the Gaussian formula | Within 5% of the rate, down to 1e-11 |
| Near-end crosstalk without a channel, against the formula for its three possible voltages | Within 5% of the rate |
| Jitter only without a channel, against the formula for two edges | Within 10% of the rate |
| No noise, against the worst of all patterns of 13 bits | Height within 0.004 |
| Samples of the program | Every one is a possible voltage at that time |
| Separate simulation of 300,000 symbols, NRZ and PAM4, with noise, jitter, CTLE and DFE | The voltages at error rates of 1e-1 to 1e-4 differ by 0.012 or less |
| Separate simulation of 100,000 symbols with crosstalk, NRZ and PAM4, at the sampling point | The voltages at error rates of 1e-1 to 1e-3 differ by less than 0.015 |
| Separate simulation of up to 20 million NRZ bits, random settings, rates of 1e-6 to 5e-2 | With noise of 0.01 or more, the rates agree within 17%, and on average within 2% |
| NRZ with 16 times finer voltage steps and exact edge sizes, 2042 random settings | The height at 1e-4, 1e-9 and 1e-12 changes by up to 0.007, and on average by less than 0.001. The lowest rate changes by up to 24% |
| PAM4 with 16 times finer voltage steps and all edges linked | The height changes by less than 0.004. The rate changes by up to about 25%, at 5e-11, and by about 1% without jitter |
| [Separate simulation](ERROR_BURSTS.md) of up to 30 million PAM4 symbols, 35 random settings with jitter, rates of 4e-6 to 3e-3 | On average 1% lower. All but 2 within 14% of the rate. These 2 have noise below 0.004, and differ by up to 31% |
| Voltage steps 4 times finer, more edges linked | The height changes by less than 0.01 and the width by less than 0.015 UI. The width is least exact for an eye that is almost closed |

With almost no noise, the rate can change many times over within one voltage step. In the comparison with NRZ bits, the
rate at a fixed threshold was then up to 40 times too low or 2 times too high. This is a shift of the voltage by 0.002 or
less, and disappears with finer steps, so the height is still right.

Rates below about 1e-6 are checked only by the formulas, the worst patterns and the finer steps. The simulations are too
short for them.

## Sources

1. A paper on statistical link analysis, hosted by Synopsys: <https://origin-www.synopsys.com/content/dam/synopsys/optical/e-newsletter-pdfs/Oh_TAP08.pdf>. The file could not be opened, so only the summary of a search result was read.
2. Teledyne LeCroy, "Get ready for PCI Express 6.0 Base": <https://blog.teledynelecroy.com/2022/06/get-ready-for-pci-express-60-base.html>
3. Granite River Labs, "PCIe receiver compliance testing guide": <https://www.graniteriverlabs.com/en-us/technical-blog/pcie-receiver-compliance-testing-guide>
