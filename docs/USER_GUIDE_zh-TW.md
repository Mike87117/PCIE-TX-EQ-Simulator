# 教學指南：打開一個閉合的眼圖

這份指南用同一條線路從頭走到尾：訊號經過 20 dB 的損耗後，眼圖完全閉合，接著一步一步把它打開。照著做一遍大約需要 30 分鐘，
做完後你會知道每一種等化各自解決什麼問題，以及怎麼判斷結果可不可信。

- 圖片和數字都是程式實際產生的。照著步驟做，你會看到相同的數字。
- 粗體字是程式畫面上的名稱。
- 只想查某個功能怎麼用，請用瀏覽器開啟 `docs` 資料夾裡的[使用說明](MANUAL_zh-TW.html)。
- 這是教學模型，不是 PCI-SIG 合規測試。數字適合用來比較設定，不能當成真實硬體的設計值。

## 開始之前

```powershell
pip install -r requirements.txt
python main.py
```

![剛啟動的程式](images/user_guide/0_start.png)

| 位置 | 內容 |
|---|---|
| 最上面一排 | 訊號經過的每一級： **TX EQ** → **Channel** → **Noise / Jitter** → **CTLE** → **Sampling / DFE** ，下方寫著目前的設定 |
| 上排左邊 | 選取的那一級的控制項，最下方是只和這一級有關的分析。按 **Pin** 可以讓它一直顯示 |
| 上排中間 | 單獨一個 bit 經過這一級之前和之後的樣子，會跟著設定改變。0 UI 的點是它自己的取樣點，其他的點越接近 0 越好 |
| 上排右邊 | **Whole Link** ：整條線路的量測結果和分析功能。 **View** 選單裡可以找到全部的分析功能 |
| 左下 | 波形：白色是發送端送出的，藍色是經過線路之後的，綠色是經過 CTLE 之後的。取消 **Waveform** 可以讓眼圖更大 |
| 右下 | 眼圖：把所有位元疊在一起。中間的空隙越大，0 和 1 越容易分辨。上方選擇眼圖在哪一級之後量測 |
| 右上角 | **Reset** 可以重設其中一部分或全部， **Detail** 說明程式模擬了什麼 |

最常看的數字是 **Whole Link** 裡的 **Eye Height** ，也就是眼高。0 或負數代表眼圖閉合，會變成紅色。下面的 **Center Spread** 是取樣點上所有電壓的範圍。

這份指南的步驟用「點 **Channel** 」這樣的說法，代表在最上面一排選那一級。

想知道某個控制項是做什麼的，把滑鼠停在它或它的名稱上。按 `F1`（**Help** → **Feature Guide**）會列出所有功能，點選其中一項就會顯示說明。說明的語言在同一個視窗的右上角切換。

做錯了可以用 **Edit** → **Undo** （`Ctrl+Z`）回到上一步。

## 1. 沒有等化時，眼圖為什麼會閉合

1. 點 **TX EQ** ，**PCIe Preset** 選 **Preset 4** 。它沒有任何等化。
2. 點 **Channel** ，**Channel Model** 選 **Lossy Line** ，旁邊的資料速率保持 **16 GT/s** 。
3. **Loss (dB)** 設為 20。
4. 點 **Sampling / DFE** ，按 **Sample Phase (UI)** 旁邊的 **Auto** ，讓程式選最好的取樣時間，這裡是 0.719。

![沒有等化的眼圖](images/user_guide/1_no_eq.png)

**Eye Height** 是紅色的 `-0.1116`，眼圖閉合。 **Center Spread** 是 `1.5598`。

原因看左下的波形就知道。連續相同的位元變化很慢，線路幾乎不影響，電壓可以升得很高。0 和 1 快速交替時，變化的頻率最高，
20 dB 的損耗只留下約十分之一的振幅。所以一長串的 1 之後突然來一個 0，電壓還來不及降到 0 以下，下一個位元就到了。
前面的位元影響到後面的位元，這叫做符號間干擾（ISI）。

等化就是解決這個落差：把高頻和低頻拉回同樣的大小。

## 2. 發送端的等化：Preset

1. 選 **View** → **Compare Presets** （`Ctrl+T`），等所有 Preset 計算完。
2. 點最後一列 Preset 10，它會套用到主視窗。
3. 關閉這個視窗。

![Preset 比較表](images/user_guide/2_presets.png)

| | Preset 4 | Preset 10 |
|---|---|---|
| Pre / De (dB) | 0.00 / 0.00 | 0.00 / -7.96 |
| Simulated Eye | -0.1116 | 0.2033 |
| 錯誤位元 | 49 of 492 | 0 of 492 |
| Height（錯誤率 1e-12） | closed | 0.0175 |
| Width（錯誤率 1e-12） | closed | 0.224 UI |

![套用 Preset 10 之後的眼圖](images/user_guide/2_best_preset.png)

**Eye Height** 變成 `0.2033`，眼圖打開了。 **Center Spread** 是 `0.6339`。

發送端沒辦法把高頻送得更大，因為電壓有上限。它改成把重複的位元送小一點，這叫做 de-emphasis。
在波形上可以看到，白線只有在位元剛改變時才到 1，之後就降到 0.4。

代價是整個訊號變小，而且表格最重要的一欄還不夠好。Simulated Eye 只看 492 個位元，看起來有 0.2033。
Height 是對無限長的隨機資料計算的，問的是「錯誤率要在 1e-12 以下，眼高還剩多少」，答案只有 0.0175。
短短 492 個位元很難剛好遇到最糟的組合，所以從這裡開始要看 Height。

## 3. 接收端的等化：CTLE

1. 點 **CTLE** ，**CTLE Type** 選 **PCIe Reference** 。
2. 按 **CTLE Adc (dB)** 旁邊的 **Auto** ，結果是 -7 dB。
3. 選 **View** → **Statistical Eye** （`Ctrl+E`）。這個視窗先不要關，後面幾步它會自動更新。

![加上 CTLE 之後的眼圖](images/user_guide/3_ctle.png)

| | 加 CTLE 之前 | 加 CTLE 之後 |
|---|---|---|
| **Eye Height** | 0.2033 | 0.2173 |
| **Center Spread** | 0.6339 | 0.3983 |
| Height（錯誤率 1e-12） | 0.0175 | 0.1578 |
| Width（錯誤率 1e-12） | 0.224 UI | 0.698 UI |

CTLE 是接收端的類比濾波器，會壓低低頻。Adc 是低頻的增益，-7 dB 表示低頻只剩下不到一半。

**Eye Height** 幾乎沒變，但 **Center Spread** 明顯縮小，眼圖上下的線也變細了：每個 1 的電壓都差不多，不再受前面的位元影響。
最糟的情況改善很多，所以 Height 從 0.0175 變成 0.1578。只看短短的模擬，會以為 CTLE 沒什麼用。

CTLE 的缺點是分不出訊號和雜訊。訊號的低頻被壓低了，高頻的雜訊卻留下來，所以雜訊相對變大。

## 4. 接收端的等化：DFE

1. 點 **Sampling / DFE** ，按 **Auto DFE** 。眼圖會切換到 **DFE (Sample Margin)** 。
2. 點 **CTLE** ，再按一次 **CTLE Adc (dB)** 旁邊的 **Auto** 。

![DFE 之前和之後的取樣點](images/user_guide/4_dfe.png)

| | 三個 DFE tap | Height | Width |
|---|---|---|---|
| 按 **Auto DFE** 之後 | 0.006 / -0.016 / -0.006 | 0.2122 | 0.767 UI |
| 再重選 CTLE 之後（-9 dB） | 0.009 / -0.023 / -0.010 | 0.2195 | 0.744 UI |

DFE 記得前三個位元判斷成 0 還是 1，直接把它們留下的影響扣掉。它只用判斷結果，不會放大雜訊。

右下的圖裡，左邊是一小段波形：白圈是扣除之前的電壓，藍點是扣除之後的電壓，橘線就是 DFE 移動的量，下方是判斷出來的 0 或 1。
右邊是所有位元扣除前後的對照，上下兩群點分得越開越好。
下方的 spread 是同一種位元的電壓最多相差多少，扣除之後應該變小，也就是 ISI 變少（Less ISI）。這裡的 CTLE 已經處理掉大部分影響，所以橘線不長。

第二次按 **Auto** 時，CTLE 從 -7 dB 改成 -9 dB。有了 DFE 之後，最適合的 CTLE 就不一樣了。這是這份指南最重要的觀念：
等化的各部分互相影響，不能分開調整。

## 5. 加上雜訊和抖動，讀懂錯誤率

1. 點 **Noise / Jitter** ，**Noise (RMS)** 設為 0.005。
2. **Jitter (UI RMS)** 設為 0.010。
3. 點 **Sampling / DFE** ，按 **Sample Phase (UI)** 旁邊的 **Auto** 。
4. 看 **Statistical Eye** 視窗，看完就可以關閉。

![統計眼圖和浴缸曲線](images/user_guide/5_statistical_eye.png)

- **Eye Height** 是 `0.2466`， **Center Spread** 是 `0.3160`，和沒有雜訊時差不多。
- Height 降為 0.1842，Width 降為 0.667 UI。

上半部的橘色線圍出錯誤率低於 1e-12 的範圍。下半部是浴缸曲線：橫軸是取樣時間，縱軸是錯誤率，-12 就是 1e-12。
取樣點左右都是平坦的底部，表示取樣時間偏一點也沒關係。
中間的綠色十字是合格線：直的是最小眼高，橫的是最小眼寬。未達合格線時會變成紅色。

為什麼不能直接數錯誤？錯誤率 1e-12 是平均一兆個位元才錯一個。模擬 492 個位元沒有錯誤，只能說明錯誤率大概低於 1%。
統計眼圖把所有位元組合、雜訊和抖動的機率算在一起，才能回答這個問題。

## 6. 讓程式找最好的組合

1. 選 **View** → **Find Best Equalization** （`Ctrl+B`），等它試完所有組合。
2. 點第一列套用，然後關閉視窗。

![最佳等化的搜尋結果](images/user_guide/6_best_equalization.png)

| | 自己一步一步調 | 搜尋結果 |
|---|---|---|
| Preset | Preset 10（0.00 / -7.96） | Preset 5（1.90 / 0.00） |
| CTLE | Adc -9 dB | Adc -7 dB |
| DFE | 0.009 / -0.023 / -0.010 | 0.127 / 0.028 / 0.002 |
| Height | 0.1842 | 0.2690 |
| Width (UI) | 0.667 | 0.728 |

最好的不是第 2 步的 Preset 10，而是 Preset 5。原因是：

- Preset 10 在發送端就把訊號變小了。只有發送端等化時，這是必要的代價。
- 有了 CTLE 和 DFE，前面的位元留下的影響可以在接收端處理，發送端就能送出比較大的訊號。
- DFE 只能扣除已經判斷過的位元，沒辦法處理下一個位元提早造成的影響。這要靠 Preset 5 的 preshoot（C-1）。

第 2 步選的是「沒有接收端等化時最好的 Preset」。條件改變，答案就跟著改變。前幾名的 Height 差距很小，不用太在意誰是第一。

## 7. 這條線路還能多長

1. 選 **View** → **Parameter Sweep** （`Ctrl+G`）。
2. **Setting** 選 **Line Loss** 。看完就關閉視窗。

![眼高和線路損耗的關係](images/user_guide/7_loss_sweep.png)

視窗下方顯示 `The eye closes between 28.0 dB and 30.0 dB.`

每一點都用自動的取樣相位和 DFE，但 Preset 和 CTLE 不變。在 20 dB 到 28 dB 之間，眼寬減少得越來越快。
最後兩個方向一起閉合。

再勾選 **Auto CTLE** 試試看：每一點都改用最適合的 CTLE，可以承受的損耗會更大。

## 8. 同一條線路，換成其他資料速率

1. 切換到 **PCIe Gen6 PAM4 TX EQ** 分頁，**Noise (RMS)** 設為 0.001， **Jitter (UI RMS)** 設為 0.005。
2. 回到 **PCIe Gen1~5 NRZ TX EQ** 分頁，選 **View** → **Compare Data Rates** （`Ctrl+L`）。
3. 勾選 **Keep Noise Density** 和 **Keep Jitter in Time** 。計算需要半分鐘到一分鐘。

![資料速率比較表](images/user_guide/8_data_rates.png)

| Data Rate | Line Loss (dB) | Noise (RMS) | Jitter (RMS) | Best Preset | CTLE | Height | Width (UI) | Eye |
|---|---|---|---|---|---|---|---|---|
| 8 GT/s | 12.1 | 0.0035 | 0.0050 UI = 0.625 ps | Preset 5 | Adc -9 dB | 0.4954 | 0.852 | Open at 1e-12 |
| 16 GT/s | 20.0 | 0.0050 | 0.0100 UI = 0.625 ps | Preset 5 | Adc -7 dB | 0.2690 | 0.728 | Passes at 1e-12 |
| 32 GT/s | 34.1 | 0.0071 | 0.0200 UI = 0.625 ps | Preset 5 | Adc -12 dB | 0.0826 | 0.602 | Passes at 1e-12 |
| 64 GT/s | 34.1 | 0.0010 | 0.0050 UI = 0.156 ps | Q1 | Adc -13 dB | 0.0342 | 0.233 | Passes at 1e-6 |

`Passes` 代表眼高和眼寬都達到合格線。8 GT/s 沒有預設的合格線，所以只寫 `Open`。

線路沒有換，速率提高時卻有三件事同時變差：

- 損耗：訊號的頻率更高，同一條線路損耗更多，從 20.0 dB 變成 34.1 dB。
- 雜訊：接收端的頻寬要加倍，收進來的雜訊變成約 1.4 倍。
- 抖動：同樣是 0.625 ps，但一個位元的時間只剩一半，所以佔的比例加倍。

64 GT/s 的損耗和 32 GT/s 一樣，因為 PAM4 一個符號帶兩個位元，每秒的符號數相同。這就是 PCIe 6.0 改用 PAM4 的原因。

最後兩列的雜訊和抖動不同，因為 PAM4 使用自己分頁的設定，不能直接比較眼高。

點 32 GT/s 那一列，NRZ 分頁會改用那個速率，並顯示 `Set at 16 GT/s. At 32 GT/s: 34.1 dB`。用 **Undo** 可以回到 16 GT/s。

## 9. PAM4：三個眼睛

1. 在資料速率比較表點 64 GT/s 那一列，然後關閉視窗。PAM4 分頁會套用這條線路和找到的設定。
2. 選 **View** → **Statistical Eye** （`Ctrl+E`）。

![PAM4 分頁](images/user_guide/9_pam4.png)

![PAM4 的統計眼圖](images/user_guide/9_pam4_statistical.png)

線路旁邊顯示 `Set at 16 GT/s. At 64 GT/s: 34.1 dB`。右下的 **U/M/L:** 是三個眼睛的眼高：`0.048 / 0.049 / 0.050`。
在統計眼圖中，由下到上是 0.0342、0.0347、0.0342。

PAM4 用四種電壓，所以有三個眼睛，每個只有 NRZ 的三分之一高。最小的那個決定結果。它的目標錯誤率是 1e-6，比 NRZ 寬鬆很多，
因為 PCIe 6.0 會用錯誤更正（FEC）和重送處理剩下的錯誤。這個程式沒有模擬 FEC。

### 換了接收端，就要重新找設定

1. **DFE Taps** 改成 **16 Taps (PCIe 6.0)** ，再按 **Auto DFE** 。
2. 選 **View** → **Find Best Equalization** （`Ctrl+B`），點第一列套用。

![16 個 tap 和它們的上限](images/user_guide/9_pam4_limit.png)

![重新搜尋的結果](images/user_guide/9_pam4_best_equalization.png)

| | 最小的 Height |
|---|---|
| 3 個 tap | 0.0342 |
| 只改成 16 個 tap | 0.0243 |
| 16 個 tap，重新搜尋（Q2、Adc -15 dB，Width 0.241 UI） | 0.0360 |

tap 變多，眼圖為什麼反而變小？PCIe 6.0 參考接收端限制了 tap 的大小，避免一個判斷錯誤引起更多錯誤。
左下的文字顯示第一個 tap 幾乎已經到達上限：`tap 1 is 0.54 of the main cursor (at most 0.55)`。

第一個 tap 不夠用，就要由 CTLE 多分擔一些。重新搜尋找到比較強的 CTLE，結果就比 3 個 tap 好。
這和第 6 步是同一個道理。

## 接下來可以試什麼

| 想知道的事 | 怎麼做 |
|---|---|
| 線路中間有反射會怎樣 | **Channel Model** 選 **Lossy Line + Reflection** ，比較 3 個和 16 個 tap |
| 旁邊的線路會干擾嗎 | **Crosstalk** 選 **Near-end (NEXT)** 或 **Far-end (FEXT)** |
| 三個 TX tap 怎麼互相影響 | **View** → **TX Tap Map** （`Ctrl+M`） |
| DFE 判斷錯誤會不會連續出錯 | **View** → **PAM4 Error Bursts** （`Ctrl+U`） |
| 眼圖是多少 mV 和 ps，離合格線還有多少 | **View** → **Units and Eye Limits** （`Ctrl+I`） |
| 改一個設定，前後差多少 | **View** → **Compare with Reference** （`Ctrl+K`） |

用 **File** → **Save Settings** （`Ctrl+S`）保存目前的設定，用 **File** → **Export Report** （`Ctrl+R`）匯出包含圖表和數字的報告。

想了解計算方法和資料來源，可以看這些英文說明：[Lossy line](LOSSY_LINE.md)、[Reference CTLE](REFERENCE_CTLE.md)、
[Statistical eye](STATISTICAL_EYE.md)、[Eye limits](EYE_LIMITS.md)、[PAM4 receiver](PAM4_RECEIVER.md)、[Crosstalk](CROSSTALK.md)、[Error bursts](ERROR_BURSTS.md)。
