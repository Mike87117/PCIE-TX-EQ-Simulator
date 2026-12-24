# Crosstalk

This note describes `pcie_eq/crosstalk.py`: the model, where its parts come from, and what it leaves out. It is a
teaching model. The PCI-SIG specification is available to members only and was not used. Sources were read on 2026-12-24.

## Model

One neighboring lane sends its own random symbols at the same rate, NRZ or PAM4 as in the shown tab. Its levels reach
from -1 to 1 like those of this lane.

`neighbor's voltage -> pulse for each transition -> channel (far-end only) -> added at the receiver input -> CTLE -> DFE`

| Part | Model | Source |
|---|---|---|
| Coupling | Only changes of the voltage couple. A transition adds a pulse of 0.25 UI with a height of strength times the transition | Crosstalk follows the change of the voltage [1]. The shape and the length are choices of this program |
| Far-end (FEXT) | Passes through the same channel as the signal, which weakens it | [1] |
| Near-end (NEXT) | Enters directly at the receiver input, and is not weakened | [1] |
| CTLE | Acts on the crosstalk like on the signal, so it amplifies it | [2] applies it to every crosstalk path |
| DFE | Does not change the crosstalk | [2] applies the receiver equalizer after the CTLE only to the signal |
| Time between the lanes | The one with the strongest crosstalk (RMS) at the sampling point, after the CTLE | [2] calculates 32 sampling phases, and uses the one with the largest variance |

- The strength reaches from 0 to 0.1. With 0.05, a full transition of the neighbor from -1 to 1 adds a pulse of 0.1.
- The time between the lanes follows the sampling point. Crosstalk is therefore equally strong at every sampling phase,
  like noise. The Auto functions for the phase and the DFE taps, and the PAM4 thresholds, leave both out. Auto CTLE
  includes them.
- The neighbor's data depends only on a fixed seed. Equal settings give equal results.

## Statistical eye

Each symbol of the neighbor adds its level times the coupled pulse at the sampling time, independently of all other
parts. These distributions are combined with the others as [2] does. Crosstalk is not treated as Gaussian noise: it
has a largest possible value, and Gaussian noise with the same RMS closes the eye far more at low error rates.

Every time of the statistical eye uses the worst time between the lanes for itself. The simulated eye uses the one of
the sampling point, so there the crosstalk is weaker at other times.

Height after the simplified CTLE, for a low-pass alpha of 0.04 (NRZ) and 0.08 (PAM4), noise of 0.01 and 0.005, and
error rates of 1e-12 and 1e-6. The transmitter has the default 1.5 dB and -3.5 dB of the config for NRZ, and no
equalization for PAM4:

| | No crosstalk | Far-end 0.05 | Near-end 0.05 |
|---|---|---|---|
| NRZ, boost 0.3 | 1.073 | 1.016 | 0.823 |
| NRZ, boost 0.6 | 1.114 | 1.044 | 0.805 |
| PAM4, boost 0.3 | 0.563 | 0.456 | 0.317 |
| PAM4, boost 0.6 | 0.582 | 0.457 | 0.279 |

With near-end crosstalk, the stronger boost is no longer better.

## Realistic strengths

No public PCIe limit was found that can be converted into a strength with confidence. As an order of magnitude, a
proposal for 40 and 100 Gb/s Ethernet cables [3] limits the integrated crosstalk noise to 4.7 to 10 mV RMS for a signal
with a peak of 600 mV, which is 0.8 to 1.7%. Near-end crosstalk of this model has an RMS value of 0.7 times the
strength for NRZ, so this is a strength of about 0.01 to 0.025. The bandwidths differ, so the comparison is rough. Larger
strengths are for making the effect visible.

## What is left out

- The neighbor has no TX equalization and no jitter. [2] applies the TX equalizer to far-end crosstalk.
- There is one neighbor. Real links have several, which add up.
- The strength is one number for all frequencies. Real coupling depends on the length, the materials and the connectors.
- The neighbor runs at exactly the same rate, so the time between the lanes does not drift.
- Crosstalk from a multiport S-parameter file is not read.

## Sources

1. S. Palermo, ECEN689 lecture 21: Crosstalk, Texas A&M University, 2010:
   <https://people.engr.tamu.edu/spalermo/ecen689/lecture21_ee689_crosstalk.pdf>
2. R. Mellitz et al., Time-domain channel specification: proposal for backplane channel characteristic sections,
   IEEE 802.3bj, July 2012: <https://www.ieee802.org/3/bj/public/jul12/mellitz_01_0712.pdf>
3. A. Healey, Integrated crosstalk noise, IEEE P802.3ba, July 2009:
   <https://www.ieee802.org/3/ba/public/jul09/healey_06_0709.pdf>
