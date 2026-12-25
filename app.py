
"""ScholarFlow AI â€” FastAPI application."""

import json
import logging
import math
import os
import re
import time
import uuid

from collections import Counter
from pathlib import Path
from typing import Optional

import requests

from dotenv import load_dotenv
from docx import Document

from fastapi import (
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile
)

from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from pydantic import BaseModel, Field
from pypdf import PdfReader
from starlette.middleware.sessions import SessionMiddleware


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

UPLOAD_DIR = Path(
    os.getenv(
        "UPLOAD_DIR",
        BASE_DIR / "instance" / "uploads"
    )
)

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED = {".pdf", ".txt", ".docx"}

MAX_FILE_MB = int(os.getenv("MAX_FILE_MB", "12"))
MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024

GROQ_API_URL = (
    "https://api.groq.com/openai/v1/chat/completions"
)

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"

# Retrieval configuration
CHUNK_SIZE = 450
CHUNK_OVERLAP = 75

RETRIEVAL_LIMIT = 5
RELEVANCE_RATIO = 0.30
MAX_CHUNKS_PER_DOCUMENT = 3


app = FastAPI(
    title="ScholarFlow AI API",
    description=(
        "Document-grounded academic research, "
        "study materials and writing feedback."
    ),
    version="1.3.0"
)


# Set a strong random SECRET_KEY in Render environment variables.
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv(
        "SECRET_KEY",
        "local-development-secret-change-before-deploy"
    ),
    same_site="lax",
    https_only=(
        os.getenv("COOKIE_HTTPS_ONLY", "false").lower()
        == "true"
    )
)


app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "static")),
    name="static"
)


templates = Jinja2Templates(
    directory=str(BASE_DIR / "templates")
)


STOP = set(
    """
    a an the and or but if then than to of in on for from by with as
    is are was were be been being it its this that these those
    i you we they he she them our your their what which who whom
    when where why how can could should would may might will do
    does did have has had not no yes
    """.split()
)


# In-memory workspace storage.
# Note: data does not persist across server restarts.
WORKSPACES = {}


# ============================================================
# REQUEST MODELS
# ============================================================

class QuestionRequest(BaseModel):

    question: str = Field(
        min_length=1,
        max_length=4000
    )


class DocumentSelection(BaseModel):

    document_id: Optional[str] = None


class StudyMaterialRequest(BaseModel):

    kind: str = Field(
        default="flashcards",
        pattern="^(flashcards|quiz)$"
    )


# ============================================================
# TEXT PROCESSING
# ============================================================

def tokens(text: str):

    """Tokenize text for retrieval."""

    return [
        word
        for word in re.findall(
            r"[a-zA-Z0-9][a-zA-Z0-9'-]*",
            (text or "").lower()
        )
        if word not in STOP and len(word) > 1
    ]


def safe_filename(filename: str) -> str:

    """Sanitize uploaded filenames."""

    name = Path(
        filename or "document"
    ).name

    name = re.sub(
        r"[^A-Za-z0-9._-]+",
        "_",
        name
    ).strip("._")

    return name[:150] or "document"


# ============================================================
# DOCUMENT EXTRACTION
# ============================================================

def extract_file(file_storage):

    extension = Path(
        file_storage.filename or ""
    ).suffix.lower()

    if extension not in ALLOWED:

        raise ValueError(
            "Only PDF, TXT and DOCX files are supported."
        )

    name = safe_filename(
        file_storage.filename
    )

    raw = (
        file_storage.file.read()
        if hasattr(file_storage, "file")
        else file_storage.read()
    )

    if not raw:

        raise ValueError(
            "The uploaded file is empty."
        )

    if len(raw) > MAX_FILE_BYTES:

        raise ValueError(
            f"File too large. Maximum upload size is {MAX_FILE_MB} MB."
        )

    path = UPLOAD_DIR / (
        f"{uuid.uuid4().hex}_{name}"
    )

    path.write_bytes(raw)

    try:

        if extension == ".pdf":

            reader = PdfReader(str(path))

            pages = [
                {
                    "page": index + 1,
                    "text": page.extract_text() or ""
                }
                for index, page in enumerate(reader.pages)
            ]

        elif extension == ".docx":

            document = Document(str(path))

            paragraphs = [
                paragraph.text
                for paragraph in document.paragraphs
                if paragraph.text.strip()
            ]

            pages = [
                {
                    "page": 1,
                    "text": "\n".join(paragraphs)
                }
            ]

        else:

            pages = [
                {
                    "page": 1,
                    "text": raw.decode(
                        "utf-8",
                        errors="replace"
                    )
                }
            ]

    except Exception:

        path.unlink(missing_ok=True)

        raise

    extracted_text = "\n".join(
        page["text"]
        for page in pages
    ).strip()

    if len(extracted_text) < 20:

        path.unlink(missing_ok=True)

        raise ValueError(
            f"No readable text found in {name}. "
            "Scanned PDFs need OCR before they can be searched."
        )

    return {
        "id": uuid.uuid4().hex[:12],
        "name": name,
        "pages": pages,
        "characters": len(extracted_text),
        "added": int(time.time()),
        "path": str(path)
    }


# ============================================================
# CHUNKING
# ============================================================

def chunk_documents(
    docs,
    size=CHUNK_SIZE,
    overlap=CHUNK_OVERLAP
):

    """
    Split each document page into smaller overlapping chunks.

    Default:
        Chunk size: 450 words
        Overlap: 75 words
    """

    chunks = []

    step = max(1, size - overlap)

    for doc in docs:

        for page in doc["pages"]:

            words = page["text"].split()

            if not words:
                continue

            for start in range(
                0,
                len(words),
                step
            ):

                part = " ".join(
                    words[start:start + size]
                )

                if len(part.strip()) <= 35:
                    continue

                chunks.append({

                    "text": part,

                    "source": doc["name"],

                    "page": page["page"]

                })

    return chunks


# ============================================================
# IMPROVED BM25 RETRIEVAL
# ============================================================

def bm25_search(
    query,
    docs,
    limit=RETRIEVAL_LIMIT,
    relevance_ratio=RELEVANCE_RATIO
):

    """
    BM25 retrieval with:

    1. Query tokenization.
    2. Generic question-word filtering.
    3. Term-frequency scoring.
    4. Inverse document frequency.
    5. Meaningful query-term coverage.
    6. Adaptive relevance filtering.
    7. Per-document result limits.
    8. Duplicate passage prevention.
    """

    chunks = chunk_documents(docs)

    if not chunks:
        return []

    retrieval_stopwords = {

        "explain", "describe", "discuss", "tell",
        "show", "give", "write", "provide",
        "using", "uploaded", "documents", "document",
        "file", "files", "based", "according",
        "please", "question", "answer", "information",
        "content", "topic", "topics", "about",
        "what", "which", "when", "where", "who",
        "why", "how", "does", "did", "can",
        "could", "would", "should", "the", "and",
        "for", "with", "from", "into", "that",
        "this", "are", "was", "were", "is",
        "its", "their", "your", "my"

    }

    query_tokens = [

        term

        for term in tokens(query)

        if term not in retrieval_stopwords

    ]

    if not query_tokens:
        return []

    unique_query_terms = set(
        query_tokens
    )

    corpus = [

        tokens(chunk["text"])

        for chunk in chunks

    ]

    average_document_length = (

        sum(map(len, corpus))

        / max(1, len(corpus))

    )

    document_frequency = Counter(

        token

        for row in corpus

        for token in set(row)

    )

    total_documents = len(corpus)

    scores = []

    k1 = 1.5
    b = 0.75

    minimum_matches = min(

        2,

        max(
            1,
            math.ceil(
                len(unique_query_terms) * 0.25
            )
        )

    )

    for index, row in enumerate(corpus):

        frequencies = Counter(row)

        matched_terms = (

            unique_query_terms.intersection(
                frequencies.keys()
            )

        )

        if len(matched_terms) < minimum_matches:
            continue

        score = 0.0

        for term in unique_query_terms:

            if term not in frequencies:
                continue

            idf = math.log(

                1 + (

                    total_documents
                    - document_frequency[term]
                    + 0.5

                ) / (

                    document_frequency[term] + 0.5

                )

            )

            frequency = frequencies[term]

            denominator = frequency + k1 * (

                1 - b

                + b * len(row) / max(
                    average_document_length,
                    1
                )

            )

            score += (

                idf

                * (frequency * (k1 + 1))

                / denominator

            )

        if score > 0:

            item = dict(
                chunks[index]
            )

            item["score"] = round(
                score,
                4
            )

            item["matched_terms"] = len(
                matched_terms
            )

            scores.append(item)

    if not scores:
        return []

    scores.sort(

        key=lambda item: item["score"],

        reverse=True

    )

    highest_score = scores[0]["score"]

    minimum_score = (

        highest_score * relevance_ratio

    )

    relevant = [

        item

        for item in scores

        if item["score"] >= minimum_score

    ]

    selected = []

    document_counts = Counter()

    seen_chunks = set()

    for item in relevant:

        source = item["source"]

        chunk_identity = (

            source,

            item["page"],

            item["text"]

        )

        if chunk_identity in seen_chunks:
            continue

        if (

            document_counts[source]

            >= MAX_CHUNKS_PER_DOCUMENT

        ):
            continue

        selected.append(item)

        seen_chunks.add(
            chunk_identity
        )

        document_counts[source] += 1

        if len(selected) >= limit:
            break

    return selected


# ============================================================
# SOURCE PREPARATION
# ============================================================

def prepare_sources(sources):

    """Assign IDs to retrieved passages."""

    prepared = []

    for index, source in enumerate(
        sources,
        start=1
    ):

        item = dict(source)

        item["source_id"] = f"S{index}"

        prepared.append(item)

    return prepared


def build_source_context(sources):

    context_parts = []

    for source in sources:

        context_parts.append(

            f"[{source['source_id']}]\n"

            f"Filename: {source['source']}\n"

            f"Page: {source['page']}\n"

            f"Passage:\n{source['text']}"

        )

    return "\n\n".join(
        context_parts
    )


def source_metadata(sources):

    """Return unique filename/page combinations."""

    unique = {}

    for source in sources:

        key = (

            source["source"],

            source["page"]

        )

        if key not in unique:

            unique[key] = {

                "name": source["source"],

                "page": source["page"],

                "score": source["score"],

                "excerpt": source["text"][:220],

                "source_id": source["source_id"]

            }

    return list(
        unique.values()
    )


# ============================================================
# GROQ AI GENERATION
# ============================================================

def groq_generate(
    system,
    prompt,
    temperature=0.2
):

    api_key = os.getenv(
        "GROQ_API_KEY"
    )

    if not api_key:

        logging.info(
            "Groq API key not configured. Using local fallback."
        )

        return None

    model = os.getenv(
        "GROQ_MODEL",
        DEFAULT_GROQ_MODEL
    )

    try:

        response = requests.post(

            GROQ_API_URL,

            headers={

                "Authorization": f"Bearer {api_key}",

                "Content-Type": "application/json"

            },

            json={

                "model": model,

                "temperature": temperature,

                "messages": [

                    {
                        "role": "system",
                        "content": system
                    },

                    {
                        "role": "user",
                        "content": prompt
                    }

                ]

            },

            timeout=50

        )

        response.raise_for_status()

        data = response.json()

        content = (

            data.get("choices", [{}])[0]

            .get("message", {})

            .get("content", "")

        )

        if (

            not isinstance(content, str)

            or not content.strip()

        ):

            logging.warning(
                "Groq returned an empty response."
            )

            return None

        return content.strip()

    except requests.exceptions.Timeout:

        logging.warning(
            "Groq request timed out."
        )

        return None

    except requests.exceptions.HTTPError as exc:

        response = exc.response

        status_code = (

            response.status_code

            if response is not None

            else "unknown"

        )

        response_text = (

            response.text[:1000]

            if response is not None

            else str(exc)

        )

        logging.warning(

            "Groq HTTP error (%s): %s",

            status_code,

            response_text

        )

        return None

    except (

        requests.exceptions.RequestException,

        ValueError,

        KeyError

    ) as exc:

        logging.warning(
            "Groq request failed: %s",
            exc
        )

        return None


# ============================================================
# LOCAL ANSWER FALLBACK
# ============================================================

def local_answer(question, sources):

    if not sources:

        return (

            "I could not find a sufficiently relevant passage "

            "in your uploaded documents. Try using terms that "

            "appear in the document, or upload another source."

        )

    lines = []

    for source in sources[:3]:

        lines.append(

            f"From **{source['source']}**, "

            f"page {source['page']}:\n\n"

            f"{source['text'][:750].strip()}"

        )

    return (

        "I found these relevant passages in your uploaded "

        "documents. The following is an extractive response "

        "rather than an AI-generated explanation.\n\n"

        + "\n\n".join(lines)

    )


# ============================================================
# WORKSPACE MANAGEMENT
# ============================================================

def get_docs(request: Request):

    workspace_id = request.session.get(
        "workspace_id"
    )

    if not workspace_id:
        return []

    return WORKSPACES.get(
        workspace_id,
        []
    )


def save_docs(request: Request, docs):

    workspace_id = request.session.get(
        "workspace_id"
    )

    if not workspace_id:

        workspace_id = uuid.uuid4().hex

        request.session["workspace_id"] = (
            workspace_id
        )

    WORKSPACES[workspace_id] = docs


# ============================================================
# LOCAL ESSAY GRADING
# ============================================================

def grade_locally(essay, rubric):

    words = re.findall(
        r"\b[\w'-]+\b",
        essay
    )

    sentences = [

        sentence

        for sentence in re.split(
            r"[.!?]+",
            essay
        )

        if sentence.strip()

    ]

    paragraphs = [

        paragraph

        for paragraph in re.split(
            r"\n\s*\n",
            essay
        )

        if paragraph.strip()

    ]

    vocabulary_ratio = (

        len(set(
            word.lower()
            for word in words
        ))

        / max(1, len(words))

    )

    average_sentence_length = (

        len(words)

        / max(1, len(sentences))

    )

    criteria = [

        (

            "Task response",

            0.0 if len(words) < 100

            else min(9, 4 + len(words) / 180)

        ),

        (

            "Organization",

            min(

                9,

                3

                + len(paragraphs) * 0.8

                + (1 if len(sentences) > 5 else 0)

            )

        ),

        (

            "Vocabulary",

            min(9, 3 + vocabulary_ratio * 8)

        ),

        (

            "Sentence control",

            min(

                9,

                7 if 10 <= average_sentence_length <= 25

                else 5

            )

        )

    ]

    score = round(

        sum(
            value
            for _, value in criteria
        ) / len(criteria),

        1

    )

    feedback_lines = []

    for name, value in criteria:

        if value < 6:

            comment = (

                "Develop this area with specific evidence "

                "and clearer structure."

            )

        else:

            comment = (

                "A reasonable foundation; refine precision "

                "and consistency."

            )

        feedback_lines.append(

            f"- **{name}: {value:.1f}/9** â€” {comment}"

        )

    feedback = "\n".join(
        feedback_lines
    )

    return (

        f"**Estimated practice score: {score}/9**\n\n"

        f"{feedback}\n\n"

        "**Next steps**\n\n"

        "- State a clear central argument and support it with specific examples.\n"

        "- Use topic sentences to connect paragraphs.\n"

        "- Review grammar, punctuation and repeated vocabulary.\n\n"

        "*This is an automated practice estimate, not an official "
        "IELTS/TOEFL score or a substitute for a qualified assessor.*"

    )


# ============================================================
# HOME PAGE
# ============================================================

@app.get("/", response_class=HTMLResponse)
def home(request: Request):

    return templates.TemplateResponse(

        request=request,

        name="index.html",

        context={}

    )


# ============================================================
# API STATUS
# ============================================================

@app.get("/api/status")
def status(request: Request):

    docs = get_docs(request)

    return {

        "documents": [

            {

                "id": doc["id"],

                "name": doc["name"],

                "characters": doc["characters"]

            }

            for doc in docs

        ],

        "ai_enabled": bool(
            os.getenv("GROQ_API_KEY")
        )

    }


# ============================================================
# UPLOAD DOCUMENTS
# ============================================================

@app.post("/api/upload")
def upload(

    request: Request,

    files: list[UploadFile] = File(...)

):

    if not files or not any(
        file.filename
        for file in files
    ):

        raise HTTPException(

            status_code=400,

            detail="Choose at least one file."

        )

    docs = get_docs(request)

    added = []

    for uploaded_file in files:

        if not uploaded_file.filename:
            continue

        try:

            doc = extract_file(
                uploaded_file
            )

            docs.append(doc)

            added.append({

                "id": doc["id"],

                "name": doc["name"],

                "characters": doc["characters"]

            })

        except Exception as exc:

            raise HTTPException(

                status_code=400,

                detail=str(exc)

            ) from exc

    save_docs(
        request,
        docs
    )

    return {

        "message": f"Added {len(added)} document(s).",

        "documents": added,

        "total": len(docs)

    }


# ============================================================
# DELETE DOCUMENT
# ============================================================

@app.delete("/api/documents/{doc_id}")
def delete_document(

    doc_id: str,

    request: Request

):

    docs = get_docs(request)

    removed = [

        doc

        for doc in docs

        if doc["id"] == doc_id

    ]

    if not removed:

        raise HTTPException(

            status_code=404,

            detail="Document not found."

        )

    kept = [

        doc

        for doc in docs

        if doc["id"] != doc_id

    ]

    for doc in removed:

        path = doc.get("path")

        if path:

            try:

                Path(path).unlink(
                    missing_ok=True
                )

            except OSError:

                logging.warning(

                    "Could not delete uploaded file: %s",

                    path

                )

    save_docs(
        request,
        kept
    )

    return {

        "message": "Document removed.",

        "total": len(kept)

    }


# ============================================================
# DOCUMENT-GROUNDED CHAT
# ============================================================

@app.post("/api/chat")
def chat(

    payload: QuestionRequest,

    request: Request

):

    question = payload.question.strip()

    if not question:

        raise HTTPException(

            status_code=400,

            detail="Enter a question."

        )

    docs = get_docs(request)

    if not docs:

        raise HTTPException(

            status_code=400,

            detail="Upload at least one document first."

        )

    # STEP 1: Retrieve relevant passages.

    sources = bm25_search(

        query=question,

        docs=docs,

        limit=RETRIEVAL_LIMIT

    )

    # STEP 2: No relevant sources means no LLM call.

    if not sources:

        return {

            "answer": local_answer(
                question,
                []
            ),

            "sources": [],

            "generated": False

        }

    # STEP 3: Assign source IDs.

    sources = prepare_sources(
        sources
    )

    # STEP 4: Prepare source context.

    context = build_source_context(
        sources
    )

    # STEP 5: Generate grounded answer.

    generated_answer = groq_generate(

        system=(

            "You are ScholarFlow AI, an academic research "

            "and study assistant.\n\n"

            "STRICT SOURCE-GROUNDING RULES:\n"

            "1. Answer using ONLY the supplied retrieved passages.\n"

            "2. Never invent facts or document citations.\n"

            "3. Every document-supported factual claim must have "

            "a citation in this format: [filename, p. X].\n"

            "4. Use only filenames and page numbers supplied "

            "in the retrieved context.\n"

            "5. Do not cite a document that does not support "

            "the specific claim.\n"

            "6. Do not introduce unrelated documents in the "

            "Sources section.\n"

            "7. If the requested information is missing, "

            "clearly acknowledge that limitation.\n"

            "8. Clearly label illustrative examples that are "

            "not present in the documents.\n"

            "9. Do not pretend an illustrative example came "

            "from an uploaded document.\n"

            "10. Explain concepts in clear academic language.\n"

            "11. Source IDs identify passages supplied to you. "

            "Use their filename and page metadata when writing citations.\n"

            "12. If the passages are not sufficient to answer "

            "the question, do not manufacture an answer.\n"

        ),

        prompt=(

            f"STUDENT QUESTION:\n{question}\n\n"

            f"RETRIEVED DOCUMENT CONTEXT:\n{context}\n\n"

            "Write a helpful, structured answer.\n"

            "Use only information supported by the supplied "

            "passages. Include page-level citations for "

            "document-supported statements.\n\n"

            "If the passages do not answer the question, "

            "say so explicitly."

        ),

        temperature=0.2

    )

    # STEP 6: Local fallback.

    answer = (

        generated_answer

        if generated_answer

        else local_answer(
            question,
            sources
        )

    )

    # STEP 7: Return source metadata.

    return {

        "answer": answer,

        "sources": source_metadata(
            sources
        ),

        "generated": bool(
            generated_answer
        )

    }


# ============================================================
# DOCUMENT SUMMARIZATION
# ============================================================

@app.post("/api/summarize")
def summarize(

    payload: DocumentSelection,

    request: Request

):

    docs = get_docs(request)

    selected = [

        doc

        for doc in docs

        if (

            not payload.document_id

            or doc["id"] == payload.document_id

        )

    ]

    if not selected:

        raise HTTPException(

            status_code=400,

            detail="Upload or select a document first."

        )

    document_text = "\n".join(

        page["text"]

        for doc in selected

        for page in doc["pages"]

    )[:18000]

    generated_result = groq_generate(

        system=(

            "You are an academic summarization assistant. "

            "Create a structured summary with an overview, "

            "key concepts, important details and a short conclusion. "

            "Use only the supplied document text. "

            "Do not invent facts."

        ),

        prompt=(

            "Summarize the following uploaded document text:\n\n"

            f"{document_text}"

        ),

        temperature=0.2

    )

    if generated_result:

        result = generated_result

    else:

        sentences = [

            sentence.strip()

            for sentence in re.split(

                r"(?<=[.!?])\s+",

                document_text

            )

            if len(sentence.strip()) > 45

        ]

        if sentences:

            result = (

                "**Quick extractive overview**\n\n"

                + "\n\n".join(

                    f"- {sentence}"

                    for sentence in sentences[:12]

                )

            )

        else:

            result = (
                "Not enough readable text to summarize."
            )

    return {

        "result": result,

        "generated": bool(
            generated_result
        )

    }


# ============================================================
# FLASHCARDS AND QUIZZES
# ============================================================

@app.post("/api/study-material")
def study_material(

    payload: StudyMaterialRequest,

    request: Request

):

    kind = payload.kind

    docs = get_docs(request)

    if not docs:

        raise HTTPException(

            status_code=400,

            detail="Upload at least one document first."

        )

    document_text = "\n".join(

        page["text"]

        for doc in docs

        for page in doc["pages"]

    )[:16000]

    if kind == "quiz":

        prompt_instruction = (

            "Create 8 multiple-choice study questions based only "

            "on the supplied material. Return only a valid JSON array. "

            'Each item must have this structure: '

            '[{"question":"...","options":["..."],'

            '"answer":"...","explanation":"..."}]. '

            "Provide four plausible options per question and ensure "

            "the answer is one of those options."

        )

    else:

        prompt_instruction = (

            "Create 10 useful study flashcards based only on the "

            "supplied material. Return only a valid JSON array. "

            'Each item must have this structure: '

            '[{"front":"...","back":"..."}].'

        )

    generated_result = groq_generate(

        system=(

            "You create accurate academic study materials. "

            "Use only the supplied material. "

            "Return valid JSON only, without Markdown fences."

        ),

        prompt=(

            f"{prompt_instruction}\n\n"

            f"MATERIAL:\n{document_text}"

        ),

        temperature=0.2

    )

    items = []

    if generated_result:

        try:

            cleaned_result = generated_result.strip()

            if cleaned_result.startswith("```"):

                cleaned_result = re.sub(

                    r"^```(?:json)?\s*|\s*```$",

                    "",

                    cleaned_result,

                    flags=re.IGNORECASE

                ).strip()

            parsed = json.loads(
                cleaned_result
            )

            if isinstance(parsed, list):

                if kind == "quiz":

                    items = [

                        item

                        for item in parsed

                        if (

                            isinstance(item, dict)

                            and isinstance(
                                item.get("question"), str
                            )

                            and isinstance(
                                item.get("options"), list
                            )

                            and len(item["options"]) == 4

                            and isinstance(
                                item.get("answer"), str
                            )

                            and isinstance(
                                item.get("explanation"), str
                            )

                            and item["answer"] in item["options"]

                        )

                    ]

                else:

                    items = [

                        item

                        for item in parsed

                        if (

                            isinstance(item, dict)

                            and isinstance(
                                item.get("front"), str
                            )

                            and isinstance(
                                item.get("back"), str
                            )

                        )

                    ]

        except (
            json.JSONDecodeError,
            TypeError
        ):

            logging.warning(

                "Groq returned invalid JSON for %s generation.",

                kind

            )

    generated = bool(items)

    if not items:

        sentences = [

            sentence.strip()

            for sentence in re.split(

                r"(?<=[.!?])\s+",

                document_text

            )

            if len(sentence.split()) >= 9

        ]

        if kind == "quiz":

            items = [

                {

                    "question": (

                        "Which statement is supported by the document?"

                    ),

                    "options": [

                        sentence,

                        "The document provides no information on this topic.",

                        "All alternatives are correct.",

                        "None of the alternatives are correct."

                    ],

                    "answer": sentence,

                    "explanation": (

                        "This option is taken directly from "

                        "the uploaded material."

                    )

                }

                for sentence in sentences[:8]

            ]

        else:

            items = [

                {

                    "front": (

                        f"What does this passage explain? "

                        f"(Card {index + 1})"

                    ),

                    "back": sentence

                }

                for index, sentence in enumerate(
                    sentences[:10]
                )

            ]

    return {

        "items": items,

        "kind": kind,

        "generated": generated

    }


# ============================================================
# ESSAY GRADING
# ============================================================

@app.post("/api/grade")
def grade(

    essay: str = Form(default=""),

    rubric: str = Form(
        default="General academic writing"
    ),

    essay_file: Optional[UploadFile] = File(
        default=None
    )

):

    essay = essay.strip()

    if essay_file and essay_file.filename:

        temporary_document = None

        try:

            temporary_document = extract_file(
                essay_file
            )

            essay = "\n".join(

                page["text"]

                for page in temporary_document["pages"]

            )

        except Exception as exc:

            raise HTTPException(

                status_code=400,

                detail=str(exc)

            ) from exc

        finally:

            if temporary_document:

                temporary_path = temporary_document.get(
                    "path"
                )

                if temporary_path:

                    Path(
                        temporary_path
                    ).unlink(
                        missing_ok=True
                    )

    if len(essay) < 80:

        raise HTTPException(

            status_code=400,

            detail=(

                "Please provide an essay of at least "

                "80 characters or upload a readable document."

            )

        )

    prompt = (

        f"Evaluate this essay using the rubric: {rubric}.\n"

        "Give criterion-wise feedback, strengths and improvements. "

        "Give an indicative score only if the rubric supports scoring. "

        "Be constructive and specific.\n\n"

        f"ESSAY:\n{essay[:14000]}"

    )

    generated_result = groq_generate(

        system=(

            "You are a fair academic writing coach. "

            "Never claim to provide an official exam score. "

            "Give specific, constructive feedback."

        ),

        prompt=prompt,

        temperature=0.2

    )

    result = (

        generated_result

        if generated_result

        else grade_locally(
            essay,
            rubric
        )

    )

    return {

        "result": result,

        "generated": bool(
            generated_result
        )

    }


# ============================================================
# CLEAR WORKSPACE
# ============================================================

@app.post("/api/clear")
def clear(request: Request):

    docs = get_docs(request)

    for doc in docs:

        path = doc.get("path")

        if path:

            try:

                Path(path).unlink(
                    missing_ok=True
                )

            except OSError:

                logging.warning(

                    "Could not delete uploaded file: %s",

                    path

                )

    save_docs(
        request,
        []
    )

    request.session.pop(
        "messages",
        None
    )

    return {
        "message": "Workspace cleared."
    }


# ============================================================
# HEALTH CHECK
# ============================================================

@app.get("/health")
def health():

    return {

        "status": "ok",

        "service": "ScholarFlow AI",

        "framework": "FastAPI"

    }


# ============================================================
# ERROR HANDLERS
# ============================================================

@app.exception_handler(413)
async def request_too_large(

    request: Request,

    exc

):

    return JSONResponse(

        status_code=413,

        content={

            "error": (

                f"File too large. Maximum upload size is {MAX_FILE_MB} MB."

            )

        }

    )


@app.exception_handler(HTTPException)
async def http_error(

    request: Request,

    exc

):

    return JSONResponse(

        status_code=exc.status_code,

        content={
            "error": exc.detail
        },

        headers=exc.headers

    )


@app.exception_handler(RequestValidationError)
async def validation_error(

    request: Request,

    exc

):

    first_error = (

        exc.errors()[0]

        if exc.errors()

        else {}

    )

    message = first_error.get(

        "msg",

        "Invalid request."

    )

    return JSONResponse(

        status_code=422,

        content={
            "error": message
        }

    )


# ============================================================
# LOCAL DEVELOPMENT
# ============================================================

if __name__ == "__main__":

    import uvicorn

    uvicorn.run(

        "app:app",

        host="0.0.0.0",

        port=int(
            os.getenv("PORT", "8000")
        ),

        reload=False

    )

