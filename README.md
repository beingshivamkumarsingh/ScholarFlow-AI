# ScholarFlow AI

An independently branded academic workspace for document-grounded research chat, study materials, and essay feedback. The interface is built with HTML, CSS and vanilla JavaScript; the backend uses FastAPI and Python.

## Features

- Upload multiple PDF, DOCX and TXT documents.
- Extract text and retain page references for PDF sources.
- Search document chunks with a lightweight BM25 retrieval implementation (no vector database or paid embedding API).
- Ask questions across the uploaded knowledge base and view retrieved source references.
- Generate summaries, flashcards and multiple-choice quizzes.
- Evaluate essays against general, IELTS-style, TOEFL-style or custom writing focuses.
- Responsive dashboard, document management, dark appearance and text exports.
- Optional Groq API integration for generated answers and study content. The core application remains usable without an API key, using extractive/local fallbacks.

## Technology

- Frontend: HTML5, CSS3, vanilla JavaScript
- Backend: Python 3.11+, FastAPI, Uvicorn
- Document extraction: pypdf, python-docx
- Retrieval: BM25 implemented in Python
- Optional generation: Groq's OpenAI-compatible API using `requests`
- Deployment: Render free web service

## Run locally (Windows PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python app.py
```

Open http://127.0.0.1:8000. Interactive API documentation is available at http://127.0.0.1:8000/docs.

### Enable generated AI responses (optional)

The application does not require a paid API. Without a key, retrieval and local fallbacks work. To enable generated explanations, create a Groq API key if its free tier is available to your account, then set `GROQ_API_KEY` in your local environment or Render environment settings. Free-tier limits and model availability can change; do not assume unlimited usage. Never commit a real key to Git.

PowerShell for the current terminal:

```powershell
$env:GROQ_API_KEY="your-key-here"
python app.py
```

## Deploy to Render

1. Create a new, empty Git repository under your own account and upload this project. Do not upload `.env`, `.venv` or `instance/`.
2. In Render, choose **New â†’ Blueprint** and connect that repository; Render will read `render.yaml`.
3. Confirm the free web service. The blueprint generates `SECRET_KEY`. No AI API key is required; add `GROQ_API_KEY` later in Render environment settings only if you want optional generated responses.
4. Deploy and open the generated `onrender.com` address.

You can alternatively create a **Web Service** manually with build command `pip install -r requirements.txt` and start command `uvicorn app:app --host 0.0.0.0 --port $PORT`.

## Important free-hosting limitations

- Render's free web services may sleep when idle and can take time to wake up.
- The free filesystem is ephemeral. Uploaded documents are not durable across restarts/redeploys, and this starter app keeps each active workspace in process memory. One worker is configured intentionally. For durable multi-user production use, add persistent storage and a database; those may incur costs or have separate free-tier limits.
- The app limits each upload to 12 MB by default. FastAPI validates request payloads and file form data. Configure `MAX_FILE_MB` if appropriate.
- Scanned/image-only PDFs need OCR; this project currently extracts selectable PDF text only.
- The local fallback is extractive and heuristic. For more natural generated answers and essay feedback, configure the optional provider and respect its current usage limits.

## API documentation

FastAPI automatically publishes interactive Swagger documentation at `/docs` and an OpenAPI schema at `/openapi.json`. Request validation is handled with Pydantic models.

## Tests

```powershell
python -m pytest -q
```

## Project structure

```text
scholarflow-ai/
â”œâ”€â”€ app.py
â”œâ”€â”€ requirements.txt
â”œâ”€â”€ Procfile
â”œâ”€â”€ render.yaml
â”œâ”€â”€ .env.example
â”œâ”€â”€ templates/
â”‚   â””â”€â”€ index.html
â”œâ”€â”€ static/
â”‚   â”œâ”€â”€ css/style.css
â”‚   â””â”€â”€ js/app.js
â””â”€â”€ tests/test_app.py
```

## Branding and source cleanup

The uploaded starter contained third-party AI framework references, externally hosted image assets, a repository architecture image, and an unrelated insurance-claims paragraph in its academic documentation. This rewrite removes those assets and dependencies, uses a new ScholarFlow AI identity, and keeps the product scope consistently academic.

No personal author name is intentionally included in the new app UI or project documentation. Add your own name only where you personally want to claim authorship, and review the final repository history before publishing. This is a substantial independent rewrite of the uploaded starter, not a claim that the initial concept or source material never existed.

