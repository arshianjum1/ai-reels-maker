import os
import json
import base64
import asyncio
import subprocess
import tempfile
import urllib.request
import re

import imageio_ffmpeg

from gtts import gTTS

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel


app = FastAPI(title="AI Reels Maker")


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)


class ReelRequest(BaseModel):

    topic: str

    voice: str = "female"

    image: str


@app.get("/")
def home():

    return {
        "message": "AI Reels Maker is running",
        "version": "fresh-1"
    }


@app.get("/health")
def health():

    return {
        "status": "ok",
        "version": "fresh-1"
    }


def generate_script(topic, api_key):

    prompt = f"""
    टॉपिक: {topic}

    इस टॉपिक पर 60 से 90 शब्दों की
    हिंदी Instagram Reel Script लिखो।

    शुरुआत में दमदार Hook हो।

    भाषा आसान और मनोरंजक हो।

    सिर्फ बोलने योग्य टेक्स्ट लिखो।

    कोई शीर्षक, नंबरिंग या
    वीडियो बनाने के निर्देश मत लिखो।
    """

    payload = {

        "model": "openrouter/free",

        "messages": [

            {
                "role": "user",
                "content": prompt
            }

        ]
    }

    request = urllib.request.Request(

        "https://openrouter.ai/api/v1/chat/completions",

        data=json.dumps(payload).encode("utf-8"),

        headers={

            "Authorization": f"Bearer {api_key}",

            "Content-Type": "application/json"
        }
    )

    with urllib.request.urlopen(
        request,
        timeout=60
    ) as response:

        data = json.load(response)

    return data["choices"][0]["message"]["content"]


def generate_voice(script, audio_path):

    tts = gTTS(

        text=script,

        lang="hi",

        slow=False
    )

    tts.save(audio_path)


def get_audio_duration(ffmpeg, audio_path):

    result = subprocess.run(

        [ffmpeg, "-i", audio_path],

        capture_output=True,

        text=True,

        timeout=15
    )

    match = re.search(

        r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)",

        result.stderr
    )

    if not match:

        raise Exception(
            "आवाज की लंबाई पता नहीं चली।"
        )

    hours = int(match.group(1))

    minutes = int(match.group(2))

    seconds = float(match.group(3))

    return hours * 3600 + minutes * 60 + seconds


def generate_video(image_path, audio_path, video_path):

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    duration = get_audio_duration(

        ffmpeg,

        audio_path
    )

    command = [

        ffmpeg,

        "-y",

        "-loop", "1",

        "-i", image_path,

        "-i", audio_path,

        "-t", str(duration),

        "-vf",

        "scale=720:1280:"
        "force_original_aspect_ratio=decrease,"
        "pad=720:1280:(ow-iw)/2:(oh-ih)/2,"
        "setsar=1",

        "-c:v", "libx264",

        "-preset", "ultrafast",

        "-crf", "28",

        "-pix_fmt", "yuv420p",

        "-r", "24",

        "-c:a", "aac",

        "-b:a", "128k",

        "-movflags", "+faststart",

        video_path
    ]

    subprocess.run(

        command,

        check=True,

        capture_output=True,

        timeout=120
    )


@app.post("/create-reel")
async def create_reel(request: ReelRequest):

    print(
        "FRESH-1: Request received",
        flush=True
    )

    try:

        if not request.topic.strip():

            raise ValueError(
                "कृपया टॉपिक लिखें।"
            )

        if not request.image:

            raise ValueError(
                "कृपया फोटो चुनें।"
            )

        api_key = os.getenv("OPENROUTER_API_KEY")

        if not api_key:

            raise ValueError(
                "Render में OPENROUTER_API_KEY नहीं मिली।"
            )

        image_data = request.image.split(",")[-1]

        image_bytes = base64.b64decode(

            image_data,

            validate=True
        )

        if not image_bytes:

            raise ValueError("फोटो खाली है।")

        if len(image_bytes) > 5 * 1024 * 1024:

            raise ValueError(
                "फोटो 5 MB से छोटी होनी चाहिए।"
            )

        script = await asyncio.to_thread(

            generate_script,

            request.topic,

            api_key
        )

        print(
            "FRESH-1: Script generated",
            flush=True
        )

        with tempfile.TemporaryDirectory() as folder:

            image_path = os.path.join(

                folder,

                "photo"
            )

            audio_path = os.path.join(

                folder,

                "voice.mp3"
            )

            video_path = os.path.join(

                folder,

                "reel.mp4"
            )

            with open(image_path, "wb") as file:

                file.write(image_bytes)

            await asyncio.wait_for(

                asyncio.to_thread(

                    generate_voice,

                    script,

                    audio_path
                ),

                timeout=45
            )

            print(

                "FRESH-1: Voice generated",

                flush=True
            )

            await asyncio.to_thread(

                generate_video,

                image_path,

                audio_path,

                video_path
            )

            print(

                "FRESH-1: Video generated",

                flush=True
            )

            with open(video_path, "rb") as file:

                video_bytes = file.read()

        return {

            "message": script,

            "video": base64.b64encode(

                video_bytes

            ).decode("utf-8"),

            "status": "success"
        }

    except subprocess.CalledProcessError as error:

        details = error.stderr.decode(

            errors="replace"

        )[-1000:]

        print(

            "FRESH-1: FFmpeg error",

            details,

            flush=True
        )

        return {

            "message":

            "वीडियो बनाने में समस्या आई। "
            "दूसरी JPG या PNG फोटो चुनें।",

            "status": "error"
        }

    except Exception as error:

        print(

            "FRESH-1: Error",

            repr(error),

            flush=True
        )

        return {

            "message":

            str(error) or "वीडियो नहीं बना।",

            "status": "error"
        }
