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
    return {
        "message": f"आपका टॉपिक प्राप्त हुआ: {request.topic}",
        "status": "success"
    }
