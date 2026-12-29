import os
import json
import base64
import asyncio
import subprocess
import tempfile
import urllib.request

import edge_tts
import imageio_ffmpeg

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel


app = FastAPI(title="AI Reels Maker")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ReelRequest(BaseModel):
    topic: str
    voice: str = "female"


@app.get("/")
def home():
    return {"message": "AI Reels Maker is running!"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/create-reel")
async def create_reel(request: ReelRequest):

    api_key = os.getenv("OPENROUTER_API_KEY")

    if not api_key:
        return {
            "message": "AI API Key सेट नहीं हुई है।",
            "status": "error"
        }

    prompt = f"""
    टॉपिक: {request.topic}

    इस टॉपिक पर 30 से 60 सेकंड की
    प्रोफेशनल हिंदी Instagram Reel की
    Voice Over Script तैयार करो।

    सिर्फ वह टेक्स्ट लिखो जिसे नैरेटर बोलेगा।
    शुरुआत में दमदार Hook हो।
    भाषा आसान और मनोरंजक हो।
    सिर्फ मुख्य और जरूरी बातें बताओ।
    अंत में छोटा Call to Action हो।
    Scene, Hook, Intro, Outro जैसे शब्द
    और फोटो या वीडियो दिखाने के निर्देश मत लिखो।
    कोई शीर्षक, ब्रैकेट या नंबरिंग मत लिखो।
    सिर्फ बोलने योग्य स्क्रिप्ट दो।
    """

    payload = {
        "model": "openrouter/free",
        "messages": [
            {"role": "user", "content": prompt}
        ]
    }

    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
    )

    try:
        def generate_script():
            with urllib.request.urlopen(
                req, timeout=60
            ) as response:
                return json.loads(response.read())

        data = await asyncio.to_thread(generate_script)

        script = data["choices"][0]["message"]["content"]

        voices = {
            "female": "hi-IN-SwaraNeural",
            "male": "hi-IN-MadhurNeural",
            "deep_male": "hi-IN-MadhurNeural",
            "energetic_female": "hi-IN-SwaraNeural"
        }

        selected_voice = voices.get(
            request.voice,
            "hi-IN-SwaraNeural"
        )

        rate = "+0%"
        pitch = "+0Hz"

        if request.voice == "deep_male":
            pitch = "-12Hz"

        elif request.voice == "energetic_female":
            rate = "+15%"
            pitch = "+5Hz"

        voice = edge_tts.Communicate(
            script,
            selected_voice,
            rate=rate,
            pitch=pitch
        )

        audio = b""

        async for chunk in voice.stream():
            if chunk["type"] == "audio":
                audio += chunk["data"]

        with tempfile.TemporaryDirectory() as folder:

            audio_path = os.path.join(folder, "voice.mp3")
            video_path = os.path.join(folder, "reel.mp4")

            with open(audio_path, "wb") as file:
                file.write(audio)

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

            command = [
                ffmpeg,
                "-y",
                "-f", "lavfi",
                "-i",
                "color=c=0x101020:s=1080x1920:r=24",
                "-i", audio_path,
                "-map", "0:v",
                "-map", "1:a",
                "-c:v", "libx264",
                "-preset", "ultrafast",
                "-crf", "28",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-b:a", "128k",
                "-shortest",
                "-movflags", "+faststart",
                video_path
            ]

            await asyncio.to_thread(
                subprocess.run,
                command,
                check=True,
                capture_output=True,
                timeout=120
            )

            with open(video_path, "rb") as file:
                video = file.read()

        return {
            "message": script,
            "audio": base64.b64encode(audio).decode(),
            "video": base64.b64encode(video).decode(),
            "status": "success"
        }

    except Exception:
        return {
            "message": "स्क्रिप्ट, आवाज या वीडियो बनाने में समस्या आई।",
            "status": "error"
        }
