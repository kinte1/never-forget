
from datetime import datetime

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from memory_store import find_memory, save_memory
from reminder_store import (
    ALLOWED_RETENTION_DAYS,
    InvalidRetentionValue,
    complete_reminder,
    create_reminder,
    delete_reminder,
    get_reminders,
    get_retention_days,
    set_retention_days,
)


app = FastAPI(title="Never-Forget API")

app.mount("/static", StaticFiles(directory="static"), name="static")


class MemoryRequest(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    limit: int = Field(default=3, ge=1, le=10)


class ReminderRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    details: str = Field(default="", max_length=2000)
    remind_at: str


class ReminderSettingsRequest(BaseModel):
    retention_days: int


@app.get("/")
def home():
    return FileResponse("static/index.html")


@app.post("/memories")
def create_memory_endpoint(request: MemoryRequest):
    memory = request.text.strip()

    if not memory:
        raise HTTPException(
            status_code=400,
            detail="Memory cannot be empty.",
        )

    saved = save_memory(memory)

    if not saved:
        return {
            "saved": False,
            "message": "This memory already exists.",
        }

    return {
        "saved": True,
        "message": "Memory saved successfully.",
    }


@app.post("/search")
def search_memories(request: SearchRequest):
    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=400,
            detail="Search question cannot be empty.",
        )

    parts = [
        part.strip(" ,?.!;")
        for part in question.split(" and ")
        if part.strip(" ,?.!;")
    ]

    if not parts:
        parts = [question]

    best_results = {}

    for part in parts:
        results = find_memory(part, limit=10)

        for score, text in results:
            if score < 0.5:
                continue

            if text not in best_results or score > best_results[text]:
                best_results[text] = score

    ranked_results = sorted(
        best_results.items(),
        key=lambda item: item[1],
        reverse=True,
    )[:request.limit]

    return {
        "question": question,
        "results": [
            {"score": float(score), "text": text}
            for text, score in ranked_results
        ],
    }


@app.post("/reminders", status_code=201)
def create_reminder_endpoint(request: ReminderRequest):
    title = request.title.strip()
    details = request.details.strip()

    if not title:
        raise HTTPException(
            status_code=400,
            detail="Reminder title cannot be empty.",
        )

    try:
        remind_at = datetime.fromisoformat(
            request.remind_at.replace("Z", "+00:00")
        )
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Enter a valid reminder date and time.",
        )

    if remind_at.tzinfo is None or remind_at.utcoffset() is None:
        raise HTTPException(
            status_code=400,
            detail="The reminder date must include a timezone.",
        )

    if remind_at <= datetime.now().astimezone():
        raise HTTPException(
            status_code=400,
            detail="Choose a date and time in the future.",
        )

    reminder = create_reminder(
        title=title,
        details=details,
        remind_at=remind_at.isoformat(),
    )

    return {
        "message": "Reminder created successfully.",
        "reminder": reminder,
    }


@app.get("/reminders")
def list_reminders_endpoint():
    reminders = get_reminders()

    return {
        "count": len(reminders),
        "reminders": reminders,
    }


@app.patch("/reminders/{reminder_id}/complete")
def complete_reminder_endpoint(reminder_id: str):
    reminder = complete_reminder(reminder_id)

    if reminder is None:
        raise HTTPException(
            status_code=404,
            detail="Reminder not found.",
        )

    return {
        "message": "Reminder marked as completed.",
        "reminder": reminder,
    }


@app.delete("/reminders/{reminder_id}")
def delete_reminder_endpoint(reminder_id: str):
    deleted = delete_reminder(reminder_id)

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Reminder not found.",
        )

    return {
        "message": "Reminder deleted successfully.",
    }


@app.get("/reminder-settings")
def get_reminder_settings_endpoint():
    try:
        return {
            "retention_days": get_retention_days(),
            "allowed_retention_days": list(ALLOWED_RETENTION_DAYS),
        }
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail="Unable to access reminder settings.",
        ) from error


@app.put("/reminder-settings")
def update_reminder_settings_endpoint(
    request: ReminderSettingsRequest,
):
    try:
        retention_days = set_retention_days(request.retention_days)
    except InvalidRetentionValue as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail="Unable to update reminder settings.",
        ) from error

    return {
        "message": "Reminder retention settings updated successfully.",
        "retention_days": retention_days,
    }
