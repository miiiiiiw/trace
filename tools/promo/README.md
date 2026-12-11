# 宣傳片（tools/promo）

63 秒直式短片（1080×1920、30fps）的原始檔。畫面是真的 App 操作（範例資料），由 Playwright 逐格截圖、ffmpeg 編碼。
第七版（2026-12-07）定下節奏，第九版（2026-12-10）換成目前的 App 畫面，「慢慢看出規律」改成熱力圖；第十一版（2026-12-11）插入血壓圖與第 2 張分享卡兩段；第十二版再插入記一筆填血壓，片長 73.5 秒。理由見 `docs/decisions.md` 的「宣傳片」各條。

## 檔案

- `stage.html`：1080×1920 的舞台。手機外框裡放 App（iframe），外面是字幕、開場點點聚成卡片、手勢、紙飛機、結尾。`R(t)` 依時間（秒）畫出每一格。
- `render.py`：控制時間與操作 App（點呼吸圓、記一筆、換頁溶接、鏡頭推近），每段輸出一個 mp4，最後串接並加上水聲。
- `make_assets.py`：產生 `assets/`（分享卡圖、日期點位置、水聲、本機字型）。`assets/`、`out/` 不進版控。
- 字型：環境連不到 Google 字型時，`make_assets.py` 會用 npm 下載 Fontsource 的霞鶩文楷 TC 與 Noto Sans TC 到 `assets/fonts/`，兩支腳本都把 `fonts.googleapis.com` 的請求改成這份本機字型，畫面才和手機上一樣。
- 影片裡的時間固定在當天早上 9:10，記的那一筆會落在熱力圖 8–10 點那排。

## 用法

```
pip install playwright pillow numpy scipy && python -m playwright install chromium   # 另需 ffmpeg
python3 tools/promo/make_assets.py          # 先產生素材（需要 npm 下載字型）
python3 tools/promo/render.py keys          # 輸出關鍵格到 out/key_*.jpg，先看
python3 tools/promo/render.py full          # 完整輸出 out/Trace-promo.mp4（約 3 分鐘）
```

可加 `CHROME=/usr/bin/google-chrome` 指定瀏覽器。時間點集中在 `render.py` 的 `act()` 與 `stage.html` 的 `CAPS`（字幕）、`R(t)`；改節奏時兩邊要一起調。

## 節奏原則（不要改壞）

- 每段「到 → 做 → 停」：換到新畫面先停約 1 秒，字幕比動作早出現，重點至少停 2.5 秒。
- 換頁一律溶接 0.6–1.2 秒；一次只動一件事；手勢在點選之間平滑移動，不消失再出現。
- 記一筆之後畫面才由暗轉亮（拉遠的同時變亮），意思是「記下來，就可以放下了」。
- 不出現紅色的緊急畫面、不放評價或推薦、不畫醫生或特定通訊軟體。

## 時間軸（第十一版起）

`render.py` 裡原本的時間都是第七版的時間軸（63 秒）。插入段列在 `render.py` 的 `INS`（原時間, 長度）：原 31.8 秒插入 3.5 秒（記一筆填血壓）、原 47.3 秒插入 4 秒（血壓圖）、原 48.9 秒插入 3 秒（滑到第 2 張分享卡），用 `N()`（原時間→影片時間）與 `W()`（影片時間→原時間，插入段停住）換算：字幕、背景、開場與紙飛機照原時間軸；鏡頭、溶接、手指用影片時間（舞台的 `R(t, tn)`）。要再插入段落，在 `INS` 加一筆、在 `ins()` 寫那段的動作，並更新 `SCENES` 與 `make_assets.py` 的水聲長度。
