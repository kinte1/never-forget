MEMORY_FILE = "data/memories.json"
import json
from pathlib import Path
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity


model = None


def get_model():
    global model

    if model is None:
        model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

    return model


def create_embedding(text):
    return get_model().encode(text).tolist()


def load_memories():
    memory_path = Path(MEMORY_FILE)
    memory_path.parent.mkdir(parents=True, exist_ok=True)

    if not memory_path.exists():
        memory_path.write_text("[]", encoding="utf-8")

    with memory_path.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_memory(memory):
    memories = load_memories()

    for existing_memory in memories:
        if existing_memory["text"].strip().lower() == memory.strip().lower():
            return False

    embedding = create_embedding(memory)
    memories.append({"text": memory, "embedding": embedding})

    with open(MEMORY_FILE, "w") as file:
        json.dump(memories, file, indent=4)

    return True


def find_memory(question, limit=3):
    if limit <= 0:
        raise ValueError("limit must be greater than 0")
    memories = load_memories()
    question_embedding = create_embedding(question)

    results = []

    for memory in memories:
        memory_embedding = memory["embedding"]

        score = cosine_similarity(
            [question_embedding],
            [memory_embedding]
        )[0][0]

        results.append((score, memory["text"]))

    results.sort(reverse=True)

    return results[:limit]
