"""產生宣傳片素材到 assets/（不進版控）：
- card_paper.png：用範例資料從 App 摘要頁取出的分享卡（去掉外框、圓角透明）
- dots.json：分享卡 30 個日期點的位置與顏色，開場「點點聚成卡片」用
- water.wav：73.5 秒的水聲（棕噪音濾波＋緩慢起伏，呼吸與紙飛機段各一次輕微起伏）
需要：playwright、Pillow、numpy、scipy。用法：python3 tools/promo/make_assets.py"""
import asyncio, base64, datetime, io, json, os, subprocess, sys, time, wave
from PIL import Image, ImageDraw
import numpy as np
from scipy.signal import butter, sosfilt
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(HERE, "assets"); os.makedirs(OUT, exist_ok=True)
PORT = 8767


def ensure_fonts():
    """Google 字型連不到時改用本機字型：用 npm 下載 Fontsource 的霞鶩文楷 TC 與 Noto Sans TC，產生 assets/fonts/fonts.css"""
    d = os.path.join(OUT, "fonts")
    if os.path.exists(os.path.join(d, "fonts.css")):
        return
    os.makedirs(d, exist_ok=True)
    subprocess.run(["npm", "i", "--prefix", d, "--no-save", "--silent", "@fontsource/lxgw-wenkai-tc", "@fontsource/noto-sans-tc"], check=True)
    css = []
    for pkg, ws in (("lxgw-wenkai-tc", (400, 700)), ("noto-sans-tc", (400, 500))):
        base = f"node_modules/@fontsource/{pkg}/"
        for w in ws:
            t = open(os.path.join(d, base, f"{w}.css"), encoding="utf-8").read()
            css.append(t.replace("url(./files/", f"url(/tools/promo/assets/fonts/{base}files/"))
    open(os.path.join(d, "fonts.css"), "w", encoding="utf-8").write("\n".join(css))


async def route_fonts(ctx):
    """把 fonts.googleapis.com 的請求改成本機 fonts.css（環境連不到 Google 字型時，畫面才會是正確字型）"""
    css = open(os.path.join(OUT, "fonts", "fonts.css"), encoding="utf-8").read()
    async def h(route):
        await route.fulfill(status=200, content_type="text/css", headers={"Access-Control-Allow-Origin": "*"}, body=css)
    await ctx.route("**/fonts.googleapis.com/**", h)
    await ctx.route("**/fonts.gstatic.com/**", lambda r: r.abort())


async def grab_card():
    async with async_playwright() as p:
        b = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}))
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2); await route_fonts(ctx); pg = await ctx.new_page()
        await pg.goto(f"http://localhost:{PORT}/index.html#today"); await pg.wait_for_timeout(1200)
        await pg.click("#loadSample"); await pg.goto(f"http://localhost:{PORT}/index.html#report"); await pg.wait_for_timeout(2000)
        src = await pg.get_attribute("#cardImg", "src")
        await b.close()
        return Image.open(io.BytesIO(base64.b64decode(src.split(",")[1]))).convert("RGBA")


def card_assets(im):
    # 卡片 1080×1364，外框 48px；日期點在 10 欄 × 3 列
    paper = im.crop((48, 48, im.size[0] - 48, im.size[1] - 48))
    m = Image.new("L", paper.size, 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, paper.size[0] - 1, paper.size[1] - 1), radius=52, fill=255)
    paper.putalpha(m); paper.save(os.path.join(OUT, "card_paper.png"))
    xs = [147, 234, 321, 409, 496, 583, 670, 758, 845, 932]; ys = [329, 445, 561]
    start = datetime.date.today() - datetime.timedelta(days=29); dots = []
    for k in range(30):
        r, c = divmod(k, 10); x, y = xs[c], ys[r]
        col = im.getpixel((x - 18, y))[:3]; med = im.getpixel((x, y + 40))[:3]
        d = start + datetime.timedelta(days=k)
        dots.append({"x": x - 48, "y": y - 48, "c": "#%02x%02x%02x" % col, "med": sum(med) < 450, "dow": (d.weekday() + 1) % 7, "day": d.day})
    json.dump(dots, open(os.path.join(OUT, "dots.json"), "w"))


def water(T=73.5, sr=48000):
    n = int(sr * T); rng = np.random.default_rng(7); t = np.arange(n) / sr; ch = []
    def brown(n):
        b = np.cumsum(rng.standard_normal(n)); b -= np.convolve(b, np.ones(4801) / 4801, "same"); return b / np.abs(b).max()
    for c in range(2):
        x = sosfilt(butter(2, [180, 1500], "bandpass", fs=sr, output="sos"), brown(n))
        hiss = sosfilt(butter(2, [1800, 5000], "bandpass", fs=sr, output="sos"), rng.standard_normal(n)) * 0.04
        sw = 0.65 + 0.35 * np.sin(2 * np.pi * t / 11 + c * 0.6) ** 2
        br = 0.16 * np.where((t > 7.8) & (t < 17.8), np.sin(np.clip((t - 7.8) / 10, 0, 1) * np.pi), 0)
        fl = 0.10 * np.where((t > 61.9) & (t < 65.9), np.sin(np.clip((t - 61.9) / 4, 0, 1) * np.pi), 0)
        env = np.clip(t / 2.5, 0, 1) * np.clip((T - t) / 3.5, 0, 1)
        ch.append((x / np.abs(x).max() * 0.9 + hiss) * (sw + br + fl) * env)
    a = np.stack(ch, 1); a *= 10 ** (-24 / 20) / np.sqrt((a ** 2).mean()); a = np.clip(a, -0.95, 0.95)
    with wave.open(os.path.join(OUT, "water.wav"), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((a * 32767).astype("<i2").tobytes())


if __name__ == "__main__":
    ensure_fonts()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT), "-d", ROOT], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    try:
        card_assets(asyncio.run(grab_card()))
    finally:
        srv.terminate()
    water()
    print("assets ->", OUT)
