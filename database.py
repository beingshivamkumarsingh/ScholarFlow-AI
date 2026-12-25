
import os
import json
import logging

import psycopg

from dotenv import load_dotenv
from psycopg.rows import dict_row


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

load_dotenv(os.path.join(BASE_DIR, ".env"))

DATABASE_URL = os.getenv("DATABASE_URL")


# ============================================================
# DATABASE CONNECTION
# ============================================================

def get_connection():
    """
    Create a PostgreSQL connection to Neon.
    """

    if not DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL is missing from environment variables."
        )

    return psycopg.connect(
        DATABASE_URL,
        connect_timeout=20,
        row_factory=dict_row
    )


# ============================================================
# DATABASE INITIALIZATION
# ============================================================

def initialize_database():
    """
    Create database tables if they do not exist.
    """

    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS workspaces (
                workspace_id VARCHAR(64) PRIMARY KEY,
                created_at TIMESTAMPTZ
                    DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                document_id VARCHAR(64) PRIMARY KEY,

                workspace_id VARCHAR(64) NOT NULL
                    REFERENCES workspaces(workspace_id)
                    ON DELETE CASCADE,

                name TEXT NOT NULL,

                pages JSONB NOT NULL,

                characters INTEGER NOT NULL,

                added BIGINT NOT NULL,

                created_at TIMESTAMPTZ
                    DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_documents_workspace
            ON documents(workspace_id);
        """)

    logging.info(
        "Neon database initialized successfully."
    )


# ============================================================
# GET WORKSPACE DOCUMENTS
# ============================================================

def get_workspace_documents(workspace_id):
    """
    Retrieve all documents belonging to a workspace.
    """

    with get_connection() as conn:

        rows = conn.execute(
            """
            SELECT
                document_id,
                name,
                pages,
                characters,
                added

            FROM documents

            WHERE workspace_id = %s

            ORDER BY added ASC
            """,
            (workspace_id,)
        ).fetchall()

    return [
        {
            "id": row["document_id"],
            "name": row["name"],
            "pages": row["pages"],
            "characters": row["characters"],
            "added": row["added"]
        }
        for row in rows
    ]


# ============================================================
# SAVE WORKSPACE DOCUMENTS
# ============================================================

def replace_workspace_documents(workspace_id, docs):
    """
    Replace all documents belonging to a workspace.

    The operation runs inside a PostgreSQL transaction.
    """

    with get_connection() as conn:

        conn.execute(
            """
            INSERT INTO workspaces (workspace_id)

            VALUES (%s)

            ON CONFLICT (workspace_id)
            DO NOTHING
            """,
            (workspace_id,)
        )

        conn.execute(
            """
            DELETE FROM documents

            WHERE workspace_id = %s
            """,
            (workspace_id,)
        )

        for doc in docs:

            pages_json = json.dumps(
                doc["pages"],
                ensure_ascii=False
            )

            conn.execute(
                """
                INSERT INTO documents (
                    document_id,
                    workspace_id,
                    name,
                    pages,
                    characters,
                    added
                )

                VALUES (
                    %s,
                    %s,
                    %s,
                    %s::jsonb,
                    %s,
                    %s
                )
                """,
                (
                    doc["id"],
                    workspace_id,
                    doc["name"],
                    pages_json,
                    doc["characters"],
                    doc["added"]
                )
            )


# ============================================================
# DELETE WORKSPACE
# ============================================================

def delete_workspace(workspace_id):
    """
    Delete a workspace and all its documents.
    """

    with get_connection() as conn:

        conn.execute(
            """
            DELETE FROM workspaces

            WHERE workspace_id = %s
            """,
            (workspace_id,)
        )
