from collections.abc import Sequence

from backend.app.core.config import get_settings


class EmbeddingServiceError(Exception):
    pass


class EmptyEmbeddingTextError(EmbeddingServiceError):
    pass


class EmbeddingModelProtocol:
    def encode(self, texts: list[str], normalize_embeddings: bool = True):
        raise NotImplementedError


class EmbeddingService:
    def __init__(
        self,
        model: EmbeddingModelProtocol | None = None,
        model_name: str | None = None,
    ) -> None:
        self.settings = get_settings()
        self.model_name = model_name or self.settings.embedding_model
        self._model = model

    @property
    def model(self) -> EmbeddingModelProtocol:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)

        return self._model

    def embed_text(self, text: str) -> list[float]:
        cleaned_text = self._clean_text(text)
        embedding = self.model.encode([cleaned_text], normalize_embeddings=True)[0]
        return self._to_float_list(embedding)

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        cleaned_texts = [self._clean_text(text) for text in texts]
        embeddings = self.model.encode(cleaned_texts, normalize_embeddings=True)
        return [self._to_float_list(embedding) for embedding in embeddings]

    def _clean_text(self, text: str) -> str:
        cleaned_text = text.strip()

        if not cleaned_text:
            raise EmptyEmbeddingTextError("Embedding text cannot be empty")

        return cleaned_text

    def _to_float_list(self, embedding) -> list[float]:
        return [float(value) for value in embedding]