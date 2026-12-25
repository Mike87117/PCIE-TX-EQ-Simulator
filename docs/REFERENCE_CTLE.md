# PCIe reference CTLE

This note records where the values in `pcie_eq/reference_ctle.py` come from, how they are used, and what is
uncertain about them. The PCI-SIG specification is available to members only and was not used. All values come from
public documents of tool vendors, read on 2026-12-24.

## Equations

`A = 10^(Adc / 20)`, and every pole and zero is in GHz with `s = j * f`. The gain at DC is Adc.

| Data rate | Gain | Adc |
|---|---|---|
| 8 GT/s | `p2 (s + A p1) / ((s + p1)(s + p2))`, p1 = 2, p2 = 8 | -6 to -12 dB |
| 16 GT/s | The same, p1 = 2, p2 = 16 | -6 to -12 dB |
| 32 GT/s | `p1 p3 p4 / z1 * (s + z1)(s + A p2) / ((s + p1)(s + p2)(s + p3)(s + p4))`, z1 = 0.45, p1 = 1.65 z1, p2 = 9.5, p3 = p4 = 28 | -5 to -15 dB |
| 64 GT/s | `p1 p3 p4 p5 p6 / (z1 z3) * (s + z1)(s + z2)(s + z3) / ((s + p1) ... (s + p6))`, z1 = 0.25, p1 = 1.3 z1, p2 = 7.7, z2 = A p2, z3 = 7.7, p3 = 22, p4 = 28, p5 = p6 = 32 | -5 to -15 dB |

Adc has steps of 1 dB. The resulting curves, for the highest and the lowest Adc:

| Data rate | Peak gain | Gain at Nyquist minus gain at DC |
|---|---|---|
| 8 GT/s | -1.6 to -1.9 dB | 4.3 to 10.1 dB |
| 16 GT/s | -0.9 to -1.0 dB | 4.8 to 10.8 dB |
| 32 GT/s | 1.6 to 0.9 dB | 6.0 to 15.6 dB |
| 64 GT/s | 3.9 to 3.7 dB | 8.9 to 18.7 dB |

For comparison, the simplified CTLE reaches at most about 4.2 dB in the last column.

## How certain the values are

- **32 GT/s: high.** [1] and [2] give the same values.
- **8 and 16 GT/s: medium to high.** The table of [1] prints different poles than the text and the plots of the same
  document. The values here follow the text and match the plots (-22 dB and -16 dB at 100 GHz). For the range of Adc
  at 16 GT/s, [5] says -1 to -9 dB, while [1] and [6] say -6 to -12 dB, and [3] has the same number of settings.
- **64 GT/s: medium to high.** Only [4] gives complete values. The peak agrees with the "around 4 dB" of [7].
- **2.5, 5 and 128 GT/s: none.** 2.5 and 5 GT/s have no reference CTLE, and no public values were found for 128 GT/s.
  The menu entry is disabled there.

## Use in the simulation

- The filter is a sum of exponential terms, integrated exactly over each sample period. A waveform made of steps is
  therefore filtered without error. Compared with the equations, the gain is within 0.004 dB at Nyquist and 0.015 dB at
  the symbol rate.
- The CTLE acts on the channel output together with the receiver noise and crosstalk, so it filters these too.
- The time before the first symbol counts as a constant first level, like in the low-pass channel.
- The channel models other than S-parameters are defined per UI and do not depend on the data rate. The CTLE does,
  so the data rate must be chosen for them as well.
- **Auto** tries every Adc and keeps the one with the largest [statistical eye](STATISTICAL_EYE.md) height, at an error
  rate of 1e-12 for NRZ and 1e-6 for PAM4: after the CTLE, or after the DFE if the DFE view is selected. If every eye is
  closed, the lowest error rate decides. Each Adc gets its own sampling phase and, for the DFE, its own tap values. The
  noise, the jitter and the crosstalk are included. For PAM4, the smallest of the three eyes counts.
- The main window shows the eye of a short simulation, which can be larger at another Adc. An earlier version chose by
  that eye. In 160 random settings, the statistical eye height is never lower than with that choice, and up to 0.11 V higher.

## Differences from the reference receiver

- The real reference receiver optimizes CTLE and DFE together, for a given eye height and width at a very low error
  ratio. **Auto** uses only the height, and the phase and the taps of the other Auto functions. Neighboring settings are
  often nearly equal.
- The DFE has three taps at every data rate, or optionally 16 for PAM4. The number of taps in the reference receiver depends on the data rate, and
  is 16 at 64 GT/s.
- There is no package model and no clock recovery. [Crosstalk](CROSSTALK.md) is a simplified model.

## Sources

1. Siemens, overview of channel equalization techniques for serial interfaces, pages 30 and 31:
   <https://static.sw.cdn.siemens.com/siemens-disw-assets/public/5XpdNUl7JPO9kHJNrjBUV6/en-US/Siemens-SW-Overview-of-Channel-Equalization-Techniques-for-Serial-Interf....pdf>
2. MathWorks, PCIe 5 transmitter and receiver models:
   <https://www.mathworks.com/help/serdes/ug/PCIe5TxRxIBISAMIModel.html>
3. MathWorks, PCIe 4 transmitter and receiver models:
   <https://www.mathworks.com/help/serdes/ug/PCIe4TxRxIBISAMIModel.html>
4. MathWorks, PCIe 6 transmitter and receiver models:
   <https://www.mathworks.com/help/serdes/ug/pcie6-transmitter-receiver-ibis-ami-models.html>
5. Granite River Labs, PCIe equalization and optimization, page 33:
   <https://downloads.graniteriverlabs.com/hubfs/Presentation-and-Publication/PCIe_EQ_and_Optimization_Fulldeck-FINAL.pdf>
6. Tektronix, PCIe 5.0 and 6.0 electrical test solutions, page 4:
   <https://dl.cdn-anritsu.com/zh-tw/test-measurement/files/Events/[Anritsu_Showcase_20220920]Tektronix_PCIe_5.0_6.0_Electrical_TRx_Test_Solution.pdf>
7. Teledyne LeCroy, PCI Express 6.0 base transmitter testing, 2022:
   <https://blog.teledynelecroy.com/2022/06/get-ready-for-pci-express-60-base.html>
