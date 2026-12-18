import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import select
from app.config import settings
from app.database import Base, engine, get_db, SessionLocal
from app.models import Conversation, Transcript
from app.security import create_access_token, hash_token, token_matches
from app.speech import speech_engine
from app.translation import translate_text

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

app = FastAPI(title=settings.app_name, version="1.0.0")
Base.metadata.create_all(bind=engine)

def conversation_auth(db: Session, conversation_id: str, token: str):
    conv = db.get(Conversation, conversation_id)
    if not conv or not token or not token_matches(token, conv.token_hash):
        raise HTTPException(status_code=404, detail="المحادثة غير موجودة أو بيانات الوصول غير صحيحة")
    return conv

@app.get("/api/health")
def health():
    return {"status": "ok", "service": settings.app_name, "time": datetime.now(timezone.utc).isoformat()}

@app.post("/api/conversations")
def create_conversation(db: Session = Depends(get_db)):
    token = create_access_token()
    conv = Conversation(token_hash=hash_token(token))
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return {"id": conv.id, "access_token": token, "title": conv.title, "created_at": conv.created_at.isoformat()}

@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str, token: str, db: Session = Depends(get_db)):
    conv = conversation_auth(db, conversation_id, token)
    return {
        "id": conv.id, "title": conv.title,
        "created_at": conv.created_at.isoformat(),
        "items": [{"id": x.id, "source_text": x.source_text, "translated_text": x.translated_text,
                   "created_at": x.created_at.isoformat()} for x in conv.items]
    }

@app.get("/api/conversations")
def list_conversations(token: str, db: Session = Depends(get_db)):
    # Conversation tokens are private per conversation; listing is intentionally not exposed
    # without an account system. The client stores conversation IDs/tokens locally.
    return {"items": [], "note": "يتم فتح المحادثات باستخدام بيانات الوصول الخاصة بكل محادثة."}

@app.patch("/api/conversations/{conversation_id}")
def rename_conversation(conversation_id: str, token: str, payload: dict, db: Session = Depends(get_db)):
    conv = conversation_auth(db, conversation_id, token)
    title = str(payload.get("title", "")).strip()[:180]
    if not title:
        raise HTTPException(status_code=400, detail="اسم المحادثة مطلوب")
    conv.title = title
    db.commit()
    return {"ok": True, "title": conv.title}

@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, token: str, db: Session = Depends(get_db)):
    conv = conversation_auth(db, conversation_id, token)
    db.delete(conv)
    db.commit()
    return {"ok": True}

@app.websocket("/ws/stream/{conversation_id}")
async def stream_audio(websocket: WebSocket, conversation_id: str):
    await websocket.accept()
    token = websocket.query_params.get("token", "")
    db = SessionLocal()
    conv = db.get(Conversation, conversation_id)
    if not conv or not token_matches(token, conv.token_hash):
        await websocket.send_json({"type": "error", "message": "بيانات الوصول غير صحيحة"})
        await websocket.close(code=1008)
        db.close()
        return

    audio_buffer = bytearray()
    last_voice = time.monotonic()
    last_process = time.monotonic()
    silence_seconds = 0.85
    sample_rate = 16000
    max_bytes = sample_rate * 2 * settings.max_audio_seconds_per_chunk
    try:
        await websocket.send_json({"type": "ready", "sample_rate": sample_rate})
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break
            raw = message.get("bytes")
            if raw is None:
                continue
            audio_buffer.extend(raw)
            if len(audio_buffer) > max_bytes:
                audio_buffer = audio_buffer[-max_bytes:]
            # PCM16 RMS energy; threshold is intentionally conservative and configurable in code.
            samples = memoryview(raw)
            if len(samples) >= 2:
                import numpy as np
                arr = np.frombuffer(raw[:len(raw)//2*2], dtype=np.int16)
                rms = float(np.sqrt(np.mean(arr.astype(np.float32) ** 2))) if arr.size else 0
                if rms > 430:
                    last_voice = time.monotonic()

            now = time.monotonic()
            enough_audio = len(audio_buffer) >= sample_rate * 2 * 2
            silence = now - last_voice >= silence_seconds
            interval = now - last_process >= 2.2
            if enough_audio and (silence or interval):
                chunk = bytes(audio_buffer)
                audio_buffer.clear()
                last_process = now
                try:
                    source = await asyncio.to_thread(speech_engine.transcribe_pcm16, chunk)
                    if source:
                        translated = await asyncio.to_thread(translate_text, source)
                        item = Transcript(conversation_id=conversation_id, source_text=source, translated_text=translated)
                        db.add(item)
                        conv.updated_at = datetime.now(timezone.utc)
                        db.commit()
                        await websocket.send_json({
                            "type": "final", "id": item.id,
                            "source_text": source, "translated_text": translated,
                            "created_at": item.created_at.isoformat()
                        })
                except Exception as exc:
                    log.exception("Audio processing failed")
                    await websocket.send_json({"type": "error", "message": str(exc)})
        if audio_buffer:
            try:
                source = await asyncio.to_thread(speech_engine.transcribe_pcm16, bytes(audio_buffer))
                if source:
                    translated = await asyncio.to_thread(translate_text, source)
                    item = Transcript(conversation_id=conversation_id, source_text=source, translated_text=translated)
                    db.add(item)
                    db.commit()
                    await websocket.send_json({"type": "final", "id": item.id, "source_text": source, "translated_text": translated})
            except Exception:
                log.exception("Final audio flush failed")
    except WebSocketDisconnect:
        pass
    finally:
        db.close()

app.mount("/static", StaticFiles(directory="app/static"), name="static")

@app.get("/")
def index():
    return FileResponse("app/static/index.html")
