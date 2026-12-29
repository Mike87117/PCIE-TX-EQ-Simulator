"""Help menu: a window that explains every function, in a language that is chosen there."""

from html import escape

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog, QHBoxLayout, QRadioButton, QSplitter, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from pcie_eq.gui.help_language import (
    CHINESE, ENGLISH, english_tip, language, save_language, set_language, set_tip, translate,
)
from pcie_eq.help_texts import (
    INTRODUCTION, LINK_EYE_TIP, LINK_TIPS, NRZ_STATUS_TIPS, PAM4_STATUS_TIPS, PARTS_DETAILS, PIN_TIP, PLOT_TEXTS,
    STAGE_PLOT_TIP, STAGE_TIPS, TABS_TIP, WAVEFORM_TIP,
)
from pcie_eq.gui.screen_fit import resize_within_screen

__all__ = ["HelpWindow", "build_help_menu"]

TITLE = "Feature Guide"


def _tips(*controls):
    # The parts need more words than fit into a tooltip.
    return [
        (name, english_tip(control) + (f"\n{PARTS_DETAILS}" if name == "Edit Parts" else "")) for name, control in controls
    ]


def _menu_section(window, menu):
    """Return the title of a menu, and the name with the shortcut and the explanation of each action."""
    entries = []
    for action in menu.actions():
        if not action.isSeparator():
            name = action.text().replace("&", "").removesuffix("...")
            text = "\n".join(filter(None, (english_tip(action), window.window_details(name))))
            entries.append((f"{name}\n{action.shortcut().toString()}", text))
    return f"{menu.title().replace('&', '')} Menu", entries


def _usual_screen(window):
    """What only the usual arrangement of the tabs has."""
    return [
        ("Signal Chain", [
            *STAGE_TIPS.items(), ("Pin", PIN_TIP), ("Stage Plot", STAGE_PLOT_TIP),
            ("RX Eye/Wave View", english_tip(window.rx_view_combo)),
            ("Waveform", WAVEFORM_TIP), *_tips(("Detail", window.btn_nrz_detail)),
        ]),
        ("NRZ: Whole Link", [(window.link_panel.main.name_label.text(), LINK_EYE_TIP), *LINK_TIPS.items()]),
        ("PAM4: Status Panel", [(label.rstrip(":"), text) for label, text in PAM4_STATUS_TIPS.items()]),
    ]


def _sections(window, screen):
    """Return (title, [(name, English explanation)]) of every group of functions."""
    channel, pam4_channel, ctle = window.channel_menu, window.pam4_channel_menu, window.ctle_menu
    return [
        *(_menu_section(window, action.menu()) for action in window.menuBar().actions()),
        ("Tabs and Plots", [("NRZ / PAM4", TABS_TIP), *((name, window.plot_help(name, text)) for name, text in PLOT_TEXTS)]),
        *screen,
        ("NRZ: Reset", _tips(
            ("Reset to TX EQ", window.action_reset_no_eq), ("Reset Channel", window.action_reset_channel),
            ("Reset RX EQ", window.action_reset_rx), ("Reset All", window.action_reset_all),
        )),
        ("NRZ: TX EQ", _tips(
            ("PCIe Preset", window.preset_combo), ("C-1", window.slider_cm1["slider"]), ("C+1", window.slider_cp1["slider"]),
            ("Test Pattern", window.pattern_combo), ("Generate New Waveform", window.btn_new_wave),
        )),
        ("NRZ: Channel", _tips(
            ("Channel Model", channel.combo), ("Data rate", channel.rate_combo), ("View Channel", channel.chart_button),
            ("Low-pass Alpha", window.slider_alpha["slider"]),
            ("Loss (dB)", channel.loss_row["slider"]), ("Keep Line", channel.keep_box),
            ("Reflection", channel.strength_row["slider"]), ("Refl. Delay (UI)", channel.delay_row["slider"]),
            ("Load CSV", channel.load_button), ("Load S-params", channel.s21_button), ("Port Pairs", channel.pairs_combo),
            ("Edit Parts", channel.parts_button),
        )),
        ("NRZ: Noise / Jitter", _tips(
            ("Noise (RMS)", window.slider_noise["slider"]), ("Jitter (UI RMS)", window.slider_jitter["slider"]),
            ("DJ (UI p-p)", window.slider_dj["slider"]), ("DCD (UI p-p)", window.slider_dcd["slider"]),
            ("Crosstalk", window.crosstalk_menu.combo), ("Crosstalk Strength", window.crosstalk_menu.strength_row["slider"]),
        )),
        ("NRZ: CTLE", _tips(
            ("CTLE Type", ctle.combo), ("CTLE Boost", window.slider_ctle["slider"]),
            ("CTLE Adc (dB)", ctle.adc_row["slider"]), ("CTLE Adc: Auto", ctle.auto_button),
        )),
        ("NRZ: Sampling / DFE", _tips(
            ("Sample Phase (UI)", window.slider_phase["slider"]), ("Sample Phase: Auto", window.btn_auto_phase),
            ("DFE Tap 1", window.slider_dfe1["slider"]), ("DFE Tap 2", window.slider_dfe2["slider"]),
            ("DFE Tap 3", window.slider_dfe3["slider"]), ("Auto DFE", window.btn_auto_dfe),
        )),
        ("NRZ: TX EQ Results", [(name, NRZ_STATUS_TIPS[name]) for name in ("Pre / De", "C0")]),
        ("PAM4: Differences from NRZ", _tips(*((name, control) for name, control in (
            ("Gen6 Preset", window.gen6_preset_combo), ("PAM4 Eye Mode", window.pam4_eye_mode_combo),
            ("New PAM4 Wave", window.btn_pam4_new_wave), ("Reset EQ", window.btn_pam4_reset_eq),
            ("Reset CH", window.btn_pam4_reset_channel), ("Detail", window.btn_pam4_detail),
            ("C-2", window.pam4_slider_cm2["slider"]), ("C-1", window.pam4_slider_cm1["slider"]),
            ("C+1", window.pam4_slider_cp1["slider"]), ("Data rate", pam4_channel.rate_combo),
            ("Noise (RMS)", window.pam4_slider_noise["slider"]), ("RX Eye/Wave View", window.pam4_rx_view_combo),
            ("Reset RX EQ", window.btn_pam4_reset_rx), ("Auto DFE", window.btn_pam4_auto_dfe),
            ("CTLE Adc: Auto", window.pam4_ctle_menu.auto_button), ("DFE Taps", window.pam4_tap_count_combo),
            ("DFE Tap 1", window.pam4_slider_dfe[0]["slider"]),
        ) if not window.is_out_of_sight(control)))),
    ]


def _lines(text):
    return escape(text).replace("\n", "<br>")


class HelpWindow(QDialog):
    """A list of all functions. The explanation of the selected one is shown next to it."""

    def __init__(self, main_window, sections):
        super().__init__(main_window)
        self.setWindowTitle(TITLE)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        font = self.font()  # One size larger, because there is more to read.
        font.setPointSize(font.pointSize() + 1)
        self.setFont(font)
        self.sections = sections
        self.list = QTreeWidget()
        self.list.setHeaderHidden(True)
        self.list.setExpandsOnDoubleClick(False)  # One click is enough, see _on_click().
        for title, entries in sections:
            group = QTreeWidgetItem(self.list, [title])
            for name, _text in entries:
                QTreeWidgetItem(group, [name.split("\n")[0]])
        self.text = QTextBrowser()
        self.text.document().setDocumentMargin(16)
        splitter = QSplitter()
        splitter.addWidget(self.list)
        splitter.addWidget(self.text)
        splitter.setChildrenCollapsible(False)
        splitter.setSizes([290, 530])
        language_row = QHBoxLayout()
        language_row.addStretch()
        self.language_buttons = {}
        for name, text in ((ENGLISH, "English"), (CHINESE, "中文")):
            button = QRadioButton(text)
            button.setChecked(name == language())
            button.clicked.connect(lambda _checked, name=name: _choose_language(name))
            set_tip(button, "Language of all explanations, also of those in the main window. It is kept for the next start.")
            language_row.addWidget(button)
            self.language_buttons[name] = button
        layout = QVBoxLayout(self)
        layout.addLayout(language_row)
        layout.addWidget(splitter, 1)
        self.on_language_changed()
        self.list.currentItemChanged.connect(self._show_entry)
        self.list.itemClicked.connect(self._on_click)
        resize_within_screen(self, 840, 520, main_window.screen())

    def show_window(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.list.setFocus()

    def _on_click(self, item):
        if item.parent() is None:
            item.setExpanded(not item.isExpanded())

    def _show_entry(self):
        item = self.list.currentItem()
        if item is None or item.parent() is None:
            self.text.setHtml(f"<p style='line-height: 140%'>{_lines(translate(INTRODUCTION))}</p>")
            return
        group = item.parent()
        _title, entries = self.sections[self.list.indexOfTopLevelItem(group)]
        name, text = entries[group.indexOfChild(item)]
        name, _, shortcut = name.partition("\n")
        self.text.setHtml(
            f"<h2>{_lines(name)}</h2>" + (f"<p style='color: gray'>{_lines(shortcut)}</p>" if shortcut else "")
            + f"<p style='line-height: 140%'>{_lines(translate(text))}</p>"
        )

    def on_language_changed(self):
        self.language_buttons[language()].setChecked(True)
        for index, (title, _entries) in enumerate(self.sections):
            self.list.topLevelItem(index).setText(0, translate(title))
        self._show_entry()


def _choose_language(name):
    set_language(name)
    save_language()


def build_help_menu(window, screen=None):
    """
    Call this after everything else is built, because it collects the explanations.

    screen: The sections about the arrangement of the tabs, if it is not the usual one.
    """
    window.help_window = HelpWindow(window, _sections(window, screen or _usual_screen(window)))
    menu = window.menuBar().addMenu("&Help")
    menu.setToolTipsVisible(True)
    window.action_feature_guide = menu.addAction(f"&{TITLE}...", window.help_window.show_window, "F1")
    set_tip(window.action_feature_guide, "Open a list of all functions, with an explanation of each.")
