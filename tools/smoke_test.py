"""尋跡 smoke test：在本機開一個伺服器，用無頭瀏覽器走過主要流程。

用法：
    pip install playwright && python -m playwright install chromium
    python tools/smoke_test.py            # 用 Playwright 內建的 Chromium
    CHROME=/usr/bin/google-chrome python tools/smoke_test.py   # 改用本機 Chrome

會檢查：頁面沒有 JS 錯誤、手機寬度沒有橫向捲動、記錄流程、緊急警訊、
血壓危象、就醫提醒暫停、摘要與知識庫頁能正常顯示。截圖存到 tools/shots/。
"""
import asyncio
import re
import datetime
import json
import urllib.parse
import os
import pathlib
import subprocess
import sys
import time

from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = ROOT / "tools" / "shots"
PORT = 8799
URL = f"http://localhost:{PORT}/index.html"
failures = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        failures.append(msg)


async def run(p, width, scheme):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    ctx = await browser.new_context(viewport={"width": width, "height": 860}, color_scheme=scheme, reduced_motion="reduce")
    if scheme == "dark":
        await ctx.add_init_script("try{if(!localStorage.getItem('hd-theme'))localStorage.setItem('hd-theme','system')}catch(e){}")
    pg = await ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    tag = f"{width}-{scheme}"
    print(f"[{tag}]")

    await pg.goto(URL)
    await pg.wait_for_timeout(700)
    check(await pg.is_visible("#orb"), "今天頁顯示呼吸圓")
    check(await pg.locator("#say small").count() == 1 and "記一筆" in await pg.inner_text("#say"), "沒有紀錄時，今天頁是「狀態＋下一步」兩行")
    check(await pg.locator("#todayArt img.art").count() == 2 and "today-mark" in (await pg.get_attribute("#todayArt img.art", "src") or ""), "沒有紀錄時，今天頁標題旁是和分享預覽同一張的角色圖")
    big_w = await pg.evaluate("document.getElementById('todayArt').getBoundingClientRect().width")
    check(not await pg.is_visible("#week"), "還沒有紀錄時先不顯示空的近七天")
    if width < 500:
        vis = await pg.evaluate("Math.round(document.querySelector('.tabbar').getBoundingClientRect().top-document.getElementById('painBtn').getBoundingClientRect().bottom)")
        check(vis >= 0, f"第一屏完整看得到「正在頭痛嗎？」（距底部列 {vis}px）")
    await pg.goto(URL + "#report")
    await pg.wait_for_timeout(300)
    check(not await pg.is_visible("#cardBox") and not await pg.is_visible("#shareBox") and "記一筆" in await pg.inner_text("#reportOut"), "沒有紀錄時摘要頁不顯示分享卡與分享按鈕")
    await pg.goto(URL + "#today")
    await pg.wait_for_timeout(300)
    man = await pg.evaluate("fetch(document.querySelector('link[rel=manifest]').href).then(r=>r.json()).then(j=>j.short_name+'|'+j.display+'|'+j.icons.length).catch(()=>'')")
    check(man == "尋跡|standalone|3", f"網頁 App 設定檔可讀取（{man}）")
    await pg.click("#loadSample")
    await pg.wait_for_timeout(400)
    await pg.wait_for_timeout(700)
    sm_w = await pg.evaluate("document.getElementById('todayArt').getBoundingClientRect().width")
    check(await pg.locator("#todayArt img.art").count() == 2 and 0 < sm_w < big_w, f"有紀錄後角色圖仍常駐，但縮小（{round(big_w)} → {round(sm_w)}px）")
    await pg.screenshot(path=str(SHOTS / f"{tag}-today.png"), full_page=True)
    nts = await pg.evaluate("[...document.querySelectorAll('#notes .nt')].map(e=>e.textContent)")
    check(nts and not any(t.endswith("。") for t in nts), f"今天頁提醒標題一律不加句號 {nts}")

    # 首頁呼吸圓：輕點開始三次呼吸，再點停止
    await pg.click("#orb")
    await pg.wait_for_timeout(900)
    check(await pg.inner_text("#orbN") == "吸氣" and "停止" in await pg.inner_text("#orbHint"), "輕點呼吸圓開始呼吸引導")
    check("按下方記一筆" in await pg.inner_text("#orbHint") and await pg.evaluate("document.querySelector('#plusBtn .plus').classList.contains('glow')"), "呼吸時用一句話和 ＋ 的光暈引導到記一筆，不新增按鈕")
    check(await pg.evaluate("document.getElementById('orbLink').classList.contains('on')&&(document.getElementById('olP').getAttribute('d')||'').startsWith('M')"), "呼吸時畫出呼吸圓到 ＋ 的連線")
    check(await pg.evaluate("document.getElementById('featherLayer').classList.contains('on')&&document.getElementById('feather').getAttribute('opacity')==='1'"), "羽毛出現在軌道上")
    await pg.click("#orb")
    await pg.wait_for_timeout(700)
    check(await pg.inner_text("#orbN") != "吸氣" and "呼吸三次" in await pg.inner_text("#orbHint"), "再點一下停止並回到天數")
    check(not await pg.evaluate("document.querySelector('#plusBtn .plus').classList.contains('glow')"), "中途停止時 ＋ 的光暈收起")
    check(not await pg.evaluate("document.getElementById('orbLink').classList.contains('on')||document.getElementById('featherLayer').classList.contains('on')"), "停止時連線與羽毛一起淡出")

    # 水聲開關：預設關閉，打開後記住，呼吸時不出錯
    check(await pg.get_attribute("#sndBtn", "aria-pressed") == "false", "水聲預設關閉")
    await pg.click("#sndBtn")
    await pg.reload()
    await pg.wait_for_timeout(600)
    check(await pg.get_attribute("#sndBtn", "aria-pressed") == "true", "打開水聲後重新整理仍記得")
    await pg.click("#orb", force=True)
    await pg.wait_for_timeout(800)
    await pg.click("#orb", force=True)
    await pg.click("#sndBtn")

    # 就醫提醒暫停
    if await pg.is_visible("#seeDoc"):
        await pg.click("#seeDoc")
        await pg.wait_for_timeout(200)
        check(await pg.is_visible("#resumeDoc"), "按下「我已經在看醫生了」後顯示暫停與恢復")
        await pg.click("#resumeDoc")
        await pg.wait_for_timeout(200)
        check(await pg.is_visible("#seeDoc"), "恢復後提醒重新出現")

    # 發作中
    await pg.click("#painBtn")
    await pg.wait_for_timeout(300)
    check(await pg.is_visible("#easeSos"), "發作中頁顯示就醫警訊")
    acu = await pg.evaluate("""()=>[...document.querySelectorAll('#easeAcu .acucard')].map(c=>[c.querySelector('b').textContent,(c.querySelector('.acutag')||{}).textContent||'',Math.round(c.getBoundingClientRect().top)])""")
    check([a[0] for a in acu]==["攢竹穴","太陽穴","百會穴","風池穴","合谷穴"] and len({a[2] for a in acu})==1, f"穴位小卡五張、順序固定、排成一列 {acu}")
    check([a[1] for a in acu]==["","","","","孕婦避免"], "只有合谷標「孕婦避免」")
    check(await pg.evaluate("document.querySelector('#easeAcu .acurow').scrollWidth>document.querySelector('#easeAcu .acurow').clientWidth"), "穴位小卡可以左右滑動")
    check(await pg.locator("#easeAcu details.why").count()==1, "穴位有「為什麼」與出處")
    await pg.goto(URL + "#history"); await pg.wait_for_timeout(300)
    lay = await pg.evaluate("""()=>{const e=document.querySelector('#dayList .ent.sw');if(!e)return null;const a=e.querySelector('.swa').getBoundingClientRect(),b=e.querySelector('.swb'),c=e.getBoundingClientRect();
      return [b.getBoundingClientRect().width>c.width-2, getComputedStyle(b).transform==='none'||getComputedStyle(b).transform.includes('1, 0, 0, 1, 0'), e.querySelector('.ebd').getBoundingClientRect().width>c.width*0.8]}""")
    check(lay is None or all(lay), f"紀錄卡片平常不顯示修改／刪除，細節用整張寬度 {lay}")
    await pg.goto(URL + "#ease"); await pg.wait_for_timeout(300)
    await pg.goto(URL + "#history"); await pg.wait_for_timeout(400)
    cal = await pg.evaluate("""()=>{const t=new Date(),k=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
      const fut=[...document.querySelectorAll('#cal button[data-day]')].filter(b=>b.dataset.day>k(t));return [fut.every(b=>b.disabled),document.getElementById('nextM').disabled]}""")
    check(cal[0] and cal[1], f"紀錄頁未來的日期不能點、不能往未來月份 {cal}")
    await pg.click("#prevM"); await pg.wait_for_timeout(300)
    hd = await pg.evaluate("[document.getElementById('mTitle').textContent, document.querySelector('#cal button.sel')?.dataset.day]")
    import datetime as _dt
    pm = (_dt.date.today().replace(day=1) - _dt.timedelta(days=1))
    check(hd[1] == pm.isoformat() and hd[0].startswith(str(pm.month)), f"換到上個月時，選取日期跟著換成該月最後一天 {hd}")
    check(await pg.is_visible("#toMonth"), "翻到其他月份時出現「回到本月」")
    for _ in range(12):
        await pg.click("#prevM")
    await pg.wait_for_timeout(300)
    yt = await pg.evaluate("[document.getElementById('mYear').textContent, document.querySelector('#dayList h3').textContent]")
    check("年" in yt[0] and "年" in yt[1], f"不是今年的月份標題與日期標題顯示年份 {yt}")
    await pg.click("#toMonth"); await pg.wait_for_timeout(300)
    back = await pg.evaluate("[document.getElementById('mTitle').textContent, document.getElementById('mSub').hidden, document.querySelector('#cal button.sel')?.classList.contains('today')]")
    check("年" not in back[0] and back[1] and back[2], f"按「回到本月」回到當月並選取今天，按鈕隱藏 {back}")
    await pg.goto(URL + "#ease"); await pg.wait_for_timeout(400)
    check("viewport-fit=cover" in (await pg.get_attribute('meta[name=viewport]','content')), "viewport 讓主畫面模式套用安全區（底部列避開 iPhone 底部橫條）")
    async def resume(hours):
        await pg.evaluate("""h=>{let hid=false;Object.defineProperty(document,'hidden',{configurable:true,get:()=>hid});
          hid=true;document.dispatchEvent(new Event('visibilitychange'));const real=Date.now;Date.now=()=>real()+h*36e5;
          hid=false;document.dispatchEvent(new Event('visibilitychange'));Date.now=real;delete document.hidden}""", hours)
        await pg.wait_for_timeout(300)
    await pg.goto(URL + "#learn"); await pg.wait_for_timeout(500)
    check(await pg.locator("#toEase").is_visible() and await pg.get_attribute("#toEase","href")=="#ease", "了解頁照顧自己下方有「正在頭痛？到先慢下來」")
    await resume(0.5)
    check(await pg.evaluate("location.hash")=="#learn", "離開不到 1 小時回來，停在原頁")
    await resume(2)
    check(await pg.evaluate("location.hash")=="#today", "離開超過 1 小時回來，回到今天頁")
    await pg.goto(URL + "#log"); await pg.wait_for_timeout(400)
    await resume(2)
    check(await pg.evaluate("location.hash")=="#log", "記一筆時離開再回來，不跳走")
    # 新版提醒：模擬伺服器上的 index.html 換了
    await pg.goto(URL + "#learn"); await pg.reload(); await pg.wait_for_timeout(700)
    await pg.evaluate("""()=>{const f=window.fetch;window.fetch=(u,o)=>(o&&o.method==='HEAD'&&String(u).includes('index.html'))?Promise.resolve(new Response('',{headers:{etag:'"new-version"'}})):f(u,o);window.__mark=1}""")
    await pg.goto(URL + "#log"); await pg.wait_for_timeout(300)
    await resume(0.5); await pg.wait_for_timeout(300)
    check(not await pg.is_visible("#toast") or "新版本" not in await pg.inner_text("#toast"), "記一筆時有新版，不打斷")
    await pg.goto(URL + "#learn"); await pg.wait_for_timeout(1000)
    check(await pg.is_visible("#toast") and "有新版本" in await pg.inner_text("#toast"), "離開記一筆後，底部提示「有新版本，點一下更新」")
    await pg.click("#toast"); await pg.wait_for_timeout(800)
    check(await pg.evaluate("!window.__mark"), "點提示會重新載入")
    await pg.evaluate("""()=>{const f=window.fetch;window.fetch=(u,o)=>(o&&o.method==='HEAD'&&String(u).includes('index.html'))?Promise.resolve(new Response('',{headers:{etag:'"newer"'}})):f(u,o);window.__mark=1}""")
    await pg.wait_for_timeout(300)
    await resume(2); await pg.wait_for_timeout(900)
    check(await pg.evaluate("!window.__mark && location.hash==='#today'"), "離開超過 1 小時且有新版：回到今天頁並安靜更新")
    await pg.goto(URL + "#ease"); await pg.wait_for_timeout(400)
    imgs = await pg.evaluate("""()=>[...document.querySelectorAll('#easeAcu .acucard')].map(c=>{const v=[...c.querySelectorAll('img.art')].filter(i=>getComputedStyle(i).display!=='none');return v.length===1?[v[0].getAttribute('src').split('/').pop(),Math.round(v[0].getBoundingClientRect().width),c.querySelectorAll('img.art').length]:null})""")
    mode = "dark" if await pg.evaluate("document.documentElement.dataset.theme==='dark'||(!document.documentElement.dataset.theme&&matchMedia('(prefers-color-scheme: dark)').matches)") else "light"
    check(all(x and x[1]==72 and x[2]==2 and x[0].endswith(f"-{mode}.webp") for x in imgs), f"穴位小卡各有一張 72px 插圖，跟著{mode}模式 {imgs}")
    await pg.screenshot(path=str(SHOTS / f"{tag}-ease.png"), full_page=True)

    # 記一筆：未選分數不能存
    await pg.goto(URL + "#today")
    await pg.click("#plusBtn")
    await pg.wait_for_timeout(300)
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(150)
    check("痛幾分" in await pg.inner_text("#toast"), "未選疼痛程度時提示")

    # 「可複選」提示與選填單選題可以取消
    check(await pg.locator("#form .lhint", has_text="可複選").count() == 5, "五題複選題都標示「可複選」")
    await pg.locator("details.more:has(input[name=function_impact]) > summary").click()
    lab = pg.locator('label.chip:has(input[name=function_impact][value="效率降低"])')
    await lab.click()
    check(await pg.is_checked('input[name=function_impact][value="效率降低"]'), "選填單選題可以選")
    await lab.click()
    check(not await pg.is_checked('input[name=function_impact][value="效率降低"]'), "再點一下可以取消")
    await pg.locator('label.chip:has(input[name=differs][value="yes"])').click()
    await pg.locator('label.chip:has(input[name=differs][value="yes"])').click()
    check(not await pg.is_visible("#flagBox"), "取消「不太一樣」時收起警訊選項")
    # 一般紀錄＋血壓
    await pg.locator('.scale label:has(input[value="6"])').click()
    await pg.locator('label.chip:has(input[name=med][value="acetaminophen"])').click()
    await pg.click("#bpS")
    await pg.keyboard.type("138")
    check(await pg.evaluate("document.activeElement.id") == "bpD", "收縮壓打滿 3 碼自動跳到舒張壓")
    await pg.keyboard.type("88")
    await pg.screenshot(path=str(SHOTS / f"{tag}-log.png"), full_page=True)
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(300)
    check(not await pg.is_visible("#sos"), "一般紀錄不會跳出緊急畫面")

    # 6 小時內記過：提示補充那一筆
    await pg.click("#plusBtn")
    await pg.wait_for_timeout(300)
    check(await pg.is_visible(".recent") and "6 分" in await pg.inner_text(".recent"), "剛記過一筆時，記一筆上方提示「補充那一筆」")
    await pg.click(".recent button")
    await pg.wait_for_timeout(300)
    check("修改這一筆" in await pg.inner_text("#logTitle"), "點「補充那一筆」打開那一筆修改")
    await pg.goto(URL + "#today")
    await pg.wait_for_timeout(300)

    # 血壓危象
    await pg.click("#plusBtn")
    await pg.wait_for_timeout(300)
    await pg.locator('.scale label:has(input[value="8"])').click()
    await pg.fill("#bpS", "190")
    await pg.fill("#bpD", "110")
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(300)
    check(await pg.is_visible("#sos"), "血壓 190/110 跳出緊急畫面")
    await pg.click("#sosClose")

    # 緊急警訊
    await pg.click("#plusBtn")
    await pg.wait_for_timeout(300)
    await pg.locator('.scale label:has(input[value="7"])').click()
    await pg.locator('label.chip:has(input[name=differs][value="yes"])').click()
    await pg.locator('label.chip:has(input[name=flags][value="thunderclap"])').click()
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(300)
    check(await pg.is_visible("#sos"), "勾選突然爆炸般劇痛跳出緊急畫面")
    await pg.click("#sosClose")

    # 「不太一樣」但沒勾任何警訊：仍提醒就醫
    await pg.click("#plusBtn")
    await pg.wait_for_timeout(300)
    await pg.locator('.scale label:has(input[value="5"])').click()
    await pg.locator('label.chip:has(input[name=differs][value="yes"])').click()
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(200)
    check(not await pg.is_visible("#sos") and "和平常不一樣" in await pg.inner_text("#toast"), "選「不太一樣」沒勾警訊也提示看醫師")
    await pg.goto(URL + "#today")
    await pg.wait_for_timeout(300)
    check("和平常不一樣" in await pg.inner_text("#notes"), "今天頁出現「和平常不一樣」的就醫提醒")
    check(await pg.locator("#seeDoc").count() <= 1, "「我已經在看醫生了」只出現一個")
    # 勾過的警訊在明細看得到
    await pg.goto(URL + "#history")
    await pg.wait_for_timeout(300)
    await pg.click("#cal button.today")
    await pg.wait_for_timeout(300)
    dl = await pg.inner_text("#dayList")
    check("突然爆炸般劇痛" in dl and await pg.locator("#dayList .flg.em").count() >= 1, "明細顯示勾過的緊急警訊（紅字）")
    check("和平常不一樣" in dl, "明細顯示「和平常不一樣」")
    # 「和平常不一樣」提醒可以被「我已經在看醫生了」暫停
    await pg.goto(URL + "#today")
    await pg.wait_for_timeout(300)
    if await pg.is_visible("#seeDoc"):
        await pg.click("#seeDoc")
        await pg.wait_for_timeout(200)
        check("和平常不一樣" not in await pg.inner_text("#notes"), "「和平常不一樣」提醒可暫停")
        await pg.click("#resumeDoc")
        await pg.wait_for_timeout(200)

    for view in ("history", "report", "learn"):
        await pg.goto(URL + "#" + view)
        await pg.wait_for_timeout(400)
        await pg.screenshot(path=str(SHOTS / f"{tag}-{view}.png"), full_page=True)
    check("頭痛天數" in await pg.inner_text("#v-report"), "摘要頁顯示統計")
    check("共" in await pg.inner_text("#reportOut") and "次）" in await pg.inner_text("#reportOut"), "吃藥天數補上次數（一天吃兩次時）")

    # 分享摘要：模擬手機的 navigator.share，確認帶出摘要文字
    await pg.goto(URL + "#report")
    await pg.evaluate("window.__shared=null;navigator.share=async d=>{window.__shared=d};navigator.canShare=()=>true")
    await pg.click("#shareRep")
    await pg.wait_for_timeout(200)
    shared = await pg.evaluate("window.__shared")
    check(bool(shared) and "尋跡｜頭痛摘要" in (shared.get("text") or ""), "「傳文字」帶出摘要文字")
    st = shared.get("text") or ""
    check("出現過的警訊：" in st and "突然爆炸般劇痛" in st, "傳出的文字列出出現過的警訊")
    check(re.search(r"\d+/\d+（[日一二三四五六]）\d\d:\d\d", st) is not None and not re.search(r"\d{4}-\d{2}-\d{2} \d\d:", st), "傳出的文字日期統一成 12/3（四）14:00")
    check("出現過的警訊" in await pg.inner_text("#reportOut"), "摘要頁列出出現過的警訊")
    check(st.rstrip().endswith("僅供參考，不能取代醫師診斷") and "僅供參考，不能取代醫師診斷" in await pg.inner_text("#reportOut"), "傳出文字與摘要頁都有聲明")
    pills = await pg.evaluate("(()=>{const s=document.createElement('span');s.className='pill no';document.body.append(s);const c=getComputedStyle(s).color;s.remove();const t=document.createElement('span');t.style.color='var(--sos)';document.body.append(t);const r=getComputedStyle(t).color;t.remove();return [c,r]})()")
    check(pills[0] != pills[1], f"「不建議自行使用」不用緊急紅色 {pills}")
    whys = await pg.evaluate("[...document.querySelectorAll('details.why summary')].filter(e=>e.checkVisibility()).map(e=>e.getBoundingClientRect().height)")
    check(all(h >= 36 for h in whys), f"「為什麼」觸控高度至少 36px {sorted(set(round(h) for h in whys))}")
    # 分享卡：10 / 30 / 90 天都能產生，「傳圖片」只帶檔案（iOS 帶文字會吃掉圖片）
    for days in (10, 90, 30):
        await pg.locator(f'label.chip:has(input[name=period][value="{days}"])').click()
        await pg.wait_for_function("document.getElementById('cardImg').src.startsWith('data:image/png')", timeout=8000)
        await pg.wait_for_timeout(300)
        await pg.locator("#cardImg").screenshot(path=str(SHOTS / f"{tag}-card-{days}.png"))
    check(await pg.is_visible("#cardImg"), "摘要頁顯示分享卡預覽（預設 30 天）")
    await pg.evaluate("window.__shared=null")
    await pg.click("#shareImg")
    await pg.wait_for_timeout(200)
    shared = await pg.evaluate("window.__shared")
    check(bool(shared) and "files" in shared and not shared.get("text"), "「傳圖片」只傳檔案、不帶文字")
    nf = await pg.evaluate("(window.__shared&&window.__shared.files||[]).length")
    has2 = await pg.evaluate("!document.getElementById('card2Box').hidden")
    check(nf == (2 if has2 else 1), f"勾選的圖片一起傳出（{nf} 張）")
    if has2:
        await pg.uncheck("#pick2"); await pg.evaluate("window.__shared=null"); await pg.click("#shareImg"); await pg.wait_for_timeout(200)
        check(await pg.evaluate("(window.__shared&&window.__shared.files||[]).length") == 1, "取消勾選第 2 張就只傳第 1 張")
        await pg.check("#pick2")
    await pg.locator("details.more:has(#exportJson) > summary").click()
    await pg.click("#exportJson")
    await pg.wait_for_timeout(200)
    shared = await pg.evaluate("window.__shared")
    check(bool(shared) and "files" in shared, "匯出備份用分享選單傳出檔案")
    check("今天備份過" in await pg.inner_text("#bkLast"), "匯出後顯示備份時間")

    sw = await pg.evaluate("document.documentElement.scrollWidth")
    check(sw <= width, f"沒有橫向捲動（{sw}px）")
    check(not errors, f"沒有 JS 錯誤 {errors}")
    await browser.close()


async def line_banner(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    ctx = await browser.new_context(viewport={"width": 390, "height": 860},
        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Line/14.0.0")
    pg = await ctx.new_page()
    await pg.goto(URL)
    await pg.wait_for_timeout(600)
    print("[LINE 內建瀏覽器]")
    check(await pg.is_visible("#inapp"), "在 LINE 裡打開時顯示改用瀏覽器的提醒")
    check(not await pg.is_visible("#tourGo"), "在 LINE 裡不顯示導覽入口（先改用瀏覽器）")
    href = await pg.get_attribute("#openExt", "href")
    check("openExternalBrowser=1" in (href or ""), "「用瀏覽器開啟」帶 openExternalBrowser=1")
    await pg.screenshot(path=str(SHOTS / "line-inapp.png"))
    await browser.close()


SEED = """(()=>{const d=n=>{const x=new Date();x.setDate(x.getDate()-n);return (x=>x.getFullYear()+'-'+String(x.getMonth()+1).padStart(2,'0')+'-'+String(x.getDate()).padStart(2,'0'))(x)};
  const es=ARR.map((n,i)=>({id:'t'+i,start_time:d(n)+'T09:00',intensity:4,meds:[],red_flags:[],triggers:[],differs:false}));
  localStorage.setItem('hd-diary-v1',JSON.stringify({entries:es,profile:Object.assign({bg:{},contra:{},customMeds:[]},PROF)}))})()"""


async def house(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[加到主畫面與備份提醒]")
    # iPhone Safari：有紀錄後出現加到主畫面說明
    ctx = await browser.new_context(viewport={"width": 390, "height": 860},
        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
    pg = await ctx.new_page()
    await pg.goto(URL)
    await pg.wait_for_timeout(500)
    check(not await pg.is_visible("[data-house]"), "還沒有紀錄時不出現提示卡")
    await pg.evaluate(SEED.replace("ARR", "[1]").replace("PROF", "{}"))
    await pg.reload()
    await pg.wait_for_timeout(500)
    check(await pg.is_visible("[data-house=a2hs]") and "加入主畫面" in await pg.inner_text("#house"), "iPhone Safari 顯示加到主畫面步驟")
    # 存完第一筆時提醒一次加到主畫面，點了帶到卡片
    ctx2 = await browser.new_context(viewport={"width": 390, "height": 760},
        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
    p2 = await ctx2.new_page()
    await p2.goto(URL)
    await p2.wait_for_timeout(400)
    await p2.click("#plusBtn")
    await p2.wait_for_timeout(300)
    await p2.locator('.scale label:has(input[value="3"])').click()
    await p2.click("button[type=submit]")
    await p2.wait_for_timeout(300)
    check("可以加到主畫面" in await p2.inner_text("#toast"), "存完第一筆時，提示泡泡提醒加到主畫面")
    check(await p2.locator("#toast img").count()==0, "其他提示泡泡不放圖")
    await p2.click("#toast")
    await p2.wait_for_timeout(500)
    bb = await p2.locator("[data-house=a2hs]").bounding_box()
    check(bb is not None and 0 <= bb["y"] < 760, "點提示泡泡會捲到加到主畫面的卡片")
    await p2.click("#plusBtn")
    await p2.wait_for_timeout(300)
    await p2.locator('.scale label:has(input[value="2"])').click()
    await p2.click("button[type=submit]")
    await p2.wait_for_timeout(300)
    check("好好休息" in await p2.inner_text("#toast"), "第二筆起不再提醒")
    ic=await p2.evaluate("""()=>[...document.querySelectorAll('#toast img.art')].map(i=>[i.src.split('/').pop(),getComputedStyle(i).display,i.getBoundingClientRect().width])""")
    check(len(ic)==2 and all('saved-' in n for n,_,_ in ic) and [w for _,d,w in ic if d!='none']==[20], f"存好提示左邊有 20px 葉子小圖 {ic}")
    await ctx2.close()
    await pg.screenshot(path=str(SHOTS / "ios-a2hs.png"), full_page=True)
    await pg.click("[data-later=a2hs-done]")
    await pg.reload()
    await pg.wait_for_timeout(400)
    check(not await pg.is_visible("[data-house]"), "按「知道了」後不再出現")
    # 超過 30 天沒備份
    await pg.evaluate(SEED.replace("ARR", "[40,30,20,10,2]").replace("PROF", "{a2hsUntil:'9999-12-31'}"))
    await pg.reload()
    await pg.wait_for_timeout(400)
    check(await pg.is_visible("[data-house=backup]"), "5 筆以上、30 天沒備份時出現備份提醒")
    await pg.click("#bkGo")
    await pg.wait_for_timeout(400)
    check(await pg.evaluate("document.querySelector('#exportJson').closest('details').open") and "還沒備份過" in await pg.inner_text("#bkLast"), "「去備份」打開備份區塊")
    await pg.goto(URL + "#today")
    await pg.wait_for_timeout(300)
    await pg.click("[data-later=backup]")
    check(not await pg.is_visible("[data-house]"), "「下次再說」先收起備份提醒")
    await ctx.close()
    # Android Chrome：可一鍵安裝
    ctx = await browser.new_context(viewport={"width": 390, "height": 860},
        user_agent="Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Mobile Safari/537.36")
    pg = await ctx.new_page()
    await pg.goto(URL)
    await pg.evaluate(SEED.replace("ARR", "[1]").replace("PROF", "{}"))
    await pg.reload()
    await pg.wait_for_timeout(500)
    check(not await pg.is_visible("[data-house]"), "Android 沒有安裝事件時不顯示")
    await pg.evaluate("const e=new Event('beforeinstallprompt');e.prompt=()=>{window.__p=1};e.userChoice=Promise.resolve({outcome:'accepted'});dispatchEvent(e)")
    await pg.wait_for_timeout(200)
    check(await pg.is_visible("#a2hsGo"), "Android 顯示「加到主畫面」按鈕")
    check("pri" not in (await pg.get_attribute("#a2hsGo", "class")), "「加到主畫面」是次要按鈕，不和主要動作搶")
    await pg.screenshot(path=str(SHOTS / "android-a2hs.png"), full_page=True)
    await pg.click("#a2hsGo")
    await pg.wait_for_timeout(300)
    check(await pg.evaluate("window.__p===1") and not await pg.is_visible("[data-house]"), "按下後叫出安裝視窗、提示卡收起")
    await browser.close()


async def fake_meteo(route):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(route.request.url).query)
    if "past_days" in q:
        end = datetime.date.today() + datetime.timedelta(days=1)
        start = datetime.date.today() - datetime.timedelta(days=int(q["past_days"][0]))
    else:
        start = datetime.date.fromisoformat(q["start_date"][0]); end = datetime.date.fromisoformat(q["end_date"][0])
    times = []
    d = start
    while d <= end:
        times += [f"{d.isoformat()}T{h:02d}:00" for h in range(24)]
        d += datetime.timedelta(days=1)
    n = len(times)
    # 前一半每小時降 0.25 hPa（24 小時降 6），後一半持平：平常「明顯下降」約占一半
    pr = [1015 - 0.25 * min(i, n // 2) for i in range(n)]
    body = {"hourly": {"time": times, "temperature_2m": [22.4] * n, "relative_humidity_2m": [81] * n,
                       "pressure_msl": pr, "weather_code": [61] * n}}
    await route.fulfill(status=200, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"}, body=json.dumps(body))


async def weather(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[天氣自動帶入]")
    ctx = await browser.new_context(viewport={"width": 390, "height": 860}, permissions=["geolocation"],
                                    geolocation={"latitude": 25.033, "longitude": 121.565})
    await ctx.route("**/*open-meteo.com/**", fake_meteo)
    pg = await ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    await pg.goto(URL)
    await pg.wait_for_timeout(500)
    await pg.click("#plusBtn")
    await pg.wait_for_timeout(300)
    check("改地點" in await pg.inner_text("#wxTxt"), "地點列的按鈕寫「改地點」，和「改時間」一致")
    check("自動定位" in await pg.inner_text("#wxTxt") and "詢問定位" in await pg.inner_text("#wxBox"), "天氣預設開啟，時間下方顯示「地點：自動定位」與第一次的說明")
    await pg.locator('.scale label:has(input[value="6"])').click()
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(1200)
    await pg.goto(URL + "#history")
    await pg.wait_for_timeout(400)
    txt = (await pg.inner_text("#dayList")).replace("\u00a0", " ")
    check("台北市" in txt and "22°C" in txt and "濕度 81%" in txt, f"紀錄帶入地點與天氣")
    check("氣壓" in txt, "紀錄帶入氣壓變化")
    # 補記兩天前：沿用上次地點，也查得到天氣
    two = (datetime.date.today() - datetime.timedelta(days=2)).isoformat()
    await pg.goto(URL + "#today")
    await pg.wait_for_timeout(300)
    await pg.click(f'#week button[data-day="{two}"]')
    await pg.wait_for_timeout(300)
    await pg.click("[data-addday]")
    await pg.wait_for_timeout(300)
    await pg.locator('.scale label:has(input[value="4"])').click()
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(1200)
    await pg.goto(URL + "#today")
    await pg.wait_for_timeout(300)
    await pg.click(f'#week button[data-day="{two}"]')
    await pg.wait_for_timeout(400)
    check("沿用上次" in await pg.inner_text("#dayList") and "°C" in await pg.inner_text("#dayList"), "補記的紀錄沿用上次地點並帶入天氣")
    # 第三筆後出現初步觀察句
    three = (datetime.date.today() - datetime.timedelta(days=5)).isoformat()
    await pg.goto(URL + "#today")
    await pg.wait_for_timeout(300)
    await pg.click(f'#week button[data-day="{three}"]')
    await pg.wait_for_timeout(300)
    await pg.click("[data-addday]")
    await pg.wait_for_timeout(300)
    await pg.locator('.scale label:has(input[value="5"])').click()
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(1500)
    await pg.goto(URL + "#history")
    await pg.wait_for_timeout(1200)
    obs = await pg.text_content("#observe")
    check("次頭痛裡" in obs and "平常這種時候占" in obs, f"3 次後出現氣壓觀察句與平常比例")
    await pg.screenshot(path=str(SHOTS / "weather-history.png"), full_page=True)
    await pg.goto(URL + "#report")
    await pg.wait_for_timeout(600)
    check("天氣" in await pg.inner_text("#reportOut"), "摘要頁顯示天氣觀察")
    await pg.wait_for_timeout(800)
    alt = await pg.get_attribute("#cardImg", "alt") or ""
    check("氣壓明顯下降時頭痛：3 次中" in alt, f"分享卡加上氣壓觀察（{alt[-40:]}）")
    await pg.evaluate("window.__shared=null;navigator.share=async d=>{window.__shared=d};navigator.canShare=()=>true")
    await pg.click("#shareRep")
    await pg.wait_for_timeout(200)
    t = (await pg.evaluate("window.__shared")).get("text", "")
    check("天氣：" in t and "台北市" not in t, "傳出的文字有天氣、不含地點")
    # 從地點選單關閉，再開啟
    await pg.click("#plusBtn")
    await pg.wait_for_timeout(300)
    check("詢問定位" not in await pg.inner_text("#wxBox") and "自動定位" in await pg.inner_text("#wxTxt"), "問過定位後不再顯示說明")
    await pg.click("#wxBtn")
    await pg.select_option("#wxPlace", "off")
    await pg.locator('.scale label:has(input[value="3"])').click()
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(400)
    await pg.click("#plusBtn")
    await pg.wait_for_timeout(300)
    check(await pg.is_visible("#wxOnBtn"), "選「不要帶入天氣」後顯示「天氣：不帶入　開啟」")
    await pg.click("#wxOnBtn")
    check(await pg.is_visible("#wxBtn"), "按「開啟」恢復自動帶入")
    # 天氣關閉時改了時間：舊天氣要清掉
    await pg.goto(URL + "#history")
    await pg.wait_for_timeout(300)
    await pg.click("#cal button.today")
    await pg.wait_for_timeout(300)
    await pg.locator("#dayList .swb").first.click()
    await pg.wait_for_timeout(300)
    await pg.click("#whenBtn")
    yd = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    await pg.fill("#whenIn", yd + "T10:00")
    await pg.click("#wxBtn")
    await pg.select_option("#wxPlace", "off")
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(500)
    await pg.goto(URL + "#today")
    await pg.wait_for_timeout(300)
    await pg.click(f'#week button[data-day="{yd}"]')
    await pg.wait_for_timeout(300)
    check("°C" not in await pg.inner_text("#dayList"), "天氣關閉時改時間，不留下舊時間的天氣")
    check(not errors, f"沒有 JS 錯誤 {errors}")
    await browser.close()


async def offline(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[離線打開]")
    ctx = await browser.new_context(viewport={"width": 390, "height": 860})
    pg = await ctx.new_page()
    await pg.goto(URL)
    await pg.wait_for_timeout(500)
    await pg.evaluate("navigator.serviceWorker.ready.then(()=>true)")
    await pg.click("#loadSample")
    await pg.wait_for_timeout(300)
    await pg.reload()
    await pg.wait_for_timeout(800)
    await ctx.set_offline(True)
    await pg.reload()
    await pg.wait_for_timeout(800)
    say = await pg.inner_text("#say")
    check(await pg.is_visible("#orb") and "載入失敗" not in say and await pg.inner_text("#orbN") not in ("", "0"), "沒網路時從快取打開，知識庫與紀錄都在")
    await pg.click("#plusBtn")
    await pg.wait_for_timeout(300)
    await pg.locator('.scale label:has(input[value="4"])').click()
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(400)
    check("記好了" in await pg.inner_text("#toast") or await pg.is_visible("#toast"), "沒網路時照樣可以記一筆")
    await ctx.set_offline(False)
    await pg.reload()
    await pg.wait_for_timeout(600)
    check(await pg.is_visible("#orb"), "恢復網路後正常打開")
    await browser.close()


async def multiselect(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[位置與感覺複選、舊資料相容]")
    ctx = await browser.new_context(viewport={"width": 390, "height": 860})
    pg = await ctx.new_page()
    await pg.goto(URL)
    await pg.wait_for_timeout(400)
    # 舊紀錄：單選字串、舊選項「雙側」
    await pg.evaluate("""(()=>{const d=new Date();d.setDate(d.getDate()-1);const k=(x=>x.getFullYear()+'-'+String(x.getMonth()+1).padStart(2,'0')+'-'+String(x.getDate()).padStart(2,'0'))(d);
      localStorage.setItem('hd-diary-v1',JSON.stringify({entries:[{id:'old1',start_time:k+'T09:00',intensity:4,side:'雙側',quality:'壓迫/緊箍',worse_with_activity:false,meds:[],red_flags:[],triggers:[]}],profile:{bg:{},contra:{},customMeds:[],wxOn:false}}))})()""")
    await pg.reload()
    await pg.wait_for_timeout(500)
    yd = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    await pg.click(f'#week button[data-day="{yd}"]')
    await pg.wait_for_timeout(300)
    check("整個頭、壓迫/緊箍" in await pg.inner_text("#dayList"), "舊紀錄的「雙側」顯示為「整個頭」")
    obs = await pg.text_content("#observe")
    check("緊縮型頭痛特徵　100%" in obs or "緊縮型頭痛特徵 100%" in obs, f"舊紀錄仍能比對頭痛類型")
    await pg.locator("#dayList .swb").first.click()
    await pg.wait_for_timeout(300)
    check(await pg.is_checked('input[name=side][value="整個頭"]'), "修改舊紀錄時「整個頭」已勾選")
    await pg.click('[data-go="back"]')
    # 新紀錄：複選
    await pg.click("#plusBtn")
    await pg.wait_for_timeout(300)
    await pg.locator('.scale label:has(input[value="6"])').click()
    for v in ("左側", "眼窩周圍"):
        await pg.locator(f'label.chip:has(input[name=side][value="{v}"])').click()
    for v in ("搏動/抽痛", "刺痛"):
        await pg.locator(f'label.chip:has(input[name=quality][value="{v}"])').click()
    await pg.click("button[type=submit]")
    await pg.wait_for_timeout(400)
    await pg.goto(URL + "#history")
    await pg.wait_for_timeout(300)
    await pg.click("#cal button.today")
    await pg.wait_for_timeout(300)
    check("左側、眼窩周圍、搏動/抽痛、刺痛" in await pg.inner_text("#dayList"), "位置與感覺可以複選並完整顯示")
    await browser.close()


async def tour(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[使用導覽]")
    ctx = await browser.new_context(viewport={"width": 390, "height": 760}, reduced_motion="reduce")
    pg = await ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    await pg.goto(URL)
    await pg.wait_for_timeout(500)
    check(not await pg.is_visible("#tour"), "導覽不會自動開始")
    box = await pg.locator("#tourGo").bounding_box()
    check(box is not None and box["y"] + box["height"] < 760, "導覽入口在第一屏（今天頁那句話的下方）")
    async def step(name):
        try:
            await pg.wait_for_function(f"document.getElementById('tourH')?.textContent==='{name}'&&!document.querySelector('#tour .ttip').classList.contains('out')", timeout=3000)
            return True
        except Exception:
            return False
    await pg.click("#tourGo")
    check(await step("今天的狀態") and not await pg.is_visible("#tourPrev"), "按「帶我看看」開始第 1 步，沒有上一步")
    await pg.click("#tourNext")
    check(await step("記一筆"), "下一步到第 2 步（過渡後）")
    await pg.click("#tourPrev")
    check(await step("今天的狀態"), "上一步回到第 1 步")
    await pg.click("#tourNext")
    await pg.click("#tourNext")
    await pg.click("#tourNext")
    check(await step("摘要") and not await pg.is_visible("#tourAct"), "第 4 步是摘要，還沒有行動按鈕")
    await pg.click("#tourNext")
    check(await step("準備好了") and await pg.inner_text("#tourNext") == "好，知道了", "第 5 步「準備好了」回到記一筆")
    check(await pg.locator("#tour .tdots i.on").count() == 5, "進度用 5 顆圓點表示")
    check(await pg.inner_text("#tourAct") == "先看看範例", "還沒有紀錄時，行動按鈕是「先看看範例」")
    await pg.click("#tourAct")
    await pg.wait_for_timeout(450)
    check(not await pg.is_visible("#tour") and not await pg.is_visible("#tourGo") and await pg.is_visible("#clearSample"), "按「先看看範例」會關閉導覽並放入範例")
    await pg.reload()
    await pg.wait_for_timeout(400)
    check(not await pg.is_visible("#tourGo"), "重新整理後不再出現入口")
    await pg.goto(URL + "#learn")
    await pg.wait_for_timeout(300)
    await pg.click("#tourAgain")
    await pg.wait_for_timeout(400)
    check(await pg.is_visible("#tour") and "#today" in pg.url, "了解頁可以再看一次導覽")
    for _ in range(4):
        await pg.click("#tourNext")
    check(await step("準備好了") and await pg.inner_text("#tourAct") == "記一筆", "已經有紀錄時，行動按鈕是「記一筆」")
    await pg.keyboard.press("Escape")
    await pg.wait_for_timeout(450)
    check(not await pg.is_visible("#tour"), "按 Esc 可以關閉導覽")
    check(not errors, f"沒有 JS 錯誤 {errors}")
    await browser.close()


async def breath(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[呼吸互動：羽毛落地與軌跡沖淡]")
    ctx = await browser.new_context(viewport={"width": 390, "height": 760})
    pg = await ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    await pg.goto(URL)
    await pg.wait_for_timeout(500)
    await pg.click("#orb", force=True)
    await pg.wait_for_timeout(1200)
    check(await pg.evaluate("document.querySelectorAll('#olDots g').length>0 && document.getElementById('olP').style.opacity==='0'"), "軌跡用點點跟著羽毛出現")
    await pg.wait_for_timeout(4600)
    st = await pg.evaluate("""[document.getElementById('feather').getAttribute('opacity'),
      document.getElementById('featherR').getAttribute('transform'),
      document.getElementById('featherLayer').style.filter,
      document.getElementById('featherLayer').classList.contains('on'),
      document.querySelectorAll('#olDots g').length,
      document.querySelectorAll('#olDots g.w').length]""")
    check(st[0] == "1" and st[1] == "rotate(-16)" and st[2] == "" and st[3], f"羽毛落地後清晰地插在 ＋ 上（{st[:4]}）")
    check(st[4] > 20 and st[4] == st[5], f"軌跡的每一點都進入沖淡（{st[4]}／{st[5]}）")
    check(await pg.evaluate("getComputedStyle(document.querySelector('.plusc .plus'),'::after').content")in("none","normal",""), "呼吸時 ＋ 沒有會擴張的外圈描邊（羽毛已經指向 ＋）")
    await pg.click("#orb", force=True)
    await pg.wait_for_timeout(800)
    check(not await pg.evaluate("document.getElementById('featherLayer').classList.contains('on')") and await pg.evaluate("document.querySelectorAll('#olDots g').length") == 0, "停止後羽毛淡出、點點清空")
    check(not errors, f"沒有 JS 錯誤 {errors}")
    await browser.close()


async def swipe(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[紀錄卡片：點一下修改、向左滑露出修改／刪除]")
    pg = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
    await pg.goto(URL); await pg.wait_for_timeout(600)
    await pg.click("#loadSample"); await pg.wait_for_timeout(400)
    await pg.goto(URL + "#history"); await pg.wait_for_timeout(500)
    await pg.locator("#cal button.i1, #cal button.i2, #cal button.i3, #cal button.i4").first.click(); await pg.wait_for_timeout(400)
    lay = await pg.evaluate("""()=>{const e=document.querySelector('#dayList .ent.sw');if(!e)return null;const c=e.getBoundingClientRect();
      return [e.querySelector('.swb').getBoundingClientRect().width>c.width-2, e.querySelector('.ebd').getBoundingClientRect().width>c.width*0.8]}""")
    check(lay is not None and all(lay), f"紀錄卡片平常不顯示修改／刪除，細節用整張寬度 {lay}")
    await pg.wait_for_timeout(2600)
    if lay:
        bb = await pg.locator("#dayList .swb").first.bounding_box()
        await pg.mouse.move(bb["x"] + bb["width"] - 30, bb["y"] + 30); await pg.mouse.down()
        for k in range(1, 9):
            await pg.mouse.move(bb["x"] + bb["width"] - 30 - k * 18, bb["y"] + 32)
        await pg.mouse.up(); await pg.wait_for_timeout(450)
        op = await pg.evaluate("[document.querySelector('#dayList .ent.sw').classList.contains('open'), location.hash]")
        check(op[0] and op[1] == "#history", f"向左滑露出修改／刪除，不會誤開修改頁 {op}")
        await pg.mouse.click(10, 10); await pg.wait_for_timeout(450)
        check(not await pg.evaluate("document.querySelector('#dayList .ent.sw').classList.contains('open')"), "點別處收回")
        check(await pg.evaluate("JSON.parse(localStorage.getItem('hd-diary-v1')).profile.swipeHinted===true"), "第一次看到紀錄時示範滑動，並記住")
        await pg.locator("#dayList .swb").first.click(); await pg.wait_for_timeout(400)
        check(await pg.evaluate("location.hash") == "#log", "點一下卡片直接打開修改")
    await browser.close()


async def bphow(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[量血壓衛教]")
    pg = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
    await pg.goto(URL + "#log"); await pg.wait_for_timeout(600)
    d = pg.locator("details.bpd")
    check(await d.count() == 1 and not await d.evaluate("e=>e.open"), "記一筆的血壓欄下有「怎麼量比較準」，預設收起")
    await d.locator("> summary").click(); await pg.wait_for_timeout(300)
    check(await d.locator(".bpsteps li").count() == 6, "量血壓步驟六條")
    imgs = d.locator(".bpcard img")
    check(await imgs.count() == 3, "三張姿勢示意圖")
    await d.locator(".bprow").evaluate("e=>e.scrollLeft=9999"); await pg.wait_for_timeout(800)
    ok = await imgs.evaluate_all("a=>a.every(i=>i.complete&&i.naturalWidth>0&&i.alt)")
    check(ok, "示意圖都載得到並有替代文字")
    w = await pg.evaluate("[document.querySelector('details.bpd .bprow').scrollWidth,document.querySelector('details.bpd .bprow').clientWidth]")
    await pg.goto(URL + "#learn"); await pg.wait_for_timeout(600)
    check(await pg.locator("#bpLearn .bpcard").count() == 3 and "722" in (await pg.locator("#bpLearn").text_content()), "了解頁有量血壓一節與 722 原則")
    await browser.close()

async def textscale(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[系統字放大 130%]")
    pg = await (await browser.new_context(viewport={"width": 360, "height": 800})).new_page()
    await pg.goto(URL + "#today"); await pg.wait_for_timeout(400)
    await pg.evaluate("()=>localStorage.setItem('hd-diary-v1',JSON.stringify({entries:[],profile:{tourDone:true,swipeHinted:true}}))")
    await pg.goto(URL + "#history"); await pg.reload(); await pg.wait_for_timeout(800)
    await pg.evaluate("""()=>{const els=[...document.querySelectorAll('body *')];const fs=els.map(e=>parseFloat(getComputedStyle(e).fontSize));els.forEach((e,i)=>e.style.fontSize=(fs[i]*1.3)+'px')}""")
    await pg.wait_for_timeout(300)
    r = await pg.evaluate("""()=>{const c=document.querySelector('.ent.none'),h=c.querySelector('.hand'),b=c.querySelector('.addday'),m=c.querySelector('.meta');
      const lh=parseFloat(getComputedStyle(h).fontSize)*1.9;return{one:h.getBoundingClientRect().height<lh,below:b.getBoundingClientRect().top>=m.getBoundingClientRect().bottom-1,fit:c.scrollWidth<=c.clientWidth+1}}""")
    check(r["one"] and r["below"] and r["fit"], "「這天沒有頭痛」在 360px＋字放大 130% 時一行排完，補記一筆在文字下方")
    await pg.evaluate("""()=>{const t=new Date(),k=d=>{const x=new Date(t);x.setDate(x.getDate()-d);const p=n=>String(n).padStart(2,'0');return x.getFullYear()+'-'+p(x.getMonth()+1)+'-'+p(x.getDate())};
      const e=(id,d,s,di,pu)=>({id,start_time:k(d)+'T09:00',intensity:5,triggers:[],red_flags:[],meds:[],bp_systolic:s,bp_diastolic:di,pulse:pu});
      localStorage.setItem('hd-diary-v1',JSON.stringify({entries:[e('a',1,158,103,88),e('b',3,146,92,80),e('c',5,132,84,77)],profile:{tourDone:true,swipeHinted:true}}))}""")
    await pg.reload(); await pg.wait_for_timeout(800)
    await pg.evaluate("""()=>{const els=[...document.querySelectorAll('body *')];const fs=els.map(e=>parseFloat(getComputedStyle(e).fontSize));els.forEach((e,i)=>e.style.fontSize=(fs[i]*1.3)+'px')}""")
    await pg.wait_for_timeout(300)
    r = await pg.evaluate("""()=>{const h=document.querySelector('.obhrow .obh'),lh=parseFloat(getComputedStyle(h).fontSize)*1.9,bs=[...document.querySelectorAll('.obhrow .seg button')],ts=[...document.querySelectorAll('.bpstat>div')];
      return{h:h.getBoundingClientRect().height<lh,seg:bs.every(b=>b.getBoundingClientRect().height<parseFloat(getComputedStyle(b).fontSize)*2.6),tiles:ts.every(d=>d.scrollWidth<=d.clientWidth+1)}}""")
    check(r["h"] and r["seg"], "字放大 130%：血壓小標題與 30／90 天切換不被擠成兩行")
    check(r["tiles"], "字放大 130%：三格數字不超出格子")
    gap = await pg.evaluate("(()=>{const h=[...document.querySelectorAll('#observe .hm b.hh')].find(b=>b.textContent==='20–22'),c=h&&h.nextElementSibling;return h&&c?c.getBoundingClientRect().left-h.getBoundingClientRect().right:-1})()")
    check(gap >= 2, "字放大 130%：熱力圖的時段標籤不貼住格子")
    check("pretty" in await pg.evaluate("getComputedStyle(document.querySelector('#observe p')).textWrap||getComputedStyle(document.querySelector('#observe p')).textWrapStyle||''"), "內文開啟防孤字換行（text-wrap: pretty）")
    await browser.close()

async def bpdot(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[日曆血壓高標記]")
    pg = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
    await pg.goto(URL + "#today"); await pg.wait_for_timeout(400)
    await pg.evaluate("""()=>{const t=new Date(),k=d=>{const x=new Date(t.getFullYear(),t.getMonth(),1+d),p=n=>String(n).padStart(2,'0');return x.getFullYear()+'-'+p(x.getMonth()+1)+'-'+p(x.getDate())};
      const e=(id,d,o)=>Object.assign({id,start_time:k(d)+'T09:00',intensity:5,triggers:[],red_flags:[],meds:[]},o);
      localStorage.setItem('hd-diary-v1',JSON.stringify({entries:[e('a',0,{bp_systolic:146,bp_diastolic:92,meds:['acetaminophen']}),e('b',0,{}),e('c',1 ,{bp_systolic:118,bp_diastolic:76})],profile:{tourDone:true,swipeHinted:true}}))}""")
    await pg.goto(URL + "#history"); await pg.reload(); await pg.wait_for_timeout(800)
    r = await pg.evaluate("""()=>{const b=[...document.querySelectorAll('#cal button')];const d1=b.find(x=>x.querySelector('b').textContent==='1'),d2=b.find(x=>x.querySelector('b').textContent==='2');
      return{both:d1.querySelectorAll('.dts em').length===2&&d1.querySelector('.dts em:last-child').classList.contains('bp'),aria:d1.getAttribute('aria-label').includes('血壓偏高'),normal:!d2.querySelector('em.bp'),
        key:[...document.querySelectorAll('.wkey')].some(x=>x.textContent.includes('血壓高')),why:document.getElementById('calWhy').textContent.includes('130/80')}}""")
    check(r["both"] and r["aria"], "吃藥與血壓高兩個點並排，血壓點在右，讀屏念「血壓偏高」")
    check(r["normal"], "血壓正常的日子沒有藍點")
    obs = await pg.locator("#observe").text_content()
    check(await pg.locator("#observe .hm .hc").count() == 84 and "累積 8 筆" not in obs, "紀錄不到 8 筆也顯示熱力圖，且不出現「累積 8 筆」的預告")
    check(r["key"] and r["why"], "圖例有「血壓高」，有藍點的月份附「為什麼」")
    await browser.close()

async def bptrend(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[血壓圖與脈搏]")
    pg = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
    await pg.goto(URL + "#today"); await pg.wait_for_timeout(400)
    await pg.evaluate("""()=>{const t=new Date(),k=d=>{const x=new Date(t);x.setDate(x.getDate()-d);const p=n=>String(n).padStart(2,'0');return x.getFullYear()+'-'+p(x.getMonth()+1)+'-'+p(x.getDate())};
      const e=(id,d,h,s,di,pu)=>({id,start_time:k(d)+'T'+h,intensity:5,triggers:[],red_flags:[],meds:[],bp_systolic:s,bp_diastolic:di,pulse:pu});
      localStorage.setItem('hd-diary-v1',JSON.stringify({entries:[e('a',1,'09:10',146,92,88),e('b',1,'15:00',132,84,80),e('c',4,'21:00',151,97,null),e('d',12,'10:00',121,78,74),e('g',50,'10:00',142,90,86)],profile:{tourDone:true,swipeHinted:true}}))}""")
    await pg.goto(URL + "#history"); await pg.reload(); await pg.wait_for_timeout(800)
    obs = await pg.locator("#observe").text_content()
    st = await pg.locator("#observe .bpstat").text_content()
    check("平均" in st and "151/97" in st and "81" in st and "近 30 天量了 4 次，3 次在 130/80 以上。" in obs, "三格數字（平均、最高、脈搏）＋一行小字：次數與偏高次數（30 天）")
    check(await pg.locator("#observe .bpch .bps").count() == 3 and await pg.locator("#observe .bpch .bpr").count() == 1 and await pg.locator("#observe .bpch .bpx").count() == 1, "一天一條（同一天取平均），量兩次的那天有範圍線與 ×2")
    lab = await pg.locator("#observe .bpch").get_attribute("aria-label")
    check("09:10 146/92，脈搏 88" in lab and "15:00 132/84" in lab, "讀屏念出同一天每一次的數字與時間")
    await pg.click("[data-bpdays='90']"); await pg.wait_for_timeout(300)
    obs = await pg.locator("#observe").text_content()
    check("近 90 天量了 5 次" in obs and await pg.locator("#observe .bpch .bpx").count() == 0, "切到 90 天：結論跟著變、不顯示 ×n")
    await pg.reload(); await pg.wait_for_timeout(600)
    check(await pg.locator("[data-bpdays='90'][aria-pressed='true']").count() == 1, "期間選擇會記住")
    await pg.goto(URL + "#log"); await pg.wait_for_timeout(500)
    check(await pg.locator("#bpP").count() == 1, "記一筆有脈搏欄")
    await browser.close()

async def bponly(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[只記血壓（疼痛 0 分）]")
    pg = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
    await pg.goto(URL + "#today"); await pg.wait_for_timeout(400)
    await pg.evaluate("""()=>{const t=new Date(),k=d=>{const x=new Date(t);x.setDate(x.getDate()-d);const p=n=>String(n).padStart(2,'0');return x.getFullYear()+'-'+p(x.getMonth()+1)+'-'+p(x.getDate())};
      const e=(id,d,h,i,s,di)=>({id,start_time:k(d)+'T'+h,intensity:i,triggers:[],red_flags:[],meds:[],bp_systolic:s,bp_diastolic:di});
      localStorage.setItem('hd-diary-v1',JSON.stringify({entries:[e('a',1,'09:00',6,150,96),e('b',2,'09:00',5,146,92),e('c',3,'21:00',0,122,78),e('d',4,'21:00',0,126,80)],profile:{tourDone:true,swipeHinted:true}}))}""")
    await pg.goto(URL + "#history"); await pg.reload(); await pg.wait_for_timeout(800)
    obs = await pg.locator("#observe").text_content()
    n = await pg.evaluate("[...document.querySelectorAll('#observe .hm .hc')].reduce((a,c)=>a+(+c.textContent||0),0)")
    check(n == 2 and "近 90 天 2 筆" in obs, "疼痛 0 分的紀錄不算進熱力圖與筆數")
    st = await pg.locator("#observe .bpstat").text_content()
    check("頭痛時" in st and "148/94" in st and "沒頭痛時" in st and "124/79" in st, "血壓分成頭痛時／沒頭痛時兩個平均")
    check(await pg.locator("#observe .bpch g.nh").count() == 2 and await pg.locator("#observe .bpch g.ha").count() == 2 and await pg.locator("#observe .bpkey .lg").count() == 2, "頭痛時與沒頭痛時的血壓用兩種顏色，圖說有兩個色點")
    await pg.goto(URL + "#report"); await pg.wait_for_timeout(600)
    rep = await pg.locator("#reportOut").text_content()
    check("發作次數2 次" in rep.replace(" ","").replace("2次","2 次") or "2 次" in rep, "摘要的發作次數不算 0 分紀錄")
    check("每一次的紀錄（4）" in rep, "摘要的逐次紀錄仍列出只記血壓的那幾筆")
    check("只記血壓" in rep and "0 分" not in rep, "0 分的紀錄顯示「只記血壓」")
    alt1 = await pg.get_attribute("#cardImg", "alt") or ""
    check("時間規律" not in alt1 or "21" not in alt1, "第 1 張卡的時間規律不算只記血壓的紀錄")
    await pg.wait_for_function("(document.getElementById('card2Img').src||'').startsWith('data:image/png')", timeout=8000)
    alt2 = await pg.get_attribute("#card2Img", "alt") or ""
    check(await pg.is_visible("#card2Img") and "發作時間與血壓" in alt2 and "頭痛時 148/94" in alt2 and await pg.locator("#reportOut .hm, #reportOut .bpch").count() == 0, "第 2 張分享卡：發作時間＋血壓；摘要頁不再重複放熱力圖與血壓圖")
    txt = await pg.evaluate("reportText()") if await pg.evaluate("typeof reportText==='function'") else ""
    if txt: check("每一次的紀錄：" in txt and "只記血壓" in txt, "傳出文字列出全部紀錄，0 分寫「只記血壓」")
    await browser.close()

async def card2parts(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[第 2 張卡只有一種資料]")
    for kind in ("hm", "bp"):
        pg = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
        await pg.goto(URL + "#today"); await pg.wait_for_timeout(300)
        await pg.evaluate("""k=>{const t=new Date(),d0=d=>{const x=new Date(t);x.setDate(x.getDate()-d);const p=n=>String(n).padStart(2,'0');return x.getFullYear()+'-'+p(x.getMonth()+1)+'-'+p(x.getDate())};
          const e=(id,d,i,s,di)=>({id,start_time:d0(d)+'T09:00',intensity:i,triggers:[],red_flags:[],meds:[],bp_systolic:s,bp_diastolic:di});
          const es=k==='hm'?[e('a',1,5,null,null),e('b',2,4,null,null)]:[e('a',1,0,128,82),e('b',2,0,132,84),e('c',3,0,124,80)];
          localStorage.setItem('hd-diary-v1',JSON.stringify({entries:es,profile:{tourDone:true,swipeHinted:true}}))}""", kind)
        await pg.goto(URL + "#report"); await pg.reload()
        await pg.wait_for_function("(document.getElementById('card2Img').src||'').startsWith('data:image/png')", timeout=8000)
        alt = await pg.get_attribute("#card2Img", "alt") or ""
        name = await pg.evaluate("1")
        if kind == "hm":
            check("發作時間分享卡" in alt and "血壓" not in alt, "只有頭痛紀錄：第 2 張只有發作時間")
        else:
            check("血壓分享卡" in alt and "發作時間" not in alt, "只有血壓：第 2 張只有血壓")
        await pg.close()
    await browser.close()

async def timepat(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[發作時段與星期]")
    pg = await (await browser.new_context(viewport={"width": 390, "height": 844})).new_page()
    await pg.goto(URL + "#log"); await pg.wait_for_timeout(600)
    check("從什麼時候開始痛" in await pg.inner_text("#form"), "第一次記錄時，時間旁提示可以改成開始痛的時間")
    import datetime as _dt
    es = []
    for k in range(10):
        d = _dt.date.today() - _dt.timedelta(days=k * 3)
        while d.weekday() < 5:
            d -= _dt.timedelta(days=1)
        es.append({"id": f"t{k}", "start_time": f"{d.isoformat()}T{7 + k % 3:02d}:10", "intensity": 5, "triggers": [], "red_flags": [], "meds": [], "saved_at": "x"})
    await pg.evaluate("x=>localStorage.setItem('hd-diary-v1',JSON.stringify({entries:x,profile:{tourDone:true,swipeHinted:true}}))", es)
    await pg.goto(URL + "#history"); await pg.reload(); await pg.wait_for_timeout(700)
    obs = await pg.evaluate("document.getElementById('observe').textContent")
    check("什麼時候發作" in obs and "7–10 點之間發作" in obs and "10 成" not in obs and "週六、日的頭痛比平日多" in obs, "有明顯規律時，觀察裡說出常發作的時段與週末")
    check(await pg.locator("#observe .hm .hc").count() == 84, "熱力圖：12 個時段（每 2 小時）× 7 天")
    check("數字是發作次數" in obs, "熱力圖下方說明數字是發作次數")
    check(await pg.evaluate("[...document.querySelectorAll('#observe .hm > b')].slice(1,9).map(b=>b.textContent).join('')") == "一二三四五六日合計", "星期從一排到日，最右是合計")
    check(await pg.evaluate("!document.querySelector('#v-history details.more') && getComputedStyle(document.getElementById('observe')).display!=='none' && document.getElementById('observe').classList.contains('obcard')"), "這段時間的觀察是一般段落（標題＋卡片），不再收合")
    check(await pg.locator("#observe h4.obh").count() >= 2, "觀察分段有小標題")
    await pg.goto(URL + "#log"); await pg.wait_for_timeout(400)
    check("從什麼時候開始痛" not in await pg.inner_text("#form"), "已經有紀錄後不再提示改時間")
    await pg.goto(URL + "#report"); await pg.wait_for_timeout(600)
    await pg.evaluate("[...document.querySelectorAll('#v-report label')].find(b=>/90/.test(b.textContent))?.click()"); await pg.wait_for_timeout(600)
    rep_t = await pg.inner_text("#reportOut")
    await pg.wait_for_function("(document.getElementById('card2Img').src||'').startsWith('data:image/png')", timeout=8000)
    check("7–10 點之間發作" in (await pg.get_attribute("#card2Img", "alt") or ""), "第 2 張分享卡寫出時段結論")
    await browser.close()


async def crossyear(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[跨年：不是今年的日期才寫年份]")
    ctx = await browser.new_context(viewport={"width": 390, "height": 844})
    pg = await ctx.new_page()
    import datetime as _dt
    await pg.clock.install(time=_dt.datetime(2027, 1, 10, 10, 0))
    await pg.goto(URL); await pg.wait_for_timeout(800)
    await pg.click("#loadSample"); await pg.wait_for_timeout(500)
    await pg.goto(URL + "#report"); await pg.wait_for_timeout(600)
    await pg.evaluate("[...document.querySelectorAll('#v-report button')].find(b=>/90/.test(b.textContent))?.click()")
    await pg.wait_for_timeout(600)
    txt = await pg.evaluate("document.getElementById('reportOut').innerText")
    check("2026/" in txt and "2027/" not in txt, "近 90 天跨年時，去年的日期寫年份、今年的不寫")
    await browser.close()


async def theme(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[外觀切換]")
    ctx = await browser.new_context(viewport={"width": 390, "height": 760}, color_scheme="light")
    pg = await ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    await pg.goto(URL + "#learn")
    await pg.wait_for_timeout(500)
    check(await pg.is_checked('input[name=theme][value="light"]') and await pg.evaluate("document.documentElement.dataset.theme") == "light", "預設是「淺色」")
    bg = "getComputedStyle(document.body).backgroundColor"
    light = await pg.evaluate(bg)
    await pg.locator('label.chip:has(input[name=theme][value="dark"])').click()
    await pg.wait_for_timeout(200)
    check(await pg.evaluate("document.documentElement.dataset.theme") == "dark" and await pg.evaluate(bg) != light, "選「深色」後整頁變深色")
    await pg.reload()
    await pg.wait_for_timeout(400)
    check(await pg.evaluate("document.documentElement.dataset.theme") == "dark" and await pg.is_checked('input[name=theme][value="dark"]'), "重新打開仍是深色")
    check(await pg.evaluate("document.querySelector('meta[name=theme-color]').content") == "#1d1917", "狀態列顏色跟著變深")
    vis = "[...document.querySelectorAll('#v-learn img.art')].filter(i=>getComputedStyle(i).display!=='none').map(i=>i.getAttribute('src'))"
    check(await pg.evaluate(vis) == ["img/learn-reading-dark.webp"], "手動選深色時，插圖換成深色版")
    await pg.locator('label.chip:has(input[name=theme][value="system"])').click()
    await pg.wait_for_timeout(900)
    check(await pg.evaluate("document.documentElement.dataset.theme") is None and await pg.evaluate(bg) == light and await pg.evaluate("localStorage.getItem('hd-theme')") == "system", "改成「跟隨系統」（系統淺色）時是淺色，並記住選擇")
    check(await pg.evaluate(vis) == ["img/learn-reading-light.webp"], "跟隨系統（淺色）時顯示淺色版插圖")
    og = await pg.evaluate("document.querySelector('meta[property=\"og:image\"]')?.content||''")
    check(og.endswith("/img/og-image.jpg") and og.startswith("https://"), "有分享連結預覽圖（完整網址）")
    check(not errors, f"沒有 JS 錯誤 {errors}")
    await browser.close()


async def firstscreen(p):
    launch = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
    browser = await p.chromium.launch(**launch)
    print("[矮螢幕第一屏與大螢幕插圖]")
    for h in (667, 740):
        ctx = await browser.new_context(viewport={"width": 375, "height": h})
        pg = await ctx.new_page()
        await pg.goto(URL)
        await pg.wait_for_timeout(500)
        gap = await pg.evaluate("Math.round(document.querySelector('.tabbar').getBoundingClientRect().top-document.getElementById('painBtn').getBoundingClientRect().bottom)")
        check(gap >= 0, f"{h} 高的手機，第一屏完整看得到「正在頭痛嗎？」（距底部列 {gap}px）")
        await ctx.close()
    ctx = await browser.new_context(viewport={"width": 1280, "height": 800})
    pg = await ctx.new_page()
    await pg.goto(URL + "#learn")
    await pg.wait_for_timeout(500)
    w = await pg.evaluate("Math.round([...document.querySelectorAll('#v-learn img.art')].find(i=>i.offsetParent).getBoundingClientRect().width)")
    check(w == 364, f"大螢幕上的大插圖適度放大（{w}px）")
    await ctx.close()
    ctx = await browser.new_context(viewport={"width": 390, "height": 844})
    pg = await ctx.new_page()
    await pg.goto(URL + "#learn")
    await pg.wait_for_timeout(500)
    w = await pg.evaluate("Math.round([...document.querySelectorAll('#v-learn img.art')].find(i=>i.offsetParent).getBoundingClientRect().width)")
    check(w == 280, f"手機上的大插圖維持原尺寸（{w}px）")
    await browser.close()


async def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT), "-d", str(ROOT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    try:
        async with async_playwright() as p:
            for width, scheme in ((390, "light"), (390, "dark"), (1280, "light")):
                await run(p, width, scheme)
            await line_banner(p)
            await house(p)
            await weather(p)
            await offline(p)
            await multiselect(p)
            await tour(p)
            await breath(p)
            await crossyear(p)
            await swipe(p)
            await timepat(p)
            await bphow(p)
            await textscale(p)
            await bpdot(p)
            await bptrend(p)
            await bponly(p)
            await card2parts(p)
            await theme(p)
            await firstscreen(p)
    finally:
        srv.terminate()
    print("\n" + ("全部通過" if not failures else f"{len(failures)} 項失敗"))
    sys.exit(1 if failures else 0)


asyncio.run(main())
