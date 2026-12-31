import os
import re
import io
import json
import base64
import asyncio
import tempfile
import subprocess
import urllib.request

import edge_tts
import imageio_ffmpeg

from PIL import Image, ImageOps
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


class TopicRequest(BaseModel):
    topic: str


class VoiceRequest(BaseModel):
    text: str
    lang: str = "hi"
    slow: bool = False
    voice: str = "heavy"


class ReelRequest(BaseModel):
    script: str = ""
    images: list[str]
    scene_texts: list[str] | None = None
    lang: str = "hi"
    slow: bool = False
    voice: str = "heavy"
    effects: list[str] = Field(default_factory=list)
    music: str | None = None
    music_volume: float = 0.15


# ==============================
# HOME
# ==============================

@app.get("/")
def home():
    return {
        "status": True,
        "version": "FRESH-9-FIXED",
        "message": "AI Reels Maker backend running"
    }


# ==============================
# AI SCRIPT GENERATOR
# ==============================

def generate_script(topic):

    key = os.getenv("OPENROUTER_API_KEY")

    if not key:
        raise Exception(
            "Render में OPENROUTER_API_KEY नहीं मिला।"
        )

    payload = {
        "model": "openrouter/free",
        "messages": [{
            "role": "user",
            "content": (
                "30 से 40 सेकंड की आकर्षक Hindi "
                "Instagram Reel script लिखो। "
                "शुरुआत दमदार Hook से करो। "
                "सिर्फ बोलने वाली स्क्रिप्ट दो। "
                "Topic: " + topic
            )
        }]
    }

    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(
        req,
        timeout=60
    ) as response:

        result = json.loads(response.read())

    return result["choices"][0]["message"]["content"]


@app.post("/generate-script")
def create_script(data: TopicRequest):

    try:

        if not data.topic.strip():
            raise Exception("पहले टॉपिक लिखें।")

        script = generate_script(data.topic)

        return {
            "status": True,
            "script": script,
            "message": script
        }

    except Exception as e:

        print("SCRIPT ERROR:", str(e), flush=True)

        return {
            "status": False,
            "message": str(e)
        }


# ==============================
# SCRIPT SPLIT
# ==============================

def split_script(script, n):

    words = script.strip().split()

    if len(words) < n:
        raise Exception(
            "स्क्रिप्ट के मुकाबले फोटो ज्यादा हैं।"
        )

    return [
        " ".join(
            words[
                i * len(words) // n:
                (i + 1) * len(words) // n
            ]
        )
        for i in range(n)
    ]


# ==============================
# MALE AI VOICE
# ==============================

async def make_voice(
    text,
    path,
    lang,
    slow,
    voice_type
):

    voices = {
        "hi": "hi-IN-MadhurNeural",
        "en": "en-IN-PrabhatNeural"
    }

    pitches = {
        "deep": "-12Hz",
        "heavy": "-6Hz",
        "normal": "+0Hz",
        "thin": "+8Hz"
    }

    if lang not in voices:
        raise Exception("भाषा सही नहीं है।")

    pitch = pitches.get(
        voice_type,
        "-6Hz"
    )

    last_error = None

    # Voice बनाने की तीन कोशिशें
    for attempt in range(3):

        try:

            if os.path.exists(path):
                os.remove(path)

            communicate = edge_tts.Communicate(
                text,
                voices[lang],
                rate="-20%" if slow else "+0%",
                pitch=pitch
            )

            await communicate.save(path)

            if os.path.exists(path) and os.path.getsize(path) > 0:
                return

            raise Exception("Voice खाली मिली।")

        except Exception as e:

            last_error = e

            if attempt < 2:
                await asyncio.sleep(2)

    raise Exception(
        "AI Voice सर्विस ने जवाब नहीं दिया। "
        "कुछ देर बाद दोबारा कोशिश करें। "
        + str(last_error)
    )


def voice(text, path, lang, slow, voice_type):

    asyncio.run(
        make_voice(
            text,
            path,
            lang,
            slow,
            voice_type
        )
    )


# ==============================
# VOICE PREVIEW
# ==============================

@app.post("/preview-voice")
def preview(data: VoiceRequest):

    try:

        if not data.text.strip():
            raise Exception(
                "पहले Scene की स्क्रिप्ट लिखें।"
            )

        with tempfile.TemporaryDirectory() as temp:

            path = os.path.join(
                temp,
                "voice.mp3"
            )

            voice(
                data.text,
                path,
                data.lang,
                data.slow,
                data.voice
            )

            with open(path, "rb") as f:
                audio = base64.b64encode(
                    f.read()
                ).decode()

        return {
            "status": True,
            "audio": "data:audio/mpeg;base64," + audio
        }

    except Exception as e:

        print("VOICE ERROR:", str(e), flush=True)

        return {
            "status": False,
            "message": str(e)
        }


# ==============================
# IMAGE PREPARATION
# ==============================

def prepare_image(data, path):

    if "," in data:
        data = data.split(",", 1)[1]

    with Image.open(
        io.BytesIO(base64.b64decode(data))
    ) as im:

        im = ImageOps.exif_transpose(im).convert("RGB")

        im.thumbnail((480, 854))

        bg = Image.new(
            "RGB",
            (480, 854),
            "black"
        )

        bg.paste(
            im,
            (
                (480 - im.width) // 2,
                (854 - im.height) // 2
            )
        )

        bg.save(
            path,
            "JPEG",
            quality=80
        )


# ==============================
# FFMPEG HELPER
# ==============================

def run(cmd):

    p = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=240
    )

    if p.returncode != 0:

        raise Exception(
            p.stderr.decode(
                errors="replace"
            )[-3000:]
        )


def duration(path):

    p = subprocess.run(
        [FFMPEG, "-i", path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=30
    )

    match = re.search(
        r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)",
        p.stderr
    )

    if not match:
        raise Exception("Audio duration नहीं मिली।")

    h, m, s = map(float, match.groups())

    return h * 3600 + m * 60 + s


# ==============================
# PHOTO ANIMATION
# ==============================

def create_scene(
    image_path,
    audio_path,
    output_path,
    effect
):

    seconds = duration(audio_path)

    frames = max(1, round(seconds * 25))

    if effect == "zoom":

        video_filter = (
            "zoompan="
            "z='min(zoom+0.0015,1.5)':"
            "x='iw/2-iw/zoom/2':"
            "y='ih/2-ih/zoom/2':"
            f"d={frames}:s=480x854:fps=25"
        )

    elif effect == "zoomout":

        video_filter = (
            "zoompan="
            "z='if(eq(on,1),1.5,max(1,zoom-0.0015))':"
            "x='iw/2-iw/zoom/2':"
            "y='ih/2-ih/zoom/2':"
            f"d={frames}:s=480x854:fps=25"
        )

    elif effect == "fade":

        video_filter = (
            "scale=480:854,"
            "fade=t=in:st=0:d=0.8"
        )

    else:

        video_filter = "scale=480:854"

    run([
        FFMPEG,
        "-y",

        "-loop", "1",
        "-i", image_path,

        "-i", audio_path,

        "-vf", video_filter,

        "-t", str(seconds),

        "-r", "25",

        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-pix_fmt", "yuv420p",

        "-c:a", "aac",
        "-b:a", "128k",

        output_path
    ])


# ==============================
# BACKGROUND MUSIC MIXER
# ==============================

def add_background_music(
    video_path,
    music_path,
    output_path,
    volume
):

    seconds = duration(video_path)

    volume = max(
        0.0,
        min(1.0, float(volume))
    )

    fade_start = max(0, seconds - 1)

    audio_filter = (
        "[0:a]"
        "aformat=sample_rates=44100:"
        "channel_layouts=stereo,"
        "apad[voice];"

        "[1:a]"
        "aformat=sample_rates=44100:"
        "channel_layouts=stereo,"
        f"volume={volume},"
        f"atrim=duration={seconds},"
        f"afade=t=out:st={fade_start}:d=1,"
        "apad[music];"

        "[voice][music]"
        "amix=inputs=2:duration=first:"
        "dropout_transition=0:normalize=0,"
        "alimiter=limit=0.95[mixed]"
    )

    run([
        FFMPEG,
        "-y",

        "-i", video_path,

        "-stream_loop", "-1",
        "-i", music_path,

        "-filter_complex", audio_filter,

        "-map", "0:v:0",
        "-map", "[mixed]",

        "-c:v", "copy",

        "-c:a", "aac",
        "-b:a", "192k",

        "-t", str(seconds),

        "-movflags", "+faststart",

        output_path
    ])

    if not os.path.exists(output_path):
        raise Exception("Music mix नहीं हुआ।")

    if os.path.getsize(output_path) == 0:
        raise Exception("Final video खाली है।")


# ==============================
# CREATE REEL
# ==============================

@app.post("/create-reel")
def create_reel(data: ReelRequest):

    try:

        if not data.images:
            raise Exception("पहले फोटो चुनें।")

        if len(data.images) > 20:
            raise Exception(
                "अधिकतम 20 फोटो चुनें।"
            )

        if data.scene_texts:

            if len(data.scene_texts) != len(data.images):
                raise Exception(
                    "फोटो और Scene Script की संख्या अलग है।"
                )

            texts = data.scene_texts

        else:

            texts = split_script(
                data.script,
                len(data.images)
            )

        if any(not t.strip() for t in texts):
            raise Exception(
                "हर Scene की स्क्रिप्ट लिखें।"
            )

        with tempfile.TemporaryDirectory() as temp:

            scene_paths = []

            for i, image in enumerate(data.images):

                image_path = os.path.join(
                    temp,
                    f"image_{i}.jpg"
                )

                audio_path = os.path.join(
                    temp,
                    f"voice_{i}.mp3"
                )

                scene_path = os.path.join(
                    temp,
                    f"scene_{i}.mp4"
                )

                prepare_image(
                    image,
                    image_path
                )

                voice(
                    texts[i],
                    audio_path,
                    data.lang,
                    data.slow,
                    data.voice
                )

                effect = (
                    data.effects[i]
                    if i < len(data.effects)
                    else "none"
                )

                create_scene(
                    image_path,
                    audio_path,
                    scene_path,
                    effect
                )

                scene_paths.append(scene_path)

            # सभी Scenes जोड़ना

            list_path = os
