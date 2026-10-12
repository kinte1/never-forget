
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from memory_store import find_memory, save_memory


app = FastAPI(title="Never-Forget API")

app.mount("/static", StaticFiles(directory="static"), name="static")


class MemoryRequest(BaseModel):
    text: str


class SearchRequest(BaseModel):
    question: str
    limit: int = Field(default=3, ge=1, le=10)


@app.get("/")
def home():
    from fastapi.responses import FileResponse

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

    # Split common combined questions into separate searches.
    # Example: "Where is my phone and where is my charger?"
    # becomes two searches.
    parts = [
        part.strip(" ,?.!;")
        for part in question.split(" and ")
        if part.strip(" ,?.!;")
    ]

    # If the question doesn't contain " and ", search it normally.
    if not parts:
        parts = [question]

    # Store each memory once, keeping its highest similarity score.
    best_results = {}

    for part in parts:
        results = find_memory(part, limit=10)

        for score, text in results:
            if score < 0.5:
                continue

            if (
                text not in best_results
                or score > best_results[text]
            ):
                best_results[text] = score

    # Rank combined results by similarity, highest first.
    ranked_results = sorted(
        best_results.items(),
        key=lambda item: item[1],
        reverse=True,
    )

    ranked_results = ranked_results[:request.limit]

    return {
        "question": question,
        "results": [
            {
                "score": float(score),
                "text": text,
            }
            for text, score in ranked_results
        ],
    }
