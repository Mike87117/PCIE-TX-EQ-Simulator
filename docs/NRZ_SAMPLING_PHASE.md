# Automatic sampling phase

## NRZ

The **Auto** button of the sampling phase, the preset comparison, the search, the parameter sweep, the tap map and the
**Auto** button of the reference CTLE all choose the phase in the same way. It depends on the stage that is measured.

| View | Largest eye height | Jitter |
|---|---|---|
| Channel, CTLE | After the CTLE, for the current waveform | The eye has to stay open while the edges move by 7 times the RMS jitter |
| DFE | After a DFE that is tuned for each phase, for fixed random bits | The same |

In the DFE view, **Auto** also sets the DFE taps, because they belong to the phase. **Auto DFE** only sets the taps for
the phase in use.

## Why the DFE needs another phase

A slow channel leaves a part of each bit in the next ones. Before the DFE, a phase with less of this is better. The DFE
removes it for the first three following bits, so afterwards a phase with more signal is better, even if more of the
earlier bits is left there.

Real receivers have the same effect. According to source 1, a clock recovery that works on the output of the DFE moves
to one side of the eye, and this costs tolerance to jitter. This is why the jitter has to be part of the choice.

## Method for the DFE view

1. Simulate 512 fixed random bits without noise, crosstalk and jitter. Noise and crosstalk are equally strong at every phase.
2. For every phase, estimate the DFE taps by least squares, and measure the eye height as in the rest of the program.
3. With jitter, measure it also half as far and as far as the jitter reaches, to both sides, and keep the smallest
   height. Gaussian jitter is beyond 7 times its RMS value with a probability of 1e-12, the usual target for NRZ.
4. Tune the taps of the 12 best phases exactly, measure them again, and use the best one.

## Jitter

Gaussian jitter is beyond 7 times its RMS value with a probability of 1e-12, and beyond 5 times with 6e-7. These are
about the usual error rates of NRZ and PAM4, so these are the distances used.

A simulation of 512 symbols has hardly any of these edges. The program therefore simulates the waveform without jitter.
An edge that comes late has the same effect as a sample taken early, so for each phase it looks at all phases within
this distance, and uses the smallest eye with fixed thresholds and the most wrong symbols among them. The real edges
move separately and not all together, so this is an estimate.

## PAM4

PAM4 has one phase for all three eyes and all views. It has the largest smallest eye after the CTLE, and the jitter
counts with 5 times its RMS value. It does not take the DFE into account.

## Checks

### DFE view of NRZ

Random settings: 11 presets, five values of the low-pass alpha, with and without a reflection, noise up to 0.02, jitter
up to 0.04 UI and three values of the CTLE boost. The table shows the average statistical eye height after the DFE,
compared with the best phase of a search in steps of 2/32 UI.

| Settings | Error rate | Phase chosen after the CTLE, with the earlier rule for jitter | Phase chosen after the DFE |
|---|---|---|---|
| 68 without jitter | 1e-12 | 95% | 99% |
| 339 with jitter | 1e-12 | 69% | 96% |
| 339 with jitter | 1e-6 | 83% | 98% |

- At 1e-6, the new phase is more than 2% worse in 20 of the 339 settings, because it keeps more distance than this rate needs.
- The choice is least exact for eyes that strong jitter has almost closed.
- Without jitter, the phase can be right before the edge of the bit. Any jitter then closes the eye, so press **Auto**
  again after adding jitter. The button is highlighted then.

### Jitter after the CTLE

Random settings with jitter of 0.005 to 0.04 UI, noise up to 0.01, four values of the low-pass alpha and three of the
CTLE boost. The table shows the average statistical eye height after the CTLE, compared with the best phase of a
search in steps of 2/32 UI. The earlier rule was the middle of the range in which the height of the short simulation
is within 2% of the largest one.

| Settings | Error rate | Earlier rule | Now | More than 2% worse than before |
|---|---|---|---|---|
| 337 of NRZ | 1e-12 | 72% | 94% | 13 |
| 337 of NRZ | 1e-6 | 88% | 98% | 37 |
| 165 of PAM4 | 1e-6 | 74% | 97% | 33 |
| 165 of PAM4 | 1e-9 | 58% | 97% | 17 |

- The settings that got worse mostly lose some percent, or have an eye that is almost closed.
- The eye of the short simulation can be a little smaller than with the earlier rule, because it hardly shows the rare
  edges that this phase allows for.

## Source

1. US patent 9438409, "Centering baud-rate CDR sampling phase in a receiver":
   <https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/9438409>. Only the summary of a search result was read.
