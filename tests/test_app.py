
import copy

import pytest

from fastapi.testclient import TestClient

import app as study_app


@pytest.fixture
def client(monkeypatch):

    """
    Use an isolated in-memory test database.

    These tests will NOT read from or write to
    your actual Neon PostgreSQL database.
    """

    test_workspaces = {}

    def fake_get_documents(workspace_id):

        return copy.deepcopy(
            test_workspaces.get(workspace_id, [])
        )

    def fake_replace_documents(workspace_id, docs):

        test_workspaces[workspace_id] = copy.deepcopy(docs)

    # Prevent the real Neon initialization during tests.
    monkeypatch.setattr(
        study_app,
        "initialize_database",
        lambda: None
    )

    # Replace database functions with isolated test storage.
    monkeypatch.setattr(
        study_app,
        "get_workspace_documents",
        fake_get_documents
    )

    monkeypatch.setattr(
        study_app,
        "replace_workspace_documents",
        fake_replace_documents
    )

    # Ensure chat uses the local fallback instead of
    # making an actual Groq API request.
    monkeypatch.delenv(
        "GROQ_API_KEY",
        raising=False
    )

    with TestClient(study_app.app) as test_client:

        yield test_client


def test_health(client):

    response = client.get("/health")

    assert response.status_code == 200

    assert response.json()["status"] == "ok"


def test_home(client):

    response = client.get("/")

    assert response.status_code == 200


def test_openapi_docs(client):

    response = client.get("/openapi.json")

    assert response.status_code == 200

    assert "openapi" in response.json()


def test_bm25_retrieval():

    docs = [

        {

            "name": "notes.txt",

            "pages": [

                {

                    "page": 1,

                    "text": (

                        "Retrieval augmented generation combines "

                        "document retrieval with language model "

                        "generation. It grounds answers in "

                        "external knowledge."

                    )

                }

            ]

        }

    ]

    results = study_app.bm25_search(

        "retrieval augmented generation",

        docs

    )

    assert results

    assert results[0]["source"] == "notes.txt"


def test_upload_and_chat_without_provider(client):

    content = (

        b"Python is a programming language. "

        b"It is widely used for data science, "

        b"automation and web development."

    )

    # Upload document.
    upload_response = client.post(

        "/api/upload",

        files=[

            (

                "files",

                (

                    "python-notes.txt",

                    content,

                    "text/plain"

                )

            )

        ]

    )

    assert upload_response.status_code == 200

    upload_data = upload_response.json()

    assert upload_data["total"] == 1

    assert upload_data["documents"][0]["name"] == "python-notes.txt"

    # Verify the document is available in the workspace.
    status_response = client.get("/api/status")

    assert status_response.status_code == 200

    assert len(status_response.json()["documents"]) == 1

    # Ask a document-grounded question.
    chat_response = client.post(

        "/api/chat",

        json={

            "question": "What is Python used for?"

        }

    )

    assert chat_response.status_code == 200

    chat_data = chat_response.json()

    assert "python-notes.txt" in chat_data["answer"]

    assert chat_data["generated"] is False


def test_reject_unsupported_file(client):

    response = client.post(

        "/api/upload",

        files=[

            (

                "files",

                (

                    "sample.exe",

                    b"Not a supported document.",

                    "application/octet-stream"

                )

            )

        ]

    )

    assert response.status_code == 400


def test_empty_question_validation(client):

    response = client.post(

        "/api/chat",

        json={

            "question": " "

        }

    )

    assert response.status_code == 400

    assert "question" in response.json()["error"].lower()


def test_delete_document(client):

    upload_response = client.post(

        "/api/upload",

        files=[

            (

                "files",

                (

                    "delete-test.txt",

                    b"This document is created to test document deletion.",

                    "text/plain"

                )

            )

        ]

    )

    assert upload_response.status_code == 200

    document_id = (

        upload_response.json()["documents"][0]["id"]

    )

    delete_response = client.delete(

        f"/api/documents/{document_id}"

    )

    assert delete_response.status_code == 200

    assert delete_response.json()["total"] == 0

    status_response = client.get("/api/status")

    assert status_response.json()["documents"] == []
