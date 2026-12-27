# Cascaded Parts

The channel model **Cascaded Parts** joins up to 8 parts, such as packages, boards and connectors. **Edit Parts** opens the table. `pcie_eq/cascade.py` calculates the channel.

## A part

A part is a line or an S-parameter file. Both can have capacitances at their ends.

- **Loss**: the loss of the line alone at the frequency in **Loss Given at**. It follows the same formulas as the [lossy line](LOSSY_LINE.md), with half of the loss from the conductor and half from the dielectric.
- **Impedance**: the differential impedance, which is the same at all frequencies.
- **Delay**: one way. The dispersion of the loss adds a little.
- **C In, C Out**: the capacitance from each line of the pair to ground, such as a die pad. For the differential signal, the two are in series and act as C / 2.
- **File**: a `.s4p` file is used as a differential pair, with the port pairs that its losses show. A `.s2p` file with a reference resistance below 70 Ω is taken as one line of the pair. Its S-parameters are then used at twice the resistance, which is exact for two equal lines without coupling. With 70 Ω or more, it is taken as differential.

## Method

1. Each part becomes a network (S11, S21, S22) on a grid from 0 to 100 GHz in steps of 10 MHz. If a file ends earlier, the grid ends there. Files are interpolated as for [S-parameter channels](TOUCHSTONE_CHANNEL.md).
2. The network is changed from the impedance of the part to **Termination**. This is the resistance of the transmitter and the receiver.
3. Two networks A and B behind each other give, with all echoes between them:
   - S21 = A21 · B21 / (1 - A22 · B11)
   - S11 = A11 + A21² · B11 / (1 - A22 · B11)
   - S22 = B22 + B21² · A22 / (1 - A22 · B11)
4. The result is used like a loaded S-parameter file: S21 gives the impulse response, and S11 and S22 give the [impedance profile](TDR.md).

The loss of the whole channel differs from the sum of the parts. The window shows the difference as "from reflections and capacitances". It can be negative, because an echo can also add to the signal.

## Examples

The losses are the budgets of the specifications, from bump to bump at the Nyquist frequency, as listed by Astera Labs:

| Part | PCIe 3.0, 4 GHz | PCIe 4.0, 8 GHz | PCIe 5.0, 16 GHz |
|---|---|---|---|
| Root package | 3.5 dB | 5.0 dB | 9.0 dB |
| System board | 10.3 dB | 13.5 dB | 16.0 dB |
| CEM connector | 1.7 dB | 1.5 dB | 1.5 dB |
| Add-in card | 6.5 dB | 8.0 dB | 9.5 dB |
| Total | 22 dB | 28 dB | 36 dB |

The loss of the add-in card includes its package. NVIDIA describes the 9.5 dB as the loss from the bump to the gold finger.

These values are the largest that are allowed. A real design should stay below them. PCIe 6.0 allows about 32 dB in total at 16 GHz, but no reliable split into parts was found, so there is no example for it. The PAM4 tab starts with the PCIe 5.0 example, which therefore has more loss than PCIe 6.0 allows.

The other values are not part of the budgets:

- Root package: 87.5 Ω, 110 fF at both ends and 180 ps (30 mm at 6.1 ps/mm), like a reference package in the IEEE 802.3 work on 100 Gb/s per lane.
- 85 Ω for all other parts and for the termination, which is a common differential impedance for PCIe boards.
- The delays of the board, the connector and the card, and the 110 fF at the end of the card, are round values without a source.

## Accuracy

These checks run in `tests/test_cascade.py`:

| Check | Result |
|---|---|
| Examples and a mixed channel against the product of chain matrices | S11, S21 and S22 within 1e-9 |
| Three lines from separate files against the whole channel | Within 1e-7 for 10 MHz steps, 1e-5 for 50 MHz steps, 5e-3 for logarithmic points |
| One matched part against the lossy line model | Impulse response within 1% of its peak |
| Parts without loss | Transmitted and reflected power add up to 1 |

## Limits

- The transmitter and the receiver are resistors. Put their pad capacitance into the first and the last part.
- The impedance of a line does not change with frequency, and the loss is always split half and half.
- The parts are joined only through their differential signals. Conversion to common mode and coupling between parts are missing.
- A file is taken to pass the same signal in both directions, so S12 equals S21. This holds for all passive channels without magnetic materials.
- The input of a file is on the side of the transmitter. A file cannot be turned around, and its port pairs cannot be chosen.
- All delays together can be at most 20 ns, and all files together can have at most 20001 frequency points for each tab.
- **Compare Data Rates** and the Line Loss of **Parameter Sweep** need a lossy line and do not work with parts. Change the data rate of the tab instead: the parts keep their length.
- This is a teaching model. It does not replace a channel simulation with the package models of your devices.

## Sources

- Astera Labs, [PCI Express 5.0 Architecture Channel Insertion Loss Budget](https://www.asteralabs.com/insights/pci-express-5-0-architecture-channel-insertion-loss-budget/): the budgets of PCIe 3.0, 4.0 and 5.0.
- NVIDIA, [BlueField-3 Channel Insertion Loss](https://docs.nvidia.com/networking/display/BF3DPU/Channel+Insertion+Loss): 36 dB in total and 9.5 dB for the add-in card at 16 GHz.
- Signal Integrity Journal, [How to Choose an Interconnect for PCIe 6.0 High-Speed Systems](https://www.signalintegrityjournal.com/articles/2964-how-to-choose-an-interconnect-for-pcie-60-high-speed-systems): 32 dB for PCIe 6.0.
- R. Mellitz, [IEEE P802.3ck contribution, September 2018](https://grouper.ieee.org/groups/802/3/ck/public/18_09/mellitz_3ck_01_0918.pdf): package with 110 fF, 87.5 Ω and 30 mm.
