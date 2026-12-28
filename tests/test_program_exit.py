"""Closing the program must not crash: Qt needs the application until every window is gone."""

import pytest
from PyQt5 import sip
from PyQt5.QtWidgets import QApplication

import main


def test_window_is_deleted_before_the_application(monkeypatch):
    windows, fonts = [], []

    class Window(main.OverviewSimulator):
        def __init__(self):
            assert fonts == [True]  # The sizes of the window depend on the font.
            super().__init__()
            windows.append(self)

    class Application:
        """Stands in for a new application, because only one can exist."""

        def __init__(self, _):
            pass

        def exec_(self):
            assert not sip.isdeleted(windows[0])
            windows[0].close()
            return 3

    monkeypatch.setattr(main, "OverviewSimulator", Window)
    monkeypatch.setattr(main, "QApplication", Application)
    monkeypatch.setattr(main, "enable_display_scaling", lambda: None)
    monkeypatch.setattr(main, "use_interface_font", lambda: fonts.append(True))
    assert QApplication.instance() is not None
    with pytest.raises(SystemExit) as stopped:
        main.main()
    assert stopped.value.code == 3
    assert sip.isdeleted(windows[0])
