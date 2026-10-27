# Never-Forget

Never-Forget is an AI-powered personal memory and productivity assistant prototype. It addresses two everyday problems: important details are easy to forget, and plans are easy to lose track of. The project brings text memory capture and semantic retrieval together with basic reminder management in one local web app.

This is a single-user prototype, not a hosted or production-ready service. It stores data in local JSON files and does not send scheduled reminder notifications.

## Current features

- Save text memories and prevent case-insensitive duplicates.
- Search saved memories by meaning using text embeddings and cosine similarity.
- Create reminders with a title, optional details, and a future date and time.
- List, complete, and delete reminders.
- View completed reminders and choose how long they are retained: 7, 14, 30, 60, or 90 days. The default is 30 days; expired completed entries are removed during cleanup.
- Try a manual desktop notification from the browser. This only tests browser notifications; it does not deliver reminders when they are due.
- Enter memories using browser speech recognition where supported. Voice input depends on browser support and configuration.

## Technology stack

- Python, FastAPI, and Uvicorn
- HTML, CSS, and JavaScript
- Sentence Transformers with `sentence-transformers/all-MiniLM-L6-v2`
- scikit-learn cosine similarity
- PyTorch, required by the sentence-transformer stack
- JSON files for memory, reminder, and reminder-settings storage

## Architecture

The browser frontend sends same-origin requests to FastAPI. The API delegates memory operations to `memory_store.py` and reminder operations to `reminder_store.py`. Memory text and its embedding are stored together; searches embed the query, compare it with saved embeddings using cosine similarity, and return the highest-scoring text matches. The app does not use a generative language model to compose answers.

```mermaid
flowchart LR
    Browser[HTML, CSS, JavaScript] -->|HTTP requests| API[FastAPI]
    API --> Memory[memory_store.py]
    API --> Reminder[reminder_store.py]
    Memory --> MemoryJSON[(data/memories.json)]
    Memory -->|creates text embeddings| Model[Sentence Transformer model]
    Memory -->|compares embeddings in find_memory| Similarity[scikit-learn cosine similarity]
    Reminder --> ReminderJSON[(data/reminders.json)]
    Reminder --> SettingsJSON[(data/reminder_settings.json)]
```

Reminder retention updates use atomic file replacement and a recovery journal. The store uses a process-local lock; it does not coordinate multiple server processes.

## Requirements and setup

Use a Python version compatible with the pinned dependencies in `requirements.txt`; the repository does not declare a supported Python-version range. The requirements include a large ML dependency stack and NVIDIA/CUDA-related packages. Installation may therefore be large or platform-dependent. A clean CPU-only installation has not been verified.

From the repository root, create and activate a virtual environment, then install the pinned dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

On Windows PowerShell, activate the environment with:

```powershell
.venv\Scripts\Activate.ps1
```

The sentence-transformer model may be downloaded the first time a memory is saved or searched. That first use may need network access and local disk space for the model cache. No API key is configured or required by the current application code.

## Running the application

Start the web app from the repository root:

```bash
uvicorn api:app --reload
```

Open `http://127.0.0.1:8000` in a browser. The development server's default address is local to the machine unless you explicitly configure a different bind address. No public deployment is provided.

A separate command-line memory interface is available with:

```bash
python app.py
```

## Running tests

Run the Python test suite with:

```bash
python3 -m unittest discover -s tests -v
```

The latest observed result was 37 passing tests. Coverage includes reminder-store validation, retention, transaction recovery, and thread synchronization; API endpoint tests use stubs; and memory-store tests cover JSON initialization and loading. There are no genuine HTTP integration tests, frontend tests, or semantic-search quality evaluation. The memory-store tests stub the ML packages rather than testing embedding generation.

## Data storage and privacy

Application data is written as JSON under `data/`:

- `data/memories.json` stores memory text and embeddings.
- `data/reminders.json` stores reminders, including completion state and timestamps.
- `data/reminder_settings.json` stores the completed-reminder retention period.

The `data/` directory is excluded by `.gitignore`, which helps keep local data out of Git. This is not an access-control or confidentiality measure. The JSON files are not encrypted by the application, and there is no authentication or per-user isolation. Anyone who can read the local files—or reach an unauthenticated shared instance—may be able to access its data. Backups are not configured.

Voice entry uses the browser's Speech Recognition API. Audio handling depends on the browser implementation; the application does not provide or guarantee local-only speech recognition.

## Known limitations

- This is a local, single-user prototype using JSON files rather than a database.
- There is no authentication, authorization, or per-user data isolation.
- Reminders are stored and displayed, but no scheduler or automatic due-time notification delivery is implemented.
- Voice input and the manual desktop-notification test depend on browser support and permissions.
- Automated coverage does not include genuine HTTP integration, browser behavior, or search relevance evaluation.
- Reminder synchronization is process-local. Filesystem and platform behavior affect crash durability; tests exercise simulated failures, not hardware-level power-loss guarantees.
- No public deployment or cross-device access is configured.
- The dependency set is large and includes GPU/CUDA-related packages; installation portability has not been established.

## Roadmap

These are future goals, not current features:

1. Add genuine API integration tests and frontend tests.
2. Simplify and verify installation and dependency management across supported platforms.
3. Evaluate semantic search with a documented dataset and measurable relevance metrics.
4. Implement reliable reminder scheduling and delivery, including timezone handling, retries, and monitoring.
5. Add authentication and per-user isolation.
6. Move to suitable persistent database storage and establish backup and restore procedures.
7. Add secure hosting and cross-device access after the security and reliability foundations are in place.

## Screenshots and demo

Screenshots or a verified live demo will be added later. No public demo is currently available.
