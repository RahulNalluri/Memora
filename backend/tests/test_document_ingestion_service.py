from backend.app.services.document_ingestion import DocumentIngestionService


def test_document_ingestion_indexes_into_document_chunk_collection() -> None:
    service = DocumentIngestionService(db=object())

    assert (
        service.indexing_service.vector_store_service.collection_name
        == "document_chunks"
    )
