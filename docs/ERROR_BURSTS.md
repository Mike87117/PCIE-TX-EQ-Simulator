# PAM4 Error Bursts

**View > PAM4 Error Bursts** simulates 1, 10 or 100 million random PAM4 symbols after the DFE. A wrong decision
feeds back a wrong level, which can make the next decisions wrong too. The window compares three receivers for the
same symbols and the same noise:

| Receiver | Feedback of the DFE |
|---|---|
| Correct feedback | The sent symbols. The [statistical eye](STATISTICAL_EYE.md) assumes this too |
| Real feedback | The receiver's own decisions |
| Real feedback, precoding | The receiver's own decisions, and the transmitter uses precoding |

## Method

- Only the samples at the sampling point are calculated. Each is the sum of the cursors times the symbols around it, the
  noise after the CTLE, crosstalk, and the movement of the edges by jitter.
- The sampling phase is the one of the DFE view, also while another view is selected. The thresholds have the lowest
  error rate in the statistical eye. Jitter is not limited to three times its RMS value, as it is in the main window.
- The simulation ends early after about 10,000 bursts or 100,000 wrong symbols, which is enough for a good average.
- **Precoding** ([1], [2]): for the data d, the transmitter sends p[n] = (d[n] - p[n-1]) mod 4, and the receiver calculates
  (p[n] + p[n-1]) mod 4 from its decisions. All symbols are numbers from 0 to 3, and the bits are Gray-coded before the
  precoding.
- **Bursts** ([1], page 13): a burst starts and ends with a wrong symbol. It ends when as many correct symbols
  follow as the DFE has taps. It can therefore contain correct symbols, and at high error rates also independent errors.

## What precoding does

- Wrong decisions often alternate between too high and too low. These cancel, except the first one. The first correct
  symbol after them becomes wrong instead. An isolated error therefore becomes two.
- With one tap, precoding always leads to about twice the error rate of correct feedback. It helps only
  if the tap is larger than about 0.6 times the main cursor ([1], page 20).
- With large taps after the first one, precoding can double the errors ([1], page 23).
- It can reduce the number of wrong symbols in a burst, but not always the length from the first to the last one.

## Checks

Symbol errors divided by those with correct feedback, for an ideal channel. The published values are from [1],
pages 20 to 28. `tests/test_error_bursts.py` repeats five of these cases.

| Taps / main cursor | Real feedback: published | Simulated | Precoding: published | Simulated |
|---|---|---|---|---|
| 0.3 | 1.05 | 1.05 | 2.00 | 2.00 |
| 0.5 | 1.60 | 1.61 | 2.00 | 2.00 |
| 0.6 | 2.40 | 2.40 | 1.99 | 2.00 |
| 0.75 | 3.70 | 3.73 | 1.99 | 2.00 |
| 1.0 | 4.00 | 4.02 | 1.99 | 2.00 |
| 0, 1.0 | 4.07 | 3.97 | 7.97 | 7.93 |
| 0, 0, 1.0 | 4.02 | 4.01 | 7.98 | 8.02 |
| -0.5 | 1.61 | 1.60 | 2.63 | 2.60 |
| 0.4, -0.1, 0.1, -0.1, 0.1 | 1.37 | 1.38 | 2.04 | 2.02 |
| 0.7, -0.1, 0.1, -0.1, 0.1 | 4.27 | 4.22 | 2.20 | 2.15 |

The simulation decides exactly the same symbols as `apply_pam4_dfe()`, which the main window uses.

The rate with correct feedback also has to agree with the statistical eye, which calculates it in another way. Without
jitter, both agree within the random error of the simulation and the voltage steps of the statistical eye. With
jitter as the main cause of errors, the statistical eye gives up to 2.5 times the simulated rate, because it treats less
important edges as independent of the symbols. The eye height hardly changes by this. Without this simplification and with finer steps, both agree again:

| TX taps (C-1 / C+1) -0.1 / -0.05, alpha 0.05, jitter 0.05 UI | Simulated | Statistical eye | Without the simplification |
|---|---|---|---|
| Noise 0.02 | 1.42e-5 | 3.49e-5 | 1.37e-5 |
| Noise 0.03 | 9.35e-5 | 1.24e-4 | 9.27e-5 |

## Limits

- An error rate below about 1e-7 needs more symbols than this. If fewer than 100 bursts were seen, the window
  also shows the calculated rate of the statistical eye.
- There is no FEC, CRC or retry, so the window does not show which bursts could be corrected.
- The PCI-SIG specification was not available. That PCIe 6.0 uses precoding is from [3]. The exact rule and the
  order with the Gray code are from the IEEE sources.

## Sources

Sources were read on 2026-12-24.

1. G. Zhang, DFE error propagation and precoding for PAM4, IEEE 802.3ck, September 2018:
   <https://grouper.ieee.org/groups/802/3/ck/public/18_09/zhang_3ck_01a_0918.pdf>
2. M. Brown and others, 100G backplane PAM4 PHY encoding, IEEE 802.3bj, March 2012, page 22:
   <https://www.ieee802.org/3/bj/public/mar12/brown_01a_0312.pdf>
3. D. Das Sharma, PCI Express 6.0 presentation, IEEE CAS, 2021 (before the final specification):
   <https://ewh.ieee.org/r6/san_diego/sscs/events/slides/2021_08_27_PCIe6.0_IEEE_CAS_iDLP_Debendra.pdf>
