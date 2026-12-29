# 教學指南：打開一個閉合的眼圖

這份指南用同一條線路從頭走到尾：訊號經過 20 dB 的損耗後，眼圖完全閉合，接著一步一步把它打開。照著做一遍大約需要 30 分鐘，
做完後你會知道每一種等化各自解決什麼問題，以及怎麼判斷結果可不可信。

- 圖片和數字都是程式實際產生的。照著步驟做，你會看到相同的數字。
- 粗體字是程式畫面上的名稱。
- 只想查某個功能怎麼用，請用瀏覽器開啟[使用說明](MANUAL_zh-TW.html)。
- 這是教學模型，不是 PCI-SIG 合規測試。數字適合用來比較設定，不能當成真實硬體的設計值。

## 開始之前

直接執行 `PCIE-TX-EQ-Simulator.exe`，不需要安裝 Python。沒有這個檔案時，也可以從 Python 啟動：

```powershell
pip install -r requirements.txt
python main.py
```

![剛啟動的程式](images/user_guide/0_start.png)

| 位置 | 內容 |
|---|---|
| 最上面的橫條 | 六個小練習，每個不到一分鐘，建議先做一遍。按 **Free Mode** 可以收起來，按 **Lesson** 會再出現 |
| 中間四格 | 訊號經過的每一級： **TX EQ** → **Channel** → **CTLE** → **DFE** 。每一格有訊號的樣子和最常用的控制項，右上角是這一級之後的眼高。按 **More** 會打開這一級全部的設定 |
| 左下 | 一個一個 bit 看。每個 bit 有一個圓點，是接收端讀取它的時間。圓點要落在有底色的那一半，而且離中線越遠越好；變成紅色就是讀錯了。最右邊是所有 bit 的圓點 |
| 下方中間 | 眼圖：把所有 bit 疊在一起。中間的空隙越大，0 和 1 越容易分辨。粉紅線是左圖標示的那個 bit。空隙裡塗色的地方，是很少見的 bit 才會到的範圍；黃框裡面幾乎沒有 bit 會進來，黃框的高度就是眼高 |
| 右下 | 整條線路最後的結果 |
| 右上角 | **Examples** 是幾種典型的線路（選了之後練習會先收起來）， **Analyze** 是各種分析， **Reset** 可以重設其中一部分或全部 |

點四格中的任何一格，下面兩張大圖就會改成那一級之後的訊號，藍框表示目前看的是哪一格。改變後面的級時，畫面會自動切換過去。
右下的結果不受影響，一律是整條線路的最後。

最常看的數字是右下的眼高：錯誤率要在 1e-12（10¹² 個 bit 錯 1 個）以下，眼高還剩多少。0 代表眼圖閉合。
它的上方用一個字說明結論： `Open` 是夠大， `Too small` 是低於需要的高度（ `Needed` ）， `Closed` 是閉合。
眼高下方的小字是上一次改變造成的差，綠色是變好，橘色是變差。

想知道某個控制項是做什麼的，把滑鼠停在它或它的名稱上。按 `F1`（**Help** → **Feature Guide**）會列出所有功能，點選其中一項就會顯示說明。說明的語言在同一個視窗的右上角切換，第一次啟動時和電腦的語言相同。

每個分析視窗最上面都有一個問題和一句話的答案，例如「這條線路最快能跑到多少？」。先看答案，再看下面的圖；最下面的灰色小字是詳細數字。
視窗沒有東西可看時（例如沒有設定抖動），按 **Show an Example** 會把主視窗換成一組看得到結果的設定，按 **Undo** 就會回到原本的設定。

做錯了可以用 **Edit** → **Undo** （`Ctrl+Z`）回到上一步。

## 1. 沒有等化時，眼圖為什麼會閉合

程式啟動時就是這個狀態：一條 16 GT/s、損耗 20 dB 的線路， **Preset** 是沒有等化的 P4，CTLE 和 DFE 都關閉。
如果已經改過設定，選 **Reset** → **Reset All** 就能回來。

1. 按 **Free Mode** 收起小練習。
2. 點 **Channel** 那一格的圖，看左下的圖。

![線路之後的每一個 bit](images/user_guide/1_no_eq.png)

右下是紅色的 `Closed`，眼高是 `0`，需要的是 `Needed: 15.0 mV`。
錯誤率約 `1.1e-01`，實際試了一小段： `Tried: 492 bits, 49 wrong`。

原因看圖就知道。前面連續四個 1，電壓有時間慢慢升高；接著單獨來一個 0，電壓還來不及降到中線以下，下一個 bit 就到了，
所以那個圓點是紅色的。連續相同的 bit 變化很慢，線路幾乎不影響。0 和 1 快速交替時頻率最高，
20 dB 的損耗只留下約十分之一的振幅。

前面的 bit 影響到後面的 bit，這叫做符號間干擾（ISI）。等化就是解決這個落差：把高頻和低頻拉回同樣的大小。

取樣時間由程式自動選，會跟著設定調整。想自己改，在 DFE 那一格按 **More** ，調整 **Sample Phase (UI)** 。

## 2. 發送端的等化：Preset

1. 選 **View** → **Compare Presets** （`Ctrl+T`），等所有 Preset 計算完。最上面會寫出哪一個最好，藍色長條越長，眼圖越大。
2. 點最後一列 Preset 10，它會套用到主視窗。
3. 關閉這個視窗。

![Preset 比較表](images/user_guide/2_presets.png)

| | Preset 4 | Preset 10 |
|---|---|---|
| Pre / De (dB) | 0.00 / 0.00 | 0.00 / -7.96 |
| Simulated Eye (mV) | -44.7 | 81.3 |
| 錯誤位元 | 49 of 492 | 0 of 492 |
| Height（錯誤率 1e-12） | closed | 7.0 mV |
| Width（錯誤率 1e-12） | closed | 14.00 ps |

模擬的眼高和錯誤位元平常不顯示，勾選視窗下方的 **All Columns** 才會出現。

點 **TX EQ** 那一格的圖，看發送端做了什麼：

![Preset 10 送出的訊號](images/user_guide/2_best_preset.png)

虛線是沒有等化時送出的訊號。Preset 10 只有在 bit 剛改變時才送到最大的 400 mV，重複的 bit 降到 160 mV，這叫做 de-emphasis。
發送端沒辦法把高頻送得更大，因為電壓有上限，所以改成把重複的 bit 送小一點。

再點 **Channel** 那一格：單獨的 bit 現在都能越過中線，圓點全部是藍色， `Tried: 492 bits, 0 wrong`。

但右下是 `Too small`，眼高只有 `7.0 mV`。代價是整個訊號變小了，而且結果還不夠好。
短短 492 個 bit 很難剛好遇到最糟的組合，所以一個都沒錯。右下的眼高是對無限長的隨機資料計算的，
問的是「錯誤率要在 1e-12 以下，眼高還剩多少」。判斷好壞時要看它，不能只看有沒有出錯。

中間的眼圖這時如果顯示 TX EQ，看起來會很開，因為那是剛送出、還沒經過線路的訊號。

## 3. 接收端的等化：CTLE

1. 在 **CTLE** 那一格按 **Auto** ，Adc 變成 `-7 dB`。
2. 選 **View** → **Statistical Eye** （`Ctrl+E`）。這個視窗先不要關，後面幾步它會自動更新。

![加上 CTLE 之後的訊號](images/user_guide/3_ctle.png)

| | 加 CTLE 之前 | 加 CTLE 之後 |
|---|---|---|
| Height（錯誤率 1e-12） | 7.0 mV | 63.1 mV |
| Width（錯誤率 1e-12） | 14.00 ps | 43.61 ps (0.698 UI) |

右下變成 `Open`，小字是 `+56.1 mV`。

CTLE 是接收端的類比濾波器，會壓低低頻。Adc 是低頻的增益，-7 dB 表示低頻只剩下不到一半。
左下的淡藍線是 CTLE 之前的訊號：連續相同的 bit 被壓低很多，單獨的 bit 只小一點，所以每個 bit 的高度變得差不多。
圖最右邊的上下兩群圓點也比之前集中。

CTLE 的缺點是分不出訊號和雜訊。訊號的低頻被壓低了，高頻的雜訊卻留下來，所以雜訊相對變大。

## 4. 接收端的等化：DFE

1. 在 **DFE** 那一格按 **Auto** 。畫面會切換到 DFE。
2. 在 **CTLE** 那一格再按一次 **Auto** 。

![DFE 之前和之後的取樣點](images/user_guide/4_dfe.png)

| | 三個 DFE tap | Height | Width |
|---|---|---|---|
| 按 DFE 的 **Auto** 之後 | 0.019 / -0.018 / -0.008 | 87.6 mV | 48.17 ps (0.771 UI) |
| 再重選 CTLE 之後（-9 dB） | 0.009 / -0.023 / -0.010 | 87.8 mV | 46.48 ps (0.744 UI) |

DFE 記得前三個 bit 判斷成 0 還是 1，直接把它們留下的影響扣掉。它只用判斷結果，不會放大雜訊。

左下的圖裡，白圈是扣除之前的電壓，藍點是扣除之後的電壓，橘線就是 DFE 移動的量。
最右邊是所有 bit 扣除前後的對照，上下兩群點各自越集中、分得越開越好。這裡的 CTLE 已經處理掉大部分影響，所以橘線不長。
眼圖在兩個 bit 的中間會斷開，因為 DFE 對每個 bit 扣除的量不同。

DFE 的 **Auto** 按下去之後會保持藍色，代表 tap 會跟著其他設定自動調整。自己拖動 tap 就會停止。

第二次按 CTLE 的 **Auto** 時，Adc 從 -7 dB 改成 -9 dB。有了 DFE 之後，最適合的 CTLE 就不一樣了。這次眼高只差一點，
但第 6 步會看到差很多的例子。這是這份指南最重要的觀念：等化的各部分互相影響，不能分開調整。

## 5. 加上雜訊和抖動，讀懂錯誤率

1. 在 **Channel** 那一格按 **Noise / Jitter** ，**Noise (RMS)** 設為 0.005。
2. **Jitter (UI RMS)** 設為 0.010，然後按 **Close** 。
3. 看 **Statistical Eye** 視窗，看完就可以關閉。

![統計眼圖和浴缸曲線](images/user_guide/5_statistical_eye.png)

Height 降為 73.7 mV，Width 降為 41.69 ps (0.667 UI)。右下還是 `Open`，因為仍然高於需要的高度。
視窗最上面寫「幾乎不會讀錯」。中間的十字是眼圖至少要有的大小，綠色代表夠大。

上半部的橘色線圍出錯誤率低於 1e-12 的範圍。下半部是浴缸曲線：橫軸是取樣時間，縱軸是錯誤率，-12 就是 1e-12。
取樣點左右都是平坦的底部，表示取樣時間偏一點也沒關係。
中間的綠色十字是合格線：直的是最小眼高，橫的是最小眼寬。未達合格線時會變成紅色。

為什麼不能直接數錯誤？錯誤率 1e-12 是平均一兆個位元才錯一個。模擬 492 個 bit 沒有錯誤，只能說明錯誤率大概低於 1%。
統計眼圖把所有位元組合、雜訊和抖動的機率算在一起，才能回答這個問題。

## 6. 讓程式找最好的組合

1. 按右上角的 **Find Best Equalization** （`Ctrl+B`），等它試完所有組合。
2. 點第一列套用，然後關閉視窗。

![最佳等化的搜尋結果](images/user_guide/6_best_equalization.png)

| | 自己一步一步調 | 搜尋結果 |
|---|---|---|
| Preset | Preset 10（0.00 / -7.96） | Preset 5（1.90 / 0.00） |
| CTLE | Adc -9 dB | Adc -7 dB |
| DFE | 0.009 / -0.023 / -0.010 | 0.127 / 0.028 / 0.002 |
| Height (mV) | 73.7 | 107.6 |
| Width (ps) | 41.69 | 45.48 |

最好的不是第 2 步的 Preset 10，而是 Preset 5。原因是：

- Preset 10 在發送端就把訊號變小了。只有發送端等化時，這是必要的代價。
- 有了 CTLE 和 DFE，前面的位元留下的影響可以在接收端處理，發送端就能送出比較大的訊號。
- DFE 只能扣除已經判斷過的位元，沒辦法處理下一個位元提早造成的影響。這要靠 Preset 5 的 preshoot（C-1）。

第 2 步選的是「沒有接收端等化時最好的 Preset」。條件改變，答案就跟著改變。前幾名的 Height 差距很小，不用太在意誰是第一。

## 7. 這條線路還能多長

1. 選 **View** → **Parameter Sweep** （`Ctrl+G`）。
2. **Setting** 已經選好 **Line Loss** 。紅色區域是眼圖太小或閉合的地方。看完就關閉視窗。

![眼高和線路損耗的關係](images/user_guide/7_loss_sweep.png)

視窗下方顯示 `The eye closes between 28.0 dB and 30.0 dB.`

每一點都用自動的取樣相位和 DFE，但 Preset 和 CTLE 不變。在 20 dB 到 28 dB 之間，眼寬減少得越來越快。
最後兩個方向一起閉合。

再勾選 **Auto CTLE** 試試看：每一點都改用最適合的 CTLE，可以承受的損耗會更大。

## 8. 同一條線路，換成其他資料速率

1. 切換到 **PCIe Gen6 PAM4 TX EQ** 分頁，在 **Channel** 那一格按 **Noise / Jitter** ， **Noise (RMS)** 設為 0.001， **Jitter (UI RMS)** 設為 0.005。
2. 回到 **PCIe Gen1~5 NRZ TX EQ** 分頁，選 **View** → **Compare Data Rates** （`Ctrl+L`）。
3. 勾選 **Keep Noise Density** 和 **Keep Jitter in Time** 。計算需要半分鐘到一分鐘。

![資料速率比較表](images/user_guide/8_data_rates.png)

| Data Rate | Line Loss (dB) | Noise (RMS) | Jitter (RMS) | Best Preset | CTLE | Height (mV) | Width (ps) | Eye |
|---|---|---|---|---|---|---|---|---|
| 8 GT/s | 12.1 | 0.0035 | 0.0050 UI = 0.625 ps | Preset 5 | Adc -9 dB | 198.1 | 106.50 | Open at 1e-12 |
| 16 GT/s | 20.0 | 0.0050 | 0.0100 UI = 0.625 ps | Preset 5 | Adc -7 dB | 107.6 | 45.48 | Passes at 1e-12 |
| 32 GT/s | 34.1 | 0.0071 | 0.0200 UI = 0.625 ps | Preset 5 | Adc -12 dB | 33.0 | 18.80 | Passes at 1e-12 |
| 64 GT/s | 34.1 | 0.0010 | 0.0050 UI = 0.156 ps | Q1 | Adc -13 dB | 13.7 | 7.29 | Passes at 1e-6 |

`Passes` 代表眼高和眼寬都達到合格線。8 GT/s 沒有預設的合格線，所以只寫 `Open`。

線路沒有換，速率提高時卻有三件事同時變差：

- 損耗：訊號的頻率更高，同一條線路損耗更多，從 20.0 dB 變成 34.1 dB。
- 雜訊：接收端的頻寬要加倍，收進來的雜訊變成約 1.4 倍。
- 抖動：同樣是 0.625 ps，但一個位元的時間只剩一半，所以佔的比例加倍。

64 GT/s 的損耗和 32 GT/s 一樣，因為 PAM4 一個符號帶兩個位元，每秒的符號數相同。這就是 PCIe 6.0 改用 PAM4 的原因。

最後兩列的雜訊和抖動不同，因為 PAM4 使用自己分頁的設定，不能直接比較眼高。

點 32 GT/s 那一列，NRZ 分頁會改用那個速率。在 **Channel** 那一格按 **More** ，會看到 `Set at 16 GT/s. At 32 GT/s: 34.1 dB`。用 **Undo** 可以回到 16 GT/s。

## 9. PAM4：三個眼睛

PAM4 分頁的畫面和 NRZ 一樣，也有六個小練習。第一次看 PAM4，建議先做一遍，再用 **Undo** 回到這裡。和 NRZ 不同的是：

- 一次送兩個 bit，叫做一個 symbol，用四種電壓的其中一種表示。左下的圖有四條底色帶，圓點要落在自己那一條裡，右邊緣標出每一條代表的兩個 bit。
- 四種電壓之間有三個眼，都要打開才能正確接收。右下的結果是最小的那一個。

1. 在資料速率比較表點 64 GT/s 那一列，然後關閉視窗。PAM4 分頁會套用這條線路和找到的設定。
2. 選 **View** → **Statistical Eye** （`Ctrl+E`）。

![PAM4 分頁](images/user_guide/9_pam4.png)

![PAM4 的統計眼圖](images/user_guide/9_pam4_statistical.png)

在 **Channel** 那一格按 **More** ，會看到 `Set at 16 GT/s. At 64 GT/s: 34.1 dB`。右下的結果是 13.7 mV，Open。
在統計眼圖中，三個眼由下到上是 13.7、13.9、13.7 mV。

四種電壓的間隔只有 NRZ 的三分之一，所以每個眼也小得多。它的目標錯誤率是 1e-6，比 NRZ 寬鬆很多，
因為 PCIe 6.0 會用錯誤更正（FEC）和重送處理剩下的錯誤。這個程式沒有模擬 FEC。

### 換了接收端，就要重新找設定

1. 在 **DFE** 那一格按 **More** ，把 **DFE Taps** 改成 **16 Taps (PCIe 6.0)** 。 **Auto** 是藍色時，tap 會自動重新計算。
2. 按右上角的 **Find Best Equalization** （`Ctrl+B`），點第一列套用。

![16 個 tap 和它們的上限](images/user_guide/9_pam4_limit.png)

![重新搜尋的結果](images/user_guide/9_pam4_best_equalization.png)

| | 最小的 Height |
|---|---|
| 3 個 tap | 13.7 mV |
| 只改成 16 個 tap | 9.7 mV |
| 16 個 tap，重新搜尋（Q2、Adc -15 dB，Width 7.54 ps） | 14.4 mV |

tap 變多，眼圖為什麼反而變小？PCIe 6.0 參考接收端限制了 tap 的大小，避免一個判斷錯誤引起更多錯誤。
tap 下方的文字顯示第一個 tap 幾乎已經到達上限：`tap 1 is 0.54 of the main cursor (at most 0.55)`。

第一個 tap 不夠用，就要由 CTLE 多分擔一些。重新搜尋找到比較強的 CTLE，結果就比 3 個 tap 好。
這和第 6 步是同一個道理。

## 接下來可以試什麼

| 想知道的事 | 怎麼做 |
|---|---|
| 線路中間有反射會怎樣 | **Channel Model** 選 **Lossy Line + Reflection** ，比較 3 個和 16 個 tap |
| 旁邊的線路會干擾嗎 | **Crosstalk** 選 **Near-end (NEXT)** 或 **Far-end (FEXT)** |
| 兩個 TX tap（C-1 和 C+1）怎麼互相影響 | **View** → **TX Tap Map** （`Ctrl+M`） |
| DFE 判斷錯誤會不會連續出錯 | **View** → **PAM4 Error Bursts** （`Ctrl+U`） |
| 修改合格線，或改用相對值顯示 | **View** → **Units and Eye Limits** （`Ctrl+I`） |
| 改一個設定，前後差多少 | **View** → **Compare with Reference** （`Ctrl+K`） |

用 **File** → **Save Settings** （`Ctrl+S`）保存目前的設定，用 **File** → **Export Report** （`Ctrl+R`）匯出包含圖表和數字的報告。

想了解計算方法和資料來源，可以看這些英文說明：[Lossy line](LOSSY_LINE.md)、[Reference CTLE](REFERENCE_CTLE.md)、
[Statistical eye](STATISTICAL_EYE.md)、[Eye limits](EYE_LIMITS.md)、[PAM4 receiver](PAM4_RECEIVER.md)、[Crosstalk](CROSSTALK.md)、[Error bursts](ERROR_BURSTS.md)。
