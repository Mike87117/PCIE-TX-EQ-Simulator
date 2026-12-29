"""
The explanations in Traditional Chinese, by their English text. Technical terms and the names of controls stay English.

A {} stands for a number or a name. If an explanation is put together from several lines, each line can have its own entry.
"""

import re

__all__ = ["CHINESE_TEXTS", "to_chinese"]

CHINESE_TEXTS = {
    "Height and width are measured where decisions are wrong at most this often.\n"
    "PCIe uses 1e-12 up to 32 GT/s, and 1e-6 at 64 GT/s, where errors are corrected afterwards.": (
        "Height 和 Width 是在判斷錯誤的機率不超過這個值時量到的。\n"
        "PCIe 到 32 GT/s 為止使用 1e-12；64 GT/s 事後會更正錯誤，所以使用 1e-6。"
    ),
    "This is a simplified model: small differences are not meaningful, and these are not recommended "
    "settings for real hardware.": (
        "這是簡化的模型：小差異沒有意義，也不是真實硬體的建議設定。"
    ),
    "Search again with the present settings.": "用目前的設定重新搜尋。",
    "Calculate the rows that do not fit the present settings any more.": "計算和目前設定不符的那幾列。",
    "On: the noise of each tab keeps its density, so a receiver with a higher data rate and a larger\n"
    "bandwidth gets more of it: 1.41 times the noise at twice the rate.\n"
    "The setting of a tab belongs to the data rate that is selected there.\n"
    "Off: the noise is the same at every rate.": (
        "勾選：各分頁的 noise density 不變。資料速率越高，接收端頻寬越大，收到的 noise 也越多：\n"
        "速率加倍時，noise 是 1.41 倍。分頁裡的設定值屬於該分頁所選的資料速率。\n"
        "不勾選：每個速率的 noise 都相同。"
    ),
    "On: the jitter of each tab keeps its time in ps, so it is a larger part of a UI at a higher rate.\n"
    "The setting of a tab belongs to the data rate that is selected there.\n"
    "Off: the jitter is the same part of a UI at every rate.": (
        "勾選：各分頁的 jitter 以 ps 計算時不變，所以速率越高，佔 UI 的比例越大。\n"
        "分頁裡的設定值屬於該分頁所選的資料速率。\n"
        "不勾選：每個速率的 jitter 佔 UI 的比例都相同。"
    ),
    "Each data rate uses the same line, so a higher rate has more loss. It gets the best TX preset and the "
    "best Adc of its PCIe reference CTLE, with Auto sampling phase and Auto DFE taps, and is measured after "
    "the DFE. Other data rates have no reference CTLE here.": (
        "每個資料速率都使用同一條線路，所以速率越高，loss 越大。每個速率都使用最好的 TX Preset、PCIe reference "
        "CTLE 最好的 Adc、Auto sampling phase 和 Auto DFE tap，並在 DFE 之後量測。其他資料速率在這裡沒有 "
        "reference CTLE。"
    ),
    "Noise, jitter, crosstalk and the number of DFE taps come from the tab of the same modulation. They do "
    "not change with the data rate, except the noise with Keep Noise Density and the jitter with Keep Jitter "
    "in Time.": (
        "Noise、jitter、crosstalk 和 DFE tap 的數量來自相同調變方式的分頁，不會隨資料速率改變。例外是勾選 Keep "
        "Noise Density 時的 noise，以及勾選 Keep Jitter in Time 時的 jitter。"
    ),
    "Calculated for endless random data. This is a teaching model and not a compliance result.": (
        "對無限長的隨機資料計算。這是教學模型，不是 compliance 結果。"
    ),
    "NRZ (PCIe Gen1 to Gen5): two levels, so one bit with each symbol, and one eye.\n"
    "PAM4 (PCIe Gen6): four levels, so two bits with each symbol, and three smaller eyes.\n"
    "Each tab has its own settings.": (
        "NRZ（PCIe Gen1 到 Gen5）：兩種電壓，一個 symbol 帶 1 bit，有一個 eye。\n"
        "PAM4（PCIe Gen6）：四種電壓，一個 symbol 帶 2 bit，有三個比較小的 eye。\n"
        "兩個分頁各有自己的設定。"
    ),
    "Return to the automatic range": "回到自動範圍",
    "Ready-made transmitter settings of PCIe Gen1 to Gen5, each with its own C-1 and C+1.\n"
    "Preset 4 has no equalization. Changing C-1 or C+1 by hand switches to Custom.": (
        "PCIe Gen1 到 Gen5 現成的發送端設定，每個 Preset 有自己的 C-1 和 C+1。\n"
        "Preset 4 沒有等化。手動改變 C-1 或 C+1 時，會切換成 Custom。"
    ),
    "Bits sent by the transmitter. The channel stays the same, so another pattern only shows another side of it.\n"
    "To judge the eye:\n"
    "Random: all kinds of bit sequences. The usual choice.\n"
    "PRBS7: like Random, but always the same bits, which repeat after 127. Good for comparing settings.\n"
    "To see why the eye closes:\n"
    "Alternating: the fastest changes. Shows how much of the high frequencies the channel leaves.\n"
    "Long Run: 8 equal bits in a row. The voltage builds up, so the next change has a longer way to go.\n"
    "Single Bit Pulse: one bit alone. The tail behind it is the interference that the DFE removes.\n"
    "Single Transition: one change. Shows how slowly the channel reacts.\n"
    "The eye of the last four looks better than the worst case, so do not judge a setting by it.\n"
    "Statistical results are for endless random data, so they do not change with the pattern.": (
        "發送端送出的 bit。Channel 不變，換 pattern 只是從另一個角度觀察它。\n"
        "判斷 eye 好不好：\n"
        "Random：包含各種 bit 排列，一般用這個就好。\n"
        "PRBS7：和 Random 差不多，但每次內容都相同，每 127 bit 重複一次，適合比較不同的設定。\n"
        "了解 eye 為什麼會閉合：\n"
        "Alternating：變化最快，可以看出 channel 留下多少高頻。\n"
        "Long Run：連續 8 個相同的 bit。電壓會越爬越高，下一次變化就要走更遠。\n"
        "Single Bit Pulse：單獨一個 bit。它後面拖的尾巴，就是 DFE 要扣掉的干擾。\n"
        "Single Transition：只變化一次，可以看出 channel 反應有多慢。\n"
        "後面四種的 eye 看起來會比 worst case 好，不要用它們判斷設定的好壞。\n"
        "統計結果是對無限長的隨機資料計算的，換 pattern 不會改變。"
    ),
    "Draws new random bits. Available for the Random pattern only.": (
        "產生新的隨機 bit。只有 Random pattern 可以使用。"
    ),
    "Switch the transmitter equalization off, which is Preset 4. The channel and RX EQ stay as they are.": (
        "關閉發送端等化，也就是 Preset 4。Channel 和 RX EQ 不變。"
    ),
    "Return to the Low-pass channel with an alpha of 0.08, without noise, jitter and crosstalk.": (
        "回到 alpha 為 0.08 的 Low-pass channel，並清除 noise、jitter 和 crosstalk。"
    ),
    "Switch TX EQ and RX EQ off, and return to the Low-pass channel and the Random pattern.\n"
    "The PAM4 tab is not changed.": (
        "關閉 TX EQ 和 RX EQ，回到 Low-pass channel 和 Random pattern。\n"
        "PAM4 分頁不受影響。"
    ),
    "Show what this tab simulates, and where the model is simplified.": (
        "顯示這個分頁模擬哪些東西，以及模型簡化了哪些地方。"
    ),
    "Pre-cursor tap. It raises the last bit before a change (preshoot),\n"
    "against interference from the next bit.\n"
    "The sizes of C-1 and C+1 add up to at most 0.49.\n"
    "Going past this limit with one of them also reduces the other.": (
        "Pre-cursor tap。提高變化前最後一個 bit 的電壓（preshoot），\n"
        "用來抵抗下一個 bit 提早造成的干擾。\n"
        "C-1 和 C+1 的大小加起來最多 0.49，其中一個超過時，另一個會跟著變小。"
    ),
    "Post-cursor tap. It lowers repeated bits (de-emphasis),\n"
    "against interference from the bit before.\n"
    "The sizes of C-1 and C+1 add up to at most 0.49.\n"
    "Going past this limit with one of them also reduces the other.": (
        "Post-cursor tap。降低重複 bit 的電壓（de-emphasis），\n"
        "用來抵抗前一個 bit 留下的干擾。\n"
        "C-1 和 C+1 的大小加起來最多 0.49，其中一個超過時，另一個會跟著變小。"
    ),
    "Strength of the simple low-pass channel.\n"
    "A smaller value means more loss, and more interference between symbols.\n"
    "Only the Low-pass and Low-pass + Reflection models use it.": (
        "簡易 low-pass channel 的強度。\n"
        "數值越小，loss 越大，symbol 之間的干擾（ISI）也越大。\n"
        "只有 Low-pass 和 Low-pass + Reflection 會用到。"
    ),
    "What the signal goes through between the transmitter and the receiver.\n"
    "Low-pass: a simple filter, set by Low-pass Alpha.\n"
    "Lossless: the signal arrives unchanged.\n"
    "Lossy Line: a line with conductor and dielectric loss, set by its loss in dB.\n"
    "+ Reflection: adds one echo of the signal.\n"
    "Custom Impulse: an impulse response from a CSV file.\n"
    "S-parameters: a measured or simulated channel from a Touchstone file.\n"
    "Cascaded Parts: packages, boards and connectors behind each other.": (
        "訊號從發送端到接收端會經過什麼。\n"
        "Low-pass：簡單的濾波器，由 Low-pass Alpha 設定。\n"
        "Lossless：訊號原封不動到達。\n"
        "Lossy Line：有 conductor loss 和 dielectric loss 的線路，用 dB 設定 loss。\n"
        "+ Reflection：再加上一個訊號的回波。\n"
        "Custom Impulse：從 CSV 檔讀取 impulse response。\n"
        "S-parameters：從 Touchstone 檔讀取量測或模擬的 channel。\n"
        "Cascaded Parts：把 package、電路板和 connector 依序接在一起。"
    ),
    "Data rate. It sets how much loss of an S-parameter file the signal sees,\n"
    "and which PCIe reference CTLE is used. The other channel models and the simplified CTLE\n"
    "are defined per UI, so the data rate does not change them. A lossy line does if Keep Line is on,\n"
    "and Cascaded Parts always do.": (
        "資料速率。它決定訊號在 S-parameter 檔中看到多少 loss，以及使用哪個 PCIe reference CTLE。\n"
        "其他 channel model 和 Simplified CTLE 是以 UI 定義的，不受資料速率影響。\n"
        "Cascaded Parts 會隨資料速率改變。開啟 Keep Line 時，Lossy Line 也會。"
    ),
    "Show the impulse response, the gain against frequency, and the pulse cursors": (
        "顯示 impulse response、各頻率的 gain，以及 pulse cursor"
    ),
    "Echo size relative to the main signal. Negative values invert the echo.": (
        "回波相對於主訊號的大小。負值代表反相的回波。"
    ),
    "How much later than the signal the echo arrives, in UI.": "回波比訊號晚多久到達，單位是 UI。",
    "Loss of the line at the Nyquist frequency, which is half of the symbol rate.\n"
    "With Keep Line, this is the loss at the data rate at which it was switched on.\n"
    "Half of it comes from the conductor, and half from the dielectric.": (
        "線路在 Nyquist 頻率（symbol rate 的一半）的 loss。\n"
        "開啟 Keep Line 時，這是開啟當下那個資料速率的 loss。\n"
        "一半來自 conductor，一半來自 dielectric。"
    ),
    "On: the same line is used at every data rate, so a higher rate has more loss.\n"
    "A reflection keeps its time, so it is more UI later at a higher rate.\n"
    "Off: the loss and the delay belong to the selected data rate.": (
        "勾選：每個資料速率都使用同一條線路，所以速率越高，loss 越大。\n"
        "Reflection 的延遲時間不變，所以速率越高，延遲的 UI 數越多。\n"
        "不勾選：loss 和延遲屬於目前所選的資料速率。"
    ),
    "One column: sample weights spaced 1/32 UI apart.\n"
    "Two columns: time in UI, then the sample weight.\n"
    "The weights add up to the DC gain. The largest one becomes time zero.": (
        "一欄：sample weight，間隔 1/32 UI。\n"
        "兩欄：時間（UI）和 sample weight。\n"
        "所有 weight 加起來就是 DC gain，最大的那個會成為時間零點。"
    ),
    "Touchstone file. A .s2p file is used from port 1 to port 2 (S21).\n"
    "A .s4p file is used as a differential pair (SDD21).\n"
    "The source and the load are matched to the file's reference resistance.": (
        "Touchstone 檔。.s2p 使用 port 1 到 port 2 的傳輸（S21）。\n"
        ".s4p 當成 differential pair 使用（SDD21）。\n"
        "Source 和 load 都與檔案的 reference resistance 匹配。"
    ),
    "Which input port leads to which output port, first the positive line and then the negative line.\n"
    "It is found from the losses when a file is loaded. Change it if your file is numbered differently.": (
        "哪個輸入 port 通往哪個輸出 port，先寫正端的線路，再寫負端的線路。\n"
        "載入檔案時會從 loss 自動判斷。如果你的檔案編號方式不同，可以在這裡更改。"
    ),
    "Random noise at the receiver input, before CTLE. The full transmitter level is 1.\n"
    "CTLE amplifies this noise too.": (
        "接收端輸入的隨機 noise，在 CTLE 之前加入。發送端的滿刻度是 1。\n"
        "CTLE 也會放大這個 noise。"
    ),
    "Random jitter (RJ): a random timing error of each transmitted edge, limited to 3 times this value.\n"
    "Equal settings always give the same noise and jitter.": (
        "隨機抖動（RJ）：每個發送 edge 的隨機時間誤差，最多到這個數值的 3 倍。\n"
        "相同的設定一定會得到相同的 noise 和 jitter。"
    ),
    "Deterministic jitter (DJ), peak to peak: every transmitted edge is either early or late by half of this value.\n"
    "Measurement reports call it DJ(dd). If theirs contains the DCD, subtract the DCD here.": (
        "確定性抖動（DJ），峰對峰值：每個發送 edge 不是提早，就是延後這個數值的一半。\n"
        "量測報告裡叫做 DJ(dd)。如果報告的 DJ 已經包含 DCD，這裡要先扣掉 DCD。"
    ),
    "Duty cycle distortion (DCD), peak to peak: the edges are early and late in turn, by half of this value.\n"
    "Long and short symbols then follow each other. It is also called even-odd jitter.": (
        "佔空比失真（DCD），峰對峰值：edge 輪流提早和延後這個數值的一半，\n"
        "所以 symbol 會一長一短交替。也叫做 even-odd jitter。"
    ),
    "Show how much of the eye width of the shown tab each type of jitter takes.": (
        "顯示目前分頁裡，每一種 jitter 各吃掉多少 eye width。"
    ),
    "Set Jitter, DJ and DCD in the main window, and choose in its RX Eye/Wave View where to measure (PAM4 only: NRZ is measured at the end of the link).": (
        "在主視窗設定 Jitter、DJ 和 DCD，並用 RX Eye/Wave View 選擇要在哪裡量測（只有 PAM4；NRZ 固定量整條線路的最後）。"
    ),
    "All jitter is 0. Set Jitter, DJ or DCD in the main window.": "Jitter 都是 0。請在主視窗設定 Jitter、DJ 或 DCD。",
    "The eye with all other settings, but without any jitter.": "其他設定都不變，但完全沒有 jitter 的 eye。",
    "Only the random jitter, which is Jitter in the main window.": "只有隨機抖動，也就是主視窗的 Jitter。",
    "Only the deterministic jitter.": "只有確定性抖動。",
    "Only the duty cycle distortion.": "只有佔空比失真。",
    "The eye with all of your settings.": "包含所有設定的 eye。",
    "Jitter means that an edge comes too early or too late, which makes the eye narrower. Its types have different "
    "causes, so it helps to know which one takes the most width.": (
        "Jitter 是 edge 太早或太晚到，會讓 eye 變窄。每一種 jitter 的原因不同，所以要知道哪一種吃掉最多寬度。"
    ),
    "RJ, random jitter: comes from noise in the clock. The rarer the errors that count, the more width it takes. Set "
    "it with Jitter, as an RMS value.": (
        "RJ（隨機抖動）：來自 clock 的雜訊。要求的錯誤率越低，它吃掉的寬度越多。用 Jitter 設定，單位是 RMS。"
    ),
    "DJ, deterministic jitter: has a largest value, for example from power supply noise. It takes the same width at "
    "every error rate.": (
        "DJ（確定性抖動）：有固定的最大值，例如電源雜訊造成的抖動。不管錯誤率多低，吃掉的寬度都差不多。"
    ),
    "DCD, duty cycle distortion: long and short symbols follow each other, because the clock is high for longer than "
    "it is low, or the other way round.": (
        "DCD（佔空比失真）：clock 的高電位和低電位時間不一樣長，所以 symbol 一長一短交替。"
    ),
    "How to use it: enter the three values of your transmitter from a measurement report. Use those of the "
    "transmitter alone, because the program already simulates the jitter that the channel adds.": (
        "怎麼用：把量測報告裡發送端的三個數值填進主視窗。請用發送端本身的數值，因為 channel 造成的抖動程式已經模擬了。"
    ),
    "How to read it: each row has only one type of jitter. Width Lost is what it takes from the eye without jitter. "
    "Reduce the type with the largest value first. The lost widths do not add up exactly.": (
        "怎麼看：每一列只有一種 jitter，Width Lost 是它吃掉的寬度。先改善數值最大的那一種。各列相加不會剛好等於總和。"
    ),
    "In the plot, DJ and DCD move the walls of the eye inwards, and RJ makes them less steep.": (
        "在圖上，DJ 和 DCD 會把兩側的曲線往內推，RJ 則讓曲線變得比較斜。"
    ),
    "TJ is the total jitter of the transmitter at the target error rate, by the usual dual-Dirac formula. The eye can "
    "lose more than TJ, because a lossy channel makes jitter larger. With noise it can also lose less, because noise and "
    "RJ are rarely large at the same time.": (
        "TJ 是發送端在目標錯誤率下的總抖動，用常見的 dual-Dirac 公式計算。Eye 損失的寬度可能比 TJ 多，因為有 loss 的 "
        "channel 會放大 jitter。有 noise 時也可能比較少，因為 noise 和 RJ 很少同時很大。"
    ),
    "The simulation can have a DJ and a DCD of at most {} UI each, so this rate was not tried.": (
        "模擬的 DJ 和 DCD 各自最多只能到 {} UI，所以沒有計算這個速率。"
    ),
    "A neighboring lane sends its own random data at the same rate. Its transitions couple into this lane.\n"
    "Far-end: the crosstalk travels through the same channel as the signal, which weakens it.\n"
    "Near-end: it enters directly at the receiver, so a channel with more loss suffers more from it.": (
        "旁邊的 lane 以相同速率送出自己的隨機資料，它的電壓變化會耦合到這條 lane。\n"
        "Far-end：crosstalk 和訊號經過同一個 channel，所以會被減弱。\n"
        "Near-end：crosstalk 直接進入接收端，所以 channel loss 越大，受到的影響越大。"
    ),
    "Height of the coupled pulse, as a part of the voltage step of the neighboring lane.\n"
    "The time between the lanes is always the worst one for the sampling point.\n"
    "CTLE amplifies crosstalk too, and DFE cannot remove it.": (
        "耦合過來的 pulse 高度，以旁邊 lane 的電壓變化為基準。\n"
        "兩條 lane 之間的時間差，固定是對取樣點最不利的情況。\n"
        "CTLE 也會放大 crosstalk，DFE 則無法消除它。"
    ),
    "The plot of the eye and its value show the signal after this stage. The analysis windows measure there too.\n"
    "Auto does not depend on it, and always looks at the end of the link.\n"
    "Changing the CTLE or a DFE tap switches to a view that shows its effect.": (
        "Eye 的圖和它的數值是這一級之後的訊號，分析視窗也在這裡量測。\n"
        "Auto 不受影響，一律以整條線路的最後為準。\n"
        "改變 CTLE 或 DFE tap 時，會自動切換到看得出效果的 view。"
    ),
    "Switch CTLE and DFE off, and sample in the middle of the bit. TX EQ and the channel stay as they are.": (
        "關閉 CTLE 和 DFE，並在 bit 的正中間取樣。TX EQ 和 channel 不變。"
    ),
    "Set the three DFE taps from the first three post-cursors, fine-tune them for eye height,\n"
    "and show the signal after the DFE. Press again after changing TX EQ, the channel, or CTLE.": (
        "由前三個 post-cursor 設定三個 DFE tap，再依 eye height 微調，並顯示 DFE 之後的訊號。\n"
        "改變 TX EQ、channel 或 CTLE 之後，要再按一次。"
    ),
    "When each bit is sampled. 0 is the start of the bit and 0.5 is the middle.\n"
    "A slow channel delays the bit, so the best time can be above 1, after the next bit has started.": (
        "每個 bit 的取樣時間。0 是 bit 的開頭，0.5 是正中間。\n"
        "反應慢的 channel 會讓 bit 延遲，所以最好的時間可能大於 1，也就是下一個 bit 開始之後。"
    ),
    "While all DFE taps are 0: find the phase with the largest eye height after CTLE for random bits.\n"
    "Phases with more wrong bits than others are ruled out first.\n"
    "With DFE taps: find the phase with the largest eye height after the DFE, and set the DFE taps for it too.\n"
    "Noise and crosstalk are left out, because they are equal at every phase. With jitter, Auto stays away "
    "from the eye's edges.\n"
    "Press again after changing other settings.": (
        "DFE tap 全部是 0 時：用隨機 bit 找出 CTLE 之後 eye height 最大的 phase。\n"
        "會先排除錯誤 bit 比較多的 phase。\n"
        "有 DFE tap 時：找出 DFE 之後 eye height 最大的 phase，並一起設定適合它的 DFE tap。\n"
        "Noise 和 crosstalk 在每個 phase 都一樣，所以不計入。有 jitter 時，Auto 會避開 eye 的邊緣。\n"
        "改變其他設定之後，要再按一次。"
    ),
    "Raises high frequencies, which the channel weakens most. Noise and crosstalk are raised too.": (
        "提高被 channel 減弱最多的高頻。Noise 和 crosstalk 也會一起放大。"
    ),
    "Gain at low frequencies, in steps of 1 dB. The gain near the Nyquist frequency hardly changes,\n"
    "so a lower value boosts high frequencies more, and the signal becomes smaller.": (
        "低頻的 gain，每一格是 1 dB。Nyquist 頻率附近的 gain 幾乎不變，\n"
        "所以數值越低，高頻相對提高越多，訊號也會變小。"
    ),
    "Find the Adc with the largest statistical eye height at an error rate of 1e-12,\n"
    "after the DFE if it has taps, and after CTLE while all of them are 0.\n"
    "The simulated eye is a short simulation, so it can be larger at another Adc.\n"
    "It also sets the sampling phase, and the DFE taps if there are any, because both depend on Adc.\n"
    "Press again after changing other settings.": (
        "找出在錯誤率 1e-12 下 statistical eye height 最大的 Adc。\n"
        "有 DFE tap 時以 DFE 之後為準，全部是 0 時以 CTLE 之後為準。\n"
        "Simulated Eye 來自短時間模擬，所以可能在另一個 Adc 比較大。\n"
        "Sampling phase 會一起設定；有 DFE tap 時也會重新設定，因為兩者都和 Adc 有關。\n"
        "改變其他設定之後，要再按一次。"
    ),
    "Ready-made transmitter settings of PCIe Gen6, each with its own C-2, C-1 and C+1.\n"
    "Q0 has no equalization. Changing a tap by hand switches to Custom.": (
        "PCIe Gen6 現成的發送端設定，每個 Preset 有自己的 C-2、C-1 和 C+1。\n"
        "Q0 沒有等化。手動改變 tap 時，會切換成 Custom。"
    ),
    "How the symbols are drawn over each other. The measured values stay the same.\n"
    "Raw Eye: every trace begins at the start of a symbol.\n"
    "Common t_center Eye: the common sampling time of the three eyes is in the middle.": (
        "Symbol 疊在一起的方式。量測數值不會改變。\n"
        "Raw Eye：每條 trace 從 symbol 的開頭開始。\n"
        "Common t_center Eye：三個 eye 共同的取樣時間放在正中間。"
    ),
    "Draws new random symbols. The settings stay as they are.": "產生新的隨機 symbol。設定不變。",
    "Switch the transmitter equalization off, which is Q0. The channel and RX EQ stay as they are.": (
        "關閉發送端等化，也就是 Q0。Channel 和 RX EQ 不變。"
    ),
    "Second pre-cursor tap. It reduces interference from the symbol after the next one.\n"
    "All taps share the full level, so a larger tap makes the signal itself smaller.": (
        "第二個 pre-cursor tap。減少下下個 symbol 造成的干擾。\n"
        "所有 tap 共用滿刻度，所以 tap 越大，訊號本身越小。"
    ),
    "First pre-cursor tap. It reduces interference from the next symbol.\n"
    "All taps share the full level, so a larger tap makes the signal itself smaller.": (
        "第一個 pre-cursor tap。減少下一個 symbol 造成的干擾。\n"
        "所有 tap 共用滿刻度，所以 tap 越大，訊號本身越小。"
    ),
    "Post-cursor tap. It reduces interference from the symbol before.\n"
    "All taps share the full level, so a larger tap makes the signal itself smaller.": (
        "Post-cursor tap。減少前一個 symbol 造成的干擾。\n"
        "所有 tap 共用滿刻度，所以 tap 越大，訊號本身越小。"
    ),
    "Random noise at the receiver input, before CTLE. The full transmitter level is 1,\n"
    "and each PAM4 eye has at most one third of the NRZ eye height.": (
        "接收端輸入的隨機 noise，在 CTLE 之前加入。發送端的滿刻度是 1，\n"
        "而每個 PAM4 eye 最多只有 NRZ eye 的三分之一高。"
    ),
    "The eye, its values, and the errors are measured after this stage.\n"
    "Changing the CTLE or a DFE tap switches to a view that shows its effect.\n"
    "The DFE view can have another sampling phase, the best one for a DFE.": (
        "Eye、它的數值和錯誤數會在這一級之後量測。\n"
        "改變 CTLE 或 DFE tap 時，會自動切換到看得出效果的 view。\n"
        "DFE view 的 sampling phase 可能不同，它使用最適合 DFE 的 phase。"
    ),
    "Switch CTLE and DFE off, and return to 3 DFE taps. TX EQ and the channel stay as they are.": (
        "關閉 CTLE 和 DFE，並回到 3 個 DFE tap。TX EQ 和 channel 不變。"
    ),
    "Set all DFE taps from the first post-cursors, and show the signal after the DFE.\n"
    "Press again after changing TX EQ, the channel, or CTLE.": (
        "由前幾個 post-cursor 設定所有 DFE tap，並顯示 DFE 之後的訊號。\n"
        "改變 TX EQ、channel 或 CTLE 之後，要再按一次。"
    ),
    "Find the Adc with the largest statistical eye height at an error rate of 1e-6,\n"
    "after the DFE where the DFE is measured, and after CTLE otherwise. The smallest of the three eyes counts.\n"
    "The eye in this window is a short simulation, so it can be larger at another Adc.\n"
    "With the DFE it also sets the DFE taps, because they depend on Adc.\n"
    "Press again after changing other settings.": (
        "找出在錯誤率 1e-6 下 statistical eye height 最大的 Adc，以三個 eye 中最小的為準。\n"
        "量測 DFE 時以 DFE 之後為準，否則以 CTLE 之後為準。\n"
        "這個視窗的 eye 來自短時間模擬，所以可能在另一個 Adc 比較大。\n"
        "量測 DFE 時也會一起設定 DFE tap，因為它們和 Adc 有關。\n"
        "改變其他設定之後，要再按一次。"
    ),
    "3 taps remove what the last three symbols leave behind, and 16 taps also later reflections.\n"
    "With 16, taps 4 to 16 are set automatically now and by Auto DFE. Auto DFE then also keeps the limits\n"
    "of the PCIe 6.0 reference receiver, which can leave a part of a strong reflection.": (
        "3 個 tap 消除前三個 symbol 留下的干擾，16 個 tap 還能消除更晚的 reflection。\n"
        "選 16 個時，tap 4 到 16 會在這時和按 Auto DFE 時自動設定。Auto DFE 也會遵守\n"
        "PCIe 6.0 reference receiver 的上限，所以強烈的 reflection 可能無法完全消除。"
    ),
    "Load the settings of both tabs from a file.": "從檔案載入兩個分頁的設定。",
    "Save the settings of both tabs in one file, with the random patterns and the loaded channels.": (
        "把兩個分頁的設定存成一個檔案，包含隨機 pattern 和載入的 channel。"
    ),
    "Save the settings, plots and results of the shown tab as a web page (HTML). It cannot be loaded again.": (
        "把目前分頁的設定、圖表和結果存成網頁（HTML）。報告無法再載入程式。"
    ),
    "Take back the last change of a setting, in either tab.": "取消最近一次的設定變更，兩個分頁都適用。",
    "Repeat the change that was taken back last.": "重做剛才取消的變更。",
    "Color both eye diagrams by how often the signal passes each point.\n"
    "Brighter means more often, on a logarithmic scale. The signal after the DFE is not affected.": (
        "依訊號經過每個點的次數，為兩個分頁的 eye diagram 上色。\n"
        "越亮代表次數越多，採用對數刻度。DFE 之後的訊號不受影響。"
    ),
    "Measure every TX preset of the shown tab with its current channel, noise, jitter and crosstalk.": (
        "用目前分頁的 channel、noise、jitter 和 crosstalk，量測每個 TX Preset。"
    ),
    "Try every TX preset of the shown tab with every CTLE setting, and list the largest eyes.": (
        "把目前分頁的每個 TX Preset 和每個 CTLE 設定都試一遍，列出最大的 eye。"
    ),
    "Calculate the eye of the shown tab at error rates that no short simulation can reach.": (
        "計算目前分頁在極低錯誤率下的 eye，這是短時間模擬做不到的。"
    ),
    "Keep the results of the shown tab as a reference, and compare them with the settings you try next.": (
        "把目前分頁的結果留作 reference，和你接下來嘗試的設定比較。"
    ),
    "Choose what to try in Setting. Line Loss needs Lossy Line as the Channel Model in the main window.": (
        "在 Setting 選要試的項目。選 Line Loss 時，主視窗的 Channel Model 要先選成 Lossy Line。"
    ),
    "First choose Lossy Line as the Channel Model in the main window, and set its Loss and Data rate there.": (
        "先在主視窗把 Channel Model 選成 Lossy Line，並設定它的 Loss 和 Data rate。"
    ),
    "Try many values of one setting, to find where the eye is largest and where it closes.": (
        "自動幫你試一個設定的許多值，找出 eye 在哪個值最大、到哪個值會閉合。"
    ),
    "Show how fast the same line can run: 8, 16, 32 or 64 GT/s.": (
        "看同一條線路能跑到多快：8、16、32 或 64 GT/s。"
    ),
    "How to use it: choose the Setting. The others stay as in the main window, except for those with a "
    "checked Auto box.": (
        "怎麼用：在 Setting 選一個設定。其他設定維持主視窗的值，只有勾選 Auto 的會自動調整。"
    ),
    "How to read it: each point is one value that was tried. At 0, the eye is closed. The upright dashed line "
    "is your present value, and the level one is the limit of View > Units and Eye Limits.": (
        "怎麼看：每一點是試過的一個值，降到 0 就是 eye 閉合。直的虛線是你目前的值，"
        "橫的虛線是 View > Units and Eye Limits 的合格線。"
    ),
    "The result is written below the plots. For example, Line Loss shows how much more loss the line can "
    "have.": (
        "結論寫在圖的下方。例如選 Line Loss，可以看出線路還能再多多少 loss。"
    ),
    "How to use it: first choose Lossy Line as the Channel Model in the main window. The calculation can take "
    "a minute.": (
        "怎麼用：先在主視窗把 Channel Model 選成 Lossy Line。計算可能需要一分鐘。"
    ),
    "How to read it: each row is one data rate with the best settings found for it. Green is an open eye, "
    "yellow one below the limits of View > Units and Eye Limits, and red a closed one.": (
        "怎麼看：每一列是一個資料速率，並使用替它找到的最好設定。綠色是 eye 打開，"
        "黃色是未達 View > Units and Eye Limits 的合格線，紅色是閉合。"
    ),
    "Click a row to use its line and all of its settings in the main window. A bold row is in use there.": (
        "點一列，就會在主視窗使用該列的線路和所有設定。粗體的那一列是目前使用的設定。"
    ),
    "Choose in RX Eye/Wave View of the main window where to measure (PAM4 only: NRZ is measured at the end of the link). Click a row to use its preset.": (
        "在主視窗的 RX Eye/Wave View 選擇要在哪裡量測（只有 PAM4；NRZ 固定量整條線路的最後）。點一列就會套用該 Preset。"
    ),
    "Choose the CTLE Type in the main window, then press Search Again. Click a row to use its settings.": (
        "先在主視窗選 CTLE Type，再按 Search Again。點一列就會套用該列的設定。"
    ),
    "Choose in RX Eye/Wave View of the main window where to measure (PAM4 only: NRZ is measured at the end of the link), and here the Target Error Rate.": (
        "在主視窗的 RX Eye/Wave View 選擇要在哪裡量測（只有 PAM4；NRZ 固定量整條線路的最後），並在這裡選 Target Error Rate。"
    ),
    "Change a setting in the main window to compare it. For a new reference, press Keep Current as Reference.": (
        "在主視窗改變設定，就會和 reference 比較。要換新的 reference 時，按 Keep Current as Reference。"
    ),
    "Choose in RX Eye/Wave View of the main window where to measure (PAM4 only: NRZ is measured at the end of the link). Click the map to use the taps at that "
    "point.": (
        "在主視窗的 RX Eye/Wave View 選擇要在哪裡量測（只有 PAM4；NRZ 固定量整條線路的最後）。點圖上的位置就會套用該處的 tap。"
    ),
    "Set the noise and the DFE taps in the PAM4 tab, for example with Auto DFE, and here the number of "
    "Symbols.": (
        "在 PAM4 分頁設定 noise 和 DFE tap（可以按 Auto DFE），並在這裡選 Symbols 數量。"
    ),
    "Height and Width are calculated for endless random data. Simulated Eye and Errors come from one short "
    "sequence.": (
        "Height 和 Width 是對無限長的隨機資料計算的。Simulated Eye 和 Errors 則來自一段短序列。"
    ),
    "How to use it: set the channel in the main window, and choose in RX Eye/Wave View where to measure (PAM4 only: NRZ is measured at the end of the link). "
    "Click a row to use its preset.": (
        "怎麼用：在主視窗設定 channel，並用 RX Eye/Wave View 選擇要在哪裡量測（只有 PAM4；NRZ 固定量整條線路的最後）。點一列就會套用該 Preset。"
    ),
    "How to read it: each row is one preset. The green row has the largest eye height at the target error "
    "rate. The selected row is the preset in use.": (
        "怎麼看：每一列是一個 Preset。綠色那一列在目標錯誤率下的 eye height 最大。選取的那一列是目前使用的 Preset。"
    ),
    "In the NRZ tab, every preset gets its own Auto sampling phase. In the DFE view, it also gets its own "
    "Auto DFE taps. A click applies them too.": (
        "在 NRZ 分頁，每個 Preset 使用自己的 Auto sampling phase；在 DFE view，也使用自己的 Auto DFE tap。點選時會一起套用。"
    ),
    "How to use it: choose the CTLE Type in the main window. The search starts by itself. After a change in "
    "the main window, press Search Again. Click a row to use its settings.": (
        "怎麼用：在主視窗選 CTLE Type，開啟視窗後會自動開始搜尋。之後在主視窗改了設定，要按 Search Again。點一列就會套用該列的設定。"
    ),
    "How to read it: each row is one TX preset with one CTLE setting, and the first row is the best. It is "
    "green if its eye is open. The selected row is the setting in use.": (
        "怎麼看：每一列是一個 TX Preset 搭配一個 CTLE 設定，第一列最好；它的 eye 打開時會是綠色。選取的那一列是目前使用的設定。"
    ),
    "Each combination uses its own Auto sampling phase and Auto DFE taps, and is measured after the DFE.": (
        "每種組合都使用自己的 Auto sampling phase 和 Auto DFE tap，並在 DFE 之後量測。"
    ),
    "How to use it: choose in RX Eye/Wave View of the main window where to measure (PAM4 only: NRZ is measured at the end of the link). A lower Target Error Rate "
    "is stricter, so the eye gets smaller.": (
        "怎麼用：在主視窗的 RX Eye/Wave View 選擇要在哪裡量測（只有 PAM4；NRZ 固定量整條線路的最後）。Target Error Rate 越低越嚴格，eye 也會越小。"
    ),
    "Upper plot: inside the colored outline, decisions are wrong at most as often as the target. The larger "
    "this area, the better.": (
        "上圖：在彩色輪廓裡面取樣，判斷錯誤的機率不會超過目標。這個範圍越大越好。"
    ),
    "Lower plot: the error rate for each sampling time. Where the curve is below the dashed line, the target "
    "is reached.": (
        "下圖：每個取樣時間的錯誤率。曲線低於虛線的地方，就達到目標。"
    ),
    "Thick bars: the limits of View > Units and Eye Limits, for height and width. Green bars fit into the eye, "
    "red bars do not.": (
        "粗線：View > Units and Eye Limits 的高度和寬度合格線。綠色代表 eye 放得下，紅色代表放不下。"
    ),
    "Show results in mV and ps, and choose how large the eye must be at each data rate.": (
        "用 mV 和 ps 顯示結果，並設定每個資料速率的 eye 至少要多大。"
    ),
    "Choose the unit, and enter how large the eye must be. Every window and the report then use it.": (
        "選擇單位，並輸入 eye 至少要多大。所有視窗和報告都會跟著使用。"
    ),
    "How to use it: enter the TX swing of your transmitter, and for each data rate the smallest height and width "
    "that you accept. 0 means no limit.": (
        "怎麼用：輸入發送端的 TX swing，以及每個資料速率可接受的最小高度和寬度。0 代表不設合格線。"
    ),
    "TX Swing is the full signal from lowest to highest, so half of it is the full level of 1. It only converts "
    "results into mV, and changes no result.": (
        "TX Swing 是訊號從最低到最高的電壓，所以它的一半就是相對值 1。它只用來把結果換算成 mV，不會改變模擬結果。"
    ),
    "The limits are compared with the smallest statistical eye, at an error rate of 1e-12 for NRZ and 1e-6 for "
    "PAM4. Simulated eyes are not compared.": (
        "合格線是和最小的 statistical eye 比較，NRZ 用 1e-12 的錯誤率，PAM4 用 1e-6。Simulated Eye 不會拿來比較。"
    ),
    "They are meant for the eye after the equalization of the receiver, at the end of the link.": (
        "合格線是給接收端等化之後的 eye 用的，也就是整條線路的最後。"
    ),
    "The limits at the start come from published receiver tests: 15 mV and 0.3 UI at 16 and 32 GT/s, 6 mV and "
    "0.1 UI at 64 GT/s. No reliable values were found for the other data rates.": (
        "預設的合格線來自公開的接收端測試資料：16 和 32 GT/s 是 15 mV、0.3 UI，64 GT/s 是 6 mV、0.1 UI。"
        "其他速率找不到可靠的數值，所以沒有預設。"
    ),
    "The swing and the limits are saved in the settings file. The unit is kept for the next start.": (
        "TX Swing 和合格線會存在設定檔裡。單位則會保留到下次開啟程式。"
    ),
    "This is a teaching model. An eye that passes here can still fail a real compliance test.": (
        "這是教學用的模型。在這裡通過，不代表真正的 compliance 測試也會通過。"
    ),
    "Relative: voltages are parts of the full transmitter level, and times are parts of a UI.\n"
    "mV and ps: as on an oscilloscope. The program keeps this choice for the next start.": (
        "Relative：電壓以發送端的最大電壓為 1，時間以 UI 表示。\n"
        "mV and ps：和示波器一樣的單位。程式會記住這個選擇，下次開啟時繼續使用。"
    ),
    "Differential, peak to peak. PCIe transmitters use about 800 to 1200 mV.": (
        "差動訊號的 peak to peak 電壓。PCIe 發送端大約是 800 到 1200 mV。"
    ),
    "0 means no limit.": "0 代表不設合格線。",
    "Use a swing of 800 mV and the published limits again. The unit stays.": (
        "TX Swing 回到 800 mV，合格線回到公開資料的數值。單位不變。"
    ),
    "How to use it: the settings at the first opening become the reference. Then change something in the main "
    "window. Return to Reference brings the old settings back.": (
        "怎麼用：第一次開啟時的設定會成為 reference，接著在主視窗改變設定。按 Return to Reference 可以回到原來的設定。"
    ),
    "How to read it: Difference is green if the current settings are better, and red if they are worse. "
    "Changed Settings lists what you have changed. The pink dotted line is the eye of the reference.": (
        "怎麼看：Difference 是綠色代表目前的設定比較好，紅色代表比較差。Changed Settings 會列出你改了什麼。粉紅色虛線是 reference 的 eye。"
    ),
    "How to use it: choose in RX Eye/Wave View of the main window where to measure (PAM4 only: NRZ is measured at the end of the link). Click a cell or a preset "
    "to use its taps.": (
        "怎麼用：在主視窗的 RX Eye/Wave View 選擇要在哪裡量測（只有 PAM4；NRZ 固定量整條線路的最後）。點一格或一個 Preset，就會套用它的 tap。"
    ),
    "How to read it: the lighter the blue, the larger the eye height. Gray is a closed eye. The orange cross "
    "is your present setting, the green square is the largest height, and circles are presets.": (
        "怎麼看：藍色越淺，eye height 越大；灰色代表 eye 閉合。橘色十字是你目前的設定，綠色方框是最大的 eye height，圓圈是 Preset。"
    ),
    "A click also uses the Auto sampling phase of the NRZ tab, and the Auto DFE taps if the eye is measured "
    "after the DFE.": (
        "點選時也會套用 NRZ 分頁的 Auto sampling phase；如果在 DFE 之後量測，還會套用 Auto DFE tap。"
    ),
    "How to use it: set the noise and the DFE taps in the PAM4 tab, for example with Auto DFE. More Symbols "
    "show rarer errors, but take longer.": (
        "怎麼用：在 PAM4 分頁設定 noise 和 DFE tap（可以按 Auto DFE）。Symbols 越多，越能看到少見的錯誤，但需要更久。"
    ),
    "How to read it: compare the three rows. Correct feedback: as if the DFE never used a wrong decision. "
    "Real feedback: a wrong decision disturbs the next symbols, so one error becomes a burst.": (
        "怎麼看：比較三列。Correct feedback 假設 DFE 從不使用錯誤的判斷。Real feedback 則是一個錯誤的判斷會影響後面的 symbol，一個錯誤就變成一連串錯誤（burst）。"
    ),
    "Precoding: errors in a burst that alternate between too high and too low cancel, but its end becomes a "
    "new error.": (
        "Precoding：burst 裡忽高忽低交替的錯誤會互相抵銷，但 burst 結束處會多一個錯誤。"
    ),
    "The plots show how often a burst has at least this many wrong symbols, and at least this length.": (
        "兩張圖顯示 burst 至少有這麼多個錯誤 symbol，以及至少有這麼長的機率。"
    ),
    "Move the mouse over the map to read a value.": (
        "把滑鼠移到圖上，就會顯示該處的數值。"
    ),
    "The selected channel model does not use Low-pass Alpha.": (
        "目前選的 Channel Model 沒有使用 Low-pass Alpha。請在主視窗把 Channel Model 選成 Low-pass，或在 Setting 選其他設定。"
    ),
    "The channel is not a lossy line. Choose a channel model with Lossy Line in the main window.": (
        "目前的 channel 不是 Lossy Line。請在主視窗把 Channel Model 選成 Lossy Line。"
    ),
    "Crosstalk is off. Choose Far-end or Near-end in the main window, with a strength above 0.": (
        "目前沒有 crosstalk。請在主視窗把 Crosstalk 選成 Far-end 或 Near-end，強度要大於 0。"
    ),
    "Load an S-parameter file or choose Cascaded Parts in the main window, and choose here how fast the test edge "
    "rises.": (
        "先在主視窗載入 S-parameter 檔或選 Cascaded Parts，並在這裡選擇測試 edge 上升得多快。"
    ),
    "Show the impedance along the channel of the shown tab, to find where the signal is reflected.": (
        "顯示目前分頁的 channel 沿路的阻抗，找出訊號在哪裡反射。"
    ),
    "How fast the test edge rises from 20% to 80%. A faster edge shows shorter parts of the channel.\n"
    "Fastest: as fast as the highest frequency in the file allows. A faster choice than that is not used.": (
        "測試 edge 從 20% 上升到 80% 的時間。越快，越能看到 channel 裡短小的部分。\n"
        "Fastest：檔案的最高頻率所允許的最快時間。選得比它更快時，仍使用這個時間。"
    ),
    "A fast edge is sent into the channel. Wherever the impedance changes, a part of it comes back. Its time shows "
    "where that is, and its size shows the impedance. This is called time domain reflectometry (TDR).": (
        "把一個很快的 edge 送進 channel，阻抗一有變化，就會有一部分反射回來。"
        "從回來的時間可以知道位置，從大小可以知道阻抗。這個方法叫做 time domain reflectometry（TDR）。"
    ),
    "How to use it: load an S-parameter file in the main window, or choose Cascaded Parts there. A slower Rise "
    "Time hides short parts of the channel, just as a slower signal hardly notices them.": (
        "怎麼用：在主視窗載入 S-parameter 檔，或選 Cascaded Parts。Rise Time 越慢，短小的部分越看不出來，"
        "就像速度慢的訊號幾乎不受它們影響。"
    ),
    "How to read it: a flat part of the curve is a line with one impedance. A short dip is a place with too much "
    "capacitance, and a short peak one with too much inductance. A via or a connector can cause either.": (
        "怎麼看：曲線平坦的一段，是阻抗固定的線路。短短的凹陷代表那裡電容太多，短短的凸起代表電感太多。"
        "Via 和 connector 都可能造成這兩種情況。"
    ),
    "Blue is measured from the input, orange from the output. Trust the curve whose end is closer: loss lets a "
    "curve drift, and earlier reflections disturb what lies behind them.": (
        "藍色是從輸入端量，橘色是從輸出端量。看某個位置時，以離它較近那一端的曲線為準："
        "loss 會讓曲線越走越偏，前面的反射也會影響後面的結果。"
    ),
    "Lower plot: how much is reflected at each frequency. The lower, the better.": (
        "下圖：每個頻率有多少訊號被反射，越低越好。"
    ),
    "The dashed level line is the reference resistance of the file, or the termination of Cascaded Parts. It is not "
    "the target of your design.": (
        "橫的虛線是檔案的 reference resistance，或 Cascaded Parts 的 Termination，不是你的設計目標。"
    ),
    "This window changes nothing in the simulation. The eye uses only what passes through the channel, with a "
    "transmitter and a receiver that match the reference resistance.": (
        "這個視窗不會改變模擬結果。Eye 只使用穿過 channel 的部分，並假設發送端和接收端都與 reference resistance 匹配。"
    ),
    "The channel has no reflections to show. In the main window, choose S-parameters (.s2p, .s4p) as the Channel Model "
    "and load a file, or choose Cascaded Parts.": (
        "目前的 channel 沒有反射可以顯示。請在主視窗把 Channel Model 選成 S-parameters (.s2p, .s4p) 並載入檔案，"
        "或選 Cascaded Parts。"
    ),
    # Cascaded Parts
    "Choose the parts of the channel, such as packages, boards, connectors and S-parameter files.": (
        "選擇 channel 由哪些部分組成，例如 package、電路板、connector 和 S-parameter 檔。"
    ),
    "The file of a part ends below {} GHz, so the eye looks smaller here than with complete data.": (
        "其中一段的檔案在 {} GHz 以下就結束，所以這裡的 eye 會比資料完整時小。"
    ),
    "List the parts from the transmitter (top) to the receiver (bottom). Click a cell twice to change it.": (
        "從發送端（最上面）到接收端（最下面）依序列出每一段。點兩下格子就能修改。"
    ),
    "Puts the packages, boards and connectors of a link behind each other, to see how much each one adds to the loss and "
    "what the whole link does to the eye.": (
        "把一條 link 的 package、電路板和 connector 依序接起來，看每一段各占多少 loss，以及整條 link 對 eye 的影響。"
    ),
    "How to use it: choose Cascaded Parts as the Channel Model and press Edit Parts. Start with Load Example, then enter "
    "the loss, impedance and delay of your own parts. A part can also be a .s2p or .s4p file.": (
        "怎麼用：把 Channel Model 選成 Cascaded Parts，再按 Edit Parts。先用 Load Example 載入範例，"
        "再改成你自己每一段的 loss、阻抗和延遲。其中一段也可以是 .s2p 或 .s4p 檔。"
    ),
    "How to read it: the last column is the loss of each part at the selected data rate. The line below adds them up. What "
    "is left over comes from reflections between the parts and from capacitances.": (
        "怎麼看：最後一欄是每一段在目前資料速率下的 loss，下方會把它們加總。多出來的部分來自各段之間的反射和電容。"
    ),
    "To see where the signal is reflected, open View > Impedance Profile (TDR).": (
        "想知道訊號在哪裡反射，請開啟 View > Impedance Profile (TDR)。"
    ),
    "The examples have the largest loss that PCIe 3.0, 4.0 and 5.0 allow for each part. Their impedances, delays and "
    "capacitances are only typical values, so enter your own.": (
        "範例的 loss 是 PCIe 3.0、4.0、5.0 分配給每一段的上限。阻抗、延遲和電容只是常見的數值，請改成你自己的。"
    ),
    "The parts keep their length when the data rate changes, so a higher rate has more loss.": (
        "改變資料速率時，每一段的長度不變，所以速率越高，loss 越大。"
    ),
    "Replace all parts with an example. It has the largest loss that a link of this PCIe generation may have.\n"
    "The name of the example is shown until you change a part. Edit > Undo brings your parts back.": (
        "用範例取代所有的部分。範例的 loss 是該代 PCIe 允許的上限。\n"
        "選完會顯示範例的名稱，直到你改動任何一段。用 Edit > Undo 可以恢復原本的內容。"
    ),
    "Frequency that the losses in the table belong to. The loss at other frequencies follows from it.": (
        "表格裡的 loss 是在這個頻率的數值。其他頻率的 loss 會由它推算。"
    ),
    "Differential resistance of the transmitter and of the receiver. Another impedance next to them reflects.": (
        "發送端和接收端的 differential 電阻。旁邊的阻抗如果不同，就會產生反射。"
    ),
    "Any name, from the transmitter at the top to the receiver at the bottom.": (
        "名稱可以自己取。最上面是發送端，最下面是接收端。"
    ),
    "Loss of the part alone, at the frequency in Loss Given at. Half comes from the conductor, and half from the "
    "dielectric.": (
        "這一段本身的 loss，頻率是 Loss Given at 的設定。一半來自 conductor，一半來自 dielectric。"
    ),
    "Differential impedance of the part. A change between parts reflects the signal.": (
        "這一段的 differential 阻抗。前後兩段的阻抗不同，就會反射訊號。"
    ),
    "Time the signal needs through the part, one way. It decides when echoes arrive.": (
        "訊號單程通過這一段的時間。它決定回波什麼時候到達。"
    ),
    "Capacitance from each line to ground at the input of the part, such as a die pad or a via.": (
        "這一段輸入端，每條線對地的電容，例如 die pad 或 via。"
    ),
    "Capacitance from each line to ground at the output of the part, such as a die pad or a via.": (
        "這一段輸出端，每條線對地的電容，例如 die pad 或 via。"
    ),
    "Loss of the part alone at the Nyquist frequency of the selected data rate.": (
        "這一段本身在目前資料速率的 Nyquist frequency 的 loss。"
    ),
    "Add a line behind the selected part.": "在選取的那一段後面加上一段線路。",
    "Use a .s2p or .s4p file for the selected part, instead of its loss, impedance and delay.": (
        "選取的那一段改用 .s2p 或 .s4p 檔，取代它的 loss、阻抗和延遲。"
    ),
    "Use loss, impedance and delay for the selected part again.": "選取的那一段改回用 loss、阻抗和延遲設定。",
    "Move the selected part towards the transmitter.": "把選取的那一段往發送端移動。",
    "Move the selected part towards the receiver.": "把選取的那一段往接收端移動。",
    "Delete the selected part.": "刪除選取的那一段。",
    "The channel model is not Cascaded Parts now, so these parts are not used.": (
        "目前的 Channel Model 不是 Cascaded Parts，所以沒有使用這些部分。"
    ),
    "The parts were not changed.": "沒有改變任何部分。",
    "{} must be a number from {} to {}.": "{} 必須是 {} 到 {} 之間的數字。",
    "{} cannot be used.": "無法使用 {}。",
    "The delays of all parts add up to {} ps. At most {} ps are possible.": "所有部分的延遲加起來是 {} ps，最多只能有 {} ps。",
    "The files of all parts together have more than {} frequency points.": "所有部分的檔案加起來超過 {} 個頻率點。",
    "{}: the frequency step of {} MHz is too large for its delay.": "{}：以它的延遲來說，{} MHz 的頻率間隔太大。",
    "{} starts at {} MHz. Its delay needs {} MHz or less.": "{} 從 {} MHz 開始，而它的延遲需要 {} MHz 以下。",
    "- Cascaded Parts joins packages, boards and connectors, with the reflections between them.": (
        "- Cascaded Parts 把 package、電路板和 connector 接在一起，也包含各段之間的反射。"
    ),
    "The settings file is from an older version, which did not save the reflections. Load the S-parameter file again.": (
        "這個設定檔是舊版程式存的，沒有保存反射資料。請重新載入 S-parameter 檔。"
    ),
    "The impedance cannot be calculated: the channel has no delay.": "無法計算阻抗：這個 channel 沒有延遲。",
    "The impedance cannot be calculated: the frequency step of {} MHz is too large for this channel's delay.": (
        "無法計算阻抗：以這個 channel 的延遲來說，{} MHz 的頻率間隔太大。"
    ),
    "The impedance cannot be calculated: the file starts at {} MHz. This channel's delay needs {} MHz or less.": (
        "無法計算阻抗：檔案從 {} MHz 開始，而這個 channel 的延遲需要 {} MHz 以下。"
    ),
    "The channel of the {} tab is not a lossy line.": (
        "{} 分頁的 channel 不是 Lossy Line。"
    ),
    "Select Lossy Line or Lossy Line + Reflection as its Channel Model.": (
        "請把它的 Channel Model 選成 Lossy Line 或 Lossy Line + Reflection。"
    ),
    "Show the statistical eye height of the shown tab for every combination of C-1 and C+1.": (
        "顯示目前分頁在每種 C-1 和 C+1 組合下的 statistical eye height。"
    ),
    "Simulate millions of PAM4 symbols, to show how a wrong DFE decision causes more errors, "
    "and what precoding changes.": (
        "模擬數百萬個 PAM4 symbol，看一個錯誤的 DFE 判斷如何引起更多錯誤，"
        "以及 precoding 能改變什麼。"
    ),
    "Language of all explanations, also of those in the main window. It is kept for the next start.": (
        "所有說明的語言，包括主視窗中的說明。下次啟動時會沿用。"
    ),
    "Open a list of all functions, with an explanation of each.": "開啟所有功能的清單，點選後顯示說明。",
    "TX preset in use. Custom means that the taps were set by hand.": (
        "目前使用的 TX Preset。Custom 代表 tap 是手動設定的。"
    ),
    "Preshoot and de-emphasis in dB, which follow from C-1 and C+1.": (
        "由 C-1 和 C+1 換算的 preshoot 和 de-emphasis，單位是 dB。"
    ),
    "Channel model in use, with its main setting.": "目前使用的 channel model 和它的主要設定。",
    "Main tap: what the other taps leave of the full level.": "Main tap：滿刻度扣掉其他 tap 之後剩下的部分。",
    "The gap between the samples of sent ones and sent zeros at the sampling phase. 0 or less means that the eye is closed.\n"
    "It leaves out the worst 5% of each group, so an open eye can still have a few wrong bits.": (
        "在 sampling phase，送出 1 和送出 0 的取樣點之間的空隙。0 以下代表 eye 已經閉合。\n"
        "每一組最差的 5% 不列入計算，所以 eye 打開時仍可能有少數錯誤的 bit。"
    ),
    "Eye height at the end of the link, whatever RX Eye/Wave View shows: after the last stage that is switched on.\n"
    "It is calculated for endless random data, at the error rate in its name. Red means closed or below the limit.\n"
    "The small number is the difference that your last change made. Undo goes back to the value before it.\n"
    "This is a teaching model and not a compliance result. Statistical Eye also shows the width.": (
        "整條線路最後的 eye height：在最後一個有開啟的級之後量測，和 RX Eye/Wave View 選什麼無關。\n"
        "對無限長的隨機資料，以名稱裡的錯誤率計算。紅色代表 eye 閉合，或低於合格線。\n"
        "旁邊的小字是上一次改變造成的差。Undo 會回到改變之前的值。\n"
        "這是教學模型，不是 compliance 結果。Statistical Eye 還會顯示 width。"
    ),
    "Wrong symbols and wrong bits in one short sequence. These are not error rates.": (
        "一段短序列中錯誤的 symbol 數和 bit 數。這不是錯誤率。"
    ),
    "Common sampling time of all three eyes, from the start of the symbol.\n"
    "Above 1 UI, the channel delays the symbol so much that the largest eye comes after its end.": (
        "三個 eye 共同的取樣時間，從 symbol 的開頭算起。\n"
        "大於 1 UI 時，表示 channel 的延遲很大，最大的 eye 出現在 symbol 結束之後。"
    ),
    "C-2 / C-1 / C0 / C+1 in use.": "目前使用的 C-2 / C-1 / C0 / C+1。",
    "Heights of the upper, middle and lower eye at the sampling time.": (
        "取樣時間上，upper、middle 和 lower eye 的高度。"
    ),
    "The smallest of the upper, middle and lower eye. 0 or less means that it is closed.": (
        "Upper、middle 和 lower eye 中最小的一個。0 或負數代表閉合。"
    ),
    "Range of all samples at the sampling time, from the lowest to the highest.": (
        "取樣時間上所有 sample 的範圍，從最低到最高。"
    ),
    "Height: range of thresholds that reach the target at the sampling point.\n"
    "Width: range of sampling times that reach it with the threshold in the middle of the eye.": (
        "Height：在取樣點上，能達到目標錯誤率的 threshold 範圍。\n"
        "Width：threshold 在 eye 正中間時，能達到目標錯誤率的取樣時間範圍。"
    ),
    "Calculated for endless random data, so the test pattern has no influence. Jitter is not limited here, "
    "and all earlier DFE decisions count as correct. This is a teaching model and not a compliance result.": (
        "對無限長的隨機資料計算，所以 test pattern 沒有影響。這裡的 jitter 沒有上限，並假設 DFE 先前的判斷全部正"
        "確。這是教學模型，不是 compliance 結果。"
    ),
    "Compare with the current settings from now on.": "從現在起，和目前的設定比較。",
    "Use the settings of the reference again. Undo (Ctrl+Z) brings the current ones back.": (
        "重新使用 reference 的設定。用 Undo（Ctrl+Z）可以回到目前的設定。"
    ),
    "The statistical values are calculated for endless random data. The simulated eye and the errors come "
    "from one short sequence. This is a simplified model: small differences are not meaningful.": (
        "統計數值是對無限長的隨機資料計算的。Simulated eye 和錯誤數則來自一段短序列。這是簡化的模型：小差異沒有意"
        "義。"
    ),
    "The setting that gets many values. All others stay as they are in the main window.": (
        "要使用許多不同值的設定。其他設定維持主視窗的值。"
    ),
    "On: every value gets its own Auto sampling phase, and its own Auto DFE taps if the eye is measured\n"
    "after the DFE. The receiver adapts, as a real one does.\n"
    "Off: every value uses the phase and the taps of the main window.": (
        "勾選：每個值都使用自己的 Auto sampling phase；在 DFE 之後量測時，也使用自己的 Auto DFE tap。\n"
        "接收端會自動適應，和真實的接收端一樣。\n"
        "不勾選：每個值都使用主視窗的 phase 和 tap。"
    ),
    "On: every value gets its own CTLE setting, the one with the largest statistical eye height at the\n"
    "target error rate. The eye is then measured after the CTLE or the DFE. This takes longer.\n"
    "Off: every value uses the CTLE setting of the main window.": (
        "勾選：每個值都使用自己的 CTLE 設定，也就是在目標錯誤率下 statistical eye height 最大的那個。\n"
        "Eye 會在 CTLE 或 DFE 之後量測，計算時間比較長。\n"
        "不勾選：每個值都使用主視窗的 CTLE 設定。"
    ),
    "On: every value gets its own Auto DFE taps, if the eye is measured after the DFE.\n"
    "The sampling phase is always chosen automatically.\n"
    "Off: every value uses the taps of the main window.": (
        "勾選：在 DFE 之後量測時，每個值都使用自己的 Auto DFE tap。\n"
        "Sampling phase 一律自動選擇。\n"
        "不勾選：每個值都使用主視窗的 tap。"
    ),
    "The height is measured where decisions are wrong at most this often.\n"
    "PCIe uses 1e-12 up to 32 GT/s, and 1e-6 at 64 GT/s, where errors are corrected afterwards.": (
        "Height 是在判斷錯誤的機率不超過這個值時量到的。\n"
        "PCIe 到 32 GT/s 為止使用 1e-12；64 GT/s 事後會更正錯誤，所以使用 1e-6。"
    ),
    "More symbols show rarer errors, but take longer.\n"
    "The simulation ends sooner when it has seen many errors.": (
        "Symbol 越多，越能看到罕見的錯誤，但需要更久。\n"
        "看到足夠多的錯誤時，模擬會提早結束。"
    ),
    "Always measured after the DFE with its current taps, for random symbols, at the sampling phase for "
    "the DFE. A burst ends after as many correct symbols as the DFE has taps, so it can contain correct "
    "symbols. There is no error correction. This is a teaching model and not a compliance result.": (
        "固定在 DFE 之後量測，使用目前的 tap、隨機 symbol，以及 DFE 使用的 sampling phase。連續正確的 symbol 數"
        "達到 DFE 的 tap 數時，一個 burst 才算結束，所以 burst 中可能包含正確的 symbol。這裡沒有錯誤更正。這是教"
        "學模型，不是 compliance 結果。"
    ),
    "As if the DFE always knew the sent symbols. The statistical eye assumes this too.": (
        "假設 DFE 永遠知道送出的 symbol 是什麼。Statistical eye 也採用這個假設。"
    ),
    "The DFE feeds back its own decisions. A wrong one disturbs the next symbols.": (
        "DFE 回授自己的判斷結果。判斷錯誤時，會干擾接下來的 symbol。"
    ),
    "The transmitter sends each symbol minus the one it sent before, and the receiver adds them again.\n"
    "Errors that alternate between too high and too low cancel, but the end of a burst becomes a new error.": (
        "發送端送出每個 symbol 減去前一次送出的 symbol，接收端再加回來。\n"
        "偏高和偏低交替出現的錯誤會互相抵消，但 burst 的結尾會變成一個新的錯誤。"
    ),
    "Wrong bits in one short sequence. This is not an error rate.": "一段短序列中錯誤的 bit 數。這不是錯誤率。",
    "ISI sum adds the size of every cursor except Main. Smaller is better.\n"
    "The DFE stage assumes that all earlier decisions are correct.\n"
    "NRZ TX EQ is not a linear filter, so NRZ cursors use its best linear fit for random bits.": (
        "ISI sum 是 Main 以外所有 cursor 的大小總和，越小越好。\n"
        "DFE 這一級假設先前的判斷全部正確。\n"
        "NRZ TX EQ 不是線性濾波器，所以 NRZ cursor 使用它對隨機 bit 的最佳線性近似。"
    ),
    "Simplified: a boost of high frequencies that you set freely. It does not depend on the data rate.\n"
    "PCIe Reference: the CTLE of the PCIe reference receiver at the data rate chosen above.\n"
    "It is available for {}.": (
        "Simplified：可以自由設定的高頻 boost，和資料速率無關。\n"
        "PCIe Reference：PCIe reference receiver 在上方所選資料速率下的 CTLE。\n"
        "適用於 {}。"
    ),
    "Error rate at the sampling phase: {}": "Sampling phase 上的錯誤率：{}",
    "Teaching Simulator Detailed Information": "教學模擬器的詳細說明",
    "Teaching Focus:": "教學重點：",
    "- NRZ waveform uses a measurement-like Va/Vb/Vc level model.": (
        "- NRZ 波形使用接近實際量測方式的 Va/Vb/Vc 電壓模型。"
    ),
    "- User directly controls C-1 and C+1.": "- 使用者直接控制 C-1 和 C+1。",
    "- C-1 controls Preshoot and raises Vc relative to Vb. It ends at 6 dB of Preshoot.": (
        "- C-1 控制 preshoot，提高 Vc 相對於 Vb 的電壓，最多到 6 dB。"
    ),
    "- C+1 controls De-emphasis and lowers Vb relative to Va.": "- C+1 控制 de-emphasis，降低 Vb 相對於 Va 的電壓。",
    "- Preshoot dB and De-emphasis dB are displayed as derived measurement values, not direct UI controls.": (
        "- 畫面上的 preshoot dB 和 de-emphasis dB 是換算出來的量測值，不能直接設定。"
    ),
    "- Va is the first bit after transition.": "- Va 是變化後的第一個 bit。",
    "- Vb is the repeated / de-emphasized level.": "- Vb 是重複 bit，也就是 de-emphasis 之後的電壓。",
    "- Vc is the last bit before transition / preshoot level.": (
        "- Vc 是變化前的最後一個 bit，也就是 preshoot 的電壓。"
    ),
    "- tx_fir() is kept only as an ideal FIR reference, not as the default NRZ waveform display.": (
        "- tx_fir() 只保留作為理想 FIR 的參考，不是預設的 NRZ 波形。"
    ),
    "- This is a teaching simulator, not a PCIe compliance calculator.": (
        "- 這是教學模擬器，不是 PCIe compliance 計算工具。"
    ),
    "Channel & RX EQ:": "Channel 和 RX EQ：",
    "- Low-pass Alpha is a simplified ISI model, not a real PCIe channel.": (
        "- Low-pass Alpha 是簡化的 ISI 模型，不是真實的 PCIe channel。"
    ),
    "- Lossless passes the TX waveform through unchanged.": "- Lossless 讓 TX 波形原封不動通過。",
    "- Low-pass + Reflection adds one delayed echo of the low-pass output.": (
        "- Low-pass + Reflection 會加上一個延遲的 low-pass 輸出回波。"
    ),
    "- Lossy Line is a uniform line with conductor and dielectric loss, set by its loss in dB.": (
        "- Lossy Line 是均勻的傳輸線，有 conductor 和 dielectric loss，用 dB 設定損耗。"
    ),
    "- Lossy Line + Reflection adds one delayed echo of the line's output.": (
        "- Lossy Line + Reflection 會加上一個延遲的傳輸線輸出回波。"
    ),
    "- S-parameters uses a measured or simulated channel from a .s2p or .s4p file.": (
        "- S-parameters 使用 .s2p 或 .s4p 檔裡量測或模擬得到的 channel。"
    ),
    "Something went wrong, and the program could not finish the last action.": "發生錯誤，程式無法完成剛才的動作。",
    "The plots and results may not match the settings. Change a setting to calculate them again. "
    "If this message comes back, save the settings and restart the program.": (
        "圖和結果可能和設定不符，更改任一個設定就會重新計算。如果這個訊息再次出現，請先儲存設定再重新啟動程式。"
    ),
    "The reflection comes {} UI late. The simulation has only {} UI, so it is left out.": (
        "Reflection 晚了 {} UI 才到達。模擬只有 {} UI，所以沒有算進去。"
    ),
    "The reflection comes {} UI late. The simulation has only {} UI, so its end is cut off.": (
        "Reflection 晚了 {} UI 才到達。模擬只有 {} UI，所以尾端被截掉。"
    ),
    "- Custom Impulse uses an impulse response loaded from a CSV file.": (
        "- Custom Impulse 使用從 CSV 檔載入的 impulse response。"
    ),
    "- Noise is white and Gaussian, and is added at the receiver input. Jitter moves each transmitted edge.": (
        "- Noise 是 white Gaussian noise，在接收端輸入加入。Jitter 會移動每個發送的 edge。"
    ),
    "- Crosstalk is what the transitions of one neighboring lane add. CTLE amplifies it, and DFE cannot "
    "remove it.": (
        "- Crosstalk 是旁邊一條 lane 的電壓變化造成的。CTLE 會放大它，DFE 無法消除它。"
    ),
    "- Errors are counted in one short bit sequence. They do not give a bit error rate.": (
        "- 錯誤數來自一段短的 bit 序列，不代表 bit error rate。"
    ),
    "- The simplified CTLE provides high-frequency boost. The PCIe reference CTLE uses published poles and "
    "zeros.": (
        "- Simplified CTLE 提供高頻 boost。PCIe reference CTLE 使用公開的 pole 和 zero。"
    ),
    "- DFE operates at symbol rate. It uses previous slicer decisions to subtract post-cursor ISI.": (
        "- DFE 以 symbol rate 運作，用 slicer 先前的判斷扣除 post-cursor ISI。"
    ),
    "- DFE sign convention: corrected[n] = sample[n] - tap * decision[n-1].": (
        "- DFE 的正負號定義：corrected[n] = sample[n] - tap * decision[n-1]。"
    ),
    "Note:": "注意：",
    "- This is a teaching simulator, not a PCIe compliance tool.": "- 這是教學模擬器，不是 PCIe compliance 工具。",
    "Subtracts what the bit sent {} UI earlier leaves behind in the present bit.\n"
    "Unlike CTLE, this does not amplify noise.\n"
    "The tap has the same sign as the interference that it removes.": (
        "扣除 {} UI 之前送出的 bit 留在目前 bit 上的干擾。\n"
        "和 CTLE 不同，DFE 不會放大 noise。\n"
        "Tap 的正負號和它要消除的干擾相同。"
    ),
    "Out of {} symbols and {} Gray-coded bits, with one slicer threshold in the middle of each eye.\n"
    "These are counts for one short sequence, not error rates.": (
        "共 {} 個 symbol、{} 個 Gray-coded bit，每個 eye 的正中間有一個 slicer threshold。\n"
        "這是一段短序列的錯誤數，不是錯誤率。"
    ),
    "PAM4 Teaching Simulator Detailed Information": "PAM4 教學模擬器的詳細說明",
    "- PAM4 uses four levels and three eyes.": "- PAM4 有四種電壓和三個 eye。",
    "- This tab uses a simplified 4-tap FIR concept.": "- 這個分頁使用簡化的 4-tap FIR 概念。",
    "- C0 is calculated from C-2 / C-1 / C+1.": "- C0 由 C-2 / C-1 / C+1 算出。",
    "- Levels: Va, Vb, Vc1, Vc2, Vd.": "- 電壓：Va、Vb、Vc1、Vc2、Vd。",
    "- Ratios: Va/Vd, Vb/Vd, Vc1/Vd, Vc2/Vd.": "- 比例：Va/Vd、Vb/Vd、Vc1/Vd、Vc2/Vd。",
    "- Metrics: De-emphasis, Preshoot 1, Preshoot 2, Boost.": "- 指標：De-emphasis、Preshoot 1、Preshoot 2、Boost。",
    "Eye Modes:": "Eye Mode（疊圖方式）：",
    "- Raw Eye: Superimposes traces directly.": "- Raw Eye：直接把 trace 疊在一起。",
    "- Common t_center Eye: Estimates one shared sampling phase that maximizes the minimum "
    "upper/middle/lower eye opening among the phases with the fewest wrong symbols, then slices the 2 UI eye "
    "around that shared t_center. It does not independently align each PAM4 eye.": (
        "- Common t_center Eye：在錯誤 symbol 最少的 phase 中，找出讓 upper/middle/lower eye 最小值最大的共同 "
        "sampling phase，再以這個 t_center 為中心切出 2 UI 的 eye。它不會分別對齊每個 PAM4 eye。"
    ),
    "Receiver EQ:": "接收端 EQ：",
    "- CTLE raises high frequencies, and the noise and crosstalk with them.": (
        "- CTLE 提高高頻，noise 和 crosstalk 也會一起放大。"
    ),
    "- DFE subtracts what the last 3 or 16 decided levels add to the current symbol. A wrong decision can "
    "therefore cause more errors.": (
        "- DFE 扣除前 3 或 16 個已判斷的電壓留在目前 symbol 上的部分。因此，一個錯誤的判斷可能引起更多錯誤。"
    ),
    "- The simplified CTLE is weaker than the CTLE of PCIe 6.0. The PCIe reference CTLE uses published poles "
    "and zeros.": (
        "- Simplified CTLE 比 PCIe 6.0 的 CTLE 弱。PCIe reference CTLE 使用公開的 pole 和 zero。"
    ),
    "- PCIe 6.0 uses 16 DFE taps. Its limits keep one wrong decision from causing many more: the first tap "
    "stays below 0.55 of the main cursor, and a weighted sum of all taps below 0.85.": (
        "- PCIe 6.0 使用 16 個 DFE tap。它的上限可以避免一個錯誤的判斷引起許多錯誤：第一個 tap 不超過 main "
        "cursor 的 0.55，所有 tap 的加權總和不超過 0.85。"
    ),
    "Noise, Jitter, Crosstalk and Errors:": "Noise、Jitter、Crosstalk 和錯誤：",
    "- Crosstalk is what the transitions of one neighboring lane add. DFE cannot remove it.": (
        "- Crosstalk 是旁邊一條 lane 的電壓變化造成的。DFE 無法消除它。"
    ),
    "- The sampling phase and the three slicer thresholds are set without the noise and the crosstalk.": (
        "- 決定 sampling phase 和三個 slicer threshold 時，不計入 noise 和 crosstalk。"
    ),
    "- The sampling phase is the best one after CTLE, or in the DFE view after a DFE with the best taps for "
    "each phase. It does not follow the DFE taps in use.": (
        "- Sampling phase 是 CTLE 之後最好的 phase；在 DFE view 中，則是每個 phase 都使用最佳 DFE tap 時最好的 "
        "phase。它不會跟著目前使用的 DFE tap 改變。"
    ),
    "- Errors are wrong symbols and wrong Gray-coded bits in one short sequence. They do not give an error "
    "rate, and there is no FEC.": (
        "- 錯誤數是一段短序列中錯誤的 symbol 和 Gray-coded bit。它不代表錯誤率，這裡也沒有 FEC。"
    ),
    "This is simplified visualization only. This is not a PCIe compliance calculator.": (
        "這只是簡化的示意，不是 PCIe compliance 計算工具。"
    ),
    "Subtracts what the symbol sent {} UI earlier leaves behind in the present symbol.\n"
    "It uses the decided level of that symbol, and does not amplify noise.\n"
    "Large taps let one wrong decision cause more errors.": (
        "扣除 {} UI 之前送出的 symbol 留在目前 symbol 上的干擾。\n"
        "它使用該 symbol 判斷後的電壓，不會放大 noise。\n"
        "Tap 越大，一個錯誤的判斷越容易引起更多錯誤。"
    ),
    "Allowed range: {} to {}": "允許範圍：{} 到 {}",
    "The lowest value gives a preshoot of 6 dB, the most that this simulator applies.": (
        "最低值對應 6 dB 的 preshoot，這是模擬器的上限。"
    ),
    "{} was changed to {}.": "{} 已改為 {}。",
    "Statistical eye height at the target error rate.": "目標錯誤率下的 statistical eye height。",
    "Statistical eye width around the sampling phase, at the target error rate.": (
        "目標錯誤率下，sampling phase 附近的 statistical eye width。"
    ),
    "Measured against the sent symbols. A value of 0 or less means that the eye is closed.": (
        "和送出的 symbol 比較後量測。0 或負數代表 eye 閉合。"
    ),
    "The smallest of the three eyes counts.": "以三個 eye 中最小的為準。",
    "The preset target cannot be reached because each tap is limited to 0.3.\n"
    "The waveform uses the actual value, not the target.": (
        "每個 tap 最多 0.3，所以無法達到 Preset 的目標值。\n"
        "波形使用的是實際值，不是目標值。"
    ),
    "Other settings have changed since the last Auto. It would now choose\n"
    "{} instead of {}.\n"
    "Click to update.": (
        "上次按 Auto 之後，其他設定已經改變。現在 Auto 會選擇\n"
        "{}，而不是 {}。\n"
        "按一下就會更新。"
    ),
    "The eye height at this phase is only {}. Auto would use the phase {}, where it is {}.\n"
    "Both are measured after {} and without noise and crosstalk. Click to use it.": (
        "這個 phase 的 eye height 只有 {}。Auto 會使用 phase {}，eye height 是 {}。\n"
        "兩者都在 {} 之後量測，不計入 noise 和 crosstalk。按一下就會套用。"
    ),
    "a DFE with Auto taps": "使用 Auto tap 的 DFE",
    "Other settings have changed, and DFE taps 4 to 16 do not fit any more.\n"
    "Click to set all taps, including the first three.": (
        "其他設定已經改變，DFE tap 4 到 16 不再適合。\n"
        "按一下就會重新設定所有 tap，包括前三個。"
    ),
    "{} UI, DC gain {}": "共 {} UI，DC gain {}",
    "Loss {} dB at {} GHz": "在 {1} GHz 的 loss 是 {0} dB",
    "{} points, {} to {} GHz": "{} 個頻率點，{} 到 {} GHz",
    "The file ends below {} GHz, so the eye looks smaller here than with complete data.": (
        "檔案的頻率不到 {} GHz，所以這裡的 eye 會比資料完整時小。"
    ),
    "More than {} UI of jitter closes the eye with every setting, so none was tried.": (
        "Jitter 超過 {} UI 時，任何設定的 eye 都會閉合，所以沒有嘗試。"
    ),
    "In use in the {} tab.": "{} 分頁正在使用。",
    "Click to use it in the {} tab.": "點一下就會套用到 {} 分頁。",
    "The {} tab can have a noise of at most {}, so this row cannot be used there.": (
        "{} 分頁的 noise 最多只能是 {}，所以無法套用這一列。"
    ),
    "Open a group on the left and choose a function to see its explanation here.\n"
    "Keep the mouse over a control or its name in the main window to see the same explanation.": (
        "點開左邊的分類，再選一個功能，這裡就會顯示它的說明。\n"
        "在主視窗中，把滑鼠停在控制項或它的名稱上，也會顯示相同的說明。"
    ),
    "File Menu": "File 選單",
    "Edit Menu": "Edit 選單",
    "View Menu": "View 選單",
    "Help Menu": "Help 選單",
    "Tabs and Plots": "分頁和圖表",
    "PAM4: Differences from NRZ": "PAM4：和 NRZ 不同的功能",
    "Signal Chain": "訊號流程",
    "NRZ Screen": "NRZ 畫面",
    "PAM4 Screen": "PAM4 畫面",
    "NRZ: Results": "NRZ：眼圖下方的數值",
    "The transmitter: which bits it sends, and how it prepares them for the channel.": (
        "發送端：送出哪些 bit，以及事先怎麼調整訊號來應付 channel。"
    ),
    "What the signal goes through on its way to the receiver, and at which data rate.": (
        "訊號到達接收端之前經過的線路，以及 data rate。"
    ),
    "What the signal goes through on its way to the receiver, and at which data rate.\n"
    "With Keep Line at another data rate, the card also shows the loss at the present one.": (
        "訊號到達接收端之前經過的線路，以及 data rate。\n"
        "勾選 Keep Line 後換速率時，這一格會多一行，寫出目前速率下的 loss。"
    ),
    "What disturbs the signal: noise, timing errors and crosstalk. They are off at the start.": (
        "干擾訊號的因素：雜訊、時間誤差和 crosstalk。一開始都是關閉的。"
    ),
    "The first part of the receiver. It raises the high frequencies, which the channel weakens most.": (
        "接收端的第一級。把 channel 衰減最多的高頻放大回來。"
    ),
    "The last part of the receiver: when each bit is sampled, and the DFE, which removes what earlier bits left behind.\n"
    "A yellow mark means that an Auto button here would now choose something better.": (
        "接收端的最後一級：決定每個 bit 的取樣時間，並用 DFE 去除前面 bit 留下的影響。\n"
        "出現黃色標記時，代表這裡的 Auto 按鈕現在會選出更好的設定。"
    ),
    "Keep these controls visible while another stage is selected. It is kept for the next start.": (
        "選擇其他級時，這一級的控制項仍然顯示。下次啟動時會保留。"
    ),
    "Show the waveform above the eye. Without it, the eye is larger. It is kept for the next start.": (
        "在眼圖上方顯示波形。關閉後眼圖會更大。下次啟動時會保留。"
    ),
    "Reset the transmitter, the channel, the receiver, or everything on this tab.": (
        "重設發送端、channel、接收端，或這個分頁的所有設定。"
    ),
    "What the selected stage does to the signal, before and after it.\n"
    "It is one single bit. The dot at 0 UI is its own sample, and should be high. The other dots are the "
    "samples of the bits around it, and should be close to zero: what is left there disturbs those bits.\n"
    "Noise / Jitter shows the same bit as it arrives at many different times. The wider the curves spread, the less "
    "certain is each sample.\n"
    "Sampling / DFE shows with orange lines what the DFE removes.\n"
    "The plot is hidden when there is not enough space next to the controls.": (
        "選取的這一級對訊號做了什麼，比較經過前和經過後。\n"
        "圖上只有單獨一個 bit。0 UI 的點是它自己的取樣點，越高越好。其他的點是前後 bit 的取樣點，"
        "越接近 0 越好，因為留在那裡的電壓會干擾那些 bit。\n"
        "Noise / Jitter 把同一個 bit 收到很多次的波形疊在一起。線散得越開，每次取樣的電壓就越不確定。\n"
        "Sampling / DFE 用橘線顯示 DFE 扣掉了多少。\n"
        "控制項旁邊放不下時，這張圖會隱藏。"
    ),
    "PAM4: Status Panel": "PAM4：右下角的狀態列",
    "White: what the transmitter sends. Blue: after the channel. Green: after CTLE.": (
        "白色是發送端送出的，藍色是經過 channel 之後的，綠色是經過 CTLE 之後的。"
    ),
    "Many symbols drawn over each other. The larger the gap in the middle, the easier the levels are told "
    "apart.\n"
    "The title says in red when an eye is closed.": (
        "把許多 symbol 疊在一起。中間的空隙越大，各個電壓越容易分辨。\n"
        "Eye 閉合時，標題會用紅字註明。"
    ),
    "Earlier symbols leave a part of their voltage behind. The DFE knows which symbols these were, and removes it.\n"
    "Left: a part of the waveform. White circles are the samples before the DFE, blue dots after it.\n"
    "An orange line shows how far the DFE moves a sample. The number below is the symbol that the receiver decides.\n"
    "Right: all samples, before and after the DFE. The gap in the middle should become larger.\n"
    "The dots of one symbol should come closer together. Their largest distance is the spread, which is "
    "written below them. It comes from ISI, which the DFE reduces, and from noise, which it cannot reduce.\n"
    "Move a DFE tap to see how the orange lines change. A red X is a wrong decision.": (
        "前面的 symbol 會殘留一點電壓。DFE 已經知道它們是什麼，所以能把殘留的部分扣掉。\n"
        "左邊：一小段波形。白圈是 DFE 之前的 sample，藍點是 DFE 之後的 sample。\n"
        "橘線是 DFE 把 sample 移動了多少。下方的數字是接收端判斷出來的 symbol。\n"
        "右邊：所有 sample 在 DFE 前後的對照。中間的空隙應該會變大。\n"
        "同一種 symbol 的點應該會靠得更近。下方的 spread 是它們之間最大的距離，來自 ISI 和 noise。DFE 能減少 ISI，但不能減少 noise。\n"
        "拖動 DFE tap，就能看到橘線怎麼改變。紅色 X 是判斷錯誤。"
    ),
    "Turn the mouse wheel over a plot to zoom, and drag to move it. The range is then kept while settings "
    "change.\n"
    "This button in the corner of the plot returns to the automatic range.": (
        "在圖上滾動滑鼠滾輪可以縮放，拖曳可以移動。之後改變設定時會保留這個範圍。\n"
        "圖表角落的這個按鈕可以回到自動範圍。"
    ),
    "A yellow Auto button means that other settings have changed, and that Auto would now choose something "
    "else.\n"
    "Keep the mouse over it to see the reason.": (
        "Auto 按鈕變成黃色，代表其他設定已經改變，現在 Auto 會選擇不同的值。\n"
        "把滑鼠停在按鈕上可以看到原因。"
    ),
    # ---------- Overview ----------
    "The signal goes through these four stages from left to right. Click a picture to show the signal after its stage in "
    "both large plots.\n"
    "A later stage is shown by itself as soon as you change it.\n"
    "The result on the right always belongs to the end of the link, whichever stage is shown.\n"
    "The number in each corner is the height of the eye after this stage, at the moment at which the receiver reads. "
    "Another DFE can move this moment, and with it the numbers of the stages before it.": (
        "訊號由左到右經過這四級。點一格的圖，下面兩張大圖就會顯示這一級之後的訊號。\n"
        "改變後面的級時，會自動切換過去。\n"
        "右邊的結果一律是整條線路的最後，和目前顯示哪一級無關。\n"
        "每一格右上角的數字，是接收端讀取的那個時間、這一級之後的眼高。"
        "改變 DFE 可能會移動讀取的時間，所以前面幾級的數字也會跟著變。"
    ),
    "Makes bits at a change stand out": "讓變化處的 bit 相對更大",
    "Weakens fast changes the most": "變化越快，減弱越多",
    "Weakens slow parts, not fast noise": "壓低慢的部分，高頻 noise 不變",
    "At {}: {} dB": "在 {} 是 {} dB",
    "Keeps {}% of the slow parts": "慢的部分保留 {}%",
    "Subtracts the effect of past bits": "扣掉前面 bit 的影響",
    "Why: one bit disturbs the others": "原因：bit 干擾前後的 bit",
    "All bits on top of each other: the eye after the {}": "把所有 bit 疊起來：{} 之後的眼圖",
    "Eye after the {}": "{} 之後的眼圖",
    "As sent, before the channel": "剛送出，還沒經過線路",
    "All bits on top of each other: as sent, before the channel": "把所有 bit 疊起來：剛送出，還沒經過線路",
    "Bit by bit, after the {}": "一個一個 bit 看：{} 之後",
    "The {} is off and changes nothing": "{} 已關閉，訊號不變",
    "The signal of a few bits. Each dot is the moment at which the receiver reads a bit.\n"
    "It reads a 1 above the middle, and a 0 below it. So every dot has to be in the shaded half, far from the middle.\n"
    "On the right are the dots of all bits.\n"
    "Keep the mouse over a bit to see its line in the eye. Without the mouse, the worst one of these bits is marked.": (
        "幾個 bit 的實際訊號。每個圓點是接收端讀取一個 bit 的瞬間。\n"
        "在中線以上讀成 1，以下讀成 0。所以每個圓點都要落在有底色的那一半，離中線越遠越好。\n"
        "最右邊是所有 bit 的圓點。\n"
        "滑鼠停在某個 bit 上，可以看到它在眼圖裡的那條線。滑鼠移開時，標示的是這幾個 bit 中最差的一個。"
    ),
    "The dot belongs here": "底色區：圓點要落在這裡",
    "Without EQ": "沒有 EQ",
    "Before the CTLE": "CTLE 之前",
    "Before": "修正前",
    "Moved by the DFE": "DFE 的修正",
    "After": "修正後",
    "Wrong side": "判斷錯誤",
    "The marked bit": "左圖標示的 bit",
    "This bit": "這個 bit",
    "What it leaves in other bits": "留給其他 bit 的干擾",
    "Before the DFE": "DFE 處理前",
    "Tried bits": "試過的 bit",
    "Rare bits get here": "偶爾才有 bit 進來",
    "Almost none inside (1e-12)": "框內幾乎沒有 bit（1e-12）",
    "Needed": "需要的高度",
    "One single bit as the receiver sees it. The white bar is its own sample, which should be high.\n"
    "The red bars are what is left of it in the samples of the bits before and after it. They add up, and close the eye.\n"
    "Dotted bars show the size before the DFE.": (
        "接收端看到的單一個 bit。白色長條是它自己的取樣值，越高越好。\n"
        "紅色長條是它留在前後 bit 取樣點上的殘餘。這些殘餘會累加，讓眼圖閉合。\n"
        "虛線長條是 DFE 處理前的大小。"
    ),
    "Eye height at the end of the link, calculated for endless random data at this error rate.\nIn the eye of the last stage, it is the thick yellow bar.\n"
    "The thin yellow line is the border of the eye at this error rate. It is smaller than the gap between the traces, "
    "because these show only a few hundred bits, and the worst combinations are rare. The colored area between them is where such rare bits get.\n"
    "The number with a sign is what the last change has added or taken away.\n"
    "After a DFE the traces jump halfway between two samples, because its correction changes there.\n"
    "The white marks show the height that is needed. This is a teaching model and not a compliance result.": (
        "整條 link 最後的眼高，以無限長的隨機資料、在這個錯誤率下計算。\n在最後一級的眼圖上，就是黃色粗線。\n"
        "黃色細線是這個錯誤率下的眼圖邊界。它比波形之間的空隙小，因為圖上只畫了幾百個 bit，最差的組合很少出現。中間塗色的地方，就是這些少見的 bit 會到的範圍。\n"
        "有正負號的數字是最後一次修改造成的增減。\n"
        "DFE 之後，波形在兩個取樣點中間會跳一下，因為修正量在那裡改變。\n"
        "白色標記是需要的眼高。這是教學模型，不是 compliance 結果。"
    ),
    "The gain of the CTLE at low frequencies (A_DC): how much the CTLE weakens the low frequencies. Further to the right is stronger, and the left end is off. All settings are under More.": (
        "CTLE 在低頻的增益（A_DC），也就是把低頻壓低多少。越往右越強，最左邊是關閉。全部設定在 More 裡。"
    ),
    "Switch the CTLE on, and choose the Adc with the largest eye.": "開啟 CTLE，並選出眼圖最大的 Adc。",
    "Switch the CTLE off.": "關閉 CTLE。",
    "Switch the DFE on with the best taps. While this button is blue, the taps follow every other change.\n"
    "Moving a tap by hand ends this.": (
        "開啟 DFE 並使用最佳的 tap。按鈕是藍色時，其他設定改變後 tap 會自動跟著調整。\n"
        "手動移動 tap 就會停止自動調整。"
    ),
    "Set all DFE taps to 0.": "把所有 DFE tap 設為 0。",
    "Show or hide all settings of this stage.": "顯示或隱藏這一級的全部設定。",
    "Show or hide all settings of noise, jitter and crosstalk.": "顯示或隱藏 noise、jitter 和 crosstalk 的全部設定。",
    "Close these settings. They stay in use.": "關閉這個設定面板，設定值仍然有效。",
    "Begin with a line that shows something typical. Undo brings your settings back.\n"
    "This hides the lesson. The button Lesson starts it again.": (
        "從一條典型的線路開始。Undo 可以回到你原本的設定。\n"
        "課程會先收起來，按 Lesson 可以重新開始這一課。"
    ),
    "Show or hide the short lesson. It is kept for the next start.\n"
    "Opening a settings file also hides it for now. If you have changed settings without the lesson, it begins again "
    "with its own settings.": (
        "顯示或隱藏短課程。下次啟動時會記得。\n"
        "開啟設定檔時也會先收起來。課程收起來之後如果改過設定，再打開時會回到這一課的設定。"
    ),
    "How to use it: choose the Setting. The others stay as in the main window, except for those with a checked "
    "Auto box. While the CTLE is off, CTLE and Auto CTLE try the same CTLE that Auto on the card CTLE would "
    "switch on.": (
        "怎麼用：在 Setting 選一個設定。其他設定維持主視窗的值，只有勾選 Auto 的會自動調整。"
        "CTLE 關閉時，選 CTLE 或勾選 Auto CTLE 試的是 CTLE 那一格按 Auto 會開啟的同一種 CTLE。"
    ),
    "Many symbols drawn over each other. The larger the gap in the middle, the easier the levels are told apart.\n"
    "The small eyes are the signal after each stage. Closed in red means that no gap is left there.": (
        "把許多 symbol 疊在一起。中間的空隙越大，各個電壓越容易分辨。\n"
        "四格裡的小圖是每一級之後的訊號。出現紅色的 Closed，代表那裡已經沒有空隙。"
    ),
    "Earlier symbols leave a part of their voltage behind. The DFE knows which symbols these were, and removes it.\n"
    "Click the plot of the card DFE to see it. White circles are the samples before the DFE, blue dots after it, and an "
    "orange line shows how far the DFE moves a sample. A red dot is a wrong decision.\n"
    "At the right edge are all samples, before and after the DFE. Afterwards, the gap between the groups should be "
    "larger. The DFE removes what earlier symbols left behind, but not the noise.\n"
    "Move Tap 1 to see how the orange lines change.": (
        "前面的 symbol 會殘留一點電壓。DFE 已經知道它們是什麼，所以能把殘留的部分扣掉。\n"
        "點 DFE 那一格的圖就能看到。白圈是 DFE 之前的 sample，藍點是 DFE 之後的 sample，橘線是 DFE 把 sample "
        "移動了多少。紅點是判斷錯誤。\n"
        "最右邊是所有 sample 在 DFE 前後的對照，DFE 之後各組之間的空隙應該會變大。DFE 能去除前面 symbol 的殘留，但不能去除 noise。\n"
        "拖動 Tap 1，就能看到橘線怎麼改變。"
    ),
    "Windows that examine the link more closely, and other plots.": "更仔細分析這條 link 的視窗，以及其他的圖。",
    "Return to the line of the start: Lossy Line with 20 dB, without noise, jitter and crosstalk.": (
        "回到一開始的線路：20 dB 的 Lossy Line，沒有 noise、jitter 和 crosstalk。"
    ),
    "Switch the CTLE and the DFE off. The moment of sampling follows by itself again.": (
        "關閉 CTLE 和 DFE，取樣時間恢復自動調整。"
    ),
    "Return to the start: Preset 4, Lossy Line with 20 dB, no noise, and CTLE and DFE off.": (
        "回到一開始的設定：Preset 4、20 dB 的 Lossy Line、沒有 noise，CTLE 和 DFE 都關閉。"
    ),
    "Go to the lesson before, with its settings.": "回到上一課，並使用它的設定。",
    "Go to the next lesson, with its settings. Undo brings yours back.": "到下一課，並使用它的設定。Undo 可以回到你原本的設定。",
    "Hide the lesson. The button Lesson starts it again.": "隱藏課程。按 Lesson 可以從頭開始。",
    "Hide the lesson. The button Lesson shows it again, with its settings if you have changed some.": (
        "隱藏課程。按 Lesson 可以再打開；如果改過設定，會回到這一課的設定。"
    ),
    "The eye is closed.": "眼圖閉合了。",
    "Move Loss to the left until the result is green (Open).": "把 Loss 往左拉，直到右下的結果變成綠色 Open。",
    "After several equal bits, a single other bit has too little time to cross the middle. Less loss gives it more reach.": (
        "連續相同的 bit 之後，單獨一個相反的 bit 來不及越過中線。Loss 變小，它就過得去。"
    ),
    "Help in the transmitter.": "在發送端幫忙。",
    "Choose P10 at TX EQ.": "在 TX EQ 選 P10。",
    "Repeated bits are sent smaller, so single bits cross the middle. But the signal shrinks, and the eye stays too small.": (
        "重複的 bit 送小一點，單獨的 bit 就能越過中線。但整個訊號也變小，眼圖還是太小。"
    ),
    "Repair it in the receiver.": "在接收端修復。",
    "Press Auto at the CTLE.": "按 CTLE 的 Auto。",
    "The CTLE makes long runs smaller. A single bit now gets almost as far as the others.": (
        "CTLE 把連續相同的 bit 壓低，單獨的 bit 就能到達差不多的高度。"
    ),
    "Subtract what is left.": "扣掉剩下的。",
    "Press Auto at the DFE.": "按 DFE 的 Auto。",
    "The DFE knows the past bits, and moves each dot by what they left behind: the orange lines.": (
        "DFE 知道前面的 bit 是什麼，就把每個圓點修正它們留下的影響，也就是橘線。"
    ),
    "Noise is different.": "Noise 不一樣。",
    "Move Noise to the right until the result is no longer green.": "把 Noise 往右拉，直到右下的結果不再是綠色。",
    "Noise moves every dot at random. Equalization can only repair what follows from the other bits.": (
        "Noise 隨機推動每個圓點。等化只能修正其他 bit 造成的影響，消不掉 noise。"
    ),
    "Tune everything together.": "全部一起調整。",
    "Press Find Best Equalization, wait, and click the first row.": "按 Find Best Equalization，等它算完，再點第一列。",
    "P10 was best without CTLE and DFE. With them, a larger signal from the transmitter leaves a larger eye.": (
        "沒有 CTLE 和 DFE 時 P10 最好。有了它們，發送端送大一點的訊號，眼圖反而更大。"
    ),
    # The PAM4 screen.
    "Makes changes stand out": "讓變化處相對更大",
    "Subtracts the effect of past symbols": "扣掉前面 symbol 的影響",
    "The transmitter: it sends two bits at once, as one of four levels. Such a step is called a symbol.\nHere it can prepare the symbols for the channel.": "發送端：一次送兩個 bit，用四個電壓的其中一個表示。這樣的一步叫做一個 symbol。\n這裡可以事先調整 symbol 來應付 channel。",
    "The last part of the receiver: it removes what earlier symbols left behind.\nThe moment at which the symbols are read is always chosen automatically.": "接收端的最後一級：去除前面 symbol 留下的影響。\n讀取 symbol 的時間一律自動選擇。",
    "Symbol by symbol, after the {}": "一個一個 symbol 看：{} 之後",
    "The signal of a few symbols. Each symbol is one of four levels, and carries two bits.\nEach dot is the moment at which the receiver reads a symbol. The dashed lines are its three limits between the levels, so every dot has to be in the shaded band of its symbol, far from both limits.\nThe numbers at the right edge are the two bits of each level. Neighboring levels differ in only one bit, so that a small error makes only one bit wrong. This is why 10 is above 11.\nOn the right are the dots of all symbols.\nKeep the mouse over a symbol to see its line in the eye. Without the mouse, the worst one of these symbols is marked.": "幾個 symbol 的實際訊號。每個 symbol 是四個電壓的其中一個，代表兩個 bit。\n每個圓點是接收端讀取一個 symbol 的瞬間。虛線是分開四個電壓的三條界線，所以每個圓點都要落在自己那條有底色的範圍裡，離上下界線越遠越好。\n右邊緣的數字是每個電壓代表的兩個 bit。相鄰的電壓只差一個 bit，所以小誤差只會錯一個 bit，這就是 10 在 11 上面的原因。\n右側是所有 symbol 的圓點。\n滑鼠停在某個 symbol 上，可以看到它在眼圖裡的那條線。滑鼠移開時，標示的是這幾個 symbol 中最差的一個。",
    "Why: one symbol disturbs the others": "原因：symbol 干擾前後的 symbol",
    "One single symbol as the receiver sees it. The white bar is its own sample, which should be high.\nThe red bars are what is left of it in the samples of the symbols before and after it. They add up, and close the eyes. The levels are only a third as far apart as those of NRZ, so the same red bars do three times the harm.\nDotted bars show the size before the DFE.": "接收端看到的單一個 symbol。白色長條是它自己的取樣值，越高越好。\n紅色長條是它留在前後 symbol 取樣點上的殘餘。這些殘餘會累加，讓三個眼閉合。四個電壓的間隔只有 NRZ 的三分之一，所以同樣的紅色長條，傷害是三倍。\n虛線長條是 DFE 處理前的大小。",
    "All symbols on top of each other: the eyes after the {}": "把所有 symbol 疊起來：{} 之後的三個眼",
    "All symbols on top of each other: as sent, before the channel": "把所有 symbol 疊起來：剛送出，還沒經過線路",
    "Wrong level": "判斷錯誤",
    "The marked symbol": "左圖標示的 symbol",
    "This symbol": "這個 symbol",
    "What it leaves in other symbols": "留給其他 symbol 的干擾",
    "Tried symbols": "試過的 symbol",
    "Rare symbols get here": "偶爾才有 symbol 進來",
    "Almost none inside (1e-6)": "框內幾乎沒有 symbol（1e-6）",
    "Height of the smallest of the three eyes at the end of the link, calculated for endless random data at this error rate.\nThe receiver has to tell four levels apart, so all three eyes have to be open. In the eyes of the last stage, the thick yellow bars are their heights.\nPCIe allows more errors here than for NRZ, because it corrects them afterwards.\nThe thin yellow lines are the borders of the eyes at this error rate. They are smaller than the gaps between the traces, because these show only a few hundred symbols, and the worst combinations are rare. The colored area between them is where such rare symbols get.\nThe number with a sign is what the last change has added or taken away.\nAfter a DFE the traces jump halfway between two samples, because its correction changes there.\nThe white marks show the height that is needed. This is a teaching model and not a compliance result.": "整條 link 最後三個眼之中最小的眼高，以無限長的隨機資料、在這個錯誤率下計算。\n接收端要分辨四個電壓，所以三個眼都要打開。在最後一級的眼圖上，三條黃色粗線就是它們的高度。\nPCIe 在這裡允許的錯誤比 NRZ 多，因為之後會再修正錯誤。\n黃色細線是這個錯誤率下的眼圖邊界。它比波形之間的空隙小，因為圖上只畫了幾百個 symbol，最差的組合很少出現。中間塗色的地方，就是這些少見的 symbol 會到的範圍。\n有正負號的數字是最後一次修改造成的增減。\nDFE 之後，波形在兩個取樣點中間會跳一下，因為修正量在那裡改變。\n白色標記是需要的眼高。這是教學模型，不是 compliance 結果。",
    "Switch the transmitter equalization off, which is Q0.": "關閉發送端的等化，也就是 Q0。",
    "Return to the line of the start: Lossy Line with 3 dB, without noise, jitter and crosstalk.": "回到一開始的線路：3 dB 的 Lossy Line，沒有 noise、jitter 和 crosstalk。",
    "Switch the CTLE and the DFE off, and return to 3 DFE taps.": "關閉 CTLE 和 DFE，並回到 3 個 DFE tap。",
    "Return to the start: Q0, Lossy Line with 3 dB, no noise, and CTLE and DFE off.": "回到一開始的設定：Q0、3 dB 的 Lossy Line、沒有 noise，CTLE 和 DFE 都關閉。",
    "One symbol is two bits: four levels, three eyes.": "一個 symbol 代表兩個 bit：四個電壓，三個眼。",
    "The three eyes after the {}": "{} 之後的三個眼",
    "Limit": "界線",
    "Move Loss to the right until the result is no longer green.": "把 Loss 往右拉，直到右下的結果不再是綠色。",
    "About 6 dB is too much. Levels are a third as far apart as in NRZ, which is fine at 10 dB.": "大約 6 dB 就不行了。四個電壓的間隔只有 NRZ 的三分之一，而 NRZ 到 10 dB 都還能用。",
    "Choose Q4 at TX EQ.": "在 TX EQ 選 Q4。",
    "Repeated symbols are sent smaller, so the others get far enough. All three eyes are open again.": "重複的 symbol 送小一點，其他的就能到達該有的電壓。三個眼又都打開了。",
    "The CTLE alone is not enough.": "只靠 CTLE 不夠。",
    "Much better, but many dots are still close to a limit. For NRZ, this was enough at the same loss.": "好很多，但很多圓點離界線還是太近。同樣的 loss，NRZ 這樣就夠了。",
    "The DFE knows the past symbols, and moves each dot by what they left behind. Now all three eyes open.": "DFE 知道前面的 symbol 是什麼，就把每個圓點修正它們留下的影響。現在三個眼都打開了。",
    "Noise hurts more.": "Noise 的影響更大。",
    "The dots spread as much as with NRZ, but the limits are only a third as far away.": "圓點散開的程度跟 NRZ 一樣，但界線的距離只有三分之一。",
    "Q4 was best without a CTLE and a DFE. With them, a larger signal from the transmitter leaves larger eyes.": "沒有 CTLE 和 DFE 時 Q4 最好。有了它們，發送端送大一點的訊號，眼圖反而更大。",
    # The questions and answers of the analysis windows.
    "How often does the receiver read a wrong value?": "接收端多久會讀錯一次？",
    "Which preset of the transmitter gives the largest eye?": "發送端用哪個 preset，眼圖最大？",
    "Which preset and which CTLE together give the largest eye?": "哪個 preset 搭配哪個 CTLE，眼圖最大？",
    "What did my changes do to the eye?": "我的修改讓眼圖變好還是變差？",
    "How far can one setting go before the eye is too small?": "一個設定調到多少，眼圖就會太小？",
    "How fast can this line go?": "這條線路最快能跑到多少？",
    "How strongly should the transmitter prepare the signal?": "發送端要事先調整多少？",
    "Does one wrong symbol cause more of them?": "錯一個 symbol，會不會連帶錯更多？",
    "Which kind of jitter makes the eye narrower the most?": "哪一種 jitter 讓眼圖變窄最多？",
    "Where in the line does a part of the signal bounce back?": "訊號在線路的哪裡被彈回來？",
    "Upper plot: inside the colored outline, the receiver reads well enough.": "上圖：在彩色框線裡面讀取，錯誤就夠少。",
    "Lower plot: the error rate if it reads earlier or later. The wider the valley, the more time there is.": "下圖：提早或延後讀取時的錯誤率。凹谷越寬，可以讀取的時間越充裕。",
    "The cross is the size that is needed at least. It is green if the eye is large enough, and red if not.": "十字是眼圖至少要有的大小：綠色是夠大，紅色是不夠大。",
    "The pink line on the right is the eye from the left.": "右圖的粉紅線就是左圖的眼圖。",
    "Each row is one preset with the same line. The longer the blue bar, the higher the eye.": "每一列是同一條線路上的一個 preset。藍色長條越長，眼高越大。",
    "Each row is one combination, the best one first. The longer the blue bar, the higher the eye.": "每一列是一種組合，最好的排在最前面。藍色長條越長，眼高越大。",
    "Left: the eye as it was. Right: the eye as it is now.": "左邊是原本的眼圖，右邊是現在的。",
    "Each dot is one value that was tried.": "每個圓點是試過的一個值。",
    "Both plots are red where the height or the width is not enough.": "高度或寬度只要有一項不夠，兩張圖都會標成紅色。",
    "Both plots are red where the eye is closed.": "眼圖閉合的地方，兩張圖都會標成紅色。",
    "The same line loses more at a higher rate. But 64 GT/s sends 2 bits at a time, so it loses only as much as 32 GT/s.": "同一條線路，速率越高損失越多。但 64 GT/s 一次送 2 個 bit，所以損失和 32 GT/s 一樣。",
    "Each square is one pair of C-1 and C+1. The lighter it is, the higher the eye. The green frame is the highest one. In the lower left corner, both are off.": "每一格是一組 C-1 和 C+1，顏色越淺，眼高越大。綠框是眼高最大的那一格，左下角是兩個都不調整。",
    "The DFE corrects with the symbols that it has read before. If one of them was wrong, it also disturbs the next ones.": "DFE 是用前面讀到的 symbol 來修正。如果其中一個讀錯了，後面的也會跟著受影響。",
    "Left plot: how many symbols are wrong each time. Right plot: how far these errors reach.": "左圖：每次一共錯幾個。右圖：從第一個錯到最後一個錯，拖了多長。",
    "The curves show the error rate without jitter, with only one kind of it, and with all of it. The narrower the valley, the less time is left to read.": "曲線是錯誤率：沒有 jitter、只有其中一種、全部一起。凹谷越窄，剩下可以讀取的時間越少。",
    "Upper plot: from left to right is the way through the line. Blue is measured from the input, and orange from the output. The one with the nearer end is more exact.": "上圖：從左到右就是沿著線路往前走。藍線從輸入端量，橘線從輸出端量，離哪一端近，那一條就比較準。",
    "Lower plot: how much bounces back at each frequency. The lower, the better.": "下圖：每個頻率彈回來多少，越低越好。",
    "Click a row to use its preset.": "點一列就會套用該 Preset。",
    "After a change in the main window, press Search Again. Click a row to use its settings.": "在主視窗修改設定後，請按 Search Again。點一列就會套用該列的設定。",
    "Target Error Rate is how rare wrong values have to be.": "Target Error Rate 是讀錯的機會要低到多少才算合格。",
    "Click the map to use the taps at that point.": "點圖上的位置就會套用該處的 tap。",
    "Set Jitter (this is RJ), DJ and DCD in the main window, with the button Noise / Jitter at Channel.": "Jitter（就是 RJ）、DJ 和 DCD 在主視窗設定：按 Channel 的 Noise / Jitter。",
    "Choose Lossy Line as the Channel Model in the main window. Then click a row to use its settings.": "先在主視窗把 Channel Model 選成 Lossy Line。算完後，點一列就會套用該速率的設定。",
    "Load an S-parameter file or choose Cascaded Parts in the main window. A faster Rise Time also shows short parts of the line.": "先在主視窗載入 S-parameter 檔或選 Cascaded Parts。Rise Time 越快，越能看出很短的一段。",
    "How to use it: set the channel in the main window. Click a row to use its preset.": "使用方式：在主視窗設定 channel。點一列就會套用該 Preset。",
    "In the NRZ tab, every preset gets its own Auto sampling phase. While the DFE is on, it also gets its own Auto DFE taps. A click applies them too.": "在 NRZ 分頁，每個 preset 都使用自己的 Auto sampling phase。DFE 開啟時，也使用自己的 Auto DFE tap。點選時會一起套用。",
    "How to use it: open it at any time. It is measured at the end of the link. A lower Target Error Rate is stricter, so the eye gets smaller.": "使用方式：隨時都可以打開，量測位置是整條線路的最後。Target Error Rate 越低越嚴格，所以眼圖會變小。",
    "How to use it: it is measured at the end of the link. Click a cell or a preset to use its taps.": "使用方式：量測位置是整條線路的最後。點圖上的格子或 preset，就會套用該處的 tap。",
    "Calculating...": "計算中...",
    "Calculating... {} of {}": "計算中...（{} / {}）",
    "This could not be calculated": "這組設定無法計算",
    "The settings have changed. Press Search Again.": "設定已經改變，請按 Search Again。",
    "The settings have changed. Press Calculate.": "設定已經改變，請按 Calculate。",
    "The loss of this channel is not known at other data rates": "這種 channel 不知道換了速率會損失多少",
    "This setting is not in use": "目前的線路沒有用到這個設定",
    "It is open, but not high enough: {} are needed.": "眼圖有打開，但不夠高：需要 {}。",
    "It is open and high enough, but too narrow: {} are needed.": "眼圖有打開，也夠高，但是太窄：需要 {}。",
    "{} seconds": "{} 秒",
    "{} minutes": "{} 分鐘",
    "{} hours": "{} 小時",
    "{} days": "{} 天",
    "About 1 of {} {}s is wrong": "大約每 {} 個 {} 就讀錯 1 個",
    "About {} wrong {}s in a second": "大約每秒讀錯 {} 個 {}",
    "Almost never": "幾乎不會讀錯",
    "Less than one wrong {} in {}. Anything rarer cannot be calculated.": "超過 {1}才會讀錯 1 個 {0}，更少的錯誤就算不出來了。",
    "About one wrong {} in {}": "大約每 {1}讀錯 1 個 {0}",
    "The eye is closed: this is more often than {}.": "眼圖是閉合的：比要求的 {} 更常出錯。",
    "The eye is {} high and {} wide.": "眼圖高 {}，寬 {}。",
    "The smallest eye is {} high and {} wide.": "三個眼之中最小的，高 {}，寬 {}。",
    "PCIe corrects rare errors afterwards.": "PCIe 之後會再修正少量的錯誤。",
    "The eye is closed with every preset.": "不管用哪個 preset，眼圖都是閉合的",
    "Less loss can help, or a CTLE and a DFE that are still off.": "可以降低 loss，或打開還沒使用的 CTLE 和 DFE。",
    "You are using it already.": "你現在用的就是它。",
    "Now you have {} with {}.": "你現在用 {}，眼高 {}。",
    "Now you have {}, and the eye is closed.": "你現在用 {}，眼圖是閉合的。",
    "{} is the best, with a height of {}": "{} 最好，眼高 {}",
    "The eye stays closed with every combination.": "不管哪種組合，眼圖都是閉合的",
    "Less loss or less noise can help.": "可以試著降低 loss 或 noise。",
    "Click the green row to use it.": "點綠色那一列就會套用。",
    "{} with {} is the best, with a height of {}": "{} 搭配 {} 最好，眼高 {}",
    "With the best preset and CTLE for each rate.": "每個速率都用了最好的 preset 和 CTLE。",
    "But the noise of NRZ and PAM4 comes from different tabs, and one of them has none. So this is no fair comparison.": "但 NRZ 和 PAM4 的 noise 來自各自的分頁，其中一邊沒有設定，所以還不能這樣比較。",
    "Not even {} works on this line": "這條線路連 {} 都跑不動",
    "Every rate works, up to {}": "每個速率都可以，最快到 {}",
    "Up to {}. {} is too fast for this line": "最快到 {}，{} 對這條線路太快了",
    "Only these work: {}": "只有這些可以：{}",
    "These work: {}": "這些可以：{}",
    "None of these work: {}": "這些都跑不動：{}",
    "Not calculated: {}. The simulation cannot have so much jitter.": "沒有計算 {}：jitter 太大，超出模擬範圍。",
    "No size is set for {}, so only open or closed counts here.": "{} 沒有設定眼圖要多大，所以這裡只看有沒有打開。",
    "A size is only set for an error rate of {}, so only open or closed counts here.": "只有錯誤率 {} 有設定眼圖要多大，所以這裡只看有沒有打開。",
    "The eye is open at every value": "每個值的眼圖都有打開",
    "The eye is open at {} of {} values": "試過的值裡，眼圖有打開的有 {} 個，總共 {} 個",
    "The eye is open up to {}": "到 {} 為止，眼圖都有打開",
    "The eye is open from {}": "從 {} 開始，眼圖才會打開",
    "The eye is open from {} to {}": "從 {} 到 {}，眼圖都有打開",
    "Nothing is changed yet": "還沒有修改任何設定",
    "Change a setting in the main window. The left eye stays, and the right one follows.": "到主視窗改一個設定：左圖不動，右圖會跟著變。",
    "You have changed: {}.": "你修改了：{}。",
    "The eye is still closed": "眼圖還是閉合的",
    "The eye has opened, to a height of {}": "眼圖打開了，眼高 {}",
    "The eye has closed": "眼圖閉合了",
    "The eye is as high as before": "眼高和原本一樣",
    "The eye is {} higher": "變好了，眼高增加 {}",
    "The eye is {} lower": "變差了，眼高減少 {}",
    "It is still large enough.": "還是夠大。",
    "Now it is at {}.": "現在的值是 {}。",
    "Now it is off.": "現在是關閉的。",
    "The eye is largest at {}, with {}.": "在 {} 時眼圖最大，眼高 {}。",
    "The eye is large enough at every value": "每個值的眼圖都夠大",
    "The eye is closed at every value": "每個值的眼圖都是閉合的",
    "The eye is too small at every value": "每個值的眼圖都太小",
    "The eye is large enough at {} of {} values": "試過的值裡，眼圖夠大的有 {} 個，總共 {} 個",
    "The eye is large enough up to {}": "到 {} 為止，眼圖都夠大",
    "The eye is large enough from {}": "從 {} 開始，眼圖才夠大",
    "The eye is large enough from {} to {}": "從 {} 到 {}，眼圖都夠大",
    "The eye is closed everywhere on the map": "整張圖上的眼圖都是閉合的",
    "You are there already.": "你現在就在這裡。",
    "You are right next to it.": "你現在的設定就在它旁邊。",
    "Next to your present setting, the eye is closed.": "離你的設定最近的一格，眼圖是閉合的。",
    "Next to your present setting, it is {}.": "離你的設定最近的一格，眼高是 {}。",
    "At your present setting, the eye is closed.": "你現在的設定，眼圖是閉合的。",
    "Your present setting is outside the map.": "你現在的設定不在這張圖的範圍內。",
    "At your present setting, it is {}.": "你現在的設定，眼高是 {}。",
    "Best at {}, with a height of {}": "最好的位置是 {}，眼高 {}",
    "random jitter (RJ)": "隨機 jitter（RJ）",
    "deterministic jitter (DJ)": "固定範圍的 jitter（DJ）",
    "duty cycle distortion (DCD)": "高低時間不一樣長（DCD）",
    "There is no jitter yet": "現在沒有任何 jitter",
    "Jitter means that the edges come a little too early or too late.": "Jitter 就是訊號變化的時間稍微提早或延後。",
    "The eye is closed even without jitter": "就算沒有 jitter，眼圖也是閉合的",
    "Open it first, for example with the CTLE or with less loss.": "請先讓眼圖打開，例如用 CTLE 或降低 loss。",
    "All jitter together closes the eye. Most of it is {}": "所有 jitter 加起來讓眼圖閉合，影響最大的是{}",
    "The {} takes the most: {} of {}": "{}影響最大：少了 {}，原本寬 {}",
    "All jitter together takes {}.": "所有 jitter 一起讓眼圖變窄 {}。",
    "This line is the same everywhere, so nothing bounces back": "這條線路每個地方都一樣，沒有訊號被彈回來",
    "A real link has connectors, vias and packages.": "真實的線路會有 connector、via 和 package。",
    "The dashed line is the reference, {}. The further away the curve is, the more bounces back.": "虛線是參考值 {}。曲線離它越遠，彈回來的訊號越多。",
    "Almost nowhere inside the line: the largest difference is {}": "線路中間幾乎沒有：差最多的地方是 {}",
    "Mostly {} after the input: {}": "主要在進入線路後 {} 的地方：{}",
    "Mostly in {}, {} after the input: {}": "主要在 {}，進入線路後 {} 的地方：{}",
    "Not one of {} symbols was wrong": "{} 個 symbol 全部都讀對了",
    "There is nothing to compare without errors.": "沒有錯誤就看不出差別。",
    "If the DFE did not pass errors on: {}.": "如果 DFE 不會把錯誤傳下去，是 {} 個。",
    "With precoding, a code against long bursts: {}.": "加上 precoding（防止連續出錯的編碼）後是 {} 個。",
    "There were only {} bursts, so this is a rough value.": "只發生過 {} 次錯誤，所以這個值很粗略。",
    "Hardly ever: {} wrong symbols each time, on average": "幾乎不會：每次出錯，平均一共錯 {} 個 symbol",
    "Yes: {} wrong symbols each time, on average": "會：每次出錯，平均一共錯 {} 個 symbol",
    "Use settings that show something here. Undo in the main window brings yours back.": "換成一組在這裡看得到結果的設定。在主視窗按 Undo 就會回到你的設定。",
    "The example replaces your settings in the main window. Undo brings them back.": "範例會換掉主視窗的設定，按 Undo 就能復原。",
    "Also show the simulated eye, the errors, the sampling phase and the DFE taps.": "也顯示模擬的眼高、錯誤數、取樣時間和 DFE tap。",
}

# A {} in a translated text stands for a number or a name.
_TEMPLATES = [
    (re.compile("(.+?)".join(map(re.escape, english.split("{}")))), chinese)
    for english, chinese in CHINESE_TEXTS.items() if "{}" in english
]


def to_chinese(text):
    """Return an English explanation in Chinese. A text or a line without a translation stays English."""
    whole = _translate(text)
    # Some explanations are put together from separate lines.
    return "\n".join(_translate(line) or line for line in text.split("\n")) if whole is None else whole


def _translate(text):
    if text in CHINESE_TEXTS:
        return CHINESE_TEXTS[text]
    for pattern, chinese in _TEMPLATES:
        found = pattern.fullmatch(text)
        if found:
            return chinese.format(*(CHINESE_TEXTS.get(part, part) for part in found.groups()))
    return None
