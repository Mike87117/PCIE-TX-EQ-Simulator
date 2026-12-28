# Units and eye limits

This note describes **View > Units and Eye Limits**: how results are converted into mV and ps, and where the limits at the
start come from. It is a teaching model and not a compliance tool. Sources were read on 2026-12-27.

## Conversion

The simulation uses a full transmitter level of 1 and measures time in UI. Only what is shown is converted, so no result
depends on the settings of this window.

- **TX Swing** is the differential peak-to-peak voltage. The signal goes from -1 to 1, so a level of 1 is half of the
  swing. With 800 mV, a height of 0.2690 is 0.2690 * 400 mV = 107.6 mV.
- One UI is 1 / symbol rate: 62.5 ps at 16 GT/s. PAM4 sends two bits per symbol, so a UI is 31.25 ps at both 32 and
  64 GT/s.
- Noise and jitter are always shown in both units in the report and in Compare with Reference.

The usual swing is 800 mV. Public data sheets give 800 to 1200 mV for the full swing of PCIe transmitters [1] [2]. Another
one gives 800 mV as the minimum, 1000 mV as the typical value and 1200 mV as the maximum [3]. These are for older data
rates. For 32 and 64 GT/s, only the statement was found that both have the same peak-to-peak level [4].

The voltage limits of the 16 DFE taps are based on 800 mV and do not follow the TX swing. See
[PAM4_RECEIVER.md](PAM4_RECEIVER.md).

## Limits

An eye passes if both the height and the width of the statistical eye are at least as large as the limits. For PAM4, the
smallest of the three eyes counts. A limit of 0 is none.

| Data rate | Height | Width | Error rate | Source |
|---|---|---|---|---|
| 16 GT/s | 15 mV | 0.3 UI = 18.75 ps | 1e-12 | [5] |
| 32 GT/s | 15 mV | 0.3 UI = 9.375 ps | 1e-12 | [5], [6] |
| 64 GT/s | 6 mV | 0.1 UI = 3.125 ps | 1e-6 | [5], error rate from [4] |
| 2.5, 5, 8 and 128 GT/s | none | none | | No reliable public value was found |

These are the values for the stressed eye of receiver tests: a receiver has to work with an eye this small.
For 32 GT/s, the eye is judged after the compensation of the receiver package, the CTLE, the DFE and the clock recovery
[6]. Switch the CTLE and the DFE on for a fair comparison.

What to keep in mind:

- The sources are published by makers of test equipment and chips. The specification itself is not public and was not read.
- For 64 GT/s, the source names the limit of the top eye. This program applies it to all three eyes.
- The package is only modeled if it is one of the [cascaded parts](CASCADED_PARTS.md), and there is only one crosstalk neighbor. A real test includes more.
- The limits belong to the error rates in the table. At another target error rate they are not checked.
- The short simulation has no error rate, so **Simulated Eye** is not compared with the limits.
- The TX Tap Map calculates no width, so it compares only the height.

## Where the limits are shown

| Place | What it shows |
|---|---|
| Statistical Eye | Thick bars with the size of the limits, green if both are reached and red if not. The text names the margin |
| Compare Presets, Find Best Equalization | Height and width in red if the eye is below the limits, with the margin in the tooltip |
| Compare Data Rates | Each row uses the limits of its own rate: passes, below limits (yellow) or closed |
| Compare with Reference | Whether the reference and the current settings reach the present limits. The reference keeps its data rate and its swing |
| Parameter Sweep | A dashed line at each limit, and between which values the eye falls below them |
| TX Tap Map | How many cells reach the height |
| Report | The limits and the margin at the error rate of the table above |

The swing and the limits are saved in the settings file, and can be undone. A file from an earlier version gets the values
of this page. The unit is not a setting of the link, so the program keeps it for the next start instead.

## Sources

1. NXP, PX1011B data sheet: https://www.nxp.com/docs/en/data-sheet/PX1011B.pdf
2. Texas Instruments, XIO2001 data sheet: https://www.ti.com/lit/ds/symlink/xio2001.pdf
3. Freescale, MSC8157E data sheet: https://www.nxp.com/docs/en/data-sheet/MSC8157E.pdf
4. Teledyne LeCroy, Get Ready for PCI Express 6.0 Base:
   https://blog.teledynelecroy.com/2022/06/get-ready-for-pci-express-60-base.html
5. Tektronix, Where Are We Going after PCIe 6?: https://www.tek.com/en/blog/where-are-we-going-after-pcie-6
6. Texas Instruments, application note SNLA433B, section 2.3:
   https://www.ti.com/document-viewer/lit/html/SNLA433B/GUID-C5B082F2-8171-4397-93A3-22F09C52749F
