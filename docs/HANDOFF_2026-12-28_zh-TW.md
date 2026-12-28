# 交接文件（2026-12-28）

寫給接手開發的人。這份取代 12 月 25 日的舊交接文件。

## 先看這裡

**正在做：把桌面版（EXE）的介面改成「訊號流程式」。** NRZ 分頁已完成，PAM4 分頁和分析視窗還沒開始。

| 項目 | 狀態 |
|---|---|
| 分支 | `feat/signal-chain-layout`，從 `main` 的 `6814ec1`（[PR 165](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/pull/165)）分出 |
| 改動 | 已 commit 在這個分支。有沒有 push 和開 PR，以 GitHub 為準 |
| 測試 | 2083 項全部通過（本機 Python 3.12）。還沒經過 CI |
| `dist` 裡的 EXE | 是 `main` 的版本，**不含新介面** |

想看目前的樣子：

```powershell
.venv-build\Scripts\python main.py
```

### 專案擁有者的決定

- 網頁版已合併，但**先不公開**。先完成桌面版的介面改版。
- 改版順序：NRZ 分頁 → PAM4 分頁 → 分析視窗。計算、設定檔格式和按鈕的英文名稱都不變。
- NRZ 的最後一版（One Bit 圖縮小、右邊加上 **Whole Link**）還沒得到確認。**開始做 PAM4 前先問。**
- commit、push、開 PR、合併和打包，都等擁有者開口才做。

## NRZ 分頁的新版面

```text
[TX EQ] → [Channel] → [Noise / Jitter] → [CTLE] → [Sampling / DFE]   [Reset ▾] [Detail]
┌ 選取那一級的控制項 ┬ One Bit：這一級的效果 ┬ Whole Link：量測結果、分析按鈕 ┐
├ Waveform 開關      ┼ RX Eye/Wave View ─────┴────────────────────────────────┤
└ 波形               ┴ 眼圖 ──────────────────────────────────────────────────┘
```

擁有者對版面的意見，做 PAM4 時也適用：

| 意見 | 目前的做法 |
|---|---|
| 功能全混在左下角，很雜亂 | 只和某一級有關的分析放在那一級的控制項下方，其他的放在 **Whole Link** |
| Reset 放在那裡很奇怪 | 所有重設收進右上角的 **Reset** 選單 |
| 左邊拉桿區很空 | 旁邊放 One Bit 圖，顯示這一級的效果 |
| 版面很亂 | 上下兩排的邊緣對齊。切換各級時，位置和大小都不變 |
| One Bit 圖太大，右半邊沒用到 | 平常只畫到 4 UI。有反射或長拖尾時才延長，最多 8 UI |

其他行為：

- **Pin** 讓一級一直顯示。預設視窗（1280×850）放不下時，One Bit 圖會隱藏；固定更多級時，上排可以左右捲動。
- 取消 **Waveform** 後，眼圖佔滿下排。
- **Pin** 和 **Waveform** 的選擇會保留到下次啟動，但不寫進設定檔。

### 程式在哪裡

新檔案都在 `pcie_eq/gui/`，只有 `stage_view.py` 在 `pcie_eq/`。

| 檔案 | 內容 |
|---|---|
| `signal_chain.py` | 最上面那一排、各級的控制項面板和 Pin |
| `tab_layout.py` | `arrange_chain_tab()` 排版，`StageArea` 分配上排寬度。舊的 `arrange_tab()` 只剩 PAM4 在用 |
| `stage_view.py` | One Bit 圖的計算，不依賴 Qt |
| `stage_chart.py` | 畫 One Bit 圖 |
| `result_cards.py` | 量測結果和 `LinkPanel`（Whole Link） |
| `tool_buttons.py` | 和選單項目做同一件事的按鈕，由 `window.py` 的 `fill_tool_buttons()` 放到各處 |
| `choice_buttons.py` | 取代下拉選單的並排按鈕，用在 RX Eye/Wave View |
| `theme.py` | 顏色和樣式 |

對應的測試是 `tests/test_signal_chain.py` 和 `tests/test_stage_view.py`。

## 下一步

1. **確認 NRZ 版面。** 有意見就先改。
2. **NRZ 先開一個 PR。** 改動已經很多，建議 PAM4 另外做。這一點還沒問過擁有者。
3. **PAM4 分頁改成同樣的版面**（見下表）。
4. **分析視窗**改成一致的樣式，並重新產生它們的截圖。
5. 介面完成後，再問網頁版要不要公開、要不要跟著改版。網頁現在沒有訊號流程、One Bit 圖和 Whole Link。

PAM4 和 NRZ 不同、要先想好的地方：

| 差異 | 要處理的事 |
|---|---|
| TX 多一個 C-2，共 4 個 tap | `take_stage_view()` 現在只收 NRZ 設定，需要 PAM4 的版本 |
| DFE 有 3 或 16 個 tap | One Bit 圖的 DFE 要能顯示到 16 UI，但目前最多算到 8 UI。延長 `LAST_UI` 時，雜訊圖的重複間隔 `_PERIOD`（13 UI）也要加大，否則前後兩次會重疊。第 4 到 16 個 tap 沒有拉桿 |
| 狀態列有 8 個數值 | 決定哪些放進 **Whole Link**，哪些像 NRZ 的 Pre / De 一樣放在各級裡 |
| 有兩種眼圖模式 | 決定 raw / common `t_center` 的選擇放在哪裡 |
| 有 **PAM4 Error Bursts** | 需要一個按鈕 |
| 重設按鈕有三個 | 收進 **Reset** 選單。每個動作先呼叫 `undo_history.begin_step`，否則會和前一個改動併成同一步復原 |

`SignalChain`、`StageArea`、`LinkPanel`、`ResultCards` 和 `ToolButton` 可以直接共用。`StageChart` 的畫法可以共用，但它呼叫的是 NRZ 的 `take_stage_view()`。
PAM4 換完後，檢查 `arrange_tab()` 和 `StatusPanel` 是否還有人用，沒有就刪除。

### 其他已知的事項

| 事項 | 說明 |
|---|---|
| 損耗大時眼圖很扁 | NRZ 眼圖的縱軸至少 ±1.43，PAM4 至少 ±1.4（`pam4_y_limit()`）。DFE 圖已經會跟著訊號大小調整。還沒決定要不要改 |
| 視窗很矮時圖會變扁 | 高度約 660 時，波形和眼圖各約 250 像素高 |
| 反射超過 8 UI | 反射延遲最多可以設 16 UI，但 One Bit 圖最多畫到 8 UI |
| 沒有真實的 `.s2p` / `.s4p` 檔可以測試 | 目前用產生的檔案測試 |
| 舊的 issue | [48](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/issues/48) 和 [71](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/issues/71) 還開著，內容早已過時 |
| 沒有 LICENSE 檔 | 專案是公開的，還沒決定授權方式 |

## 從 12 月 25 日到現在完成的功能

都已合併到 `main`：

| PR | 內容 |
|---|---|
| [157](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/pull/157) | 每個功能的中英文說明，以及新的 DFE 圖 |
| [158](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/pull/158) | 修正程式碼審查找到的問題 |
| [159](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/pull/159) | mV / ps 單位和眼圖合格線 |
| [160](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/pull/160) | HTML 操作手冊 |
| [161](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/pull/161) | Impedance Profile（TDR） |
| [162](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/pull/162) | Cascaded Parts |
| [163](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/pull/163) | RJ、DJ、DCD 和 Jitter Breakdown |
| [164](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/pull/164) | 換成清楚的字型 |
| [165](https://github.com/Mike87117/PCIE-TX-EQ-Simulator/pull/165) | 網頁版，功能和桌面版相同 |

## 不要改的設計

- **NRZ 發送端在有 preshoot 時會超過滿刻度**（`tx_eq_levels()`，Preset 9 的峰值約 1.5）。擁有者確認過這是刻意的設計，不是錯誤。
- **這是教學模型，不是合規測試。** 畫面、報告和文件都要保留這個說明。資料來源要寫清楚，沒有查到的要寫成假設。

## 寫介面和說明的原則

這些來自擁有者的回饋：

- 畫面要整齊，不要把所有東西放在同一頁，也不要留大片空白。
- 按鈕、控制項、結果和報告用英文。說明有中文和英文。
- 視窗裡只寫要設定什麼。功能說明放在停留提示和 **Feature Guide**。
- 用白話說明功能做什麼、怎麼用，不要冗長。

## 開發和檢查

```powershell
.venv-build\Scripts\python -m pip install -r requirements-dev.txt
```

完整測試，用 11 個程序約 140 秒：

```powershell
$env:QT_QPA_PLATFORM = "offscreen"; .venv-build\Scripts\python -m pytest -q -n 11
```

重新產生使用說明的截圖，約 90 秒。要用真實畫面，所以要開新的終端機，不能設定 `offscreen`：

```powershell
.venv-build\Scripts\python tests\user_guide_walk.py
```

在本機看網頁版：

```powershell
.venv-build\Scripts\python web\build.py --serve
```

打包 EXE：

```powershell
.venv-build\Scripts\python -m PyInstaller --noconfirm PCIE-TX-EQ-Simulator.spec
```

### 改了介面後要一起更新

- 新的英文說明要在 `pcie_eq/help_zh.py` 加上中文，`tests/test_help.py` 會檢查。
- [使用說明](USER_GUIDE_zh-TW.md)的位置表、[操作手冊](MANUAL_zh-TW.html)的圖說和標號，以及兩者的截圖。手冊的標號是用百分比放在 `0_start.png` 上，版面一變就要重新對位置。
- `README.md` 的功能列表。

### 容易踩到的地方

- **Python 版本**：CI 用 3.11 和 3.12，這台電腦只有 3.12。f-string 的大括號裡有反斜線、相同的引號、註解或換行時，本機會通過，CI 會失敗。
- **換行字元**：工作目錄的檔案是 CRLF。Git Bash 的 `sed -i` 會把整個檔案改成 LF。
- **字型**：`offscreen` 的字型和真實畫面不同。文字有沒有被截斷、版面擠不擠，要在真實畫面上看。
- **匯入限制**：`test_*_module_boundary.py` 限制各模組可以匯入什麼、有哪些屬性。在 `gui/window.py` 新增匯入時，要更新 `test_window_imports_module_boundary.py`。
- **測試中的對話框**：`offscreen` 下出現 `QMessageBox` 會卡住，測試要換掉它。不要直接呼叫 `monkeypatch.undo()`，它會連 `conftest.py` 的保護一起取消。
- **設定檔**：目前是第 17 版（`pcie_eq/settings_format.py` 的 `VERSION`）。格式改變時要加一版、保留舊版的轉換，並在 `tests/data/` 放一個舊版檔案。
- **兩個介面**：網頁和桌面版共用 `pcie_eq` 的計算和說明文字，`tests/test_web*.py` 會比較兩邊的結果。改共用的部分時，兩邊都要看。
- **不要 commit 的檔案**：`.claude/` 只是本機設定，`docs/HANDOFF_zh-TW.md` 是過時的舊交接文件。

## 工作方式

- 每項功能一個分支和一個 PR，CI 通過後用 merge commit 合併。
- 程式、註解、commit 訊息和 PR 用英文。給使用者的文件用繁體中文。
- 牽涉 PCIe 規格的內容先查公開資料，把來源寫進 `docs/`，再開始寫程式。
- 新功能都要有測試。

`docs/` 裡名稱有 `CONTRACT` 或 `AUDIT` 的是早期紀錄，可能和現在的程式不同，以程式為準。
