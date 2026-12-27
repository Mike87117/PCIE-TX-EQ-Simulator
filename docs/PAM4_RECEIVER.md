# PAM4 receiver model

This note records how the PAM4 receiver in `pcie_eq/pam4_rx.py` and `pcie_eq/pipeline.py` works, where the
behavior comes from, and what is left out. It is a teaching model, not a PCIe reference receiver.
Sources were read on 2026-12-24.

## Signal chain

`channel wave + crosstalk + noise -> CTLE -> one sample per symbol -> DFE -> slicer with three thresholds`

| Part | Model | Source |
|---|---|---|
| Levels | -1, -1/3, 1/3, 1, sliced at three thresholds | [1], [2] |
| Bits | Gray code from the lowest level: 00, 01, 11, 10 | [1] |
| Thresholds | Middle of each eye without noise and [crosstalk](CROSSTALK.md). Nearly the same as the mean of two neighboring levels, which [2] uses | [2] |
| DFE feedback | The decided level times the tap, for the last 3 symbols (default) or the last 16 | [2], [3] |
| Sampling phase | One common phase for all three eyes, chosen after the CTLE, or in the DFE view after a DFE with the best taps for each phase. It does not follow the DFE taps in use, so moving a tap does not move the phase. The search covers 1.5 symbol periods from the start of the symbol, because the channel delays it. The phase has the largest minimum eye of those with the fewest wrong symbols. With jitter, the eyes have to stay open while the edges move, see [the method](NRZ_SAMPLING_PHASE.md) | Program convention. [2] uses one recovered clock |
| CTLE | The simplified high-frequency boost of the NRZ tab (default), or the [PCIe reference CTLE](REFERENCE_CTLE.md) at 64 GT/s | The default is not from PCIe |

- The taps and thresholds are set with known symbols and without noise and crosstalk. The decisions then use the receiver's
  own earlier decisions, so a wrong decision can cause more errors.
- `auto_pam4_dfe_taps()` uses the first 3 or 16 post-cursors at the phase of the DFE view. The PAM4 transmitter is a
  linear filter, so these are exact. The NRZ transmitter is not, which is why Auto DFE for NRZ needs a search.

## 16 taps

The PCIe 6.0 reference receiver has 16 taps with these limits, where h0 is the main cursor. They keep one wrong
decision from causing many more ([1]).

| Limit | Source |
|---|---|
| \|d1\| / h0 < 0.55 | [3], [6] |
| (\|d1\| + \|d2\| + 0.85 \|d3\| + 0.60 \|d4\| + 0.25 \|d5\| + 0.10 \|d6\| + 0.05 (\|d7\| + ... + \|d16\|)) / h0 < 0.85 | [3], [6] |
| Tap 1: 0.4 V, tap 2: 0.2 V, taps 3 to 6: 0.125 V, taps 7 to 16: 0.04 V | Only [3], which calls them its interpretation of the specification |

- **Assumption:** a level of 1 is 0.4 V, which is a swing of 800 mV. This is the smallest full swing in public data
  sheets ([EYE_LIMITS.md](EYE_LIMITS.md)). Another TX swing in **View > Units and Eye Limits** changes only the units of the
  results, and not these limits. The largest taps are then 0.5 for the first two (the range of the sliders), 0.312 for taps 3 to 6, and 0.1 for taps 7 to 16.
- Auto DFE keeps these limits. If the post-cursors are larger, it uses the allowed taps with the smallest sum of the
  squared errors. The sliders of the first three taps do not stop at the limits, but the text below them names the
  first and the second limit.
- With 3 taps, none of these limits apply, as before. Each tap reaches to 0.5.

Statistical height of the smallest eye at 1e-6, for preset Q0, a low-pass alpha of 0.08, noise of 0.005 and Auto DFE:

| Reflection | 3 taps | 16 taps |
|---|---|---|
| None | 0.575 | 0.575 |
| 0.2 after 4 UI | 0.181 | 0.574 |
| 0.2 after 8 UI | 0.181 | 0.406 |
| 0.3 after 8 UI | closed | 0.221 |
| 0.2 after 20 UI | 0.181 | 0.181 |

- A reflection after more than 16 UI stays, and the limit of taps 7 to 16 leaves a part of a strong one.
- On very lossy channels, the limits can cost more than the additional taps gain. In about 2110 random settings where
  Auto DFE reached a limit, the average height was 0.23 with 16 taps and 0.15 with 3, but 3 taps were better in 2% of them.
- More taps feed back more wrong decisions. In six simulations of 100,000 symbols, at an error rate of 2e-3 without wrong feedback, the
  feedback of 16 taps added up to 26% more errors, and the longest burst had 4. These simulations had only a limit of 0.5 for each tap.

## Check against published data

Symbol errors with a 1-tap DFE, relative to a receiver without error propagation, at a base ratio of 1.005e-4
([5], case 4a). `tests/test_pam4_receiver.py` repeats this comparison with `apply_pam4_dfe()`.

| Tap / main cursor | 0.30 | 0.50 | 0.60 | 0.75 | 1.00 |
|---|---|---|---|---|---|
| Published | 1.050 | 1.605 | 2.401 | 3.696 | 4.000 |

## Differences from PCIe 6.0

- The PCIe 6.0 reference receiver has a CTLE with 6 poles and 3 zeros, and a 16-tap DFE ([3], [4]). This model
  uses that CTLE only with the CTLE type "PCIe Reference", and 16 taps only if they are selected.
- At the Nyquist frequency, the simplified CTLE gives up to about 4 dB more gain than at DC. The curves in [3] give
  about 9 to 19 dB. The simplified boost also has no upper bandwidth limit, so it passes more noise.
- The PCI-SIG specification itself was not available. The tap limits above are from secondary sources.
- There is no FEC, CRC or retry. Precoding is only in the window for [error bursts](ERROR_BURSTS.md).
- Error counts from one short sequence are not an error rate. That window simulates enough symbols for one.

## Sources

1. D. Das Sharma, PCI Express 6.0 presentation, IEEE CAS, 2021 (before the final specification):
   <https://ewh.ieee.org/r6/san_diego/sscs/events/slides/2021_08_27_PCIe6.0_IEEE_CAS_iDLP_Debendra.pdf>
2. MathWorks, PAM4 receiver model with a dual summing node DFE:
   <https://www.mathworks.com/help/serdes/ug/architectural-100g-dual-summing-node-dfe-pam4-serdes-receiver-model.html>
3. MathWorks, PCIe 6 transmitter and receiver models:
   <https://www.mathworks.com/help/serdes/ug/pcie6-transmitter-receiver-ibis-ami-models.html>
4. Teledyne LeCroy, PCI Express 6.0 base transmitter testing, 2022:
   <https://blog.teledynelecroy.com/2022/06/get-ready-for-pci-express-60-base.html?m=1>
5. G. Zhang, DFE error propagation and precoding for PAM4, IEEE 802.3ck, September 2018:
   <https://grouper.ieee.org/groups/802/3/ck/public/18_09/zhang_3ck_01a_0918.pdf>
6. Keysight, Simulate with Confidence: Your Next Gen SerDes Design, 2023, page 13:
   <https://edadownload.software.keysight.com/eedl/ads/pdf/Simulate_with_Confidence_Your_Next_Gen_SerDes_Design_Final_07-17-2023.pdf>
