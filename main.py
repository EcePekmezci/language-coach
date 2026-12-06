"""FastAPI backend for the local Language Coach application."""

from __future__ import annotations

import json
import os
import hashlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from config import (
    LANGUAGES,
    LEVELS,
    LIVE_MODEL,
    LIVE_VOICE,
    SUMMARY_MODEL,
    build_coach_instructions,
    build_live_greeting,
)

ROOT = Path(__file__).parent
STATIC_DIR = ROOT / "static"
DATA_DIR = ROOT / "data"
FLASHCARDS_PATH = DATA_DIR / "flashcards.json"
PROGRESS_PATH = DATA_DIR / "progress.json"

load_dotenv(ROOT / ".env")

app = FastAPI(title="Language Coach")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/assets", StaticFiles(directory=ROOT / "assets"), name="assets")


class SessionRequest(BaseModel):
    language: str = Field(..., min_length=1)
    level: str = Field(..., min_length=1)


class LiveSessionRequest(SessionRequest):
    sdp: str = Field(..., min_length=1, max_length=100_000)


class TranscriptTurn(BaseModel):
    speaker: str
    text: str = Field(..., min_length=1, max_length=5000)


class SummaryRequest(SessionRequest):
    transcript: list[TranscriptTurn] = Field(..., min_length=1, max_length=300)


class ChallengeCompletionRequest(SessionRequest):
    pass


SUMMARY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["mistakes", "flashcards"],
    "properties": {
        "mistakes": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["original", "corrected", "explanation"],
                "properties": {
                    "original": {"type": "string"},
                    "corrected": {"type": "string"},
                    "explanation": {"type": "string"},
                },
            },
        },
        "flashcards": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["word", "meaning", "example_sentence"],
                "properties": {
                    "word": {"type": "string"},
                    "meaning": {"type": "string"},
                    "example_sentence": {"type": "string"},
                },
            },
        },
    },
}


def validate_choice(language: str, level: str) -> None:
    if language not in LANGUAGES:
        allowed = ", ".join(LANGUAGES)
        raise HTTPException(400, f"Unsupported language '{language}'. Choose one of: {allowed}.")
    if level not in LEVELS:
        allowed = ", ".join(LEVELS)
        raise HTTPException(400, f"Unsupported level '{level}'. Choose one of: {allowed}.")


def api_key_or_error() -> str:
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(
            503,
            "OPENAI_API_KEY is missing. Copy .env.example to .env and add a valid key.",
        )
    return key


@app.get("/")
@app.get("/flashcards")
@app.get("/progress")
@app.get("/challenge")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/config")
async def public_config() -> dict[str, Any]:
    """Only non-sensitive configuration required to render choices."""
    return {"languages": LANGUAGES, "levels": LEVELS}


@app.get("/session")
async def session_requires_choices() -> None:
    raise HTTPException(400, "Start a session by sending valid language and level choices to POST /session.")


@app.post("/session")
async def create_session(request: LiveSessionRequest) -> dict[str, Any]:
    validate_choice(request.language, request.level)
    api_key = api_key_or_error()
    payload = {
        "session": {
            "model": LIVE_MODEL,
            "instructions": build_coach_instructions(request.language, request.level),
            "audio": {"output": {"voice": LIVE_VOICE}},
            "delegation": {"type": "client"},
            "input": [{
                "type": "message",
                "role": "developer",
                "content": [{"type": "input_text", "text": build_live_greeting(request.language, request.level)}],
            }],
        },
        "transport": {"type": "webrtc", "sdp": request.sdp},
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                "https://api.openai.com/v1/live/sessions",
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
            )
        if response.is_error:
            raise HTTPException(502, "GPT-Live session creation failed. Check your API key and GPT-Live access.")
        live_session = response.json()
        answer_sdp = live_session.get("transport", {}).get("sdp")
        session_id = live_session.get("session", {}).get("id")
        if not answer_sdp or not session_id:
            raise HTTPException(502, "GPT-Live session creation failed: OpenAI returned no SDP answer.")
        # Unified WebRTC flow: only the SDP answer and opaque session ID reach the browser.
        return {
            "sdp": answer_sdp,
            "session_id": session_id,
            "model": LIVE_MODEL,
        }
    except httpx.HTTPError as error:
        raise HTTPException(502, "GPT-Live session creation failed because OpenAI could not be reached.") from error


def build_summary_prompt(request: SummaryRequest) -> str:
    transcript = "\n".join(f"{turn.speaker}: {turn.text}" for turn in request.transcript)
    level_note = {
        "beginner": "Use very simple, brief explanations and select only essential, useful words.",
        "intermediate": "Use clear explanations, practical vocabulary, and a few useful everyday words.",
        "advanced": "Include register, idiom, collocation, or native-like phrasing notes when relevant.",
    }[request.level]
    return f"""Analyze this {request.level}-level {request.language} language-practice transcript.
Return only the requested structured data. Include genuine learner mistakes, not coach turns.
For flashcards, choose useful new or difficult {request.language} words/phrases from the session.
{level_note}

Transcript:
{transcript}
"""


def save_flashcards(cards: list[dict[str, str]], language: str, level: str) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, Any]] = []
    if FLASHCARDS_PATH.exists():
        try:
            loaded = json.loads(FLASHCARDS_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                existing = loaded
        except (json.JSONDecodeError, OSError):
            existing = []

    seen = {(item.get("word", "").lower(), item.get("language"), item.get("level")) for item in existing}
    for card in cards:
        key = (card["word"].lower(), language, level)
        if key not in seen:
            existing.append({
                **card,
                "language": language,
                "level": level,
                "saved_at": datetime.now(timezone.utc).isoformat(),
            })
            seen.add(key)
    FLASHCARDS_PATH.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")


def local_day() -> date:
    """Use the machine's local day for streaks and the daily challenge."""
    return datetime.now().astimezone().date()


def load_progress_events() -> list[dict[str, Any]]:
    if not PROGRESS_PATH.exists():
        return []
    try:
        loaded = json.loads(PROGRESS_PATH.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_progress_events(events: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PROGRESS_PATH.write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")


def record_session_progress(request: SummaryRequest, result: dict[str, Any]) -> None:
    events = load_progress_events()
    events.append({
        "kind": "session",
        "day": local_day().isoformat(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "language": request.language,
        "level": request.level,
        "mistakes": len(result["mistakes"]),
        "flashcards": len(result["flashcards"]),
    })
    save_progress_events(events)


CHALLENGE_TOPICS: dict[str, list[tuple[str, str, str]]] = {
    "beginner": [
        ("Introduce yourself", "Say three short sentences about yourself in {language}."),
        ("Daily life", "Describe one part of your day in {language}: morning, food, work, or a hobby."),
        ("Ask a question", "Ask your coach one simple question in {language}."),
    ],
    "intermediate": [
        ("Tell a small story", "Describe a recent plan, experience, or recommendation in {language}."),
        ("Give an opinion", "Share an opinion and one reason for it in {language}."),
        ("Keep it going", "Ask a natural follow-up question in {language}."),
    ],
    "advanced": [
        ("Take a position", "Make a nuanced point about culture, work, or a current topic in {language}."),
        ("Add colour", "Support it with an example, contrast, or concession in {language}."),
        ("Challenge yourself", "Use one idiom or precise connector, then ask a probing follow-up question in {language}."),
    ],
}


def daily_challenge(language: str, level: str, day: date | None = None) -> dict[str, Any]:
    selected_day = day or local_day()
    topics = CHALLENGE_TOPICS[level]
    digest = hashlib.sha256(f"{selected_day.isoformat()}:{language}:{level}".encode()).digest()
    offset = digest[0] % len(topics)
    rotated = topics[offset:] + topics[:offset]
    return {
        "date": selected_day.isoformat(),
        "date_label": selected_day.strftime("%A, %d %B"),
        "title": "Today's speaking sprint",
        "intro": f"Spend around three minutes speaking {language}. Keep it light, then mark it complete.",
        "tasks": [{"title": title, "prompt": prompt.format(language=language)} for title, prompt in rotated],
    }


@app.post("/summary")
async def create_summary(request: SummaryRequest) -> dict[str, Any]:
    validate_choice(request.language, request.level)
    api_key = api_key_or_error()
    try:
        client = AsyncOpenAI(api_key=api_key)
        response = await client.responses.create(
            model=SUMMARY_MODEL,
            input=build_summary_prompt(request),
            text={
                "format": {
                    "type": "json_schema",
                    "name": "language_coach_summary",
                    "strict": True,
                    "schema": SUMMARY_SCHEMA,
                }
            },
        )
        result = json.loads(response.output_text)
        save_flashcards(result["flashcards"], request.language, request.level)
        record_session_progress(request, result)
        return result
    except json.JSONDecodeError as error:
        raise HTTPException(502, "Summary generation returned invalid data. Please try again.") from error
    except Exception as error:  # Do not expose provider details or credentials to the browser.
        raise HTTPException(502, "Summary generation failed. Check your API key and try again.") from error


@app.get("/flashcards-data")
async def list_flashcards(language: str | None = None, level: str | None = None) -> dict[str, Any]:
    if language is not None and language not in LANGUAGES:
        raise HTTPException(400, f"Unsupported language '{language}'.")
    if level is not None and level not in LEVELS:
        raise HTTPException(400, f"Unsupported level '{level}'.")
    cards: list[dict[str, Any]] = []
    if FLASHCARDS_PATH.exists():
        try:
            cards = json.loads(FLASHCARDS_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            cards = []
    cards = [card for card in cards if (language is None or card.get("language") == language)
             and (level is None or card.get("level") == level)]
    return {"flashcards": cards}


@app.get("/daily-challenge")
async def get_daily_challenge(language: str, level: str) -> dict[str, Any]:
    validate_choice(language, level)
    challenge = daily_challenge(language, level)
    events = load_progress_events()
    challenge["completed"] = any(
        event.get("kind") == "challenge"
        and event.get("day") == challenge["date"]
        and event.get("language") == language
        and event.get("level") == level
        for event in events
    )
    return challenge


@app.post("/daily-challenge/complete")
async def complete_daily_challenge(request: ChallengeCompletionRequest) -> dict[str, bool]:
    validate_choice(request.language, request.level)
    day = local_day().isoformat()
    events = load_progress_events()
    exists = any(
        event.get("kind") == "challenge"
        and event.get("day") == day
        and event.get("language") == request.language
        and event.get("level") == request.level
        for event in events
    )
    if not exists:
        events.append({
            "kind": "challenge",
            "day": day,
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "language": request.language,
            "level": request.level,
        })
        save_progress_events(events)
    return {"completed": True}


@app.get("/progress-data")
async def progress_data() -> dict[str, Any]:
    events = load_progress_events()
    today = local_day()
    activity_days = {event.get("day") for event in events if isinstance(event.get("day"), str)}

    streak = 0
    cursor = today
    while cursor.isoformat() in activity_days:
        streak += 1
        cursor -= timedelta(days=1)

    chart_days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    activity = [{
        "day": chart_day.isoformat(),
        "count": sum(event.get("day") == chart_day.isoformat() for event in events),
    } for chart_day in chart_days]

    week_start = today - timedelta(days=today.weekday())
    weekly_days = {
        event.get("day") for event in events
        if isinstance(event.get("day"), str) and event["day"] >= week_start.isoformat()
    }
    weekly_goal = 5
    total_sessions = sum(event.get("kind") == "session" for event in events)
    flashcards = load_flashcards_for_progress()
    recent = []
    for event in reversed(events[-5:]):
        if event.get("kind") == "challenge":
            recent.append({
                "label": f"Daily challenge · {event.get('language', 'Language practice')}",
                "detail": f"{event.get('level', 'practice').title()} level completed",
            })
        else:
            word_count = event.get("flashcards", 0)
            recent.append({
                "label": f"Conversation · {event.get('language', 'Language practice')}",
                "detail": f"{event.get('level', 'practice').title()} · {word_count} new word{'s' if word_count != 1 else ''} saved",
            })
    return {
        "streak": streak,
        "total_sessions": total_sessions,
        "words_learned": len(flashcards),
        "activity": activity,
        "recent": recent,
        "weekly_progress": {
            "completed": len(weekly_days),
            "goal": weekly_goal,
            "remaining": max(weekly_goal - len(weekly_days), 0),
        },
    }


def load_flashcards_for_progress() -> list[dict[str, Any]]:
    if not FLASHCARDS_PATH.exists():
        return []
    try:
        loaded = json.loads(FLASHCARDS_PATH.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, list) else []
    except (json.JSONDecodeError, OSError):
        return []
