# Jitter: RJ, DJ and DCD

Each tab has three types of transmitter jitter. **View > Jitter Breakdown** (Ctrl+J) shows how much of the eye width each one takes. This is a teaching model and not a compliance tool. Sources were read on 2026-12-27.

## The three types

Edge n, the one before symbol n, moves from its ideal time by the sum of:

| Control | Type | Movement |
|---|---|---|
| **Jitter (UI RMS)**, 0 to 0.1 | Random jitter (RJ) | Gaussian with this standard deviation |
| **DJ (UI p-p)**, 0 to 0.2 | Deterministic jitter, dual-Dirac | +DJ/2 or -DJ/2, equally likely and independent for each edge |
| **DCD (UI p-p)**, 0 to 0.2 | Duty cycle distortion | +DCD/2 before even symbols and -DCD/2 before odd ones, so symbols are 1 - DCD and 1 + DCD UI long in turn |

- The dual-Dirac model describes jitter by two values: a random one and a peak-to-peak one, DJ(δδ) [1][2]. Real deterministic jitter, for example from a power supply, has other distributions. DJ(δδ) is the value that gives the same total jitter at low error rates, so it is usually not the measured peak-to-peak value.
- DCD here is the jitter of every other symbol [3], which is also called even-odd jitter. Other texts use DCD for a different length of ones and zeros [4]. That is not in this model.
- PCIe tests separate RJ and a dual-Dirac deterministic part of the transmitter too [5]. The limits are in the PCI-SIG specifications, which are not public, so the program has none.

## Entering measured values

- Use the jitter of the transmitter alone. The program simulates the intersymbol interference of the channel, so data-dependent jitter would count twice.
- If the DJ of a report contains the DCD, subtract it and enter the DCD on its own.

## Total jitter

The window shows the usual formula, with the DCD added to the DJ:

    TJ = DJ + DCD + 2 Q RJ

Q is the distance at which a Gaussian tail has the target error rate. 2 Q is 14.069 at 1e-12 [2], 9.507 at 1e-6.

The eye without a channel loses almost this width. It loses slightly less, because only half of the bits have an edge. With a channel:

- Loss makes jitter larger, so the eye can lose more than TJ.
- With noise the eye can lose less, because noise and RJ are rarely large at the same time.
- For the same reasons, the widths lost to each type do not add up to the width lost to all.

## Method

- **Simulation**: every edge of the waveform is moved. RJ is limited to 3 times its RMS value, so an edge moves by at most 0.3 + 0.1 + 0.1 = 0.5 UI and never passes the middle of a symbol.
- **Statistical eye** and **PAM4 Error Bursts**: RJ is not limited. The two sides of the DJ are part of the distribution of each edge. With DCD, the eye is calculated once with a late and once with an early edge at the start of the sampled symbol, and the average counts. See [the statistical eye](STATISTICAL_EYE.md).
- **Auto sampling phase**: the eye has to stay open while the edges move by 7 (NRZ) or 5 (PAM4) times the RJ plus half of the DJ and half of the DCD.
- **Jitter Breakdown**: five statistical eyes, without jitter, with each type alone, and with all. All other settings stay the same, also the sampling phase. The usual time steps of 1/32 UI are too coarse to compare small widths, so they are halved four times where a bathtub curve crosses a target. The statistical eye keeps the usual steps, so its widths can be up to 1/16 UI smaller.
- **Compare Data Rates**: Keep Jitter in Time also keeps the DJ and the DCD in ps. A rate that would need more than 0.2 UI of either is not calculated.

## Checks

These run as tests, in `tests/test_jitter_breakdown.py`, `tests/test_impairments.py`, `tests/test_statistical_eye.py` and `tests/test_error_bursts.py`:

| Check | Result |
|---|---|
| No channel, against the formula for two edges with RJ, DJ and DCD | Within 10% of the rate, down to 1e-12 |
| No channel or noise, width lost to DJ or DCD alone | Within 0.004 UI of the setting |
| Separate simulation of 100,000 symbols, NRZ and PAM4 | The voltages at error rates of 1e-1 to 1e-3 differ by less than 0.015 |
| Separate simulation of 2 million NRZ bits | Within 25% of the rate at 1e-4, 10% at 1e-3 and 5% at 1e-2 |
| Error bursts of 6 million PAM4 symbols | Within 7% of the rate |
| 16 times finer voltage steps | The height changes by less than 0.008 for NRZ and 0.004 for PAM4 |
| DJ and DCD of 0, settings file of the previous version | The same eyes as before |

## Limits

- There is no sinusoidal jitter and no frequency of the jitter. A real receiver follows slow jitter, which is not in this model, so leave slow jitter out.
- The two sides of the DJ are independent from edge to edge. Real periodic jitter moves neighboring edges in a similar way.
- The clock of the receiver has no jitter.
- The neighboring lane of the crosstalk has no jitter.

## Sources

1. Keysight, [Jitter Analysis: The Dual-Dirac Model, RJ/DJ, and Q-scale (5989-3206EN)](https://www.keysight.com/zz/en/assets/7018-01309/white-papers/5989-3206.pdf). Only the abstract was read.
2. Teledyne LeCroy, [Essential Principles of Jitter, Part 3](https://www.slideshare.net/slideshow/essentials-of-jitter-part-3-webinar-slides/38892834): Tj = α Rj + Dj(δδ), with α = 14.069 at 1e-12.
3. MathWorks, [Jitter.DutyCycle](https://www.mathworks.com/help/serdes/ref/jitterdutycycle.html): duty cycle distortion as the jitter of every other symbol. Only an extract was read.
4. Analog Devices, [An Introduction to Jitter in Communications Systems](https://www.analog.com/en/resources/technical-articles/an-introduction-to-jitter-in-communications-systems.html): the difference between the times of a 1 and a 0. Only an extract was read.
5. Teledyne LeCroy, [How PAM4 Signaling is Changing PCIe 6.0 Jitter Measurements](https://teledynelecroy.com/doc/docview.aspx?id=14227): RJ, and the uncorrelated deterministic jitter by the dual-Dirac model.
