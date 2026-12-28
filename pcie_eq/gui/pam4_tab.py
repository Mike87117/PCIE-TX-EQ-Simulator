"""
PAM4 Tab UI Builder for PCIe TX/RX EQ Simulator.

Constructs the PAM4 Gen6 tab layout, plots, status panel, controls, sliders,
validators, and connects UI signals to handlers on owner.
"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QGroupBox, QGridLayout
)
from PyQt5.QtCore import Qt
import pyqtgraph as pg

from pcie_eq.gui.channel_menu import PAM4_RATES, ChannelMenu
from pcie_eq.gui.crosstalk_menu import CrosstalkMenu
from pcie_eq.gui.ctle_menu import CTLE_BOOST_TIP, CtleMenu
from pcie_eq.gui.constants import GROUP_BOX_STYLE
from pcie_eq.gui.density_eye import DensityEyeImage
from pcie_eq.gui.dfe_plot import DfePlot
from pcie_eq.gui.help_language import link_label, set_tip
from pcie_eq.gui.help_texts import DCD_TIP, DJ_TIP
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.plot_zoom import PlotZoom
from pcie_eq.gui.status_panel import StatusPanel
from pcie_eq.gui.tab_layout import CHANNEL_COLOR, add_wave_legend, arrange_tab, make_compact
from pcie_eq.impairments import MAX_DCD_UI, MAX_DJ_UI
from pcie_eq.pcie6_dfe import PCIE6_TAPS

__all__ = ["build_pam4_tab"]


def build_pam4_tab(owner):
    """
    Builds the PAM4 Gen6 Tab UI layout and widgets on owner.pam4_tab.
    Attaches all PAM4 plots, curves, status items, controls, and sliders to owner.
    """
    owner.pam4_wave_plot = Plot(title="PCIe Gen6 PAM4 TX EQ Waveform")
    owner.pam4_wave_plot.setLabel("bottom", "Symbol / UI")
    owner.pam4_wave_plot.setLabel("left", "Normalized Level")
    owner.pam4_wave_plot.showGrid(x=True, y=True)

    owner.pam4_eye_plot = Plot(title="PAM4 Eye Diagram after Simplified Channel")
    owner.pam4_eye_plot.setLabel("bottom", "UI")
    owner.pam4_eye_plot.setLabel("left", "Normalized Level")
    owner.pam4_eye_plot.showGrid(x=True, y=True)
    owner.pam4_wave_zoom, owner.pam4_eye_zoom = PlotZoom(owner.pam4_wave_plot), PlotZoom(owner.pam4_eye_plot)

    owner.pam4_tx_curve = owner.pam4_wave_plot.plot(pen=pg.mkPen(width=2))
    owner.pam4_ch_curve = owner.pam4_wave_plot.plot(pen=pg.mkPen(CHANNEL_COLOR, width=2, style=Qt.DashLine))
    owner.pam4_rx_curve = owner.pam4_wave_plot.plot(pen=pg.mkPen(color='g', width=2))
    owner.pam4_wave_legend = add_wave_legend(
        owner.pam4_wave_plot, owner.pam4_tx_curve, owner.pam4_ch_curve, owner.pam4_rx_curve
    )
    owner.pam4_eye_curve = owner.pam4_eye_plot.plot(pen=pg.mkPen(width=1))
    owner.pam4_eye_density = DensityEyeImage()
    owner.pam4_eye_density.add_to(owner.pam4_eye_plot)
    owner.pam4_dfe_plot = DfePlot(owner.pam4_eye_plot, owner.pam4_eye_zoom, threshold_count=3)
    for curve in (owner.pam4_tx_curve, owner.pam4_ch_curve, owner.pam4_rx_curve):
        curve.setDownsampling(auto=True)
        curve.setClipToView(True)

    # Status Panel
    owner.pam4_status_panel = StatusPanel()
    owner.pam4_status_layout = owner.pam4_status_panel.layout()
    owner.pam4_status_items = owner.pam4_status_panel.items

    # Controls
    controls = QWidget()
    controls_layout = QVBoxLayout(controls)
    make_compact(controls_layout)
    tx_group = QGroupBox("TX EQ / Channel")
    rx_group = QGroupBox("RX EQ")
    tx_group.setStyleSheet(GROUP_BOX_STYLE)
    rx_group.setStyleSheet(GROUP_BOX_STYLE)
    tx_layout = QVBoxLayout(tx_group)
    rx_layout = QVBoxLayout(rx_group)
    make_compact(tx_layout)
    make_compact(rx_layout)

    # Control Layout
    control_layout = QGridLayout()
    preset_label = QLabel("Gen6 Preset")
    preset_label.setFixedWidth(120)
    owner.gen6_preset_combo = QComboBox()
    owner.gen6_preset_combo.addItem("Custom")
    for q in range(10):
        owner.gen6_preset_combo.addItem(f"Q{q}")
    owner.gen6_preset_combo.currentIndexChanged.connect(owner.on_gen6_preset_change)
    set_tip(
        owner.gen6_preset_combo,
        "Ready-made transmitter settings of PCIe Gen6, each with its own C-2, C-1 and C+1.\n"
        "Q0 has no equalization. Changing a tap by hand switches to Custom."
    )
    control_layout.addWidget(link_label(preset_label, owner.gen6_preset_combo), 0, 0)
    control_layout.addWidget(owner.gen6_preset_combo, 0, 1)

    eye_mode_label = QLabel("PAM4 Eye Mode")
    eye_mode_label.setFixedWidth(120)
    owner.pam4_eye_mode_combo = QComboBox()
    owner.pam4_eye_mode_combo.addItem("Raw Eye")
    owner.pam4_eye_mode_combo.addItem("Common t_center Eye")
    owner.pam4_eye_mode_combo.currentIndexChanged.connect(owner.on_pam4_eye_mode_change)
    set_tip(
        owner.pam4_eye_mode_combo,
        "How the symbols are drawn over each other. The measured values stay the same.\n"
        "Raw Eye: every trace begins at the start of a symbol.\n"
        "Common t_center Eye: the common sampling time of the three eyes is in the middle."
    )
    control_layout.addWidget(link_label(eye_mode_label, owner.pam4_eye_mode_combo), 1, 0)
    control_layout.addWidget(owner.pam4_eye_mode_combo, 1, 1)
    controls_layout.addLayout(control_layout)

    owner.btn_pam4_new_wave = QPushButton("New PAM4 Wave")
    owner.btn_pam4_new_wave.clicked.connect(owner.on_pam4_generate_new_waveform)
    set_tip(owner.btn_pam4_new_wave, "Draws new random symbols. The settings stay as they are.")
    owner.btn_pam4_reset_eq = QPushButton("Reset EQ")
    owner.btn_pam4_reset_eq.clicked.connect(owner.on_pam4_reset_eq)
    set_tip(
        owner.btn_pam4_reset_eq,
        "Switch the transmitter equalization off, which is Q0. The channel and RX EQ stay as they are."
    )
    owner.btn_pam4_reset_channel = QPushButton("Reset CH")
    owner.btn_pam4_reset_channel.clicked.connect(owner.on_pam4_reset_channel)
    set_tip(
        owner.btn_pam4_reset_channel,
        "Return to the Low-pass channel with an alpha of 0.08, without noise, jitter and crosstalk."
    )
    owner.btn_pam4_detail = QPushButton("Detail")
    owner.btn_pam4_detail.clicked.connect(owner.on_toggle_pam4_detail)
    set_tip(owner.btn_pam4_detail, "Show what this tab simulates, and where the model is simplified.")
    button_layout = QHBoxLayout()
    for btn in (
        owner.btn_pam4_new_wave,
        owner.btn_pam4_reset_eq,
        owner.btn_pam4_reset_channel,
        owner.btn_pam4_detail,
    ):
        btn.setFixedHeight(24)
        button_layout.addWidget(btn)
    controls_layout.addLayout(button_layout)

    # Sliders & Validators
    owner.pam4_slider_cm2 = owner.make_slider(
        "C-2", 0, 250, round(owner.pam4_cm2_current * 1000)
    )
    owner.pam4_slider_cm1 = owner.make_slider(
        "C-1", -300, 0, round(owner.pam4_cm1_current * 1000)
    )
    owner.pam4_slider_cp1 = owner.make_slider(
        "C+1", -250, 0, round(owner.pam4_cp1_current * 1000)
    )
    owner.pam4_slider_alpha = owner.make_slider(
        "Low-pass Alpha", 1, 300, round(owner.pam4_alpha_current * 1000)
    )

    for row, effect in (
        (owner.pam4_slider_cm2, "Second pre-cursor tap. It reduces interference from the symbol after the next one.\n"),
        (owner.pam4_slider_cm1, "First pre-cursor tap. It reduces interference from the next symbol.\n"),
        (owner.pam4_slider_cp1, "Post-cursor tap. It reduces interference from the symbol before.\n"),
    ):
        set_tip(row["slider"], effect + "All taps share the full level, so a larger tap makes the signal itself smaller.")
    set_tip(
        owner.pam4_slider_alpha["slider"],
        "Strength of the simple low-pass channel.\n"
        "A smaller value means more loss, and more interference between symbols.\n"
        "Only the Low-pass and Low-pass + Reflection models use it."
    )
    owner.pam4_slider_cm2["edit"].set_range(0.0, 0.25, 4)
    owner.pam4_slider_cm1["edit"].set_range(-0.30, 0.0, 4)
    owner.pam4_slider_cp1["edit"].set_range(-0.25, 0.0, 4)
    owner.pam4_slider_alpha["edit"].set_range(0.001, 0.3, 3)

    tx_layout.addLayout(owner.pam4_slider_cm2["layout"])
    tx_layout.addLayout(owner.pam4_slider_cm1["layout"])
    tx_layout.addLayout(owner.pam4_slider_cp1["layout"])
    tx_layout.addLayout(owner.pam4_slider_alpha["layout"])
    owner.pam4_channel_menu = ChannelMenu(owner, owner.pam4_slider_alpha, "PAM4 Channel", PAM4_RATES)
    owner.pam4_channel_menu.changed.connect(owner.on_pam4_channel_menu_change)
    owner.pam4_channel_menu.parts_button.clicked.connect(owner.pam4_parts.show_window)
    tx_layout.addWidget(owner.pam4_channel_menu)

    owner.pam4_slider_noise = owner.make_slider("Noise (RMS)", 0, 200, round(owner.pam4_noise_rms_current * 1000))
    owner.pam4_slider_noise["edit"].set_range(0.0, 0.2, 4)
    set_tip(
        owner.pam4_slider_noise["slider"],
        "Random noise at the receiver input, before CTLE. The full transmitter level is 1,\n"
        "and each PAM4 eye has at most one third of the NRZ eye height."
    )
    owner.pam4_slider_jitter = owner.make_slider("Jitter (UI RMS)", 0, 100, round(owner.pam4_jitter_rms_current * 1000))
    owner.pam4_slider_jitter["edit"].set_range(0.0, 0.1, 4)
    set_tip(
        owner.pam4_slider_jitter["slider"],
        "Random jitter (RJ): a random timing error of each transmitted edge, limited to 3 times this value.\n"
        "Equal settings always give the same noise and jitter."
    )
    owner.pam4_slider_dj = owner.make_slider("DJ (UI p-p)", 0, 200, round(owner.pam4_jitter_dj_current * 1000))
    owner.pam4_slider_dj["edit"].set_range(0.0, MAX_DJ_UI, 4)
    set_tip(owner.pam4_slider_dj["slider"], DJ_TIP)
    owner.pam4_slider_dcd = owner.make_slider("DCD (UI p-p)", 0, 200, round(owner.pam4_jitter_dcd_current * 1000))
    owner.pam4_slider_dcd["edit"].set_range(0.0, MAX_DCD_UI, 4)
    set_tip(owner.pam4_slider_dcd["slider"], DCD_TIP)
    for row, target in (
        (owner.pam4_slider_noise, "noise"), (owner.pam4_slider_jitter, "jitter"), (owner.pam4_slider_dj, "dj"),
        (owner.pam4_slider_dcd, "dcd"),
    ):
        tx_layout.addLayout(row["layout"])
        row["slider"].valueChanged.connect(owner.on_pam4_impairment_slider_change)
        row["edit"].committed.connect(lambda target=target: owner.on_pam4_edit_change(target))
    owner.pam4_crosstalk_menu = CrosstalkMenu(owner)
    owner.pam4_crosstalk_menu.changed.connect(owner.on_pam4_channel_menu_change)
    tx_layout.addWidget(owner.pam4_crosstalk_menu)

    owner.pam4_slider_cm2["slider"].valueChanged.connect(owner.on_pam4_slider_change)
    owner.pam4_slider_cm1["slider"].valueChanged.connect(owner.on_pam4_slider_change)
    owner.pam4_slider_cp1["slider"].valueChanged.connect(owner.on_pam4_slider_change)
    owner.pam4_slider_alpha["slider"].valueChanged.connect(owner.on_pam4_alpha_slider_change)

    owner.pam4_slider_cm2["edit"].committed.connect(lambda: owner.on_pam4_edit_change("cm2"))
    owner.pam4_slider_cm1["edit"].committed.connect(lambda: owner.on_pam4_edit_change("cm1"))
    owner.pam4_slider_cp1["edit"].committed.connect(lambda: owner.on_pam4_edit_change("cp1"))
    owner.pam4_slider_alpha["edit"].committed.connect(lambda: owner.on_pam4_edit_change("alpha"))

    # RX EQ Section
    rx_control_layout = QHBoxLayout()
    rx_view_label = QLabel("RX Eye/Wave View")
    rx_view_label.setFixedWidth(120)
    owner.pam4_rx_view_combo = QComboBox()
    owner.pam4_rx_view_combo.addItems(["Channel (Before RX EQ)", "CTLE", "DFE (Sample Margin)"])
    set_tip(
        owner.pam4_rx_view_combo,
        "The eye, its values, and the errors are measured after this stage.\n"
        "Changing the CTLE or a DFE tap switches to a view that shows its effect.\n"
        "The DFE view can have another sampling phase, the best one for a DFE."
    )
    owner.pam4_rx_view_combo.currentIndexChanged.connect(owner.on_pam4_rx_view_change)
    owner.btn_pam4_reset_rx = QPushButton("Reset RX EQ")
    owner.btn_pam4_reset_rx.clicked.connect(owner.on_pam4_reset_rx)
    set_tip(
        owner.btn_pam4_reset_rx,
        "Switch CTLE and DFE off, and return to 3 DFE taps. TX EQ and the channel stay as they are."
    )
    owner.btn_pam4_auto_dfe = QPushButton("Auto DFE")
    set_tip(
        owner.btn_pam4_auto_dfe,
        "Set all DFE taps from the first post-cursors, and show the DFE view.\n"
        "Press again after changing TX EQ, the channel, or CTLE."
    )
    owner.btn_pam4_auto_dfe.clicked.connect(owner.on_pam4_auto_dfe)
    rx_control_layout.addWidget(link_label(rx_view_label, owner.pam4_rx_view_combo))
    rx_control_layout.addWidget(owner.pam4_rx_view_combo, stretch=1)
    rx_layout.addLayout(rx_control_layout)
    rx_button_layout = QHBoxLayout()
    for btn in (owner.btn_pam4_reset_rx, owner.btn_pam4_auto_dfe):
        btn.setFixedHeight(24)
        rx_button_layout.addWidget(btn)
    rx_layout.addLayout(rx_button_layout)

    owner.pam4_slider_ctle = owner.make_slider("CTLE Boost", 0, 1000, round(owner.pam4_ctle_boost_current * 1000))
    owner.pam4_slider_ctle["edit"].set_range(0.0, 1.0, 3)
    set_tip(owner.pam4_slider_ctle["slider"], CTLE_BOOST_TIP)
    owner.pam4_slider_dfe = [
        owner.make_slider(f"DFE Tap {k}", -500, 500, round(tap * 1000))
        for k, tap in enumerate(owner.pam4_dfe_taps_current, start=1)
    ]
    for index, row in enumerate(owner.pam4_slider_dfe, start=1):
        row["edit"].set_range(-0.5, 0.5, 3)
        set_tip(
            row["slider"],
            f"Subtracts what the symbol sent {index} UI earlier leaves behind in the present symbol.\n"
            "It uses the decided level of that symbol, and does not amplify noise.\n"
            "Large taps let one wrong decision cause more errors."
        )
    owner.pam4_ctle_menu = CtleMenu(owner, owner.pam4_slider_ctle, owner.pam4_channel_menu)
    set_tip(
        owner.pam4_ctle_menu.auto_button,
        "Find the Adc with the largest statistical eye height at an error rate of 1e-6,\n"
        "after the DFE in the DFE view and after CTLE otherwise. The smallest of the three eyes counts.\n"
        "The eye in this window is a short simulation, so it can be larger at another Adc.\n"
        "In the DFE view it also sets the DFE taps, because they depend on Adc.\n"
        "Press again after changing other settings."
    )
    owner.pam4_ctle_menu.auto_button.clicked.connect(owner.on_pam4_auto_ctle)
    owner.pam4_ctle_menu.changed.connect(owner.on_pam4_ctle_menu_change)
    rx_layout.addWidget(owner.pam4_ctle_menu)
    tap_count_layout = QHBoxLayout()
    tap_count_label = QLabel("DFE Taps")
    tap_count_label.setFixedWidth(120)
    owner.pam4_tap_count_combo = QComboBox()
    owner.pam4_tap_count_combo.addItems(["3 Taps", f"{PCIE6_TAPS} Taps (PCIe 6.0)"])
    set_tip(
        owner.pam4_tap_count_combo,
        "3 taps remove what the last three symbols leave behind, and 16 taps also later reflections.\n"
        "With 16, taps 4 to 16 are set automatically now and by Auto DFE. Auto DFE then also keeps the limits\n"
        "of the PCIe 6.0 reference receiver, which can leave a part of a strong reflection."
    )
    owner.pam4_tap_count_combo.currentIndexChanged.connect(owner.on_pam4_tap_count_change)
    tap_count_layout.addWidget(link_label(tap_count_label, owner.pam4_tap_count_combo))
    tap_count_layout.addWidget(owner.pam4_tap_count_combo, stretch=1)
    rx_layout.addLayout(tap_count_layout)
    for row in owner.pam4_slider_dfe:
        rx_layout.addLayout(row["layout"])
    owner.pam4_more_taps_label = QLabel()
    owner.pam4_more_taps_label.setWordWrap(True)
    owner.pam4_more_taps_label.hide()
    rx_layout.addWidget(owner.pam4_more_taps_label)
    for index, row in enumerate([owner.pam4_slider_ctle, *owner.pam4_slider_dfe]):
        row["slider"].valueChanged.connect(owner.on_pam4_rx_slider_change)
        row["edit"].committed.connect(lambda index=index: owner.on_pam4_rx_edit_change(index))

    controls_layout.addWidget(tx_group)
    controls_layout.addWidget(rx_group)
    controls_layout.addStretch()
    arrange_tab(owner.pam4_tab, owner.pam4_wave_plot, owner.pam4_eye_plot, owner.pam4_status_panel, controls)
