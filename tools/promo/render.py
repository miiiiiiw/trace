"""宣傳片輸出（說明見 README.md）
python3 tools/promo/render.py keys   只輸出關鍵格 JPEG，先看畫面
python3 tools/promo/render.py full   逐場景輸出 mp4，串接並加上水聲，產出 out/Trace-promo.mp4"""
import asyncio, json, sys, os, subprocess, datetime, urllib.parse
from playwright.async_api import async_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_assets import route_fonts, ensure_fonts

FPS = 30
DUR = 70.0
# 第十一版插入兩段：I1 血壓圖（原 47.3 起 4 秒）、I2 滑到第 2 張卡（原 48.9 起 3 秒）。N：原時間→影片時間；W：影片時間→原時間（插入段停住）
I1, D1, I2, D2 = 47.3, 4.0, 48.9, 3.0
def N(o): return o if o < I1 else (o + D1 if o < I2 else o + D1 + D2)
def W(T):
    if T < I1: return T
    if T < I1 + D1: return I1
    if T < I2 + D1: return T - D1
    if T < I2 + D1 + D2: return I2
    return T - D1 - D2
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PORT = 8766
BASE = f"http://localhost:{PORT}"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)
# scene boundaries (seconds) -> one mp4 per scene
SCENES = [(0, 7), (7, 15.8), (15.8, 22.4), (22.4, 33.0), (33.0, 40.2), (40.2, 51.6), (51.6, 59.0), (59.0, 65.4), (65.4, 70)]
KEYS = [45.5, 48.0, 50.0, 52.0, 53.6, 55.0, 56.5, 59.5, 64.0, 68.0]

SCALE, PX, PY = 1.62, 224, 460


async def fake_meteo(route):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(route.request.url).query)
    if "past_days" in q:
        end = datetime.date.today() + datetime.timedelta(days=1)
        start = datetime.date.today() - datetime.timedelta(days=int(q["past_days"][0]))
    else:
        start = datetime.date.fromisoformat(q["start_date"][0]); end = datetime.date.fromisoformat(q["end_date"][0])
    times, d = [], start
    while d <= end:
        times += [f"{d.isoformat()}T{h:02d}:00" for h in range(24)]; d += datetime.timedelta(days=1)
    n = len(times)
    body = {"hourly": {"time": times, "temperature_2m": [22.4] * n, "relative_humidity_2m": [81] * n,
                       "pressure_msl": [1015 - 0.25 * min(i, n // 2) for i in range(n)], "weather_code": [61] * n}}
    await route.fulfill(status=200, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"}, body=json.dumps(body))


STEP_JS = """dt=>{const f=document.getElementById('app'),d=f.contentDocument;
 for(const a of d.getAnimations()){if(a.__v===undefined)a.__v=0;a.pause();a.__v+=dt;try{a.currentTime=a.__v}catch(e){}}}"""


async def main(mode):
    async with async_playwright() as p:
        b = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}))
        ctx = await b.new_context(viewport={"width": 1080, "height": 1920}, device_scale_factor=1,
                                  geolocation={"latitude": 25.03, "longitude": 121.56}, permissions=["geolocation"],
                                  service_workers="block")
        await ctx.route("**/*open-meteo.com/**", fake_meteo)
        await route_fonts(ctx)
        pg = await ctx.new_page()
        # --- prepare data in the app's origin
        await pg.goto(BASE + "/index.html#today"); await pg.wait_for_timeout(1500)
        await pg.click("#loadSample"); await pg.wait_for_timeout(600)
        await pg.evaluate("""()=>{const k='hd-diary-v1',o=JSON.parse(localStorage.getItem(k));o.profile=Object.assign(o.profile||{},{tourDone:true,a2hsHinted:true,backupAt:new Date().toISOString(),place:{name:'臺北市',lat:25.0,lon:121.6}});
          localStorage.setItem(k,JSON.stringify(o));localStorage.setItem('hd-theme','dark')}""")
        # --- stage with fake clock
        T0 = datetime.datetime.combine(datetime.date.today(), datetime.time(9, 10))   # 早上，影片裡記的那一筆落在 8–10 點那排
        await pg.clock.install(time=T0)
        await pg.goto(BASE + "/tools/promo/stage.html"); await pg.wait_for_timeout(2500)
        await pg.evaluate("initStage()")
        await pg.evaluate("document.fonts.ready.then(()=>1)")
        await pg.evaluate("()=>{const d=document.getElementById('app').contentDocument;return d.fonts.ready.then(()=>1)}")
        await pg.wait_for_timeout(800)
        await pg.clock.pause_at(T0 + datetime.timedelta(seconds=8))
        fr = pg.frame_locator("#app")
        app = pg.frames[1]

        async def rect(sel, scroll=False):
            r = await app.evaluate("""s=>{const e=document.querySelector(s);if(!e)return null;const b=e.getBoundingClientRect();return[b.left+b.width/2,b.top+b.height/2,b.width]}""", sel)
            return r

        async def mark(t, sel):
            r = await rect(sel)
            if r:
                await pg.evaluate("k=>{window.FING.push(k);window.FING.sort((a,b)=>(a.t??a.t0)-(b.t??b.t0))}", {"k": "tap", "t": N(t), "x": PX + r[0] * SCALE, "y": PY + r[1] * SCALE})

        async def scroll_to(sel, frac=0.45):
            return await app.evaluate("""([s,f])=>{const e=document.querySelector(s);const b=e.getBoundingClientRect();return Math.max(0,scrollY+b.top+b.height/2-innerHeight*f)}""", [sel, frac])

        st = {}

        def ease(x):
            import math
            x = max(0, min(1, x)); return .5 - .5 * math.cos(math.pi * x)

        async def xfade(t, d):
            buf = await pg.locator("#screen").screenshot(type="jpeg", quality=92)
            import base64
            await pg.evaluate("""async ([u,t,d])=>{const i=document.getElementById('xf');i.src=u;await i.decode();window.XF={t,d}}""",
                              ["data:image/jpeg;base64," + base64.b64encode(buf).decode(), N(t), d])

        async def cam(sel, a, b, c, d, s, ty, fx=None):
            r = await rect(sel)
            x = PX + r[0] * SCALE if fx is None else fx
            await pg.evaluate("k=>window.CAM.push(k)", {"a": N(a), "b": N(b), "c": N(c), "d": N(d), "s": s, "ty": ty, "f": [x, PY + r[1] * SCALE]})

        async def act(t):
            async def once(name, at, fn):
                if t >= at - 1e-9 and name not in st:
                    st[name] = True; await fn()
            # breathing + feather (no camera)
            await once("m_orb", 7.2, lambda: mark(7.8, "#orb"))
            await once("orb", 7.8, lambda: app.evaluate("document.getElementById('orb').click()"))
            # acupoints, with swipe gestures
            async def to_ease():
                await xfade(15.9, 1.0); await app.evaluate("location.hash='#ease'")
            await once("ease", 15.9, to_ease)
            if "ease" in st and t < 22.3:
                if st.get("ease_y") is None:
                    st["ease_y"] = await scroll_to("#easeAcu", 0.5)
                    await app.evaluate(f"scrollTo(0,{st['ease_y']})")
                    r = await app.evaluate("()=>{const e=document.querySelector('#easeAcu .acurow');const b=e.getBoundingClientRect();return[b.top+b.height/2,e.scrollWidth-e.clientWidth]}")
                    st["acu"] = r
                    y = PY + r[0] * SCALE; mx = r[1]; st["sw"] = min(260, mx / 2)
                    await pg.evaluate("a=>window.FING.push(...a)", [
                        {"k": "swipe", "t0": 17.7, "t1": 18.9, "x0": PX + 330 * SCALE, "x1": PX + (330 - st["sw"]) * SCALE, "y": y},
                        {"k": "swipe", "t0": 19.7, "t1": 20.9, "x0": PX + 330 * SCALE, "x1": PX + (330 - st["sw"]) * SCALE, "y": y}])
                if "sw" in st:
                    k = ease((t - 17.7) / 1.2) + ease((t - 19.7) / 1.2)
                    await app.evaluate(f"document.querySelector('#easeAcu .acurow').scrollLeft={k * st['sw']:.1f}")
            # record (still dark)
            await once("m_plus", 21.4, lambda: mark(22.0, "#plusBtn"))
            async def plus():
                await xfade(22.0, 0.9); await app.evaluate("document.getElementById('plusBtn').click();scrollTo(0,0)")
            await once("plus", 22.0, plus)
            async def scam():
                r = await rect(".scale")
                await pg.evaluate("k=>window.CAM.push(k)", {"a": 23.3, "b": 24.4, "c": 28.0, "d": 29.0, "s": 1.45, "ty": 1060,
                                  "f": [540, PY + (r[1] + 26) * SCALE]})
            await once("scam", 22.95, scam)
            for v, tt in ((2, 24.5), (4, 25.95), (6, 27.4)):
                await once(f"m{v}", 22.96, lambda v=v, tt=tt: mark(tt, f'input[name=intensity][value="{v}"]'))
                await once(f"s{v}", tt, lambda v=v: app.evaluate(f"""()=>{{const i=document.querySelector('input[name=intensity][value="{v}"]');(i.closest('label')||i).click()}}"""))
            async def chip_mark(text, tt):
                r = await app.evaluate("""s=>{const e=[...document.querySelectorAll('label.chip')].find(l=>l.textContent.trim().startsWith(s));e.id='chip_'+s.length;const b=e.getBoundingClientRect();return[b.left+b.width/2,b.top+b.height/2]}""", text)
                await pg.evaluate("k=>{window.FING.push(k);window.FING.sort((a,b)=>(a.t??a.t0)-(b.t??b.t0))}", {"k": "tap", "t": tt, "x": PX + r[0] * SCALE, "y": PY + r[1] * SCALE})
            async def chip_click(text):
                await app.evaluate("""s=>{const e=[...document.querySelectorAll('label.chip')].find(l=>l.textContent.trim().startsWith(s));e.click()}""", text)
            await once("m_side", 22.97, lambda: chip_mark("右側", 29.9))
            await once("c_side", 29.9, lambda: chip_click("右側"))
            await once("m_q", 22.98, lambda: chip_mark("搏動", 31.3))
            await once("c_q", 31.3, lambda: chip_click("搏動"))
            await once("m_save", 22.99, lambda: mark(32.7, "#form button[type=submit]"))
            async def save():
                await xfade(32.7, 0.8); await app.evaluate("document.querySelector('#form button[type=submit]').click()")
            await once("save", 32.7, save)
            await once("tcam", 33.0, lambda: cam("#toast", 33.3, 34.6, 35.2, 36.8, 1.6, 1250))
            # relief: brighten
            async def theme():
                await pg.evaluate("document.getElementById('phone').style.transform='none'")
                await xfade(35.2, 1.6)
                await app.evaluate("localStorage.setItem('hd-theme','light');document.documentElement.dataset.theme='light'")
            await once("theme", 35.2, theme)
            # patterns: 紀錄頁 → 慢慢往下到「什麼時候發作」熱力圖 → 鏡頭推近、停
            async def hist():
                await xfade(40.3, 1.0); await app.evaluate("location.hash='#history';scrollTo(0,0)")
            await once("hist", 40.3, hist)
            if "hist" in st and t < 47.7 and "bp_y" not in st:   # 血壓那段開始後就不再把畫面拉回熱力圖
                if st.get("hm_y") is None and t >= 40.35:
                    st["hm_y"] = await scroll_to("#observe .hm", 0.5)
                k = ease((t - 41.4) / 1.6)
                if st.get("hm_y") is not None:
                    await app.evaluate(f"scrollTo(0,{k * st['hm_y']:.1f})")
            await once("hcam", 43.05, lambda: cam("#observe .hm", 43.2, 44.4, 46.5, 47.25, 1.32, 1130))
            # share card
            async def top():
                await xfade(47.7, 1.0); await app.evaluate("location.hash='#report';scrollTo(0,0)")
            await once("top", 47.7, top)
            await once("m_share", 48.6, lambda: mark(49.2, "#shareImg"))
            async def fly():
                r = await app.evaluate("()=>{const b=document.getElementById('cardImg').getBoundingClientRect();return[b.left+b.width/2,b.top+b.height/2,b.width]}")
                await pg.evaluate("f=>window.CARDFLY=f", {"x": PX + r[0] * SCALE, "y": PY + r[1] * SCALE, "s": r[2] * SCALE / 984})
            await once("fly", 49.2, fly)

        async def ins(T):
            # I1：熱力圖之後往下到血壓圖，鏡頭推近、停
            if I1 <= T < I1 + D1:
                if "bp_y" not in st:
                    st["bp_y0"] = await app.evaluate("scrollY")
                    st["bp_y"] = await scroll_to("#observe .bpch", 0.42)
                k = ease((T - (I1 + .1)) / 1.0)
                await app.evaluate(f"scrollTo(0,{st['bp_y0'] + k * (st['bp_y'] - st['bp_y0']):.1f})")
                if T >= I1 + 1.15 and "bcam" not in st:
                    st["bcam"] = True
                    r = await rect("#observe .bpch")
                    await pg.evaluate("k=>window.CAM.push(k)", {"a": I1 + 1.2, "b": I1 + 2.0, "c": I1 + 3.25, "d": I1 + 3.9, "s": 1.3, "ty": 1060, "f": [PX + r[0] * SCALE, PY + r[1] * SCALE]})
            # I2：摘要頁把卡片往左滑，露出第 2 張，停一下再滑回來
            s2 = I2 + D1
            if s2 <= T < s2 + D2:
                if "row" not in st:
                    r = await rect("#cardBox")
                    st["row_w"] = await app.evaluate("(()=>{const e=document.getElementById('cardBox');return e.scrollWidth-e.clientWidth})()")
                    y = PY + r[1] * SCALE; x0 = PX + (r[0] + 90) * SCALE; x1 = PX + (r[0] - 110) * SCALE
                    await pg.evaluate("k=>{window.FING.push(...k);window.FING.sort((a,b)=>(a.t??a.t0)-(b.t??b.t0))}", [
                        {"k": "swipe", "t0": s2 + .3, "t1": s2 + 1.1, "x0": x0, "x1": x1, "y": y},
                        {"k": "swipe", "t0": s2 + 2.0, "t1": s2 + 2.6, "x0": x1, "x1": x0, "y": y}])
                    st["row"] = True
                k = ease((T - (s2 + .3)) / .8) - ease((T - (s2 + 2.0)) / .6)
                await app.evaluate(f"(()=>{{const e=document.getElementById('cardBox');e.style.scrollSnapType='none';e.scrollLeft={k * st['row_w']:.1f}}})()")
            if T >= s2 + D2 and st.get("row") and "row_end" not in st:
                st["row_end"] = True
                await app.evaluate("(()=>{const e=document.getElementById('cardBox');e.scrollLeft=0;e.style.scrollSnapType=''})()")

        total = int(DUR * FPS)
        dt = 1000 / FPS
        scene_i, proc = 0, None
        keys = sorted(KEYS)

        def open_scene(i):
            a, bnd = SCENES[i]
            tmp = f"{OUT}/scene{i}.tmp.mp4"
            return subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
                                     "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", str(FPS), tmp], stdin=subprocess.PIPE), tmp

        for f in range(total):
            t = f / FPS
            if f > 0:
                await pg.clock.run_for(round(f * 1000 / FPS) - round((f - 1) * 1000 / FPS))
                await pg.evaluate(STEP_JS, dt)
            T = t; t = W(T)
            await act(t)
            await ins(T)
            await pg.evaluate(f"R({t},{T})")
            if mode == "full":
                if proc is None or T >= SCENES[scene_i][1] - 1e-9:
                    if proc is not None:
                        proc[0].stdin.close(); proc[0].wait()
                        assert proc[0].returncode == 0
                        os.replace(proc[1], proc[1].replace(".tmp", "")); scene_i += 1
                    proc = open_scene(scene_i)
                img = await pg.screenshot(type="jpeg", quality=92)
                proc[0].stdin.write(img)
            elif keys and T >= keys[0] - 1e-9:
                await pg.screenshot(path=f"{OUT}/key_{keys[0]:05.2f}.jpg", type="jpeg", quality=88)
                keys.pop(0)
            if f % 90 == 0:
                print(f"t={T:.1f}", flush=True)
        if proc is not None:
            proc[0].stdin.close(); proc[0].wait(); assert proc[0].returncode == 0
            os.replace(proc[1], proc[1].replace(".tmp", ""))
        await b.close()

def finish():
    with open(f"{OUT}/list.txt", "w") as f:
        for i in range(len(SCENES)):
            f.write(f"file 'scene{i}.mp4'\n")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", f"{OUT}/list.txt", "-c", "copy", f"{OUT}/video.tmp.mp4"], check=True)
    wav = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "water.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/video.tmp.mp4", "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", f"{OUT}/final.tmp.mp4"], check=True)
    os.replace(f"{OUT}/final.tmp.mp4", f"{OUT}/Trace-promo.mp4")
    print("->", f"{OUT}/Trace-promo.mp4")


if __name__ == "__main__":
    ensure_fonts()
    mode = sys.argv[1] if len(sys.argv) > 1 else "keys"
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT), "-d", ROOT], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    import time; time.sleep(1)
    try:
        asyncio.run(main(mode))
    finally:
        srv.terminate()
    if mode == "full":
        finish()
