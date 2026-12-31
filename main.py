import os
import re
import json
import base64
import tempfile
import subprocess
import urllib.request
import io
import asyncio
import edge_tts
import imageio_ffmpeg

from PIL import Image, ImageOps
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)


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
    effects: list[str] = []
    music: str | None = None
    music_volume: float = 0.15


# ==============================
# SCRIPT GENERATOR
# ==============================

def generate_script(topic):

    key = os.getenv("OPENROUTER_API_KEY")

    if not key:
        raise Exception("OpenRouter API key missing")

    payload = {
        "model": "openrouter/free",
        "messages": [{
            "role": "user",
            "content": (
                "30 से 40 सेकंड की आकर्षक Hindi Instagram "
                "Reel script लिखो। शुरुआत दमदार Hook से करो। "
                "सिर्फ बोलने वाली स्क्रिप्ट दो। Topic: " + topic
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

    with urllib.request.urlopen(req, timeout=60) as response:
        result = json.loads(response.read())

    return result["choices"][0]["message"]["content"]


@app.get("/")
def home():

    return {
        "status": True,
        "version": "FRESH-8-MUSIC"
    }


@app.post("/generate-script")
def create_script(data: TopicRequest):

    try:

        if not data.topic.strip():
            raise Exception("पहले टॉपिक लिखिए।")

        script = generate_script(data.topic)

        return {
            "status": True,
            "script": script,
            "message": script
        }

    except Exception as e:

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

    if voice_type not in pitches:
        voice_type = "heavy"

    communicate = edge_tts.Communicate(
        text,
        voices[lang],
        rate="-20%" if slow else "+0%",
        pitch=pitches[voice_type]
    )

    await communicate.save(path)


def voice(
    text,
    path,
    lang,
    slow,
    voice_type
):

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
            "audio": (
                "data:audio/mp3;base64,"
                + audio
            )
        }

    except Exception as e:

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
        io.BytesIO(
            base64.b64decode(data)
        )
    ) as im:

        im = ImageOps.exif_transpose(
            im
        ).convert("RGB")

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
# FFMPEG
# ==============================

def run(cmd):

    p = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=240
    )

    if p.returncode:

        raise Exception(
            p.stderr.decode(
                errors="replace"
            )[-2000:]
        )


def duration(path):

    p = subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-i",
            path
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=30
    )

    m = re.search(
        r"Duration: (\d+):(\d+):(\d+\.\d+)",
        p.stderr
    )

    if not m:
        raise Exception(
            "Audio duration नहीं मिली।"
        )

    h, mi, s = map(
        float,
        m.groups()
    )

    return h * 3600 + mi * 60 + s


# ==============================
# PHOTO ANIMATION
# ==============================

def
