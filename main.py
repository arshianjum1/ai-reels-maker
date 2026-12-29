import os
import json
import urllib.request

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

@app.get("/")
def home():
    return {"message": "AI Reels Maker is running!"}

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/create-reel")
def create_reel(request: ReelRequest):

    api_key = os.getenv("OPENROUTER_API_KEY")

    if not api_key:
        return {
            "message": "AI API Key अभी सेट नहीं हुई है।"
        }

    prompt = f"""
    टॉपिक: {request.topic}

    इस टॉपिक पर 30 से 60 सेकंड की
    आकर्षक हिंदी Instagram Reel स्क्रिप्ट बनाओ।

    शुरुआत में दमदार Hook हो।
    भाषा आसान और मनोरंजक हो।
    अंत में छोटा Call to Action हो।
    सिर्फ स्क्रिप्ट लिखो।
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
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            data = json.loads(response.read())

        script = data["choices"][0]["message"]["content"]

        return {
            "message": script,
            "status": "success"
        }

    except Exception:
        return {
            "message": "AI स्क्रिप्ट बनाने में समस्या आई।",
            "status": "error"
        }
