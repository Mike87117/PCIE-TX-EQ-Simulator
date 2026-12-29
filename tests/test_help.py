"""Every function needs an explanation, in English and in Chinese."""

import ast
import pathlib
import re

import pytest
from PyQt5.QtCore import QLocale, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import (
    QAbstractButton, QAction, QApplication, QComboBox, QDialog, QLabel, QMenuBar, QMessageBox, QSlider, QTabBar,
    QTableWidget, QTableWidgetItem,
)

import main
from pcie_eq import help_zh
from pcie_eq.auto_advice import MORE_TAPS_ADVICE, describe_outdated
from pcie_eq.control_tips import (
    NRZ_DETAIL, NRZ_TIPS, PAM4_DETAIL, PAM4_TIPS, PART_COLUMN_TIPS, PART_TIPS,
)
from pcie_eq.gui import help_language
from pcie_eq.gui.answer_head import AnswerHead
from pcie_eq.gui.help_language import (
    CHINESE, ENGLISH, english_tip, explanation_label, language, link_label, load_language, save_language,
    set_language, set_tip, translate,
)
from pcie_eq.help_texts import (
    CHANNEL_CHART_TIP, CURSOR_TIP, EDIT_TIPS, FILE_TIPS, LINK_EYE_TIP, LINK_TIPS, MENU_DETAILS, NRZ_STATUS_TIPS,
    PAM4_STATUS_TIPS, WINDOW_SETUP,
)
from pcie_eq.help_zh import CHINESE_TEXTS, to_chinese
from pcie_eq.overview_texts import OVERVIEW_PLOTS
from pcie_eq.sweep_view import MISSING

CHINESE_CHARACTER = re.compile("[\u4e00-\u9fff]")


@pytest.fixture
def win():
    window = main.PCIeTxEqSimulator()
    window.show()
    QApplication.processEvents()
    yield window
    window.close()


def _own_widgets(window, kind):
    """The widgets of the program, without the parts of tables and bars, and without the menus of the plots."""
    windows = (window, *window.findChildren(QDialog))
    return [
        widget for widget in window.findChildren(kind)
        if widget.window() in windows and not isinstance(widget.parent(), (QTableWidget, QTabBar, QMenuBar))
    ]


def _build_dialogs(win):
    """Build the windows that are otherwise built when they are first shown, without starting their calculations."""
    for dialog in win.findChildren(QDialog):
        if dialog.layout() is None and hasattr(dialog, "_build"):
            dialog._build()


# ---------- Texts ----------

def test_the_feature_guide_describes_the_plots_of_the_usual_window():
    window = main.OverviewSimulator()
    plots = dict(next(entries for title, entries in window.help_window.sections if title == "Tabs and Plots"))
    assert OVERVIEW_PLOTS.keys() <= plots.keys()
    assert all(plots[name] == text for name, text in OVERVIEW_PLOTS.items())
    window.close()


def test_placeholders_of_the_translations_match():
    for english, chinese in CHINESE_TEXTS.items():
        assert CHINESE_CHARACTER.search(chinese), english
        count = english.count("{}")
        assert chinese.format(*["#"] * count).count("#") == count, english


def test_no_text_is_translated_twice():
    """Python keeps only the last one, so a change of the first would have no effect."""
    tree = ast.parse(pathlib.Path(help_zh.__file__).read_text(encoding="utf-8"))
    for table in (node for node in ast.walk(tree) if isinstance(node, ast.Dict)):
        keys = [ast.literal_eval(key) for key in table.keys]
        assert len(keys) == len(set(keys))


def test_details_name_every_channel_model(win, monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "exec_", lambda box: shown.append(box.informativeText()))
    combo = win.channel_menu.combo
    models = [combo.itemText(index).split(" (")[0] for index in range(combo.count())]
    win.on_toggle_nrz_detail()
    assert len(models) == 8 and all(f"- {model} " in shown[0] for model in models)


def test_every_shared_tip_has_a_translation():
    """The desktop program and the web page take these from the same place."""
    texts = [
        *NRZ_TIPS.values(), *PAM4_TIPS.values(), *PART_TIPS.values(), *PART_COLUMN_TIPS, *FILE_TIPS.values(),
        *EDIT_TIPS.values(), CHANNEL_CHART_TIP, CURSOR_TIP, MORE_TAPS_ADVICE, describe_outdated([0.1], [0.2]),
        NRZ_DETAIL, PAM4_DETAIL,
    ]
    assert [text for text in texts if not all(
        CHINESE_CHARACTER.search(line) for line in to_chinese(text).split("\n") if re.search("[a-z]{3}", line)
    )] == []


def test_every_text_in_the_code_has_a_translation():
    """Also texts that the other tests do not cause, such as warnings."""
    set_language(CHINESE)
    functions = ("set_tip", "translate", "explanation_label")
    missing = []
    for path in pathlib.Path("pcie_eq/gui").glob("*.py"):
        if path.name in ("help_language.py",):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or getattr(node.func, "id", "") not in functions:
                continue
            text = node.args[-1]
            if isinstance(text, ast.JoinedStr):
                text = "".join(part.value if isinstance(part, ast.Constant) else "7" for part in text.values)
                text = re.sub(r"\.7$", ".", text)  # An optional second line, which has its own translation.
            elif isinstance(text, ast.Constant):
                text = text.value
            else:
                continue  # Put together at run time. The tests with windows see these.
            if re.search("[a-z]{3}", text) and not CHINESE_CHARACTER.search(translate(text)):
                missing.append((path.name, text))
    assert missing == []


def test_parts_of_a_template_are_translated():
    set_language(CHINESE)
    text = translate(
        "The eye height at this phase is only 0.1. Auto would use the phase 0.5, where it is 0.2.\n"
        "Both are measured after a DFE with Auto taps and without noise and crosstalk. Click to use it."
    )
    assert "0.1" in text and "0.5" in text and "0.2" in text
    assert "a DFE with" not in text


def test_text_without_translation_stays_english():
    set_language(CHINESE)
    assert translate("Nobody translated this.") == "Nobody translated this."
    assert translate("") == ""


# ---------- Language of widgets ----------

def test_widgets_that_exist_change_their_language():
    english = "Search again with the present settings."
    label, combo, note, table = QLabel("Name"), QComboBox(), explanation_label(english), QTableWidget(1, 1)
    link_label(label, combo)
    set_tip(combo, english)  # After the link, because some tips are set later.
    table.setItem(0, 0, QTableWidgetItem("1"))
    table.setHorizontalHeaderItem(0, QTableWidgetItem("H"))
    set_tip(table.item(0, 0), english)
    set_tip(table.horizontalHeaderItem(0), english)

    def shown():
        return {
            label.toolTip(), combo.toolTip(), note.text(), table.item(0, 0).toolTip(),
            table.horizontalHeaderItem(0).toolTip(),
        }

    assert shown() == {english}
    set_language(CHINESE)
    assert shown() == {CHINESE_TEXTS[english]}
    assert english_tip(combo) == english
    set_language(ENGLISH)
    assert shown() == {english}
    assert label.text() == "Name"


def test_language_is_saved_and_loaded():
    set_language(CHINESE)
    save_language()
    set_language(ENGLISH)
    load_language()
    assert language() == CHINESE


@pytest.mark.parametrize("country, expected", [
    (QLocale.Taiwan, CHINESE), (QLocale.China, CHINESE), (QLocale.UnitedStates, ENGLISH),
])
def test_first_language_is_that_of_the_computer(monkeypatch, country, expected):
    name = QLocale.English if country == QLocale.UnitedStates else QLocale.Chinese
    monkeypatch.setattr(help_language.QLocale, "system", staticmethod(lambda: QLocale(name, country)))
    load_language()
    assert language() == expected


def test_damaged_preference_is_ignored(monkeypatch):
    help_language._settings().setValue("explanations", "??")
    monkeypatch.setattr(help_language.QLocale, "system", staticmethod(lambda: QLocale(QLocale.English)))
    load_language()
    assert language() == ENGLISH


# ---------- Main window ----------

def test_every_control_has_an_explanation(win):
    _build_dialogs(win)
    unexplained = [
        (type(widget).__name__, getattr(widget, "text", widget.objectName)())
        for kind in (QAbstractButton, QComboBox, QSlider) for widget in _own_widgets(win, kind)
        if widget.toolTip() == ""
    ]
    assert unexplained == []
    actions = [action for menu in win.menuBar().actions() for action in menu.menu().actions()]
    names = [
        action.text() for action in actions
        if not action.isSeparator() and not english_tip(action)
    ]
    assert names == []
    assert all(menu.menu().toolTipsVisible() for menu in win.menuBar().actions())


def test_chinese_reaches_every_window_and_leaves_the_names(win):
    _build_dialogs(win)

    def names():
        return [
            widget.text() for widget in (*_own_widgets(win, QAbstractButton), *_own_widgets(win, QLabel))
            if widget.property("englishText") is None and not isinstance(widget.parent().parent(), AnswerHead)
        ] + [action.text() for action in win.findChildren(QAction)]

    before = names()
    win.help_window.language_buttons[CHINESE].click()
    assert names() == before
    for head in win.findChildren(AnswerHead):
        assert CHINESE_CHARACTER.search(head.main_label.text())
    for widget in QApplication.allWidgets():
        text = widget.property("englishTip")
        if text and re.search("[a-z]{3}", text):
            assert CHINESE_CHARACTER.search(widget.toolTip()), text
        note = widget.property("englishText")
        if note:
            # Every line, because each can have its own translation.
            assert all(CHINESE_CHARACTER.search(line) for line in widget.text().split("\n") if line), note
    win.help_window.language_buttons[ENGLISH].click()
    assert not CHINESE_CHARACTER.search(win.preset_combo.toolTip())


def test_choosing_a_language_saves_it(win):
    win.help_window.language_buttons[CHINESE].click()
    set_language(ENGLISH)
    load_language()
    assert language() == CHINESE
    assert [name for name, button in win.help_window.language_buttons.items() if button.isChecked()] == [CHINESE]


def test_status_values_have_the_tip_of_their_label(win):
    nrz = NRZ_STATUS_TIPS | LINK_TIPS | {"Eye Height at 1e-12": LINK_EYE_TIP}
    for items, tips in ((win.status_items, nrz), (win.pam4_status_items, PAM4_STATUS_TIPS)):
        shown = [label for label, _ in items.values() if not label.isHidden()]
        assert len(shown) > 4
        for label in shown:
            assert english_tip(label.parentWidget()) == tips[label.text()], label.text()


def test_feature_guide_explains_everything_in_both_languages(win):
    win.action_feature_guide.trigger()
    assert win.help_window.isVisible()
    assert all(name and text for _, entries in win.help_window.sections for name, text in entries)
    _choose(win.help_window, "View Menu", "Statistical Eye")
    win.help_window.language_buttons[CHINESE].click()
    for title, entries in win.help_window.sections:
        assert CHINESE_CHARACTER.search(translate(title)) or title.startswith("NRZ: "), title
        for name, text in entries:
            assert CHINESE_CHARACTER.search(translate(text)), name


def _choose(guide, title, name):
    group = next(item for item in map(guide.list.topLevelItem, range(len(guide.sections))) if item.text(0) == title)
    guide.list.setCurrentItem(next(item for item in map(group.child, range(group.childCount())) if item.text(0) == name))


def test_feature_guide_shows_only_the_chosen_function(win):
    guide = win.help_window
    guide.show_window()
    assert "Open a group on the left" in guide.text.toPlainText()
    assert not any(guide.list.topLevelItem(index).isExpanded() for index in range(len(guide.sections)))
    _choose(guide, "View Menu", "Statistical Eye")
    shown = guide.text.toPlainText()
    assert shown.split("\n") == [
        "Statistical Eye", "Ctrl+E", english_tip(win.action_statistical_eye), *MENU_DETAILS["Statistical Eye"].split("\n"),
    ]
    _choose(guide, "NRZ: Sampling / DFE", "Auto DFE")
    assert english_tip(win.btn_auto_dfe).split("\n")[0] in guide.text.toPlainText()
    assert "Statistical Eye" not in guide.text.toPlainText()
    win.help_window.language_buttons[CHINESE].click()  # The chosen function stays.
    shown = guide.text.toPlainText()
    assert shown.startswith("Auto DFE") and translate(english_tip(win.btn_auto_dfe)).split("\n")[0] in shown


def test_every_entry_of_the_guide_shows_its_own_explanation(win):
    guide = win.help_window
    for index, (_title, entries) in enumerate(guide.sections):
        for row, (_name, text) in enumerate(entries):
            guide.list.setCurrentItem(guide.list.topLevelItem(index).child(row))
            assert text.split("\n")[0] in guide.text.toPlainText()


def test_a_click_opens_and_closes_a_group(win):
    guide = win.help_window
    guide.show_window()
    group = guide.list.topLevelItem(2)
    for expanded in (True, False):
        position = guide.list.visualItemRect(group).center()
        QTest.mouseClick(guide.list.viewport(), Qt.LeftButton, pos=position)
        assert group.isExpanded() == expanded


def test_feature_guide_does_not_keep_temporary_hints(win):
    """It is made before the Auto buttons can show a reason."""
    texts = [text for _, entries in win.help_window.sections for _, text in entries]
    assert not any("It would now choose" in text or "Click to use it" in text for text in texts)


def test_start_uses_the_saved_language(monkeypatch):
    help_language._settings().setValue("explanations", CHINESE)
    seen = []
    monkeypatch.setattr(main, "OverviewSimulator", lambda: seen.append(language()))
    monkeypatch.setattr(main, "QApplication", lambda arguments: QApplication.instance())
    with pytest.raises(AttributeError):
        main.main()  # The stand-in has no show().
    assert seen == [CHINESE]


@pytest.mark.parametrize("tab", [0, 1])
@pytest.mark.parametrize("name", WINDOW_SETUP)
def test_a_window_says_only_what_to_select_and_the_guide_explains_it(win, name, tab):
    win.tabs.setCurrentIndex(tab)
    action = next(action for action in win.findChildren(QAction) if _name(action) == name)
    action.trigger()
    window = next(dialog for dialog in win.findChildren(QDialog) if dialog.isVisible())
    # The only explanation. The other labels are for results, or say that something is missing.
    explanations = [
        label.property("englishText") for label in window.findChildren(QLabel)
        if label.property("englishText") in {*WINDOW_SETUP.values(), *MENU_DETAILS[name].split("\n")}
    ]
    assert explanations == [WINDOW_SETUP[name]]

    _choose(win.help_window, "View Menu", name)  # Before the change, because the titles are translated too.
    set_language(CHINESE)
    assert CHINESE_TEXTS[WINDOW_SETUP[name]] in [label.text() for label in window.findChildren(QLabel)]
    lines = [translate(line) for line in f"{english_tip(action)}\n{MENU_DETAILS[name]}".split("\n")]
    assert all(CHINESE_CHARACTER.search(line) for line in lines)
    shown = win.help_window.text.toPlainText()
    assert all(line in shown for line in lines)


def _name(action):
    return action.text().replace("&", "").removesuffix("...")


def test_every_window_of_the_view_menu_has_a_setup_and_details(win):
    menu = next(action.menu() for action in win.menuBar().actions() if _name(action) == "View")
    names = [_name(action) for action in menu.actions() if not action.isSeparator() and not action.isCheckable()]
    assert names == list(WINDOW_SETUP) == list(MENU_DETAILS)


@pytest.mark.parametrize("action", ["action_parameter_sweep", "action_compare_rates"])
def test_a_window_tells_that_the_channel_does_not_fit(win, action):
    """The default channel is not a lossy line."""
    getattr(win, action).trigger()
    window = next(dialog for dialog in win.findChildren(QDialog) if dialog.isVisible())
    if action == "action_parameter_sweep":
        window.setting_combo.setCurrentText("Line Loss")

    def shown():
        return "\n".join(label.text() for label in window.findChildren(QLabel) if label.isVisible())

    for _ in range(200):  # The window calculates in the background.
        if "not a lossy line" in shown():
            break
        QTest.qWait(50)
    assert "not a lossy line" in shown()
    set_language(CHINESE)
    assert "\u4e0d\u662f Lossy Line" in shown() and "not a lossy line" not in shown()


def test_every_missing_setting_has_a_translation():
    set_language(CHINESE)
    assert all(CHINESE_CHARACTER.search(translate(text)) for text in MISSING.values())
