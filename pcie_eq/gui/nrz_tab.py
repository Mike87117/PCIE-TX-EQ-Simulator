"""
NRZ Tab UI Builder for PCIe TX/RX EQ Simulator.

Constructs the NRZ tab layout, plots, results, controls, sliders,
and connects UI signals to handlers on owner.
"""

from PyQt5.QtWidgets import (
    QAction, QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QWidget
)
from PyQt5.QtCore import Qt
import pyqtgraph as pg

from pcie_eq.control_tips import NRZ_TIPS
from pcie_eq.gui.channel_menu import NRZ_RATES, ChannelMenu
from pcie_eq.gui.choice_buttons import ChoiceButtons
from pcie_eq.gui.crosstalk_menu import CrosstalkMenu
from pcie_eq.gui.ctle_menu import CtleMenu
from pcie_eq.gui.constants import SPB
from pcie_eq.gui.density_eye import DensityEyeImage
from pcie_eq.gui.dfe_plot import DfePlot
from pcie_eq.gui.help_language import link_label, preferences, set_tip
from pcie_eq.help_texts import LINK_TIPS, NRZ_STATUS_TIPS, RESET_TIP, STAGE_TIPS, WAVEFORM_TIP
from pcie_eq.link_result import LinkHistory
from pcie_eq.nrz_patterns import MENU_PATTERNS
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.plot_zoom import PlotZoom
from pcie_eq.gui.result_cards import LinkPanel, ResultCards
from pcie_eq.gui.signal_chain import SignalChain
from pcie_eq.gui.stage_chart import StageChart
from pcie_eq.gui.tab_layout import CHANNEL_COLOR, add_wave_legend, arrange_chain_tab
from pcie_eq.impairments import MAX_DCD_UI, MAX_DJ_UI
from pcie_eq.result_texts import target_name
from pcie_eq.sampling import sampling_phase_count
from pcie_eq.statistical_eye import DEFAULT_TARGET
from pcie_eq.tx_eq import NRZ_LOWEST_CM1

__all__ = ["build_nrz_tab"]

_WAVEFORM_PREFERENCE = "nrz_waveform"
# In the order of the signal.
_STAGES = (
    ("tx", "TX EQ"), ("channel", "Channel"), ("noise", "Noise / Jitter"), ("ctle", "CTLE"), ("dfe", "Sampling / DFE"),
)


def _value_row(name, tip, name_width=None):
    """A result that belongs to the controls above it. Returns the row, its label and the label of its value."""
    row, label, value = QWidget(), QLabel(name), QLabel()
    if name_width is not None:
        label.setFixedWidth(name_width)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(label)
    layout.addWidget(value, stretch=1)
    set_tip(row, tip)
    return row, label, value


def _reset_menu(owner):
    """All resets in one button, where none of them is pressed by mistake."""
    owner.btn_reset = QPushButton("Reset")
    menu = QMenu(owner.btn_reset)
    menu.setToolTipsVisible(True)
    owner.action_reset_no_eq, owner.action_reset_channel, owner.action_reset_rx, owner.action_reset_all = (
        QAction(name, menu) for name in ("Reset to TX EQ", "Reset Channel", "Reset RX EQ", "Reset All")
    )
    for action, slot, tip in (
        (owner.action_reset_no_eq, owner.on_reset_no_eq, "reset_transmitter"),
        (owner.action_reset_channel, owner.on_reset_channel, "reset_channel"),
        (owner.action_reset_rx, owner.on_reset_rx, "reset_receiver"),
        (owner.action_reset_all, owner.on_reset_all, "reset"),
    ):
        action.triggered.connect(owner.undo_history.begin_step)  # Also right after another change.
        action.triggered.connect(slot)
        set_tip(action, NRZ_TIPS[tip])
        menu.addAction(action)
    menu.insertSeparator(owner.action_reset_all)
    owner.btn_reset.setMenu(menu)
    set_tip(owner.btn_reset, RESET_TIP)
    return owner.btn_reset


def _show_waveform(owner, is_shown):
    owner.wave_plot.setVisible(is_shown)
    preferences().setValue(_WAVEFORM_PREFERENCE, "shown" if is_shown else "hidden")


def build_nrz_tab(owner):
    """
    Builds the NRZ Tab UI layout and widgets on owner.nrz_tab.
    Attaches all NRZ plots, curves, status items, controls, and sliders to owner.
    """
    pg.setConfigOptions(antialias=False)

    owner.wave_plot = Plot(title="PCIe TX EQ Waveform")
    owner.wave_plot.setLabel("bottom", "Bit / UI")
    owner.wave_plot.setLabel("left", "Voltage")
    owner.wave_plot.showGrid(x=True, y=True)
    owner.wave_plot.hideButtons()

    owner.eye_plot = Plot(title="Eye Diagram after Channel")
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
    owner.dfe_plot = DfePlot(owner.eye_plot, owner.eye_zoom, threshold_count=1)

    owner.tx_curve.setDownsampling(auto=True)
    owner.ch_curve.setDownsampling(auto=True)
    owner.rx_curve.setDownsampling(auto=True)
    owner.tx_curve.setClipToView(True)
    owner.ch_curve.setClipToView(True)
    owner.rx_curve.setClipToView(True)

    owner.signal_chain = SignalChain([(key, title, STAGE_TIPS[title]) for key, title in _STAGES], "nrz_pinned")
    tx_layout, channel_layout, noise_layout, ctle_layout, dfe_layout = (
        owner.signal_chain.panels[key].rows for key, _title in _STAGES
    )

    # Results
    owner.result_cards = ResultCards(LINK_TIPS)
    owner.status_items = {
        name: (card.name_label, card.value_label) for name, card in owner.result_cards.cards.items()
    }

    # TX EQ
    preset_label = QLabel("PCIe Preset")
    preset_label.setFixedWidth(120)
    owner.preset_combo = QComboBox()
    owner.preset_combo.addItem("Custom")
    for p in range(11):
        owner.preset_combo.addItem(f"Preset {p}")
    owner.preset_combo.currentIndexChanged.connect(owner.on_preset_change)
    set_tip(owner.preset_combo, NRZ_TIPS["preset"])
    preset_layout = QHBoxLayout()
    preset_layout.addWidget(link_label(preset_label, owner.preset_combo))
    preset_layout.addWidget(owner.preset_combo, stretch=1)
    tx_layout.addLayout(preset_layout)

    pattern_label = QLabel("Test Pattern")
    pattern_label.setFixedWidth(120)
    owner.pattern_combo = QComboBox()
    owner.pattern_combo.addItems(MENU_PATTERNS)
    set_tip(owner.pattern_combo, NRZ_TIPS["pattern"])
    owner.pattern_combo.currentIndexChanged.connect(owner.on_nrz_pattern_change)
    pattern_layout = QHBoxLayout()
    pattern_layout.addWidget(link_label(pattern_label, owner.pattern_combo))
    pattern_layout.addWidget(owner.pattern_combo, stretch=1)

    owner.btn_new_wave = QPushButton("Generate New Waveform")
    set_tip(owner.btn_new_wave, NRZ_TIPS["new_waveform"])
    owner.btn_new_wave.clicked.connect(owner.on_generate_new_waveform)
    owner.btn_nrz_detail = QPushButton("Detail")
    owner.btn_nrz_detail.clicked.connect(owner.on_toggle_nrz_detail)
    set_tip(owner.btn_nrz_detail, "Show what this tab simulates, and where the model is simplified.")

    owner.btn_new_wave.setFixedHeight(24)
    pattern_layout.addWidget(owner.btn_new_wave)

    owner.slider_cm1 = owner.make_slider(
        "C-1", round(NRZ_LOWEST_CM1 * 1000), 0, round(owner.cm1_current * 1000)
    )
    owner.slider_cp1 = owner.make_slider(
        "C+1", -300, 0, round(owner.cp1_current * 1000)
    )
    owner.slider_alpha = owner.make_slider(
        "Low-pass Alpha", 1, 300, round(owner.channel_alpha_current * 1000)
    )

    set_tip(owner.slider_cm1["slider"], NRZ_TIPS["cm1"])
    set_tip(owner.slider_cp1["slider"], NRZ_TIPS["cp1"])
    owner.slider_cm1["edit"].set_range(
        round(NRZ_LOWEST_CM1, 4), 0.0, 4, "The lowest value gives a preshoot of 6 dB, the most that this simulator applies."
    )
    owner.slider_cp1["edit"].set_range(-0.3, 0.0, 4)
    set_tip(owner.slider_alpha["slider"], NRZ_TIPS["alpha"])
    owner.slider_alpha["edit"].set_range(0.001, 0.3, 3)

    tx_layout.addLayout(owner.slider_cm1["layout"])
    tx_layout.addLayout(owner.slider_cp1["layout"])
    value_layout = QHBoxLayout()
    for name, width, stretch in (("Pre / De", 120, 1), ("C0", None, 0)):
        row, *owner.status_items[name] = _value_row(name, NRZ_STATUS_TIPS[name], width)
        value_layout.addWidget(row, stretch=stretch)
    tx_layout.addLayout(value_layout)
    tx_layout.addLayout(pattern_layout)

    # Channel
    # Only the low-pass models use this row. The channel menu hides it for the others.
    owner.slider_alpha["widget"] = QWidget()
    owner.slider_alpha["layout"].setContentsMargins(0, 0, 0, 0)
    owner.slider_alpha["widget"].setLayout(owner.slider_alpha["layout"])
    channel_layout.addWidget(owner.slider_alpha["widget"])
    owner.channel_menu = ChannelMenu(owner, owner.slider_alpha, "NRZ Channel", NRZ_RATES)
    owner.channel_menu.changed.connect(owner.on_channel_menu_change)
    owner.channel_menu.released.connect(owner.on_slider_released)
    owner.channel_menu.parts_button.clicked.connect(owner.nrz_parts.show_window)
    channel_layout.insertWidget(1, owner.channel_menu)  # Below the title.

    # Noise / Jitter

    owner.slider_noise = owner.make_slider("Noise (RMS)", 0, 200, round(owner.noise_rms_current * 1000))
    owner.slider_noise["edit"].set_range(0.0, 0.2, 4)
    set_tip(owner.slider_noise["slider"], NRZ_TIPS["noise"])
    owner.slider_jitter = owner.make_slider("Jitter (UI RMS)", 0, 100, round(owner.jitter_rms_current * 1000))
    owner.slider_jitter["edit"].set_range(0.0, 0.1, 4)
    set_tip(owner.slider_jitter["slider"], NRZ_TIPS["jitter"])
    owner.slider_dj = owner.make_slider("DJ (UI p-p)", 0, 200, round(owner.jitter_dj_current * 1000))
    owner.slider_dj["edit"].set_range(0.0, MAX_DJ_UI, 4)
    set_tip(owner.slider_dj["slider"], NRZ_TIPS["dj"])
    owner.slider_dcd = owner.make_slider("DCD (UI p-p)", 0, 200, round(owner.jitter_dcd_current * 1000))
    owner.slider_dcd["edit"].set_range(0.0, MAX_DCD_UI, 4)
    set_tip(owner.slider_dcd["slider"], NRZ_TIPS["dcd"])
    for row, target in (
        (owner.slider_noise, "noise"), (owner.slider_jitter, "jitter"), (owner.slider_dj, "dj"),
        (owner.slider_dcd, "dcd"),
    ):
        noise_layout.addLayout(row["layout"])
        row["slider"].valueChanged.connect(owner.on_impairment_slider_change)
        row["slider"].sliderReleased.connect(owner.on_slider_released)
        row["edit"].committed.connect(lambda target=target: owner.on_edit_change(target))
    owner.crosstalk_menu = CrosstalkMenu(owner)
    owner.crosstalk_menu.changed.connect(owner.on_channel_menu_change)
    owner.crosstalk_menu.released.connect(owner.on_slider_released)
    noise_layout.addWidget(owner.crosstalk_menu)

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

    # Receiver
    owner.btn_auto_dfe = QPushButton("Auto DFE")
    owner.btn_auto_dfe.setFixedHeight(24)
    set_tip(owner.btn_auto_dfe, NRZ_TIPS["auto_dfe"])
    owner.btn_auto_dfe.clicked.connect(owner.on_auto_dfe)

    owner.slider_phase = owner.make_slider("Sample Phase (UI)", 0, sampling_phase_count(SPB) - 1, owner.sampling_phase_current)
    set_tip(owner.slider_phase["slider"], NRZ_TIPS["phase"])
    owner.btn_auto_phase = QPushButton("Auto")
    owner.btn_auto_phase.setFixedSize(60, 24)
    set_tip(owner.btn_auto_phase, NRZ_TIPS["auto_phase"])
    owner.btn_auto_phase.clicked.connect(owner.on_auto_phase)
    owner.slider_phase["layout"].addWidget(owner.btn_auto_phase)
    owner.slider_ctle = owner.make_slider("CTLE Boost", 0, 1000, round(owner.ctle_boost_current * 1000))
    owner.slider_dfe1 = owner.make_slider("DFE Tap 1", -500, 500, round(owner.dfe_tap1_current * 1000))
    owner.slider_dfe2 = owner.make_slider("DFE Tap 2", -500, 500, round(owner.dfe_tap2_current * 1000))
    owner.slider_dfe3 = owner.make_slider("DFE Tap 3", -500, 500, round(owner.dfe_tap3_current * 1000))

    owner.slider_phase["edit"].set_range(0.0, (sampling_phase_count(SPB) - 1) / SPB, 3)
    owner.slider_ctle["edit"].set_range(0.0, 1.0, 3)
    owner.slider_dfe1["edit"].set_range(-0.5, 0.5, 3)
    owner.slider_dfe2["edit"].set_range(-0.5, 0.5, 3)
    owner.slider_dfe3["edit"].set_range(-0.5, 0.5, 3)

    set_tip(owner.slider_ctle["slider"], NRZ_TIPS["boost"])
    for index, row in enumerate((owner.slider_dfe1, owner.slider_dfe2, owner.slider_dfe3), start=1):
        set_tip(row["slider"], NRZ_TIPS[f"dfe{index}"])

    dfe_layout.addLayout(owner.slider_phase["layout"])
    owner.ctle_menu = CtleMenu(owner, owner.slider_ctle, owner.channel_menu)
    set_tip(owner.ctle_menu.auto_button, NRZ_TIPS["auto_ctle"])
    owner.ctle_menu.auto_button.clicked.connect(owner.on_auto_ctle)
    owner.ctle_menu.changed.connect(owner.on_ctle_menu_change)
    owner.ctle_menu.released.connect(owner.on_slider_released)
    ctle_layout.addWidget(owner.ctle_menu)
    dfe_layout.addLayout(owner.slider_dfe1["layout"])
    dfe_layout.addLayout(owner.slider_dfe2["layout"])
    dfe_layout.addLayout(owner.slider_dfe3["layout"])
    dfe_layout.addWidget(owner.btn_auto_dfe)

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

    # The analysis functions of the whole link. Those of one stage are among its controls. See fill_tool_buttons().
    owner.link_tools = QWidget()
    link_layout = QGridLayout(owner.link_tools)
    link_layout.setContentsMargins(0, 0, 0, 0)
    link_layout.setSpacing(4)

    owner.stage_chart = StageChart(owner.signal_chain.selected())
    owner.signal_chain.stage_selected.connect(owner.stage_chart.select)
    owner.signal_chain.add_button(_reset_menu(owner))
    owner.signal_chain.add_button(owner.btn_nrz_detail)

    # Above the plots
    owner.waveform_box = QCheckBox("Waveform")
    set_tip(owner.waveform_box, WAVEFORM_TIP)
    owner.waveform_box.setChecked(preferences().value(_WAVEFORM_PREFERENCE, "shown") != "hidden")
    owner.waveform_box.toggled.connect(lambda is_shown: _show_waveform(owner, is_shown))
    owner.rx_view_combo = ChoiceButtons(["Channel (Before RX EQ)", "CTLE", "DFE (Sample Margin)"], NRZ_TIPS["view"])
    owner.rx_view_combo.currentIndexChanged.connect(owner.on_rx_view_change)
    header = QWidget()
    view_layout = QHBoxLayout(header)
    view_layout.setContentsMargins(0, 0, 0, 0)
    view_layout.addWidget(link_label(QLabel("RX Eye/Wave View"), owner.rx_view_combo))
    view_layout.addWidget(owner.rx_view_combo)
    view_layout.addStretch()
    view_layout.addWidget(owner.waveform_box)

    owner.link_history = LinkHistory()
    link_eye = f"Eye Height at {target_name(DEFAULT_TARGET['NRZ'])}"
    owner.link_panel = LinkPanel(link_eye, owner.result_cards, owner.link_tools)
    owner.status_items[link_eye] = owner.link_panel.main.name_label, owner.link_panel.main.value_label
    owner.chain_column = arrange_chain_tab(
        owner.nrz_tab, owner.signal_chain, owner.stage_chart, header, (owner.eye_plot, owner.wave_plot), owner.link_panel,
    )
    if not owner.waveform_box.isChecked():
        owner.wave_plot.hide()
