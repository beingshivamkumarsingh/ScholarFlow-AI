# ScholarFlow AI

**An AI-powered academic workspace for document-grounded research, study materials, and essay feedback.**

**Live application:** https://scholarflow-ai-singapore.onrender.com

ScholarFlow AI helps students organize academic documents, ask questions grounded in their uploaded sources, generate study resources, and improve their writing through AI-assisted feedback.

## Features

- Upload multiple PDF, DOCX, and TXT documents.
- Extract document text and retain PDF page references.
- Search relevant document chunks using BM25 retrieval.
- Ask questions across uploaded documents with source-grounded answers.
- Generate summaries, flashcards, and multiple-choice quizzes.
- Evaluate essays using general, IELTS-style, TOEFL-style, or custom writing focuses.
- Manage uploaded documents and workspace content.
- Responsive interface with dark appearance and text exports.
- Persistent workspace and document metadata using PostgreSQL.
- Optional Groq API integration for AI-generated responses.

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | HTML5, CSS3, JavaScript |
| Backend | Python 3.11, FastAPI |
| Database | Neon PostgreSQL |
| Retrieval | BM25 |
| Document processing | pypdf, python-docx |
| AI generation | Groq API |
| Server | Uvicorn |
| Deployment | Render |

## Live Deployment

The application is deployed on Render in the Singapore region.

- **Application:** https://scholarflow-ai-singapore.onrender.com
- **Health check:** https://scholarflow-ai-singapore.onrender.com/health
- **API documentation:** https://scholarflow-ai-singapore.onrender.com/docs

## Application Screenshots

### Dashboard

![ScholarFlow AI Dashboard](docs/screenshots/dashboard.png)

### Research Chat

![ScholarFlow AI Research Chat](docs/screenshots/research-chat.png)

### My Documents

![ScholarFlow AI My Documents](docs/screenshots/my-documents.png)

## Run Locally (Windows PowerShell)

### 1. Clone the repository

```powershell
git clone https://github.com/beingshivamkumarsingh/ScholarFlow-AI.git
cd ScholarFlow-AI
```

### 2. Create and activate a virtual environment

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

```powershell
Copy-Item .env.example .env
```

Configure the required values in your local `.env` file.

### 5. Start the application

```powershell
python -m uvicorn app:app --reload
```

Open:

http://127.0.0.1:8000

Interactive API documentation:

http://127.0.0.1:8000/docs

## Environment Variables

Configure these variables in your local environment or Render dashboard.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Neon PostgreSQL connection string |
| `SECRET_KEY` | Secure session signing key |
| `GROQ_API_KEY` | Optional Groq API authentication |
| `GROQ_MODEL` | Groq model selection |

Never commit `.env` files, database credentials, API keys, or secret keys to GitHub.

## Database and Persistence

ScholarFlow AI uses Neon PostgreSQL to persist workspace and document metadata.

- Workspace records are stored in PostgreSQL.
- Document metadata and extracted content are persisted.
- PostgreSQL JSONB is used for structured document data.
- Original uploaded file bytes are not stored in the database.

## Deployment

The project is deployed using a Render Web Service.

**Build command:**

```bash
pip install -r requirements.txt
```

**Start command:**

```bash
uvicorn app:app --host 0.0.0.0 --port $PORT
```

Required environment variables must be configured in the Render dashboard.

## Important Free-Hosting Limitations

- Render free services may sleep after inactivity and take time to wake up.
- Free-tier resource limits apply.
- Groq API usage is subject to current provider limits and availability.
- Neon database usage is subject to its current free-tier limits.
- Scanned or image-only PDFs require OCR, which is not currently included.
- AI-generated responses depend on the configured provider; local fallback behavior may be more limited.

## API Documentation

FastAPI automatically provides:

- Swagger UI: `/docs`
- OpenAPI schema: `/openapi.json`
- Health check: `/health`

## Run Tests

```powershell
python -m pytest -v
```

## Project Structure

```text
StudyForge-AI/
│
├── app.py
├── database.py
├── requirements.txt
├── Procfile
├── render.yaml
├── .env.example
├── README.md
│
├── docs/
│   └── screenshots/
│       ├── dashboard.png
│       ├── research-chat.png
│       └── my-documents.png
│
├── templates/
│   └── index.html
│
├── static/
│   ├── css/
│   │   └── style.css
│   └── js/
│       └── app.js
│
└── tests/
    └── test_app.py
```

---

**ScholarFlow AI** — Your personal academic workspace.
