import pytest

from backend.app.services.embedding import (
    EmbeddingService,
    EmptyEmbeddingTextError,
)


class FakeEmbeddingModel:
    def __init__(self) -> None:
        self.last_texts = None
        self.last_normalize_embeddings = None

    def encode(self, texts: list[str], normalize_embeddings: bool = True):
        self.last_texts = texts
        self.last_normalize_embeddings = normalize_embeddings

        return [
            [float(index), float(len(text)), 1.0]
            for index, text in enumerate(texts)
        ]


def test_embed_text_returns_float_list() -> None:
    fake_model = FakeEmbeddingModel()
    service = EmbeddingService(model=fake_model)

    embedding = service.embed_text("User wants to watch Interstellar.")

    assert embedding == [0.0, 33.0, 1.0]
    assert fake_model.last_texts == ["User wants to watch Interstellar."]
    assert fake_model.last_normalize_embeddings is True


def test_embed_text_strips_text_before_embedding() -> None:
    fake_model = FakeEmbeddingModel()
    service = EmbeddingService(model=fake_model)

    embedding = service.embed_text("  User prefers short answers.  ")

    assert embedding == [0.0, 27.0, 1.0]
    assert fake_model.last_texts == ["User prefers short answers."]


def test_embed_text_rejects_empty_text() -> None:
    service = EmbeddingService(model=FakeEmbeddingModel())

    with pytest.raises(EmptyEmbeddingTextError, match="Embedding text cannot be empty"):
        service.embed_text("   ")


def test_embed_texts_returns_multiple_embeddings() -> None:
    fake_model = FakeEmbeddingModel()
    service = EmbeddingService(model=fake_model)

    embeddings = service.embed_texts(
        [
            "User wants to watch Interstellar.",
            "User needs to submit an assignment.",
        ]
    )

    assert embeddings == [
        [0.0, 33.0, 1.0],
        [1.0, 35.0, 1.0],
    ]
    assert fake_model.last_texts == [
        "User wants to watch Interstellar.",
        "User needs to submit an assignment.",
    ]


def test_embed_texts_rejects_empty_text_inside_batch() -> None:
    service = EmbeddingService(model=FakeEmbeddingModel())

    with pytest.raises(EmptyEmbeddingTextError, match="Embedding text cannot be empty"):
        service.embed_texts(["Valid text", "   "])