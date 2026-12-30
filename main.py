import os
import json
import base64
import asyncio
import subprocess
import tempfile
import urllib.request
import shutil

import edge_tts
import imageio_ffmpeg

from gradio_client import Client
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


@app.get("/")
def home():
    return {"message": "AI Reels Maker is running!"}


@app.get("/health")
def health():
    return {"status": "ok"}


def generate_image(script, topic, style, output_path):

    if style == "3d_cartoon":
        style_prompt = (
            "high quality 3D cartoon animation, "
            "expressive characters, colorful, "
            "cinematic lighting, detailed"
        )
    else:
        style_prompt = (
            "cinematic, visually engaging, "
            "detailed, professional illustration, "
            "appropriate artistic style for the story"
        )

    image_prompt = f"""
    Create a vertical 9:16 image for a short video.

    Topic: {topic}

    Story context: {script[:700]}

    Style: {style_prompt}

    No text, no letters, no watermark.
    """

        client = Client(
        "black-forest-labs/FLUX.1-schnell",
        hf_token=os.getenv("HF_TOKEN")
        )

    result = client.predict(
        prompt=image_prompt,
        seed=0,
        randomize_seed=True,
        width=768,
        height=1024,
        num_inference_steps=4,
        api_name="/infer"
    )

    image_result = result[0]

    if isinstance(image_result, dict):
        source_path = image_result["path"]
    else:
        source_path = image_result

    shutil.copyfile(source_path, output_path)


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
            image_path = os.path.join(folder, "scene.png")
            video_path = os.path.join(folder, "reel.mp4")

            with open(audio_path, "wb") as file:
                file.write(audio)

            # Hugging Face से फोटो बनाना
            image_success = False

            try:
                await asyncio.wait_for(
                    asyncio.to_thread(
                        generate_image,
                        script,
                        request.topic,
                        request.image_style,
                        image_path
                    ),
                    timeout=120
                )

                image_success = True

            except Exception as image_error:
                print("Image error:", str(image_error))

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

            # फोटो मिलने पर उसे वीडियो में लगाना
            if image_success:

                video_input = [
                    "-loop", "1",
                    "-i", image_path,
                    "-i", audio_path,
                    "-vf",
                    "scale=1080:1920:"
                    "force_original_aspect_ratio=increase,"
                    "crop=1080:1920,setsar=1"
                ]

            else:

                video_input = [
                    "-f", "lavfi",
                    "-i",
                    "color=c=0x101020:s=1080x1920:r=24",
                    "-i", audio_path
                ]

            command = [
                ffmpeg,
                "-y",
                *video_input,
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
            "image_status": image_success,
            "status": "success"
        }

    except Exception as error:

        print("Reel error:", str(error))

        return {
            "message": "स्क्रिप्ट, आवाज या वीडियो बनाने में समस्या आई।",
            "status": "error"
        }
