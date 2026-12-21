import os
import re
import time
import uuid
import shutil
import asyncio
import threading
import subprocess
import textwrap
import requests
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
from flask import Flask
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes
import imageio_ffmpeg

TELEGRAM_TOKEN = "9096830983:AAEl9h0G5Gej0WiOLyQuRv-VauW5VtgQX8E"
ADMIN_ID = int(os.environ.get("ADMIN_ID", "8900016557"))

free_used = {}
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

def find_font():
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            return p
    return None

FONT_PATH = find_font()

def split_scenes(text):
    text = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r'(?<=[.!?])\s+', text)
    chunks = []
    for s in sentences:
        words = s.split()
        cur = []
        for w in words:
            cur.append(w)
            if len(" ".join(cur)) > 24:
                chunks.append(" ".join(cur))
                cur = []
        if cur:
            chunks.append(" ".join(cur))
    return chunks[:6]  # максимум 6 сцен, чтобы не убить бесплатный сервер

def gen_image(prompt, seed, path):
    full_prompt = (
        "flat 2D cartoon vector illustration, thick black outlines, big expressive eyes, "
        "simple solid color background, tiktok story animation style, scene: " + prompt
    )
    url = "https://image.pollinations.ai/prompt/" + requests.utils.quote(full_prompt)
    params = {"width": 720, "height": 1280, "nologo": "true", "seed": seed}
    r = requests.get(url, params=params, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    img = Image.open(BytesIO(r.content)).convert("RGB")
    img = img.resize((720, 1280))
    img.save(path)

def add_subtitle(img_path, text):
    img = Image.open(img_path).convert("RGBA")
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_size = 52
    font = ImageFont.truetype(FONT_PATH, font_size) if FONT_PATH else ImageFont.load_default()
    wrapped = "\n".join(textwrap.wrap(text.upper(), width=18))
    draw.multiline_text(
        (360, 1060), wrapped, font=font, fill=(255, 230, 0, 255),
        anchor="mm", align="center", stroke_width=6, stroke_fill=(0, 0, 0, 255)
    )
    out = Image.alpha_composite(img, overlay).convert("RGB")
    out.save(img_path)

def make_video(text, out_path):
    tmp = f"/tmp/{uuid.uuid4().hex}"
    os.makedirs(tmp, exist_ok=True)
    try:
        scenes = split_scenes(text)
        clip_paths = []
        for i, chunk in enumerate(scenes):
            frame = os.path.join(tmp, f"f_{i}.png")
            gen_image(chunk, 100 + i, frame)
            add_subtitle(frame, chunk)
            clip = os.path.join(tmp, f"c_{i}.mp4")
            cmd = [
                FFMPEG, "-y", "-loop", "1", "-i", frame,
                "-t", "4",
                "-vf", "scale=720:1280,format=yuv420p",
                "-r", "20", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30",
                clip
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            clip_paths.append(clip)

        list_file = os.path.join(tmp, "list.txt")
        with open(list_file, "w") as f:
            for c in clip_paths:
                f.write(f"file '{c}'\n")
        subprocess.run(
            [FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", out_path],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text

    if user_id != ADMIN_ID:
        used = free_used.get(user_id, 0)
        if used >= 4:
            await update.message.reply_text("4 бесплатных видео закончились. Оплата скоро.")
            return
        free_used[user_id] = used + 1

    await update.message.reply_text("Делаю 2D-ролик с субтитрами, подожди 1–2 минуты...")
    out_path = f"/tmp/vid_{uuid.uuid4().hex}.mp4"
    try:
        await asyncio.to_thread(make_video, text, out_path)
        with open(out_path, "rb") as v:
            await update.message.reply_video(v, caption="Готово ✅ Добавь свою озвучку в CapCut/TikTok")
    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")
    finally:
        if os.path.exists(out_path):
            os.remove(out_path)

def run_bot():
    print(">>> забуск бота <<<",flush=True)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    tg_app = Application.builder().token(TELEGRAM_TOKEN).build()
    tg_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle))
    print(">>> начинаю POLLING <<<",flush=True)
    tg_app.run_polling()

app = Flask(__name__)
 
@app.route("/")
def home():
    return "Bot is running"

def run_flask():
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",8080)))

threading.Threard(target=run_flask,daemon=True).start()   

if __name__ == "__main__":
    run_bot()
