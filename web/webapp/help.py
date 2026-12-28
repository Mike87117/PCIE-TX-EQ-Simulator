"""The explanations of the page, in English and in Chinese. Most of them are those of the desktop program."""

import re

from pcie_eq.control_tips import (
    NRZ_DETAIL, NRZ_TIPS, PAM4_DETAIL, PAM4_TIPS, PART_COLUMN_TIPS, PART_TIPS,
)
from pcie_eq.help_texts import (
    CHANNEL_CHART_TIP, CURSOR_TIP, EDIT_TIPS, FILE_TIPS, MENU_DETAILS, MENU_TIPS, NRZ_STATUS_TIPS, PAM4_MIN_EYE_TIP, PAM4_STATUS_TIPS,
    PAM4_TIME_TIP, PARTS_DETAILS, PLOT_TEXTS, TABS_TIP,
)
from pcie_eq.help_zh import to_chinese

__all__ = ["HEADER_TIPS", "PARTS_HELP", "RANGE", "TIPS", "RESULT_TIPS", "bilingual", "build_guide", "spoken"]

# What is different on the page, with its translation.
_INTRODUCTION = (
    "Open a group in the list and choose a function to see its explanation here.\n"
    "Outside of this window, keep the mouse over a control or its name to see the same explanation. "
    "On a touch screen, tap the name."
)
_FILE = "The file is only read in your browser, and not sent anywhere."
_NEW_WAVEFORM = "Draws new random bits, and returns to the Random pattern."
_EYE_HEIGHT = (
    "The gap between the samples of sent ones and sent zeros at the sampling phase. 0 or less means that the eye is closed.\n"
    "It leaves out the worst 5% of each group, so an open eye can still have a few wrong bits."
)
_TAPS = "Transmitter taps in use. C0 is what the other taps leave of the full level."
_EXAMPLE = (
    "Replace all parts with an example. It has the largest loss that a link of this PCIe generation may have.\n"
    "The name of the example is shown until you change a part. Undo brings your parts back."
)
_DOWNLOAD = "The browser saves it like any other download."
_BOTH_WAYS = "The page and the desktop program can open each other's files."
_UNDO_KEY, _REDO_KEY = "Ctrl+Z does the same.", "Ctrl+Y does the same."
_HEADER_TITLE = "Settings Files, Report and Undo"
_PARTS_SETUP = "List the parts from the transmitter (top) to the receiver (bottom)."
_ADD = "Add a part at the end of the list. Move it with the arrow."
_PART_FILE = "Use a .s2p or .s4p file for this part, instead of its loss, impedance and delay."
_PART_LINE = "Use loss, impedance and delay for this part again."
_PART_UP = "Move this part towards the transmitter."
_PART_DELETE = "Delete this part."
_VIEW_TITLE = "View: Windows"
_VIEW = "Opens a list of windows with further results. A window takes the place of the plots until you close it."
_CHINESE = {
    _INTRODUCTION: (
        "點開清單裡的分類，再選一個功能，這裡就會顯示它的說明。\n"
        "在這個視窗以外，把滑鼠停在控制項或它的名稱上，也會顯示相同的說明。觸控螢幕請點名稱。"
    ),
    _FILE: "檔案只在你的瀏覽器裡讀取，不會傳到任何地方。",
    _NEW_WAVEFORM: "產生新的隨機 bit，並回到 Random pattern。",
    _EYE_HEIGHT: (
        "在 sampling phase，送出 1 和送出 0 的取樣點之間的空隙。0 以下代表 eye 已經閉合。\n"
        "每一組最差的 5% 不列入計算，所以 eye 打開時仍可能有少數錯誤的 bit。"
    ),
    _TAPS: "目前使用的發送端 tap。C0 是其他 tap 用掉之後剩下的部分。",
    _EXAMPLE: (
        "用範例取代所有的部分。範例的 loss 是該代 PCIe 允許的上限。\n"
        "選完會顯示範例的名稱，直到你改動任何一段。按 Undo 可以恢復原本的內容。"
    ),
    _DOWNLOAD: "瀏覽器會像一般下載一樣儲存檔案。",
    _BOTH_WAYS: "網頁和桌面版存的檔案可以互相開啟。",
    _UNDO_KEY: "也可以按 Ctrl+Z。",
    _REDO_KEY: "也可以按 Ctrl+Y。",
    _HEADER_TITLE: "設定檔、報告和 Undo",
    _PARTS_SETUP: "從發送端（最上面）到接收端（最下面）依序列出每一段。",
    _ADD: "在清單最後加上一段，再用箭頭移動位置。",
    _PART_FILE: "這一段改用 .s2p 或 .s4p 檔案，取代 loss、impedance 和 delay。",
    _PART_LINE: "這一段改回使用 loss、impedance 和 delay。",
    _PART_UP: "把這一段往發送端移動。",
    _PART_DELETE: "刪除這一段。",
    _VIEW_TITLE: "View：其他視窗",
    _VIEW: "打開視窗清單，查看更多結果。視窗會取代眼圖和波形的位置，直到你關閉它。",
    "The swing and the limits are saved in the settings file. The unit is kept for the next start.": (
        "TX Swing 和合格線會存進設定檔。單位會保留到網頁關閉或重新整理為止。"
    ),
    "Relative: voltages are parts of the full transmitter level, and times are parts of a UI.": (
        "Relative：電壓以發送端的最大電壓為 1，時間以 UI 表示。"
    ),
    "mV and ps: as on an oscilloscope.": "mV and ps：和示波器一樣的單位。",
    "The settings have changed. Press Search Again.": "設定已經改變，請按 Search Again。",
    "The settings have changed. Press Calculate.": "設定已經改變，請按 Calculate。",
    "Buttons": "按鈕",
    "NRZ: Results": "NRZ：眼圖下方的數值",
    "PAM4: Results": "PAM4：眼圖下方的數值",
}
# A line break inside of a sentence only keeps a tooltip of the desktop program narrow. A browser breaks lines itself.
# The page has no main window and no menu bar. The keys stand for what the desktop program has.
_PAGE_WORDS = (
    ("RX Eye/Wave View of the main window", "RX View"), ("its RX Eye/Wave View", "RX View"), ("RX Eye/Wave View", "RX View"),
    ("the main window", "the page"), ("in the page", "on the page"), ("In the page", "On the page"), ("View > ", ""),
    ("The selected row", "The bold row"), ("Data rate there", "Data Rate there"),
    ("The unit is kept for the next start.", "The unit stays until the page is closed or reloaded."),
)
_PAGE_WORDS_CHINESE = (
    ("在主視窗的 RX Eye/Wave View", "在 RX View"), ("RX Eye/Wave View", "RX View"), ("在主視窗", "在頁面上"),
    ("主視窗的", "頁面上的"), ("主視窗", "頁面"), ("選取的那一列", "粗體的那一列"), ("View > ", ""), ("Data rate", "Data Rate"),
)
_BREAK = re.compile(r"(?<=[^\n.:。：])\n(?=[^\n-])")

RANGE = "Allowed range: {} to {}"
_FILES = {name: f"{NRZ_TIPS[name]}\n{_FILE}" for name in ("csv", "s21")}
_COMMON = _FILES | {"view_channel": CHANNEL_CHART_TIP}
TIPS = {
    "nrz": NRZ_TIPS | _COMMON | {"new_waveform": _NEW_WAVEFORM},
    "pam4": PAM4_TIPS | _COMMON,
}
RESULT_TIPS = {
    "nrz": {
        "Eye Height": _EYE_HEIGHT, "Center Spread": PAM4_STATUS_TIPS["Spread:"], "Pre / De": NRZ_STATUS_TIPS["Pre/De:"],
        "C-1 / C0 / C+1": _TAPS, "Wrong Bits": NRZ_STATUS_TIPS["Errors:"],
    },
    "pam4": {
        "Min Eye": PAM4_MIN_EYE_TIP, "Upper / Middle / Lower": PAM4_STATUS_TIPS["U/M/L:"],
        "Center Spread": PAM4_STATUS_TIPS["Spread:"], "Symbol / Bit Errors": PAM4_STATUS_TIPS["Sym / Bit Errors:"],
        "Sampling Phase": PAM4_TIME_TIP, "C-2 / C-1 / C0 / C+1": _TAPS,
    },
}


def bilingual(text):
    """Return the English text and its translation, as paragraphs."""
    english, chinese = spoken(text)
    return [_BREAK.sub(" ", english), _BREAK.sub("", chinese)]


def spoken(text):
    """Return the English text and its translation, with the names that things have on the page."""
    chinese = "\n".join(_translate(part) for part in _parts(text))
    return [_replace(text, _PAGE_WORDS), _replace(chinese, _PAGE_WORDS_CHINESE)]


def _translate(text):
    if text in _CHINESE:
        return _CHINESE[text]
    chinese = to_chinese(text)
    if chinese != text and not any(line in _CHINESE for line in text.split("\n")):
        return chinese
    return "\n".join(_CHINESE.get(line) or to_chinese(line) for line in text.split("\n"))


def _replace(text, pairs):
    for old, new in pairs:
        text = text.replace(old, new)
    return text


def _parts(text):
    """Split off a line of this file at the end of a text of the desktop program."""
    return [text.removesuffix(f"\n{_FILE}"), _FILE] if text.endswith(f"\n{_FILE}") else [text]


# The buttons at the top of the page.
HEADER_TIPS = {name: bilingual("\n".join(texts)) for name, texts in {
    "Open Settings": (FILE_TIPS["Open Settings"], _BOTH_WAYS, _FILE),
    "Save Settings": (FILE_TIPS["Save Settings"], _BOTH_WAYS, _DOWNLOAD),
    "Export Report": (FILE_TIPS["Export Report"], _DOWNLOAD),
    "Undo": (EDIT_TIPS["Undo"], _UNDO_KEY),
    "Redo": (EDIT_TIPS["Redo"], _REDO_KEY),
}.items()}


# The window of Cascaded Parts. The other names are those of its actions and values.
PARTS_HELP = {
    "setup": bilingual(_PARTS_SETUP),
    "columns": [bilingual(tip) for tip in PART_COLUMN_TIPS],
    "example": bilingual(_EXAMPLE),
    "add": bilingual(_ADD),
    "file": bilingual(f"{_PART_FILE}\n{_FILE}"),
    "line": bilingual(_PART_LINE),
    "up": bilingual(_PART_UP),
    "delete": bilingual(_PART_DELETE),
    **{name: bilingual(PART_TIPS[name]) for name in ("loss_frequency_ghz", "termination_ohm")},
}


def _entries(described):
    """Return the title and the (name, explanation) pairs of each group of controls of a tab."""
    groups = []
    for group in described["groups"]:
        entries = []
        for row in group["rows"]:
            if row["kind"] == "buttons":
                entries += [[label, tip] for _, label, tip in row["actions"]]
            elif row["tip"]:
                entries.append([row["label"], row["tip"]])
            if row.get("auto"):
                entries.append([f"{row['label']}: Auto", row["auto_tip"]])
        groups.append((group["title"] or "Buttons", entries))
    return groups


def _window_entries():
    """Return the entries of the View list, with how to use and to read each window."""
    texts = {name: "\n".join(filter(None, (tip, MENU_DETAILS.get(name)))) for name, tip in MENU_TIPS.items()}
    return [["View", bilingual(_VIEW)], *([name, bilingual(text)] for name, text in texts.items())]


def build_guide(tabs):
    """Return the introduction and the groups of the Feature Guide from the descriptions of the tabs."""
    nrz, pam4 = _entries(tabs["nrz"]), _entries(tabs["pam4"])
    known = [entry for _, entries in nrz for entry in entries]
    for _, entries in nrz:
        for entry in entries:
            if entry[0] == "Edit Parts":
                entry[1] = bilingual(f"{NRZ_TIPS['parts']}\n{PARTS_DETAILS}")
            if entry[0] == "View Channel":
                entry[1] = [f"{tip}{stop}\n{more}" for tip, stop, more in zip(entry[1], ".。", bilingual(CURSOR_TIP))]
    plots = dict(PLOT_TEXTS)
    return {
        "introduction": bilingual(_INTRODUCTION),
        "groups": [
            [bilingual("Tabs and Plots"), [
                ["NRZ / PAM4", bilingual(TABS_TIP)],
                *([name, bilingual(plots[name])] for name in ("Waveform", "Eye Diagram", "DFE View", "Auto !")),
                ["NRZ: Details", bilingual(NRZ_DETAIL)], ["PAM4: Details", bilingual(PAM4_DETAIL)],
            ]],
            [bilingual(_HEADER_TITLE), [[name, tip] for name, tip in HEADER_TIPS.items()]],
            [bilingual(_VIEW_TITLE), _window_entries()],
            *([[f"NRZ: {title}", f"NRZ：{_CHINESE.get(title, title)}"], entries] for title, entries in nrz),
            [bilingual("PAM4: Differences from NRZ"), [
                entry for _, entries in pam4 for entry in entries if entry not in known and entry[0] not in ("Edit Parts", "View Channel")
            ]],
            *([bilingual(f"{name}: Results"), [[label, bilingual(tip)] for label, tip in RESULT_TIPS[tab].items()]]
              for name, tab in (("NRZ", "nrz"), ("PAM4", "pam4"))),
        ],
    }
