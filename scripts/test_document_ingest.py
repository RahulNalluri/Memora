from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.core.config import get_settings
from backend.app.db.init_db import create_db_and_tables, seed_default_user
from backend.app.db.models import DocumentChunk
from backend.app.db.session import SessionLocal
from backend.app.services.document_ingestion import DocumentIngestionService
from backend.app.services.document_retrieval import DocumentRetrievalService
from backend.app.services.embedding import EmbeddingService
from backend.app.services.vector_store import VectorStoreService


def print_chunks(*, db, document_id: int) -> None:
    chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )

    print("\nChunks")
    print("-" * 80)
    print(f"Total chunks: {len(chunks)}")

    for chunk in chunks[:8]:
        preview = " ".join(chunk.chunk_text.split())[:240]
        print(
            f"\nChunk {chunk.chunk_index} "
            f"(size={chunk.chunk_size}, vector_id={chunk.vector_chunk_id})"
        )
        print(preview)

    if len(chunks) > 8:
        print(f"\n... {len(chunks) - 8} more chunks not shown")


def print_retrieval_results(
    *,
    db,
    query: str,
    user_id: int,
) -> None:
    retrieval_service = DocumentRetrievalService(
        db=db,
        embedding_service=EmbeddingService(),
        vector_store_service=VectorStoreService(
            collection_name="document_chunks"
        ),
    )

    results = retrieval_service.search_hybrid(
        query=query,
        user_id=user_id,
        limit=5,
    )

    print("\nRetrieval")
    print("-" * 80)
    print(f"Query: {query}")

    if not results:
        print("No matching documents found.")
        return

    for index, result in enumerate(results, start=1):
        document = result.document

        print(
            f"\n{index}. {document.title} "
            f"(id={document.id}, score={result.score:.2f})"
        )
        print(f"File: {document.file_name}")
        print(f"Type: {document.document_type}")
        print(f"Owner: {document.owner_name or 'unknown'}")
        print(f"Keywords: {', '.join(document.keywords or [])}")
        print(f"Sources: {', '.join(result.sources)}")
        print(f"Matched terms: {', '.join(result.matched_terms)}")

        if result.matched_chunk_previews:
            print(f"Chunk preview: {result.matched_chunk_previews[0]}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Smoke-test Memora document ingestion, keyword extraction, "
            "chunking, indexing, and hybrid retrieval."
        )
    )
    parser.add_argument("file_path")
    parser.add_argument("--title", default=None)
    parser.add_argument("--type", default="other", dest="document_type")
    parser.add_argument("--owner", default=None)
    parser.add_argument("--sensitivity", default="medium")
    parser.add_argument("--query", default=None)
    parser.add_argument(
        "--skip-index",
        action="store_true",
        help="Create/update the document without indexing chunks.",
    )

    args = parser.parse_args()

    settings = get_settings()
    user_id = settings.default_user_id
    file_path = Path(args.file_path).expanduser().resolve()
    query = args.query or args.title or file_path.stem

    print("=" * 80)
    print("Memora Document Ingestion Smoke Test")
    print("=" * 80)
    print(f"Database: {settings.database_url}")
    print(f"Chroma dir: {settings.chroma_persist_dir}")
    print(f"Embedding model: {settings.embedding_model}")
    print(f"File: {file_path}")
    print(f"Query: {query}")

    create_db_and_tables()

    db = SessionLocal()

    try:
        seed_default_user(db)

        ingestion_service = DocumentIngestionService(db=db)
        result = ingestion_service.ingest_local_file(
            file_path=file_path,
            title=args.title,
            document_type=args.document_type,
            owner_name=args.owner,
            sensitivity=args.sensitivity,
            user_id=user_id,
            index_immediately=not args.skip_index,
        )

        document = result.document

        print("\nIngestion")
        print("-" * 80)
        print(f"Document ID: {document.id}")
        print(f"Title: {document.title}")
        print(f"Type: {document.document_type}")
        print(f"Owner: {document.owner_name or 'unknown'}")
        print(f"Status: {document.status}")
        print(f"Processing status: {document.processing_status}")
        print(f"Reused duplicate: {result.reused_existing_document}")
        print(f"Indexed: {result.indexed}")
        print(f"Extracted characters: {result.extracted_character_count}")
        print(f"Keywords ({result.keyword_count}): {', '.join(document.keywords or [])}")
        print(f"Chunks indexed: {result.chunk_count}")
        print(f"Vector document ID: {document.vector_document_id}")

        if document.document_metadata:
            keyword_metadata = document.document_metadata.get("keywords", {})
            extracted_identifiers = keyword_metadata.get("extracted_identifiers", {})
            phrase_keywords = keyword_metadata.get("phrase_keywords", [])

            if phrase_keywords:
                print(f"Phrase keywords: {', '.join(phrase_keywords)}")

            if extracted_identifiers:
                print(f"Extracted identifiers: {extracted_identifiers}")

        print_chunks(db=db, document_id=document.id)

        if result.indexed:
            print_retrieval_results(
                db=db,
                query=query,
                user_id=user_id,
            )

        print("\nSmoke test completed successfully.")

    finally:
        db.close()


if __name__ == "__main__":
    main()
