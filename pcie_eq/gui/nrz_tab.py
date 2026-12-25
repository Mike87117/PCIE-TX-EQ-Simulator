"""
NRZ Tab UI Builder for PCIe TX/RX EQ Simulator.

Constructs the NRZ tab layout, plots, status panel, controls, sliders,
and connects UI signals to handlers on owner.
"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QGroupBox, QGridLayout
)
from PyQt5.QtCore import Qt
import pyqtgraph as pg

from pcie_eq.gui.channel_menu import NRZ_RATES, ChannelMenu
from pcie_eq.gui.crosstalk_menu import CrosstalkMenu
from pcie_eq.gui.ctle_menu import CtleMenu
from pcie_eq.gui.constants import GROUP_BOX_STYLE, SPB
from pcie_eq.gui.density_eye import DensityEyeImage
from pcie_eq.gui.nrz_patterns import NRZ_PATTERNS, RANDOM_PATTERN
from pcie_eq.gui.plot_zoom import PlotZoom
from pcie_eq.gui.status_panel import StatusPanel
from pcie_eq.gui.tab_layout import CHANNEL_COLOR, add_wave_legend, arrange_tab, make_compact
from pcie_eq.sampling import sampling_phase_count
from pcie_eq.tx_eq import NRZ_LOWEST_CM1

__all__ = ["build_nrz_tab"]


def build_nrz_tab(owner):
    """
    Builds the NRZ Tab UI layout and widgets on owner.nrz_tab.
    Attaches all NRZ plots, curves, status items, controls, and sliders to owner.
    """
    pg.setConfigOptions(antialias=False)

    owner.wave_plot = pg.PlotWidget(title="PCIe TX EQ Waveform")
    owner.wave_plot.setLabel("bottom", "Bit / UI")
    owner.wave_plot.setLabel("left", "Voltage")
    owner.wave_plot.showGrid(x=True, y=True)
    owner.wave_plot.hideButtons()

    owner.eye_plot = pg.PlotWidget(title="Eye Diagram after Channel")
    owner.eye_plot.setLabel("bottom", "UI")
    owner.eye_plot.setLabel("left", "Voltage")
    owner.eye_plot.showGrid(x=True, y=True)
    owner.eye_plot.hideButtons()
    owner.wave_zoom, owner.eye_zoom = PlotZoom(owner.wave_plot), PlotZoom(owner.eye_plot)

    owner.tx_curve = owner.wave_plot.plot(pen=pg.mkPen(width=2))
    owner.ch_curve = owner.wave_plot.plot(pen=pg.mkPen(CHANNEL_COLOR, width=2, style=Qt.DashLine))
    owner.rx_curve = owner.wave_plot.plot(pen=pg.mkPen(color='g', width=2))
    owner.wave_legend = add_wave_legend(owner.wave_plot, owner.tx_curve, owner.ch_curve, owner.rx_curve)
    owner.eye_curve = owner.eye_plot.plot(pen=pg.mkPen(width=1))
    owner.eye_density = DensityEyeImage()
    owner.eye_density.add_to(owner.eye_plot)
    # The eye is drawn around the sampling point, so it is always at 1 UI.
    owner.eye_sample_line = pg.InfiniteLine(pos=1.0, pen=pg.mkPen("y", style=Qt.DashLine))
    owner.eye_plot.addItem(owner.eye_sample_line)

    owner.tx_curve.setDownsampling(auto=True)
    owner.ch_curve.setDownsampling(auto=True)
    owner.rx_curve.setDownsampling(auto=True)
    owner.tx_curve.setClipToView(True)
    owner.ch_curve.setClipToView(True)
    owner.rx_curve.setClipToView(True)

    # Status Panel
    owner.status_panel = StatusPanel()
    owner.status_layout = owner.status_panel.layout()
    owner.status_items = owner.status_panel.items

    # Controls
    controls = QWidget()
    controls_layout = QVBoxLayout(controls)
    make_compact(controls_layout)

    control_layout = QGridLayout()
    preset_label = QLabel("PCIe Preset")
    preset_label.setFixedWidth(120)
    owner.preset_combo = QComboBox()
    owner.preset_combo.addItem("Custom")
    for p in range(11):
        owner.preset_combo.addItem(f"Preset {p}")
    owner.preset_combo.currentIndexChanged.connect(owner.on_preset_change)
    control_layout.addWidget(preset_label, 0, 0)
    control_layout.addWidget(owner.preset_combo, 0, 1, 1, 2)

    owner.pattern_combo = QComboBox()
    owner.pattern_combo.addItems([RANDOM_PATTERN, *NRZ_PATTERNS])
    owner.pattern_combo.setToolTip(
        "Bit pattern sent by the transmitter.\n"
        "Single Bit Pulse and Single Transition are for viewing the waveform:\n"
        "their eye values rest on one event and look better than the worst case."
    )
    owner.pattern_combo.currentIndexChanged.connect(owner.on_nrz_pattern_change)
    control_layout.addWidget(QLabel("Test Pattern"), 1, 0)
    control_layout.addWidget(owner.pattern_combo, 1, 1)
    control_layout.setColumnStretch(1, 1)

    owner.btn_new_wave = QPushButton("Generate New Waveform")
    owner.btn_new_wave.setToolTip("Draws new random bits. Available for the Random pattern only.")
    owner.btn_new_wave.clicked.connect(owner.on_generate_new_waveform)
    owner.btn_reset_no_eq = QPushButton("Reset to TX EQ")
    owner.btn_reset_no_eq.clicked.connect(owner.on_reset_no_eq)
    owner.btn_reset_channel = QPushButton("Reset Channel")
    owner.btn_reset_channel.clicked.connect(owner.on_reset_channel)
    owner.btn_reset_all = QPushButton("Reset All")
    owner.btn_reset_all.clicked.connect(owner.on_reset_all)
    owner.btn_nrz_detail = QPushButton("Detail")
    owner.btn_nrz_detail.clicked.connect(owner.on_toggle_nrz_detail)

    owner.btn_new_wave.setFixedHeight(24)
    control_layout.addWidget(owner.btn_new_wave, 1, 2)
    controls_layout.addLayout(control_layout)
    button_layout = QHBoxLayout()
    for btn in (owner.btn_reset_no_eq, owner.btn_reset_channel, owner.btn_reset_all, owner.btn_nrz_detail):
        btn.setFixedHeight(24)
        button_layout.addWidget(btn)
    controls_layout.addLayout(button_layout)

    tx_group = QGroupBox("TX EQ / Channel")
    rx_group = QGroupBox("RX EQ")

    tx_group.setStyleSheet(GROUP_BOX_STYLE)
    rx_group.setStyleSheet(GROUP_BOX_STYLE)

    tx_layout = QVBoxLayout(tx_group)
    rx_layout = QVBoxLayout(rx_group)
    make_compact(tx_layout)
    make_compact(rx_layout)

    owner.slider_cm1 = owner.make_slider(
        "C-1", int(NRZ_LOWEST_CM1 * 1000), 0, int(owner.cm1_current * 1000)
    )
    owner.slider_cp1 = owner.make_slider(
        "C+1", -300, 0, int(owner.cp1_current * 1000)
    )
    owner.slider_alpha = owner.make_slider(
        "Low-pass Alpha", 1, 300, int(owner.channel_alpha_current * 1000)
    )

    for row in (owner.slider_cm1, owner.slider_cp1):
        row["slider"].setToolTip(
            "The sizes of C-1 and C+1 add up to at most 0.49.\n"
            "Going past this limit with one of them also reduces the other."
        )
    owner.slider_cm1["edit"].set_range(
        round(NRZ_LOWEST_CM1, 4), 0.0, 4, "The lowest value gives a preshoot of 6 dB, the most that this simulator applies."
    )
    owner.slider_cp1["edit"].set_range(-0.3, 0.0, 4)
    owner.slider_alpha["edit"].set_range(0.001, 0.3, 3)

    tx_layout.addLayout(owner.slider_cm1["layout"])
    tx_layout.addLayout(owner.slider_cp1["layout"])
    tx_layout.addLayout(owner.slider_alpha["layout"])
    owner.channel_menu = ChannelMenu(owner, owner.slider_alpha, "NRZ Channel", NRZ_RATES)
    owner.channel_menu.changed.connect(owner.on_channel_menu_change)
    owner.channel_menu.released.connect(owner.on_slider_released)
    tx_layout.addWidget(owner.channel_menu)

    owner.slider_noise = owner.make_slider("Noise (RMS)", 0, 200, int(owner.noise_rms_current * 1000))
    owner.slider_noise["edit"].set_range(0.0, 0.2, 3)
    owner.slider_noise["slider"].setToolTip(
        "Random noise at the receiver input, before CTLE. The full transmitter level is 1.\n"
        "CTLE amplifies this noise too."
    )
    owner.slider_jitter = owner.make_slider("Jitter (UI RMS)", 0, 100, int(owner.jitter_rms_current * 1000))
    owner.slider_jitter["edit"].set_range(0.0, 0.1, 3)
    owner.slider_jitter["slider"].setToolTip(
        "Random timing error of each transmitted edge, limited to 3 times this value.\n"
        "Equal settings always give the same noise and jitter."
    )
    for row, target in ((owner.slider_noise, "noise"), (owner.slider_jitter, "jitter")):
        tx_layout.addLayout(row["layout"])
        row["slider"].valueChanged.connect(owner.on_impairment_slider_change)
        row["slider"].sliderReleased.connect(owner.on_slider_released)
        row["edit"].committed.connect(lambda target=target: owner.on_edit_change(target))
    owner.crosstalk_menu = CrosstalkMenu(owner)
    owner.crosstalk_menu.changed.connect(owner.on_channel_menu_change)
    owner.crosstalk_menu.released.connect(owner.on_slider_released)
    tx_layout.addWidget(owner.crosstalk_menu)

    owner.slider_cm1["slider"].valueChanged.connect(owner.on_tap_slider_change)
    owner.slider_cp1["slider"].valueChanged.connect(owner.on_tap_slider_change)
    owner.slider_alpha["slider"].valueChanged.connect(owner.on_alpha_slider_change)

    for s in (
        owner.slider_cm1["slider"],
        owner.slider_cp1["slider"],
        owner.slider_alpha["slider"],
    ):
        s.sliderReleased.connect(owner.on_slider_released)

    owner.slider_cm1["edit"].committed.connect(lambda: owner.on_edit_change("cm1"))
    owner.slider_cp1["edit"].committed.connect(lambda: owner.on_edit_change("cp1"))
    owner.slider_alpha["edit"].committed.connect(lambda: owner.on_edit_change("alpha"))

    # RX EQ Section
    rx_control_layout = QHBoxLayout()
    rx_view_label = QLabel("RX Eye/Wave View")
    rx_view_label.setFixedWidth(120)
    owner.rx_view_combo = QComboBox()
    owner.rx_view_combo.addItems(["Channel (Before RX EQ)", "CTLE", "DFE (Sample Margin)"])
    owner.rx_view_combo.currentIndexChanged.connect(owner.on_rx_view_change)
    rx_control_layout.addWidget(rx_view_label)
    rx_control_layout.addWidget(owner.rx_view_combo, stretch=1)
    rx_layout.addLayout(rx_control_layout)
    owner.rx_view_combo.setToolTip(
        "The eye and its values are measured after this stage.\n"
        "Changing the CTLE or a DFE tap switches to a view that shows its effect."
    )
    rx_button_layout = QHBoxLayout()

    owner.btn_reset_rx = QPushButton("Reset RX EQ")
    owner.btn_reset_rx.setFixedHeight(24)
    owner.btn_reset_rx.clicked.connect(owner.on_reset_rx)
    rx_button_layout.addWidget(owner.btn_reset_rx)
    owner.btn_auto_dfe = QPushButton("Auto DFE")
    owner.btn_auto_dfe.setFixedHeight(24)
    owner.btn_auto_dfe.setToolTip(
        "Set the three DFE taps from the first three post-cursors, fine-tune them for eye height,\n"
        "and show the DFE view. Press again after changing TX EQ, the channel, or CTLE."
    )
    owner.btn_auto_dfe.clicked.connect(owner.on_auto_dfe)
    rx_button_layout.addWidget(owner.btn_auto_dfe)
    rx_layout.addLayout(rx_button_layout)

    owner.slider_phase = owner.make_slider("Sample Phase (UI)", 0, sampling_phase_count(SPB) - 1, owner.sampling_phase_current)
    owner.slider_phase["slider"].setToolTip(
        "When each bit is sampled. 0 is the start of the bit and 0.5 is the middle.\n"
        "A slow channel delays the bit, so the best time can be above 1, after the next bit has started."
    )
    owner.btn_auto_phase = QPushButton("Auto")
    owner.btn_auto_phase.setFixedSize(60, 24)
    owner.btn_auto_phase.setToolTip(
        "Channel and CTLE view: find the phase with the largest eye height after CTLE for the current waveform.\n"
        "Phases with more wrong bits than others are ruled out first.\n"
        "DFE view: find the phase with the largest eye height after the DFE, and set the DFE taps for it too.\n"
        "Noise and crosstalk are left out, because they are equal at every phase. With jitter, Auto stays away from the eye's edges.\n"
        "Press again after changing other settings or the view."
    )
    owner.btn_auto_phase.clicked.connect(owner.on_auto_phase)
    owner.slider_phase["layout"].addWidget(owner.btn_auto_phase)
    owner.slider_ctle = owner.make_slider("CTLE Boost", 0, 1000, int(owner.ctle_boost_current * 1000))
    owner.slider_dfe1 = owner.make_slider("DFE Tap 1", -500, 500, int(owner.dfe_tap1_current * 1000))
    owner.slider_dfe2 = owner.make_slider("DFE Tap 2", -500, 500, int(owner.dfe_tap2_current * 1000))
    owner.slider_dfe3 = owner.make_slider("DFE Tap 3", -500, 500, int(owner.dfe_tap3_current * 1000))

    owner.slider_phase["edit"].set_range(0.0, (sampling_phase_count(SPB) - 1) / SPB, 3)
    owner.slider_ctle["edit"].set_range(0.0, 1.0, 3)
    owner.slider_dfe1["edit"].set_range(-0.5, 0.5, 3)
    owner.slider_dfe2["edit"].set_range(-0.5, 0.5, 3)
    owner.slider_dfe3["edit"].set_range(-0.5, 0.5, 3)

    rx_layout.addLayout(owner.slider_phase["layout"])
    owner.ctle_menu = CtleMenu(owner, owner.slider_ctle, owner.channel_menu)
    owner.ctle_menu.auto_button.setToolTip(
        "Find the Adc with the largest statistical eye height at an error rate of 1e-12,\n"
        "after the DFE in the DFE view and after CTLE otherwise.\n"
        "The eye in this window is a short simulation, so it can be larger at another Adc.\n"
        "It also sets the sampling phase, and in the DFE view the DFE taps, because both depend on Adc.\n"
        "Press again after changing other settings."
    )
    owner.ctle_menu.auto_button.clicked.connect(owner.on_auto_ctle)
    owner.ctle_menu.changed.connect(owner.on_ctle_menu_change)
    owner.ctle_menu.released.connect(owner.on_slider_released)
    rx_layout.addWidget(owner.ctle_menu)
    rx_layout.addLayout(owner.slider_dfe1["layout"])
    rx_layout.addLayout(owner.slider_dfe2["layout"])
    rx_layout.addLayout(owner.slider_dfe3["layout"])

    owner.slider_phase["slider"].valueChanged.connect(owner.on_rx_slider_change)
    owner.slider_ctle["slider"].valueChanged.connect(owner.on_rx_slider_change)
    owner.slider_dfe1["slider"].valueChanged.connect(owner.on_rx_slider_change)
    owner.slider_dfe2["slider"].valueChanged.connect(owner.on_rx_slider_change)
    owner.slider_dfe3["slider"].valueChanged.connect(owner.on_rx_slider_change)

    for s in (owner.slider_phase["slider"], owner.slider_ctle["slider"], owner.slider_dfe1["slider"], owner.slider_dfe2["slider"], owner.slider_dfe3["slider"]):
        s.sliderReleased.connect(owner.on_slider_released)

    owner.slider_phase["edit"].committed.connect(lambda: owner.on_rx_edit_change("phase"))
    owner.slider_ctle["edit"].committed.connect(lambda: owner.on_rx_edit_change("ctle"))
    owner.slider_dfe1["edit"].committed.connect(lambda: owner.on_rx_edit_change("dfe1"))
    owner.slider_dfe2["edit"].committed.connect(lambda: owner.on_rx_edit_change("dfe2"))
    owner.slider_dfe3["edit"].committed.connect(lambda: owner.on_rx_edit_change("dfe3"))

    controls_layout.addWidget(tx_group)
    controls_layout.addWidget(rx_group)
    controls_layout.addStretch()
    arrange_tab(owner.nrz_tab, owner.wave_plot, owner.eye_plot, owner.status_panel, controls)
