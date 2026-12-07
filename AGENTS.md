# AGENTS.md：尋跡 Trace 專案說明

給接手開發的人或 AI agent。開始工作前先讀完這份和 `HANDOFF.md`。

## 工作流程（每次都要做）

1. **開始前**：讀 `AGENTS.md`（這份）、`HANDOFF.md`（目前狀態與待辦）、`docs/decisions.md`（不要推翻的設計決定）。
2. **改完後**：跑 `tools/smoke_test.py`，全部通過才 commit。第一次先執行 `git config core.hooksPath tools/hooks`，之後每次提交會自動跑測試，沒通過就擋下。
3. **結束前**：更新 `HANDOFF.md`（覆寫「目前狀態」與「下一步」，不要一直往下累加）；如果做了新的設計決定，追加一條到 `docs/decisions.md`。文件和程式碼放在同一個 commit。
4. **不要寫進 repo 的東西**：任何金鑰或密碼、任何人的真實頭痛或血壓紀錄。
5. **唯一正本是這個 repo**。Claude 上的預覽頁（artifact）會同步發布一份，只用來看畫面、留言審稿；兩邊不同時以 repo 為準。「生活小工具」Claude 專案只放指向 repo 的說明。

## 專案是什麼

給長期頭痛的人用的頭痛日記。目標是：發作時 10 秒內記完、平常看得出規律、看診時拿得出清楚的摘要，並知道什麼情況要立刻就醫。

- 網址：https://miiiiiiw.github.io/trace/（GitHub Pages，main 分支根目錄）
- 使用者：台灣、繁體中文（台灣用語）。介面文字一律繁體中文。

## 設計原則（最重要）

- **感受**：溫暖、安靜、有呼吸感、壓力被釋放。不能有壓迫感或「萬劫不復」的沉重感。
- **認知負荷：三層資訊**
  1. 可以做的事：每頁一個主要動作，放最前面。
  2. 需要知道的事：一句話說完（`kb.json` 的 `short`、`one_liner`）。
  3. 為什麼／更多：預設收起（「為什麼」或「展開」），裡面才放完整說明與出處。
- **肌肉記憶**：位置固定、順序固定。底部列固定是「今天、紀錄、＋、摘要、了解」，＋ 在正中間。藥物清單順序不因使用頻率而改變。
- **最少兩下完成**：記一筆只需「選疼痛程度 → 儲存」，其他都是選填。
- **不做遊戲化**：沒有連續天數、徽章、排行。對慢性疼痛的人來說，中斷就像失敗。
- **紅色只留給緊急就醫**。
- **文案一致**：完整的句子加句號；標題、按鈕、標籤、提示泡泡不加。清單項目（`<li>`）、藥物的 `one_liner`、今天頁提醒的標題、卡片副標也不加。空狀態一律「一句狀態（手寫字 20px 墨色）＋一句下一步（15px 灰字）」。錯誤訊息一律「○○失敗，請稍後再試」。呼吸圓下方的提示屬於提示，不加句號。文字裡提到底部按鈕時寫「記一筆」（加引號）；用連結色強調時不加引號；有光環直接指著時可以說「按這裡」。
- **導覽**：不自動開始。第一次來（沒有紀錄、沒看過或關過）時，今天頁那句「還沒有紀錄。」下方多一行連結色小字「第一次用？看看怎麼用」（第一屏就看得到、不搶眼）；導覽 5 步（最後一步「準備好了」回到 ＋，附行動按鈕：沒有紀錄是「先看看範例」，有紀錄是「記一筆」）、光環＋小卡、上一步／下一步、圓點進度、可隨時關閉；看完或關閉後記住（`profile.tourDone`）；了解頁最上方有同樣式的「怎麼使用尋跡？看看導覽」可以再看一次。
- **呼吸互動**：按下呼吸圓後的光暈、羽毛與軌跡，目前規格寫在 `HANDOFF.md`「呼吸互動目前規格」，改之前先讀。
- **選項**：複選題在題目旁標「可複選」（和「有量再填」同樣式）；選填的單選題再點一下可以取消。

視覺規格與每個決定的理由，見 `docs/decisions.md`。

## 檔案結構

```
index.html          單一頁面：HTML + CSS + JS 全在這裡，沒有建置步驟
kb.json             知識庫：所有醫療內容、規則、文案（頁面不寫死醫療資訊）
tools/smoke_test.py 端到端測試（Playwright）
docs/decisions.md   設計決策紀錄（只增不改）
docs/illustration-brief.md 插畫製作說明（位置、規格、IP 角色規則）
HANDOFF.md          交接板（每次覆寫）
manifest.webmanifest 加到主畫面用的設定（名稱、圖示、主題色）
icons/              主畫面圖示（PIL 產生：杏桃圓＋亞麻底）
img/                插圖（IP 角色，淺色／深色各一張 WebP）與分享連結預覽圖 og-image.jpg
sw.js               離線機制：有網路一律抓新版，沒網路才用快取
tools/hooks/        提交前自動跑 smoke test
.nojekyll           讓 GitHub Pages 原樣提供檔案
```

## 技術約定

- 純 HTML/CSS/原生 JS，不引入框架與建置工具。外部資源只有 Google Fonts（霞鶩文楷 TC 標題、Noto Sans TC 內文），以及查天氣用的 Open-Meteo（預設開啟，可在記一筆關閉；免金鑰，CC BY 4.0，「了解」頁要保留出處）。
- 路由用 `location.hash`：`#today`、`#ease`（正在頭痛嗎）、`#log`、`#history`、`#report`、`#learn`。App 在背景超過 1 小時再回到畫面時自動回到 `#today`（停在今天頁、記一筆、緊急畫面或導覽進行中時不跳）。
- 資料存在瀏覽器 `localStorage`（鍵 `hd-diary-v1`）。程式碼也支援在 Claude artifact 裡改用帳號資料庫（`window.claude`），GitHub Pages 上沒有這個物件，會自動退回 `localStorage`。
- 使用者輸入與 `kb.json` 的文字一律經過 `esc()` 再放進 HTML。
- 顏色只用 `:root` 定義的 CSS 變數，深淺色模式都要能讀。外觀可在了解頁選「跟隨系統／淺色／深色」：存在 `localStorage` 的 `hd-theme`，`<head>` 裡的小段程式在畫面出現前就套用 `data-theme`（不閃）；新增深色樣式時，`@media(prefers-color-scheme:dark)` 與 `:root[data-theme=dark]` 兩處都要改。尊重 `prefers-reduced-motion`。
- 天氣自動帶入：預設開啟。記一筆的時間下方有「地點　自動定位　改地點」，第一次儲存時才詢問定位（儲存前有一行說明）；關閉放在「改」的選單最後一項。只存縣市名稱與四捨五入到 0.1 度的座標；分享卡與傳出的文字**不放地點**。抓天氣不能擋住儲存：先存紀錄，再在背景補上天氣（`wx.pending`）。
- 加到主畫面：manifest＋圖示＋meta，加上 `sw.js`。viewport 必須有 `viewport-fit=cover`，否則 iPhone 從主畫面開啟時 `env(safe-area-inset-*)` 都是 0，底部列會貼在底部橫條上；底部固定元素（底部列、儲存列、提示泡泡）都要加 `env(safe-area-inset-bottom)`。`sw.js` **只能是 network-first**（有網路一律向伺服器拿新檔並更新快取，失敗才用快取），只處理同網站的 GET；不要改成 cache-first，否則使用者會卡在舊版。在 Claude 預覽（`window.claude`）裡不註冊。
- 插圖：一律用兩張 `<img class="art art-light|art-dark">`，由 CSS 同時依 `prefers-color-scheme` 與 `data-theme` 切換（只用 `<picture>` 會在手動切換時選錯）；`alt=""`、`aria-hidden`、寫死寬高、`loading="lazy"`（今天頁第一屏那張與存好提示的 20px 小圖除外）。插圖不加進 `sw.js` 的 `CORE`。螢幕 ≥700px 時 16:9 大插圖放大到 364px、摘要空狀態到 260px，小圖示不放大。圖檔縮到顯示尺寸約 3 倍再壓縮。位置與狀態以 `docs/illustration-brief.md` 第 4 節表格為準。
- 觸控目標：主要按鈕至少 44px、選項膠囊（`.chip`）38px、次要小膠囊與文字按鈕 36px，相鄰目標間距至少 8px。輸入框字級至少 16px。

## 知識庫 `kb.json` 規則

- **每一條醫療內容都要有 `source_ids`**，對應 `sources`。沒有來源的內容不要加。
- **不放每次劑量**。用藥一律寫「依包裝標示」。
- 文案字數：`short` 不超過 16 字、`one_liner` 不超過 24 字、提示泡泡（toast 與 `action.toast`）不超過 16 字。
- 規則是宣告式的（`rules[].condition`）：只含 `metric` 的規則顯示在「今天」，含 `field` 的規則在儲存每筆紀錄時檢查。`block_alert` 會跳出緊急畫面。
- `pausable_when_seeing_doctor: true` 的提醒可被「我已經在看醫生了」暫停：所有 urgent（近期就醫）等級都要設成可暫停；只有 emergency（立即就醫）與藥物過度使用不可暫停。
- 改了 `kb.json` 要更新 `meta.version` 與 `meta.changelog`。
- 頁面不顯示審閱狀態（2026-12-04 使用者決定）。內容未經醫師或藥師正式審閱，所以新增或修改醫療內容時一定要附出處，並保留「僅供參考，不能取代醫師診斷」的聲明。不要寫成「經醫師審閱」。

## 測試

```
pip install playwright && python -m playwright install chromium
python tools/smoke_test.py
# 或用本機 Chrome：CHROME=/usr/bin/google-chrome python tools/smoke_test.py
```

測試涵蓋手機與電腦寬度、深淺色模式、首頁呼吸圓互動與水聲開關、記錄流程、緊急警訊、血壓危象、就醫提醒暫停、原生分享（模擬）、分享卡 10／30／90 天、LINE 內建瀏覽器提醒、「不太一樣」的就醫提醒、加到主畫面提示（iPhone 步驟與 Android 一鍵安裝，模擬）、備份提醒、天氣自動帶入（模擬定位與 Open-Meteo）、6 小時內重複記錄的提示、勾過的警訊出現在明細與摘要、提醒暫停、傳出文字的日期格式、沒網路時打開（離線機制）、位置與感覺複選與舊資料相容、選填單選題可取消與「可複選」標示、空狀態格式、使用導覽、呼吸時的 ＋ 光暈與連線、羽毛落地與軌跡沖淡、外觀切換、插圖跟著深淺色切換、存好提示小圖、穴位小卡、了解頁到先慢下來的連結、紀錄頁換月與未來日期、跨年顯示年份與回到本月、離開 1 小時回到今天頁、傳出文字與摘要頁的聲明、提醒標題不加句號、「為什麼」觸控高度、分享連結預覽圖、矮螢幕第一屏、大螢幕插圖尺寸。真正的分享選單只能在手機上確認。截圖在 `tools/shots/`（不進版控）。

## 部署

推到 `main` 就會由 GitHub Pages 自動發布，通常一兩分鐘生效。
