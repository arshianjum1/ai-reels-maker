import os
import json
import base64
import urllib.request

import edge_tts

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
    return {
        "message": "AI Reels Maker is running!"
    }


@app.get("/health")
def health():
    return {
        "status": "ok"
    }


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

    इन नियमों का पालन करो:

    1. सिर्फ वह टेक्स्ट लिखो जिसे नैरेटर बोलेगा।

    2. शुरुआत में दमदार Hook होना चाहिए।

    3. भाषा आसान, स्वाभाविक और मनोरंजक हो।

    4. सिर्फ मुख्य और जरूरी बातें बताओ।

    5. अंत में छोटा Call to Action हो।

    6. Scene 1, Scene 2, Hook, Intro,
       Outro जैसे शब्द मत लिखो।

    7. फोटो दिखाएँ, वीडियो दिखाएँ,
       कैमरा घुमाएँ, स्क्रीन पर लिखें,
       बैकग्राउंड म्यूजिक जैसे निर्देश मत लिखो।

    8. कोई शीर्षक, ब्रैकेट या नंबरिंग मत लिखो।

    9. ऐसी स्क्रिप्ट लिखो जिसे सीधे
       Text to Speech में बोला जा सके।

    10. सिर्फ बोलने योग्य स्क्रिप्ट दो।
        कोई अतिरिक्त जानकारी मत लिखो।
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

    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
    )

    try:
        with urllib.request.urlopen(
            req,
            timeout=60
        ) as response:

            data = json.loads(response.read())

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

        audio_base64 = base64.b64encode(
            audio
        ).decode("utf-8")

        return {
            "message": script,
            "audio": audio_base64,
            "status": "success"
        }

    except Exception:
        return {
            "message": "स्क्रिप्ट या आवाज बनाने में समस्या आई।",
            "status": "error"
        }
