import os
import uuid
import base64
import asyncio
import tempfile
import subprocess
import requests
import edge_tts
import imageio_ffmpeg

from PIL import Image
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

VERSION = "FRESH-9-FIX"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

OPENROUTER_KEY = os.getenv("OPENROUTER_API_KEY", "")
MODEL = os.getenv(
    "OPENROUTER_MODEL",
    "openai/gpt-4o-mini"
)


class ScriptRequest(BaseModel):
    topic: str = ""
    language: str = "Hindi"
    duration: int = 30


class ReelRequest(BaseModel):
    scenes: list[str] = []
    images: list[str] = []
    language: str = "hi"
    speed: float = 1.0
    voice: str = "normal"
    effects: list[str] = []
    music: str = ""
    music_volume: float = 0.15


def run(cmd):
    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )

    if result.returncode != 0:
        raise Exception(result.stderr[-3000:])


def decode_data(data):
    if "," in data:
        data = data.split(",", 1)[1]

    return base64.b64decode(data)


def save_data(data, path):
    with open(path, "wb") as f:
        f.write(decode_data(data))


def get_voice(language):
    if str(language).lower() in ["hi", "hindi", "hin", "hindi india"]:
        return "hi-IN-MadhurNeural"

    return "en-IN-PrabhatNeural"


def get_pitch(voice):
    voice = str(voice).lower()

    if voice in ["heavy", "deep"]:
        return "-20Hz"

    if voice in ["thin", "light"]:
        return "+15Hz"

    return "+0Hz"


def get_rate(speed):
    try:
        value = int((float(speed) - 1) * 100)
        value = max(-40, min(60, value))
        return f"{value:+d}%"
    except:
        return "+0%"


async def make_voice(text, output, language, speed, voice):
    communicator = edge_tts.Communicate(
        text=str(text),
        voice=get_voice(language),
        rate=get_rate(speed),
        pitch=get_pitch(voice)
    )

    await communicator.save(output)


def prepare_image(data, output):
    original = output + ".source"

    save_data(data, original)

    with Image.open(original) as img:
        img = img.convert("RGB")
        img.thumbnail((480, 854))

        background = Image.new(
            "RGB",
            (480, 854),
            "black"
        )

        x = (480 - img.width) // 2
        y = (854 - img.height) // 2

        background.paste(img, (x, y))
        background.save(output, "JPEG")


def create_scene(image, audio, output, effect):
    effect = str(effect).lower()

    filters = {
        "none": (
            "scale=480:854,"
            "setsar=1"
        ),

        "zoom": (
            "scale=960:1708,"
            "zoompan=z='min(zoom+0.0015,1.20)':"
            "x='iw/2-iw/zoom/2':"
            "y='ih/2-ih/zoom/2':"
            "d=1:s=480x854:fps=25,"
            "setsar=1"
        ),

        "zoomout": (
            "scale=960:1708,"
            "zoompan=z='if(eq(on,0),1.20,max(1.0,zoom-0.0015))':"
            "x='iw/2-iw/zoom/2':"
            "y='ih/2-ih/zoom/2':"
            "d=1:s=480x854:fps=25,"
            "setsar=1"
        ),

        "fade": (
            "scale=480:854,"
            "fade=t=in:st=0:d=0.5,"
            "setsar=1"
        )
    }

    vf = filters.get(effect, filters["none"])

    run([
        FFMPEG,
        "-y",
        "-loop", "1",
        "-framerate", "25",
        "-i", image,
        "-i", audio,
        "-vf", vf,
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-ar", "44100",
        "-ac", "2",
        "-shortest",
        output
    ])


def add_background_music(video, music_data, volume, folder):
    music_file = os.path.join(folder, "music.audio")
    output = os.path.join(folder, "music_reel.mp4")

    save_data(music_data, music_file)

    volume = max(0.0, min(1.0, float(volume)))

    run([
        FFMPEG,
        "-y",
        "-i", video,
        "-stream_loop", "-1",
        "-i", music_file,
        "-filter_complex",
        (
            "[0:a]aformat=sample_rates=44100:"
            "channel_layouts=stereo[voice];"
            f"[1:a]volume={volume},"
            "aformat=sample_rates=44100:"
            "channel_layouts=stereo[music];"
            "[voice][music]amix="
            "inputs=2:duration=first:"
            "dropout_transition=0:"
            "normalize=0,"
            "alimiter=limit=0.95[aout]"
        ),
        "-map", "0:v:0",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "44100",
        "-ac", "2",
        "-movflags", "+faststart",
        output
    ])

    return output


@app.get("/")
def home():
    return {
        "status": "online",
        "version": VERSION
    }


@app.get("/health")
def health():
    return {
        "status": "ok",
        "version": VERSION
    }


@app.post("/generate-script")
def generate_script(data: ScriptRequest):
    if not OPENROUTER_KEY:
        return {
            "success": False,
            "error": "OPENROUTER_API_KEY missing"
        }

    prompt = f"""
Write an original, engaging short video script.

Topic: {data.topic}
Language: {data.language}
Duration: about {data.duration} seconds.

Use a powerful hook in the first 3 seconds.
Keep the script natural and easy to speak.
Do not include headings, numbering or instructions.
"""

    try:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": MODEL,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt
                    }
                ]
            },
            timeout=90
        )

        response.raise_for_status()

        script = response.json()["choices"][0]["message"]["content"]

        return {
            "success": True,
            "script": script
        }

    except Exception as e:
        print("SCRIPT ERROR:", str(e))

        return {
            "success": False,
            "error": str(e)
        }


@app.post("/preview-voice")
async def preview_voice(data: ReelRequest):
    try:
        if not data.scenes:
            return {"success": False, "error": "Text missing"}

        folder = tempfile.mkdtemp()
        audio = os.path.join(folder, "preview.mp3")

        await make_voice(
            data.scenes[0],
            audio,
            data.language,
            data.speed,
            data.voice
        )

        return FileResponse(
            audio,
            media_type="audio/mpeg"
        )

    except Exception as e:
        print("VOICE ERROR:", str(e))

        return {
            "success": False,
            "error": str(e)
        }


@app.post("/create-reel")
async def create_reel(data: ReelRequest):
    try:
        if not data.scenes:
            raise Exception("Scenes missing")

        if len(data.scenes) != len(data.images):
            raise Exception("Scenes and images count mismatch")

        folder = tempfile.mkdtemp()
        videos = []

        for i, scene in enumerate(data.scenes):
            image = os.path.join(folder, f"image_{i}.jpg")
            audio = os.path.join(folder, f"voice_{i}.mp3")
            video = os.path.join(folder, f"scene_{i}.mp4")

            prepare_image(data.images[i], image)

            await make_voice(
                scene,
                audio,
                data.language,
                data.speed,
                data.voice
            )

            effect = (
                data.effects[i]
                if i < len(data.effects)
                else "none"
            )

            create_scene(
                image,
                audio,
                video,
                effect
            )

            videos.append(video)

        list_file = os.path.join(folder, "list.txt")

        with open(list_file, "w") as f:
            for video in videos:
                f.write(f"file '{video}'\n")

        final_video = os.path.join(folder, "final.mp4")

        run([
            FFMPEG,
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", list_file,
            "-c", "copy",
            final_video
        ])

        if data.music:
            final_video = add_background_music(
                final_video,
                data.music,
                data.music_volume,
                folder
            )

        return FileResponse(
            final_video,
            media_type="video/mp4",
            filename="AI_Reel.mp4"
        )

    except Exception as e:
        print(f"{VERSION} ERROR:", str(e))

        return {
            "success": False,
            "error": str(e)
        }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=int(os.getenv("PORT", 10000))
    )
