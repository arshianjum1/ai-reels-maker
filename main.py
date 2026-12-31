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
    script: str
    images: list[str]
    scene_texts: list[str] | None = None
    lang: str = "hi"
    slow: bool = False
    voice: str = "heavy"
    effects: list[str] = []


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
    return {"status": True, "version": "FRESH-7-MALE"}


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
        return {"status": False, "message": str(e)}


def split_script(script, n):
    words = script.strip().split()

    if len(words) < n:
        raise Exception("स्क्रिप्ट के मुकाबले फोटो ज्यादा हैं।")

    return [
        " ".join(words[
            i * len(words) // n:
            (i + 1) * len(words) // n
        ])
        for i in range(n)
    ]


async def make_voice(text, path, lang, slow, voice_type):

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


def voice(text, path, lang, slow, voice_type):
    asyncio.run(
        make_voice(text, path, lang, slow, voice_type)
    )


@app.post("/preview-voice")
def preview(data: VoiceRequest):
    try:
        if not data.text.strip():
            raise Exception("पहले Scene की स्क्रिप्ट लिखें।")

        with tempfile.TemporaryDirectory() as temp:

            path = os.path.join(temp, "voice.mp3")

            voice(
                data.text,
                path,
                data.lang,
                data.slow,
                data.voice
            )

            with open(path, "rb") as f:
                audio = base64.b64encode(f.read()).decode()

        return {
            "status": True,
            "audio": "data:audio/mp3;base64," + audio
        }

    except Exception as e:
        return {"status": False, "message": str(e)}


def prepare_image(data, path):

    if "," in data:
        data = data.split(",", 1)[1]

    with Image.open(
        io.BytesIO(base64.b64decode(data))
    ) as im:

        im = ImageOps.exif_transpose(im).convert("RGB")

        im.thumbnail((480, 854))

        bg = Image.new("RGB", (480, 854), "black")

        bg.paste(
            im,
            (
                (480 - im.width) // 2,
                (854 - im.height) // 2
            )
        )

        bg.save(path, "JPEG", quality=80)


def run(cmd):

    p = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=240
    )

    if p.returncode:
        raise Exception(
            p.stderr.decode(errors="replace")[-2000:]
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
        raise Exception("Audio duration नहीं मिली।")

    h, mi, s = map(float, m.groups())

    return h * 3600 + mi * 60 + s


def scene_video(img, audio, out, effect="none"):

    ff = imageio_ffmpeg.get_ffmpeg_exe()

    effects = {
        "none": "setsar=1",
        "zoom": (
            "scale=960:1708,"
            "zoompan=z='min(zoom+0.0015,1.4)':"
            "x='iw/2-iw/zoom/2':"
            "y='ih/2-ih/zoom/2':"
            "d=1:s=480x854:fps=12"
        ),
        "zoomout": (
            "scale=960:1708,"
            "zoompan=z='if(eq(on,0),1.4,max(1.0,zoom-0.0015))':"
            "x='iw/2-iw/zoom/2':"
            "y='ih/2-ih/zoom/2':"
            "d=1:s=480x854:fps=12"
        ),
        "fade": "fade=t=in:st=0:d=1"
    }

    vf = effects.get(effect, effects["none"])

    vf += ",setsar=1,format=yuv420p"

    run([
        ff,
        "-y",
        "-loop", "1",
        "-framerate", "12",
        "-i", img,
        "-i", audio,
        "-t", str(duration(audio)),
        "-vf", vf,
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-crf", "30",
        "-threads", "2",
        "-c:a", "aac",
        "-b:a", "96k",
        "-r", "12",
        "-shortest",
        "-movflags", "+faststart",
        out
    ])


@app.post("/create-reel")
def reel(data: ReelRequest):

    try:

        n = len(data.images)

        if not 1 <= n <= 20:
            raise Exception("1 से 20 फोटो चुनें।")

        if data.scene_texts is not None:

            if (
                len(data.scene_texts) != n
                or any(not x.strip() for x in data.scene_texts)
            ):
                raise Exception("हर Scene की स्क्रिप्ट लिखें।")

            scenes = data.scene_texts

        else:
            scenes = split_script(data.script, n)

        with tempfile.TemporaryDirectory() as temp:

            paths = []

            for i, (text, img) in enumerate(
                zip(scenes, data.images)
            ):

                ip = os.path.join(temp, f"photo_{i}.jpg")
                ap = os.path.join(temp, f"voice_{i}.mp3")
                vp = os.path.join(temp, f"scene_{i}.mp4")

                effect = (
                    data.effects[i]
                    if i < len(data.effects)
                    else "none"
                )

                prepare_image(img, ip)

                voice(
                    text,
                    ap,
                    data.lang,
                    data.slow,
                    data.voice
                )

                scene_video(ip, ap, vp, effect)

                paths.append(vp)

            listing = os.path.join(temp, "scenes.txt")

            with open(listing, "w") as f:
                for p in paths:
                    f.write("file '" + p + "'\n")

            out = os.path.join(temp, "final.mp4")

            run([
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", listing,
                "-c", "copy",
                "-movflags", "+faststart",
                out
            ])

            with open(out, "rb") as f:
                video = base64.b64encode(f.read()).decode()

        return {
            "status": True,
            "message": "आपकी रील तैयार है!",
            "scenes": scenes,
            "video": "data:video/mp4;base64," + video
        }

    except Exception as e:

        print("FRESH-7 error:", repr(e), flush=True)

        return {
            "status": False,
            "message": str(e)
        }
