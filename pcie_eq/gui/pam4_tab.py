"""
PAM4 Tab UI Builder for PCIe TX/RX EQ Simulator.

Constructs the PAM4 Gen6 tab layout, plots, status panel, controls, sliders,
validators, and connects UI signals to handlers on owner.
"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSlider, QLineEdit, QPushButton,
    QComboBox, QScrollArea, QSizePolicy, QGroupBox, QGridLayout, QFrame
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QDoubleValidator
import pyqtgraph as pg

from pcie_eq.gui.channel_menu import PAM4_RATES, ChannelMenu
from pcie_eq.gui.constants import GROUP_BOX_STYLE
from pcie_eq.gui.density_eye import DensityEyeImage

__all__ = ["build_pam4_tab"]


def build_pam4_tab(owner):
    """
    Builds the PAM4 Gen6 Tab UI layout and widgets on owner.pam4_tab.
    Attaches all PAM4 plots, curves, status items, controls, and sliders to owner.
    """
    layout = QVBoxLayout(owner.pam4_tab)

    owner.pam4_wave_plot = pg.PlotWidget(title="PCIe Gen6 PAM4 TX EQ Waveform")
    owner.pam4_wave_plot.setLabel("bottom", "Symbol / UI")
    owner.pam4_wave_plot.setLabel("left", "Normalized Level")
    owner.pam4_wave_plot.showGrid(x=True, y=True)

    owner.pam4_eye_plot = pg.PlotWidget(title="PAM4 Eye Diagram after Simplified Channel")
    owner.pam4_eye_plot.setLabel("bottom", "UI")
    owner.pam4_eye_plot.setLabel("left", "Normalized Level")
    owner.pam4_eye_plot.showGrid(x=True, y=True)

    owner.pam4_tx_curve = owner.pam4_wave_plot.plot(pen=pg.mkPen(width=2))
    owner.pam4_ch_curve = owner.pam4_wave_plot.plot(pen=pg.mkPen(width=2, style=Qt.DashLine))
    owner.pam4_rx_curve = owner.pam4_wave_plot.plot(pen=pg.mkPen(color='g', width=2))
    owner.pam4_eye_curve = owner.pam4_eye_plot.plot(pen=pg.mkPen(width=1))
    owner.pam4_eye_density = DensityEyeImage()
    owner.pam4_eye_density.add_to(owner.pam4_eye_plot)
    # The DFE view: one corrected sample per symbol, wrong decisions, and the slicer thresholds.
    owner.pam4_dfe_points = owner.pam4_eye_plot.plot(
        pen=None, symbol="o", symbolSize=5, symbolPen=None, symbolBrush=pg.mkBrush(100, 200, 255, 200)
    )
    owner.pam4_error_points = owner.pam4_eye_plot.plot(
        pen=None, symbol="x", symbolSize=12, symbolPen=None, symbolBrush=pg.mkBrush(255, 80, 80)
    )
    owner.pam4_threshold_lines = [
        pg.InfiniteLine(angle=0, pen=pg.mkPen("y", width=2, style=Qt.DashLine)) for _ in range(3)
    ]
    for line in owner.pam4_threshold_lines:
        line.setZValue(-5)
        owner.pam4_eye_plot.addItem(line)
    for curve in (owner.pam4_tx_curve, owner.pam4_ch_curve, owner.pam4_rx_curve):
        curve.setDownsampling(auto=True)
        curve.setClipToView(True)

    # Three eyes need more height than the waveform.
    layout.addWidget(owner.pam4_wave_plot, stretch=3)
    layout.addWidget(owner.pam4_eye_plot, stretch=4)

    # Status Panel
    owner.pam4_status_panel = QFrame()
    owner.pam4_status_panel.setMinimumHeight(90)
    owner.pam4_status_panel.setMaximumHeight(110)
    owner.pam4_status_panel.setStyleSheet("""
        QFrame {
            border: 1px solid #c0c0c0;
            border-radius: 4px;
            background-color: #f9f9f9;
        }
    """)

    owner.pam4_status_layout = QGridLayout(owner.pam4_status_panel)
    owner.pam4_status_layout.setContentsMargins(8, 4, 8, 4)
    owner.pam4_status_layout.setSpacing(4)
    owner.pam4_status_items = {}

    for r in range(2):
        for c in range(4):
            container = QWidget()
            hlay = QHBoxLayout(container)
            hlay.setContentsMargins(0, 0, 0, 0)
            hlay.setSpacing(4)
            lbl = QLabel()
            lbl.setStyleSheet("font-size: 13px; color: #555; border: none; background: transparent;")
            val = QLabel()
            val.setStyleSheet("font-size: 16px; font-weight: bold; color: #111; border: none; background: transparent;")
            hlay.addWidget(lbl)
            hlay.addWidget(val)
            hlay.addStretch()
            owner.pam4_status_layout.addWidget(container, r, c)
            owner.pam4_status_items[(r, c)] = (lbl, val)

    layout.addWidget(owner.pam4_status_panel)

    # Scrollable Controls Area
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setMaximumHeight(280)
    scroll.setMinimumHeight(160)
    scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
    bottom_widget = QWidget()
    bottom_layout = QVBoxLayout(bottom_widget)
    tx_group = QGroupBox("TX EQ / Channel")
    rx_group = QGroupBox("RX EQ")
    tx_group.setStyleSheet(GROUP_BOX_STYLE)
    rx_group.setStyleSheet(GROUP_BOX_STYLE)
    tx_layout = QVBoxLayout(tx_group)
    rx_layout = QVBoxLayout(rx_group)

    # Control Layout
    control_layout = QHBoxLayout()
    preset_label = QLabel("Gen6 Preset")
    preset_label.setFixedWidth(120)
    owner.gen6_preset_combo = QComboBox()
    owner.gen6_preset_combo.addItem("Custom")
    for q in range(10):
        owner.gen6_preset_combo.addItem(f"Q{q}")
    owner.gen6_preset_combo.currentIndexChanged.connect(owner.on_gen6_preset_change)
    control_layout.addWidget(preset_label)
    control_layout.addWidget(owner.gen6_preset_combo)

    eye_mode_label = QLabel("PAM4 Eye Mode")
    eye_mode_label.setFixedWidth(120)
    owner.pam4_eye_mode_combo = QComboBox()
    owner.pam4_eye_mode_combo.addItem("Raw Eye")
    owner.pam4_eye_mode_combo.addItem("Common t_center Eye")
    owner.pam4_eye_mode_combo.currentIndexChanged.connect(owner.on_pam4_eye_mode_change)
    control_layout.addWidget(eye_mode_label)
    control_layout.addWidget(owner.pam4_eye_mode_combo)

    owner.btn_pam4_new_wave = QPushButton("New PAM4 Wave")
    owner.btn_pam4_new_wave.clicked.connect(owner.on_pam4_generate_new_waveform)
    owner.btn_pam4_reset_eq = QPushButton("Reset EQ")
    owner.btn_pam4_reset_eq.clicked.connect(owner.on_pam4_reset_eq)
    owner.btn_pam4_reset_channel = QPushButton("Reset CH")
    owner.btn_pam4_reset_channel.clicked.connect(owner.on_pam4_reset_channel)
    owner.btn_pam4_detail = QPushButton("Detail")
    owner.btn_pam4_detail.clicked.connect(owner.on_toggle_pam4_detail)
    for btn in (
        owner.btn_pam4_new_wave,
        owner.btn_pam4_reset_eq,
        owner.btn_pam4_reset_channel,
        owner.btn_pam4_detail,
    ):
        btn.setFixedHeight(24)
        control_layout.addWidget(btn)
    bottom_layout.addLayout(control_layout)

    # Sliders & Validators
    owner.pam4_slider_cm2 = owner.make_slider(
        "C-2", 0, 250, int(owner.pam4_cm2_current * 1000)
    )
    owner.pam4_slider_cm1 = owner.make_slider(
        "C-1", -300, 0, int(owner.pam4_cm1_current * 1000)
    )
    owner.pam4_slider_cp1 = owner.make_slider(
        "C+1", -250, 0, int(owner.pam4_cp1_current * 1000)
    )
    owner.pam4_slider_alpha = owner.make_slider(
        "Low-pass Alpha", 1, 300, int(owner.pam4_alpha_current * 1000)
    )

    owner.pam4_slider_cm2["edit"].setValidator(QDoubleValidator(0.0, 0.25, 4, owner))
    owner.pam4_slider_cm1["edit"].setValidator(QDoubleValidator(-0.30, 0.0, 4, owner))
    owner.pam4_slider_cp1["edit"].setValidator(QDoubleValidator(-0.25, 0.0, 4, owner))
    owner.pam4_slider_alpha["edit"].setValidator(QDoubleValidator(0.001, 0.3, 3, owner))

    tx_layout.addLayout(owner.pam4_slider_cm2["layout"])
    tx_layout.addLayout(owner.pam4_slider_cm1["layout"])
    tx_layout.addLayout(owner.pam4_slider_cp1["layout"])
    tx_layout.addLayout(owner.pam4_slider_alpha["layout"])
    owner.pam4_channel_menu = ChannelMenu(owner, owner.pam4_slider_alpha, "PAM4 Channel", PAM4_RATES)
    owner.pam4_channel_menu.changed.connect(owner.on_pam4_channel_menu_change)
    tx_layout.addWidget(owner.pam4_channel_menu)

    owner.pam4_slider_noise = owner.make_slider("Noise (RMS)", 0, 200, int(owner.pam4_noise_rms_current * 1000))
    owner.pam4_slider_noise["edit"].setValidator(QDoubleValidator(0.0, 0.2, 3, owner))
    owner.pam4_slider_noise["slider"].setToolTip(
        "Random noise at the receiver input, before CTLE. The full transmitter level is 1,\n"
        "and each PAM4 eye has at most one third of the NRZ eye height."
    )
    owner.pam4_slider_jitter = owner.make_slider("Jitter (UI RMS)", 0, 100, int(owner.pam4_jitter_rms_current * 1000))
    owner.pam4_slider_jitter["edit"].setValidator(QDoubleValidator(0.0, 0.1, 3, owner))
    owner.pam4_slider_jitter["slider"].setToolTip(
        "Random timing error of each transmitted edge, limited to 3 times this value.\n"
        "Equal settings always give the same noise and jitter."
    )
    for row, target in ((owner.pam4_slider_noise, "noise"), (owner.pam4_slider_jitter, "jitter")):
        tx_layout.addLayout(row["layout"])
        row["slider"].valueChanged.connect(owner.on_pam4_impairment_slider_change)
        row["edit"].editingFinished.connect(lambda target=target: owner.on_pam4_edit_change(target))
    tx_layout.addStretch()

    owner.pam4_slider_cm2["slider"].valueChanged.connect(owner.on_pam4_slider_change)
    owner.pam4_slider_cm1["slider"].valueChanged.connect(owner.on_pam4_slider_change)
    owner.pam4_slider_cp1["slider"].valueChanged.connect(owner.on_pam4_slider_change)
    owner.pam4_slider_alpha["slider"].valueChanged.connect(owner.on_pam4_alpha_slider_change)

    owner.pam4_slider_cm2["edit"].editingFinished.connect(lambda: owner.on_pam4_edit_change("cm2"))
    owner.pam4_slider_cm1["edit"].editingFinished.connect(lambda: owner.on_pam4_edit_change("cm1"))
    owner.pam4_slider_cp1["edit"].editingFinished.connect(lambda: owner.on_pam4_edit_change("cp1"))
    owner.pam4_slider_alpha["edit"].editingFinished.connect(lambda: owner.on_pam4_edit_change("alpha"))

    # RX EQ Section
    rx_control_layout = QHBoxLayout()
    rx_view_label = QLabel("RX Eye/Wave View")
    rx_view_label.setFixedWidth(120)
    owner.pam4_rx_view_combo = QComboBox()
    owner.pam4_rx_view_combo.addItems(["Channel (Before RX EQ)", "CTLE", "DFE (Sample Margin)"])
    owner.pam4_rx_view_combo.setToolTip("The eye values and errors above are measured after this stage.")
    owner.pam4_rx_view_combo.currentIndexChanged.connect(owner.on_pam4_rx_view_change)
    owner.btn_pam4_reset_rx = QPushButton("Reset RX EQ")
    owner.btn_pam4_reset_rx.clicked.connect(owner.on_pam4_reset_rx)
    owner.btn_pam4_auto_dfe = QPushButton("Auto DFE")
    owner.btn_pam4_auto_dfe.setToolTip(
        "Set the three DFE taps from the first three post-cursors, and show the DFE view.\n"
        "Press again after changing TX EQ, the channel, or CTLE."
    )
    owner.btn_pam4_auto_dfe.clicked.connect(owner.on_pam4_auto_dfe)
    rx_control_layout.addWidget(rx_view_label)
    rx_control_layout.addWidget(owner.pam4_rx_view_combo)
    for btn in (owner.btn_pam4_reset_rx, owner.btn_pam4_auto_dfe):
        btn.setFixedHeight(24)
        rx_control_layout.addWidget(btn)
    rx_layout.addLayout(rx_control_layout)

    owner.pam4_slider_ctle = owner.make_slider("CTLE Boost", 0, 1000, int(owner.pam4_ctle_boost_current * 1000))
    owner.pam4_slider_ctle["edit"].setValidator(QDoubleValidator(0.0, 1.0, 3, owner))
    owner.pam4_slider_ctle["slider"].setToolTip("Raises high frequencies, and the noise with them.")
    owner.pam4_slider_dfe = [
        owner.make_slider(f"DFE Tap {k}", -500, 500, int(tap * 1000))
        for k, tap in enumerate(owner.pam4_dfe_taps_current, start=1)
    ]
    for row in owner.pam4_slider_dfe:
        row["edit"].setValidator(QDoubleValidator(-0.5, 0.5, 3, owner))
        row["slider"].setToolTip(
            "Part of an earlier decided level that is subtracted.\n"
            "Large taps let one wrong decision cause more errors."
        )
    for index, row in enumerate([owner.pam4_slider_ctle, *owner.pam4_slider_dfe]):
        rx_layout.addLayout(row["layout"])
        row["slider"].valueChanged.connect(owner.on_pam4_rx_slider_change)
        row["edit"].editingFinished.connect(lambda index=index: owner.on_pam4_rx_edit_change(index))
    rx_layout.addStretch()

    sliders_layout = QHBoxLayout()
    sliders_layout.addWidget(tx_group)
    sliders_layout.addWidget(rx_group)
    bottom_layout.addLayout(sliders_layout)
    scroll.setWidget(bottom_widget)
    layout.addWidget(scroll, stretch=0)
