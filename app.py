"""Local browser interface for the AI CUP guided teaching assistant."""

from threading import RLock
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from tutor import LOG_DIR, MODEL, ROOT, STAGES, Tutor, append_event, public_state, read_events, status

app = FastAPI(title="AI CUP Guided TA")
app.mount("/assets", StaticFiles(directory=ROOT / "web"), name="assets")
tutor = Tutor()
lock = RLock()
Stage = Literal["task", "data", "modeling", "submission", "review"]


class StageInput(BaseModel):
    stage: Stage = "task"


class Question(StageInput):
    idea: str = Field(min_length=1, max_length=800)
    question: str = Field(min_length=1, max_length=1200)


class Hint(BaseModel):
    idea: str = Field(min_length=1, max_length=800)


def log_path(session_id):
    path = LOG_DIR / f"{session_id}.jsonl"
    if not path.is_file():
        raise HTTPException(404, "找不到這份對話。")
    return path


@app.get("/")
def home():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/api/status")
def model_status():
    return {"ready": status(), "model": MODEL, "stages": STAGES}


@app.post("/api/sessions")
def create_session(body: StageInput):
    session_id = str(uuid4())
    with lock:
        initial = append_event(LOG_DIR / f"{session_id}.jsonl", {
            "event": "session", "purpose": "student", "session_id": session_id, "stage": body.stage,
        }, create=True)
    return public_state([initial])


@app.get("/api/sessions/{session_id}")
def view_session(session_id: UUID):
    with lock:
        return public_state(read_events(log_path(session_id)))


@app.get("/api/sessions/{session_id}/log")
def download_log(session_id: UUID):
    with lock:
        path = log_path(session_id)
        return FileResponse(path, media_type="application/x-ndjson", filename=f"aicup-{session_id}.jsonl")


@app.post("/api/sessions/{session_id}/new")
def new_question(session_id: UUID, body: StageInput):
    with lock:
        path = log_path(session_id)
        events = read_events(path)
        event = append_event(path, {"event": "new_question", "stage": body.stage, "tier": 1})
        return public_state([*events, event])


def record_reply(path, events, stage, tier, question, idea, previous=None):
    if not question.strip() or not idea.strip():
        raise HTTPException(422, "請先填寫你的想法和問題。")
    event = "answer" if tier == 1 else "hint"
    common = {"stage": stage, "tier": tier, "question": question, "idea": idea}
    try:
        result = tutor.reply(stage, tier, question, idea, previous=previous)
    except RuntimeError as error:
        append_event(path, {"event": "model_error", "attempt": event, **common})
        raise HTTPException(503, str(error)) from error
    item = append_event(path, {"event": event, **common, **result})
    return public_state([*events, item])


@app.post("/api/sessions/{session_id}/ask")
def ask(session_id: UUID, body: Question):
    with lock:
        path = log_path(session_id)
        events = read_events(path)
        if public_state(events)["turns"]:
            raise HTTPException(409, "請先按「新問題」，或使用「更多提示」繼續這個問題。")
        return record_reply(path, events, body.stage, 1, body.question.strip(), body.idea.strip())


@app.post("/api/sessions/{session_id}/hint")
def hint(session_id: UUID, body: Hint):
    with lock:
        path = log_path(session_id)
        events = read_events(path)
        state = public_state(events)
        if not state["turns"] or state["tier"] == 3:
            raise HTTPException(409, "此問題目前沒有可追加的提示層級。")
        previous = state["turns"][-1]
        return record_reply(path, events, previous["stage"], previous["tier"] + 1,
                            previous["question"], body.idea.strip(), previous["answer"])
