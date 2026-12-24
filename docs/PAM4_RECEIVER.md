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
| DFE feedback | The decided level times the tap, for the last three symbols | [2] |
| Sampling phase | One common phase for all three eyes, chosen after the CTLE, or in the DFE view after a DFE with the best taps for each phase. It does not follow the DFE taps in use, so moving a tap does not move the phase. The search covers 1.5 symbol periods from the start of the symbol, because the channel delays it. The phase has the largest minimum eye of those with the fewest wrong symbols. With jitter, the eyes have to stay open while the edges move, see [the method](NRZ_SAMPLING_PHASE.md) | Program convention. [2] uses one recovered clock |
| CTLE | The simplified high-frequency boost of the NRZ tab (default), or the [PCIe reference CTLE](REFERENCE_CTLE.md) at 64 GT/s | The default is not from PCIe |

- The taps and thresholds are set with known symbols and without noise and crosstalk. The decisions then use the receiver's
  own earlier decisions, so a wrong decision can cause more errors.
- `auto_pam4_dfe_taps()` uses the first three post-cursors at the phase of the DFE view. The PAM4 transmitter is a linear filter, so
  these are exact. The NRZ transmitter is not, which is why Auto DFE for NRZ needs a search.

## Check against published data

Symbol errors with a 1-tap DFE, relative to a receiver without error propagation, at a base ratio of 1.005e-4
([5], case 4a). `tests/test_pam4_receiver.py` repeats this comparison with `apply_pam4_dfe()`.

| Tap / main cursor | 0.30 | 0.50 | 0.60 | 0.75 | 1.00 |
|---|---|---|---|---|---|
| Published | 1.050 | 1.605 | 2.401 | 3.696 | 4.000 |

## Differences from PCIe 6.0

- The PCIe 6.0 reference receiver has a CTLE with 6 poles and 3 zeros, and a 16-tap DFE ([3], [4]). This model
  has three taps, and uses that CTLE only with the CTLE type "PCIe Reference".
- At the Nyquist frequency, the simplified CTLE gives up to about 4 dB more gain than at DC. The curves in [3] give
  about 9 to 19 dB. The simplified boost also has no upper bandwidth limit, so it passes more noise.
- PCIe 6.0 limits the DFE taps relative to the main cursor to keep error bursts short ([1], [3]). This model only
  limits each tap to 0.5. The PCI-SIG specification itself was not available, and secondary sources disagree on
  the limit for the sum of the taps, so no such limit is claimed here.
- There is no precoding, FEC, CRC or retry. With a small first tap, precoding makes errors more frequent ([5]).
- Error counts from one short sequence are not an error rate.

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
