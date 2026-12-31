import asyncio
import edge_tts

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel


app = FastAPI()


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"]
)


ALLOWED_VOICES = [
    "hi-IN-MadhurNeural",
    "hi-IN-SwaraNeural",
    "en-IN-PrabhatNeural",
    "en-IN-NeerjaNeural"
]


ALLOWED_PITCHES = [
    "0Hz",
    "-12Hz",
    "-25Hz",
    "+15Hz"
]


class VoiceRequest(BaseModel):

    text: str
    voice: str = "hi-IN-MadhurNeural"
    pitch: str = "0Hz"


@app.get("/")
def home():

    return {
        "status": "Voice Generator Running",
        "version": "VOICE-1"
    }


@app.post("/voice")
async def generate_voice(request: VoiceRequest):

    text = request.text.strip()

    if not text:
        raise HTTPException(
            status_code=400,
            detail="स्क्रिप्ट खाली है।"
        )

    if len(text) > 3000:
        raise HTTPException(
            status_code=400,
            detail="स्क्रिप्ट 3000 अक्षरों से कम रखें।"
        )

    if request.voice not in ALLOWED_VOICES:
        raise HTTPException(
            status_code=400,
            detail="गलत Voice चुनी गई है।"
        )

    if request.pitch not in ALLOWED_PITCHES:
        raise HTTPException(
            status_code=400,
            detail="गलत Pitch चुनी गई है।"
        )

    for attempt in range(3):

        try:

            audio_data = bytearray()

            communicate = edge_tts.Communicate(
                text=text,
                voice=request.voice,
                pitch=request.pitch
            )

            async for chunk in communicate.stream():

                if chunk["type"] == "audio":

                    audio_data.extend(
                        chunk["data"]
                    )

            if not audio_data:
                raise RuntimeError(
                    "Audio खाली है।"
                )

            return Response(
                content=bytes(audio_data),
                media_type="audio/mpeg",
                headers={
                    "Content-Disposition":
                    'attachment; filename="voice.mp3"'
                }
            )

        except Exception as error:

            print(
                f"VOICE-1 Error: {error}"
            )

            if attempt < 2:
                await asyncio.sleep(2 ** attempt)

    raise HTTPException(
        status_code=503,
        detail=(
            "Voice Service अभी उपलब्ध नहीं है। "
            "थोड़ी देर बाद दोबारा कोशिश करें।"
        )
    )
