import os
import base64
import tempfile
import subprocess
import re
import urllib.request
import json

import imageio_ffmpeg

from PIL import Image, ImageOps
from gtts import gTTS

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class TopicRequest(BaseModel):
    topic: str


class ReelRequest(BaseModel):
    script: str
    voice: str = "female"
    image: str


def generate_script(topic):

    api_key = os.getenv("OPENROUTER_API_KEY")

    if not api_key:
        raise Exception("OpenRouter API key missing")

    payload = {
        "model": "openrouter/free",
        "messages": [
            {
                "role": "user",
                "content": (
                    "30 से 40 सेकंड की आकर्षक "
                    "Hindi Instagram Reel script लिखो। "
                    "शुरुआत दमदार Hook से करो। "
                    "सिर्फ बोलने वाली स्क्रिप्ट दो। "
                    "Topic: " + topic
                )
            }
        ]
    }

    request = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(
        request,
        timeout=60
    ) as response:

        result = json.loads(response.read())

    return result["choices"][0]["message"]["content"]


@app.post("/generate-script")
def create_script(data: TopicRequest):

    try:

        if not data.topic.strip():
            return {
                "status": False,
                "message": "पहले अपना टॉपिक लिखिए।"
            }

        print("FRESH-3: Generating script")

        script = generate_script(data.topic)

        return {
            "status": True,
            "script": script,
            "message": script
        }

    except Exception as error:

        print("FRESH-3: Script error", str(error))

        return {
            "status": False,
            "message": str(error)
        }


def prepare_image(image_data, output_path):

    if "," in image_data:
        image_data = image_data.split(",", 1)[1]

    image_bytes = base64.b64decode(
        image_data,
        validate=True
    )

    input_path = output_path + ".original"

    with open(input_path, "wb") as file:
        file.write(image_bytes)

    with Image.open(input_path) as image:

        image = ImageOps.exif_transpose(image)
        image.thumbnail((480, 854))

        background = Image.new(
            "RGB",
            (480, 854),
            "black"
        )

        x = (480 - image.width) // 2
        y = (854 - image.height) // 2

        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGBA")

        background.paste(image, (x, y))

        background.save(
            output_path,
            "JPEG",
            quality=80
        )


def generate_voice(script, output_path):

    gTTS(
        text=script,
        lang="hi",
        slow=False
    ).save(output_path)


def get_duration(audio_path):

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    result = subprocess.run(
        [ffmpeg, "-i", audio_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )

    match = re.search(
        r"Duration: (\d+):(\d+):(\d+\.\d+)",
        result.stderr
    )

    if not match:
        raise Exception("Audio duration नहीं मिली।")

    hours, minutes, seconds = map(
        float,
        match.groups()
    )

    return hours * 3600 + minutes * 60 + seconds


def generate_video(image_path, audio_path, video_path):

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    duration = get_duration(audio_path)

    print("FRESH-3: Video duration", duration)

    command = [
        ffmpeg,
        "-y",

        "-loop", "1",
        "-framerate", "12",
        "-i", image_path,

        "-i", audio_path,

        "-t", str(duration),

        "-vf", "scale=480:854,setsar=1,format=yuv420p",

        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-crf", "30",
        "-threads", "2",

        "-c:a", "aac",
        "-b:a", "96k",

        "-shortest",
        "-movflags", "+faststart",

        video_path
    ]

    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=240
    )

    if result.returncode != 0:

        raise Exception(
            result.stderr.decode(
                errors="replace"
            )[-1500:]
        )


@app.post("/create-reel")
def create_reel(data: ReelRequest):

    try:

        if not data.script.strip():
            return {
                "status": False,
                "message": "पहले स्क्रिप्ट जनरेट कीजिए।"
            }

        if not data.image:
            return {
                "status": False,
                "message": "अपनी फोटो अपलोड कीजिए।"
            }

        with tempfile.TemporaryDirectory() as temp:

            image_path = os.path.join(
                temp, "photo.jpg"
            )

            audio_path = os.path.join(
                temp, "voice.mp3"
            )

            video_path = os.path.join(
                temp, "reel.mp4"
            )

            print("FRESH-3: Preparing photo")

            prepare_image(
                data.image,
                image_path
            )

            print("FRESH-3: Generating voice")

            generate_voice(
                data.script,
                audio_path
            )

            print("FRESH-3: Generating video")

            generate_video(
                image_path,
                audio_path,
                video_path
            )

            with open(video_path, "rb") as file:

                video_data = base64.b64encode(
                    file.read()
                ).decode()

            return {
                "status": True,
                "message": "आपकी रील तैयार है!",
                "video": "data:video/mp4;base64," + video_data
            }

    except Exception as error:

        print("FRESH-3: Reel error", str(error))

        return {
            "status": False,
            "message": str(error)
        }
