from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from memory_store import save_memory, find_memory

app = FastAPI(
    title="Never-Forget API",
    description="Save and retrieve personal memories.",
    version="1.0.0",
)
app.mount("/static", StaticFiles(directory="static"), name="static")

class MemoryRequest(BaseModel):
    text: str



class SearchRequest(BaseModel):
    question: str
    limit: int = 3


@app.get("/")
def home():
    return FileResponse("static/index.html")


@app.post("/memories")
def create_memory(request: MemoryRequest):
    memory = request.text.strip()

    if not memory:
        raise HTTPException(
            status_code=400,
            detail="Memory cannot be empty.",
        )

    saved = save_memory(memory)

    if not saved:
        return {
            "message": "Memory already exists.",
            "saved": False,
        }

    return {
        "message": "Memory saved successfully.",
        "saved": True,
    }


@app.post("/search")
def search_memories(request: SearchRequest):
    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=400,
            detail="Search question cannot be empty.",
        )

    if not 1 <= request.limit <= 10:
        raise HTTPException(
            status_code=400,
            detail="Limit must be between 1 and 10.",
        )



    results = find_memory(question, limit=request.limit)

    # Only return memories with a similarity score of 0.5 or higher
    filtered_results = [
        (score, text)
        for score, text in results
        if score >= 0.5
    ]

    return {
        "question": question,
        "results": [
            {"score": float(score), "text": text}
            for score, text in filtered_results
        ],
    }

