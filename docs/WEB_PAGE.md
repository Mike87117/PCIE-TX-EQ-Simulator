# Web page (trial)

A page that runs the NRZ and the PAM4 tab in a browser, without an installation. It has all functions of the desktop program, with the few differences below.

## Show it

```powershell
python web/build.py --serve
```

This builds the page in `dist/web` and opens it. Only this computer can reach it. The page needs internet access, because it loads Python and NumPy from the jsDelivr CDN.

## How it works

- [Pyodide](https://pyodide.org) runs the same Python code as the desktop program inside the browser. No server calculates anything, and no data leaves the computer.
- `web/webapp` holds the settings and their rules, describes the controls, and uses the calculations of `pcie_eq`. Rules and texts that both programs need are in `pcie_eq`, for example in `channel_models.py` and the `*_view.py` files. `tests/test_web.py`, `tests/test_web_windows.py` and `tests/test_web_files.py` change the same settings in the page and in the desktop program, and compare the results.
- `web/static` is the page itself. It builds the controls from their description, and draws the results. Python runs in a worker, so the page stays usable during a calculation. While a slider moves, only its last value is calculated.
- The windows of the **View** list and the report calculate in a second worker, which has a Python of its own. It starts with the first window that needs it. A calculation that is no longer needed is stopped if it would still take longer than about 3 seconds.
- The explanations come from `pcie_eq/control_tips.py`, `help_texts.py` and `help_zh.py`, which the desktop program uses too. `web/webapp/help.py` has only what is different on the page. The texts of the page itself, such as the messages while it loads, are in `web/static/help.js`.
- A chosen file is only read into the memory of the browser. Settings files and reports are saved like any other download.

## What it has

Both tabs with their presets and TX taps, all eight channel models with Keep Line, the files and the parts of Cascaded Parts, noise, all kinds of jitter, crosstalk, the test patterns, both CTLE types, the DFE with 3 or 16 taps, all Auto buttons, the three RX views and both PAM4 eye modes.

**View** lists the same twelve entries as the View menu of the desktop program: Density Eye, Compare Presets, Find Best Equalization, Statistical Eye, Compare with Reference, Parameter Sweep, Compare Data Rates, TX Tap Map, PAM4 Error Bursts, Jitter Breakdown, Impedance Profile (TDR), and Units and Eye Limits. **View Channel** is a button next to the channel model. One window is open at a time, and takes the place of the plots.

**File** opens and saves settings files, and exports the report of the shown tab. The settings files are those of the desktop program, so each program can open the files of the other one. **Undo** and **Redo** work for both tabs, also with Ctrl+Z and Ctrl+Y. A yellow Auto button means that Auto would now choose something else.

Every control has an explanation, in English or Chinese. Keep the mouse over a control or its name to see it, or tap the name on a touch screen. **Feature Guide** lists all of them, and has the choice of the language. At first, it is the one of the browser.

## Differences from the desktop program

- The unit (Relative, or mV and ps) lasts until the page is closed or reloaded. The desktop program keeps it for the next start. In both, the TX swing and the limits are in the settings file.
- With unsaved changes, the browser asks before the page is closed, but it cannot offer to save them.
- A new part of Cascaded Parts is always added at the end of the table, and moved from there.
- The report has its plots always in the same size, and not in that of the screen.

## Speed

Measured on 2026-12-28 on one desktop computer, in the browser of the Claude app (Chromium):

| | Web page |
|---|---|
| Move a slider, Low-pass with or without a reflection | 5 ms in NRZ, 10 ms in PAM4 |
| Move a slider, all other channel models | about 60 ms, so about 16 pictures per second |
| Move the loss of a line in PAM4 with 16 taps | 115 ms |
| Auto DFE | 0.1 to 0.2 s |
| Auto CTLE | 1.0 s in NRZ, 1.5 s in PAM4 |
| Statistical Eye, Compare with Reference | about 1 s |
| Parameter Sweep, Jitter Breakdown | about 5 s in NRZ, 1 to 2 s in PAM4 |
| Compare Presets | 11 s in NRZ, 1 s in PAM4 |
| Export Report | about 8 s in NRZ, 1 to 2 s in PAM4 |
| TX Tap Map | 16 s in NRZ, 2 s in PAM4 |
| Find Best Equalization | 21 s in NRZ |
| Compare Data Rates, four data rates | about 75 s |

The NRZ values are for a lossy line with the PCIe reference CTLE, and the PAM4 values for the low-pass channel, which is faster. The desktop program is roughly 2 to 4 times as fast.

The first visit downloads about 9 MB. With these files in the browser cache, the page starts in about 2 seconds. Phones were only checked for their layout, not for their speed.
