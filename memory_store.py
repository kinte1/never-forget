MEMORY_FILE = "data/memories.json"
import json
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
     with open(MEMORY_FILE, "r") as file:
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


def find_memory(question):
    memories = load_memories()
    question_embedding = create_embedding(question)

    best_memory = None
    best_score = -1

    for memory in memories:
        memory_embedding = memory["embedding"]

        score = cosine_similarity(
            [question_embedding],
            [memory_embedding]
        )[0][0]

        if score > best_score:
            best_score = score
            best_memory = memory["text"]

    if best_score >= 0.5:
        return best_memory, best_score

    return None
