MEMORY_FILE = "data/memories.json"
import json


def load_memories():
     with open(MEMORY_FILE, "r") as file:
        return json.load(file)


def save_memory(memory):
    memories = load_memories()
    memories.append(memory)
    with open(MEMORY_FILE, "w") as file:
        json.dump(memories, file, indent=4)


def find_memory(question):
    memories = load_memories()
    for memory in memories:
        if question.lower() in memory.lower():
            return memory
    return None
