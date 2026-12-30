import os
import re
import io
import json
import base64
import tempfile
import subprocess
import urllib.request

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


class VoiceRequest(BaseModel):
    text: str
    language: str = "hi"
    speed: str = "normal"


class ReelRequest(BaseModel):
    script: str = ""
    images: list[str] = []
    scenes: list[str] = []
    language: str = "hi"
    speed: str = "normal"


def generate_script(topic):
    api_key = os.getenv("OPENROUTER_API_KEY")

    if not api_key:
        raise Exception("OpenRouter API key missing")

    payload = {
        "model": "openrouter/free",
        "messages": [{
            "role": "user",
            "content": (
                "30 से 40 सेकंड की आकर्षक "
                "Hindi Instagram Reel script लिखो। "
                "शुरुआत दमदार Hook से करो। "
                "सिर्फ बोलने वाली स्क्रिप्ट दो। "
                "Topic: " + topic
            )
        }]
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
        request, timeout=60
    ) as response:
        result = json.loads(response.read())

    return result["choices"][0]["message"]["content"]


@app.get("/")
def home():
    return {
        "status": True,
        "version": "FRESH-6",
        "message": "AI Reels Maker is running"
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

    except Exception as error:
        return {
            "status": False,
            "message": str(error)
        }


def split_script(script, count):
    words = script.strip().split()

    if len(words) < count:
        raise Exception(
            "स्क्रिप्ट के मुकाबले फोटो ज्यादा हैं।"
        )

    return [
        " ".join(
            words[i * len(words) // count:
                  (i + 1) * len(words) // count]
        )
        for i in range(count)
    ]


def prepare_image(image_data, output_path):
    if "," in image_data:
        image_data = image_data.split(",", 1)[1]

    image_bytes = base64.b64decode(image_data)

    with Image.open(io.BytesIO(image_bytes)) as image:
        image = ImageOps.exif_transpose(image)
        image = image.convert("RGB")
        image.thumbnail((480, 854))

        background = Image.new(
            "RGB", (480, 854), "black"
        )

        x = (480 - image.width) // 2
        y = (854 - image.height) // 2

        background.paste(image, (x, y))

        background.save(
            output_path, "JPEG", quality=80
        )


def generate_voice(
    text, output_path,
    language="hi", speed="normal"
):
    if language not in ["hi", "en"]:
        raise Exception("Language सही नहीं है।")

    if speed not in ["normal", "slow"]:
        raise Exception("Speed सही नहीं है।")

    gTTS(
        text=text,
        lang=language,
        slow=(speed == "slow"),
        timeout=30
    ).save(output_path)


@app.post("/preview-voice")
def preview_voice(data: VoiceRequest):
    try:
        if not data.text.strip():
            raise Exception("पहले Scene की स्क्रिप्ट लिखें।")

        with tempfile.TemporaryDirectory() as temp:
            audio_path = os.path.join(
                temp, "preview.mp3"
            )

            generate_voice(
                data.text,
                audio_path,
                data.language,
                data.speed
            )

            with open(audio_path, "rb") as file:
                audio = base64.b64encode(
                    file.read()
                ).decode()

            return {
                "status": True,
                "audio": "data:audio/mpeg;base64," + audio
            }

    except Exception as error:
        return {
            "status": False,
            "message": str(error)
        }


def get_duration(audio_path):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    result = subprocess.run(
        [ffmpeg, "-i", audio_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=30
    )

    match = re.search(
        r"Duration: (\d+):(\d+):(\d+\.\d+)",
        result.stderr
    )

    if not match:
        raise Exception("Audio duration नहीं मिली।")

    hours, minutes, seconds = map(
        float, match.groups()
    )

    return hours * 3600 + minutes * 60 + seconds


def create_scene_video(
    image_path, audio_path, video_path
):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    duration = get_duration(audio_path)

    command = [
        ffmpeg, "-y",
        "-loop", "1",
        "-framerate", "12",
        "-i", image_path,
        "-i", audio_path,
        "-t", str(duration),
        "-vf", "setsar=1,format=yuv420p",
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-crf", "30",
        "-threads", "2",
        "-c:a", "aac",
        "-b:a", "96k",
        "-r", "12",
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
            )[-2000:]
        )


def join_scenes(scene_paths, output_path, temp):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    list_path = os.path.join(temp, "scenes.txt")

    with open(list_path, "w") as file:
        for path in scene_paths:
            file.write("file '" + path + "'\n")

    command = [
        ffmpeg, "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", list_path,
        "-c", "copy",
        "-movflags", "+faststart",
        output_path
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
            )[-2000:]
        )


@app.post("/create-reel")
def create_reel(data: ReelRequest):
    try:
        if not data.images:
            raise Exception("पहले फोटो चुनिए।")

        if len(data.images) > 20:
            raise Exception(
                "अधिकतम 20 फोटो चुन सकते हैं।"
            )

        if data.scenes:
            if len(data.scenes) != len(data.images):
                raise Exception(
                    "हर फोटो के लिए एक स्क्रिप्ट चाहिए।"
                )

            scenes = [
                scene.strip() for scene in data.scenes
            ]

            if any(not scene for scene in scenes):
                raise Exception(
                    "किसी Scene की स्क्रिप्ट खाली है।"
                )
        else:
            if not data.script.strip():
                raise Exception("पहले स्क्रिप्ट लिखिए।")

            scenes = split_script(
                data.script, len(data.images)
            )

        with tempfile.TemporaryDirectory() as temp:
            scene_videos = []

            for index, (scene_text, image_data) in enumerate(
                zip(scenes, data.images)
            ):
                print(
                    f"FRESH-6: Scene {index + 1}",
                    flush=True
                )

                image_path = os.path.join(
                    temp, f"photo_{index}.jpg"
                )

                audio_path = os.path.join(
                    temp, f"voice_{index}.mp3"
                )

                video_path = os.path.join(
                    temp, f"scene_{index}.mp4"
                )

                prepare_image(image_data, image_path)

                generate_voice(
                    scene_text,
                    audio_path,
                    data.language,
                    data.speed
                )

                create_scene_video(
                    image_path,
                    audio_path,
                    video_path
                )

                scene_videos.append(video_path)

            final_video = os.path.join(
                temp, "final_reel.mp4"
            )

            join_scenes(
                scene_videos,
                final_video,
                temp
            )

            with open(final_video, "rb") as file:
                video_data = base64.b64encode(
                    file.read()
                ).decode()

            return {
                "status": True,
                "message": "आपकी रील तैयार है!",
                "scenes": scenes,
                "video": "data:video/mp4;base64," + video_data
            }

    except Exception as error:
        print("FRESH-6 Error:", repr(error), flush=True)

        return {
            "status": False,
            "message": str(error)
        }
