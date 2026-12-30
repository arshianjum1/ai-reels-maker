import os
import json
import base64
import asyncio
import subprocess
import tempfile
import urllib.request
import binascii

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
    image_style: str = "auto"
    image: str = ""


@app.get("/")
def home():
    return {"message": "AI Reels Maker is running!"}


@app.get("/health")
def health():
    return {"status": "ok"}


async def generate_voice(script, voice_type):

    male = voice_type in ["male", "deep_male"]

    if male:
        voices = [
            "hi-IN-MadhurNeural",
            "hi-IN-SwaraNeural"
        ]
    else:
        voices = [
            "hi-IN-SwaraNeural",
            "hi-IN-MadhurNeural"
        ]

    rate = "+0%"
    pitch = "+0Hz"

    if voice_type == "deep_male":
        pitch = "-12Hz"

    elif voice_type == "energetic_female":
        rate = "+15%"
        pitch = "+5Hz"

    last_error = None

    for attempt in range(3):

        selected_voice = voices[attempt % len(voices)]

        try:
            print(
                f"Voice attempt {attempt + 1}: "
                f"{selected_voice}"
            )

            communicator = edge_tts.Communicate(
                script,
                selected_voice,
                rate=rate,
                pitch=pitch
            )

            audio = bytearray()

            async for chunk in communicator.stream():

                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])

            if not audio:
                raise Exception("Audio खाली मिला।")

            print("Voice generated successfully")

            return audio

        except Exception as error:

            last_error = error

            print(
                f"Voice attempt {attempt + 1} failed:",
                str(error)
            )

            if attempt < 2:
                await asyncio.sleep(3)

    raise Exception(
        f"तीन कोशिशों के बाद भी आवाज नहीं बनी: "
        f"{last_error}"
    )


@app.post("/create-reel")
async def create_reel(request: ReelRequest):

    api_key = os.getenv("OPENROUTER_API_KEY")

    if not api_key:
        return {
            "message": "AI API Key सेट नहीं हुई है।",
            "status": "error"
        }

    if not request.image:
        return {
            "message": "कृपया गैलरी से एक फोटो चुनें।",
            "status": "error"
        }

    try:
        image_data = request.image

        if "," in image_data:
            image_data = image_data.split(",", 1)[1]

        try:
            image_bytes = base64.b64decode(
                image_data,
                validate=True
            )
        except (ValueError, binascii.Error):
            return {
                "message": "फोटो का फॉर्मेट सही नहीं है।",
                "status": "error"
            }

        if not image_bytes:
            return {
                "message": "फोटो खाली है।",
                "status": "error"
            }

        if len(image_bytes) > 5 * 1024 * 1024:
            return {
                "message": "फोटो 5 MB से छोटी होनी चाहिए।",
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

        def generate_script():
            with urllib.request.urlopen(
                req,
                timeout=60
            ) as response:
                return json.loads(response.read())

        data = await asyncio.to_thread(generate_script)

        script = data["choices"][0]["message"]["content"]

        print("Script generated successfully")

        try:
            audio = await generate_voice(
                script,
                request.voice
            )

        except Exception as error:

            print("Voice final error:", str(error))

            return {
                "message": "AI आवाज बनाने में समस्या आई। कुछ देर बाद दोबारा कोशिश करें।",
                "status": "error"
            }

        with tempfile.TemporaryDirectory() as folder:

            audio_path = os.path.join(folder, "voice.mp3")
            image_path = os.path.join(folder, "photo.jpg")
            video_path = os.path.join(folder, "reel.mp4")

            with open(audio_path, "wb") as file:
                file.write(audio)

            with open(image_path, "wb") as file:
                file.write(image_bytes)

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

            command = [
                ffmpeg,
                "-y",
                "-loop", "1",
                "-i", image_path,
                "-i", audio_path,
                "-vf",
                "scale=1080:1920:"
                "force_original_aspect_ratio=increase,"
                "crop=1080:1920,setsar=1",
                "-map", "0:v",
                "-map", "1:a",
                "-c:v", "libx264",
                "-preset", "ultrafast",
                "-crf", "28",
                "-pix_fmt", "yuv420p",
                "-r", "24",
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
            "image_status": True,
            "status": "success"
        }

    except subprocess.CalledProcessError as error:

        print(
            "FFmpeg error:",
            error.stderr.decode(errors="replace")
        )

        return {
            "message": "फोटो से वीडियो बनाने में समस्या आई। JPG या PNG फोटो चुनकर दोबारा कोशिश करें।",
            "status": "error"
        }

    except Exception as error:

        print("Reel error:", str(error))

        return {
            "message": "स्क्रिप्ट या वीडियो बनाने में समस्या आई।",
            "status": "error"
        }
