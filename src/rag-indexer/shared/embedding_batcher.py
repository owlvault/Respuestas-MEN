"""
embedding_batcher.py — Batcher con rate limit y exponential backoff para Vertex AI

Resuelve:
  - INVALID_ARGUMENT: max 250 instancias por prediccion
  - HTTP 429 Too Many Requests
  - Timeouts transitorios

Vertex AI text-embedding-004 limites:
  - Max 250 textos por request
  - Max 20,000 tokens por texto individual (~60K caracteres)
  - Rate limit ~1500 req/min (varia por proyecto)
  - Token limit ~250K tokens/min
"""

import time
import math
import random
from langchain_core.documents import Document
from langchain_community.vectorstores import FAISS
from langchain_google_vertexai import VertexAIEmbeddings


class EmbeddingBatcher:
    """Envuelve las llamadas a Vertex AI Embeddings con sub-batching y backoff."""

    MAX_TEXTS_PER_CALL = 5     # El SDK google.genai suma tokens de todo el batch.
                                # text-embedding-004 tiene limite de 20K tokens/request.
                                # Con chunks de ~1000 chars (~300 tokens), 5 chunks = ~1500 tokens.
    MAX_CHARS_PER_TEXT = 50000 # ~16K tokens, margen vs limite de 20K tokens
    MAX_RETRIES = 5
    BASE_DELAY = 1.5           # Backoff: 1.5s, 3s, 6s, 12s, 24s
    JITTER_MAX = 0.5           # Jitter aleatorio para evitar thundering herd

    def __init__(self, project: str, region: str, model: str = "text-embedding-004"):
        self.embeddings = VertexAIEmbeddings(
            model_name=model, project=project, location=region
        )
        self._total_embedded = 0
        self._total_api_calls = 0

    @property
    def stats(self) -> dict:
        return {
            "total_embedded": self._total_embedded,
            "total_api_calls": self._total_api_calls,
        }

    def _truncate_texts(self, texts: list[str]) -> list[str]:
        """Trunca textos que excedan el limite de tokens del modelo.

        text-embedding-004 soporta max 20K tokens por texto.
        Usamos ~50K caracteres como proxy conservador (~3 chars/token).
        """
        truncated = []
        for t in texts:
            if len(t) > self.MAX_CHARS_PER_TEXT:
                print(f"  [TRUNC] Texto de {len(t)} chars truncado a {self.MAX_CHARS_PER_TEXT}")
                truncated.append(t[:self.MAX_CHARS_PER_TEXT])
            else:
                truncated.append(t)
        return truncated

    def embed_documents_safe(self, texts: list[str]) -> list[list[float]]:
        """Vectoriza una lista de textos en sub-batches de MAX_TEXTS_PER_CALL.

        Aplica:
        - Truncamiento de textos >50K chars (limite de 20K tokens del modelo)
        - Sub-batching de max 200 textos por llamada API
        - Exponential backoff con jitter en caso de error transitorio
        """
        # Pre-truncar textos que excedan el limite del modelo
        texts = self._truncate_texts(texts)

        all_embeddings = []
        num_batches = math.ceil(len(texts) / self.MAX_TEXTS_PER_CALL)

        for i in range(num_batches):
            start = i * self.MAX_TEXTS_PER_CALL
            end = min(start + self.MAX_TEXTS_PER_CALL, len(texts))
            batch = texts[start:end]

            embeddings = self._call_with_backoff(batch)
            all_embeddings.extend(embeddings)
            self._total_embedded += len(batch)
            self._total_api_calls += 1

            # Micro-pausa entre batches para no saturar rate limit
            if num_batches > 1 and i < num_batches - 1:
                time.sleep(0.3)

        return all_embeddings

    def _call_with_backoff(self, texts: list[str]) -> list[list[float]]:
        """Llama a embed_documents con exponential backoff + jitter."""
        for attempt in range(self.MAX_RETRIES):
            try:
                return self.embeddings.embed_documents(texts)
            except Exception as e:
                error_str = str(e)

                # Errores que NO se pueden recuperar con reintento
                is_permanent = any(code in error_str for code in [
                    "input token count", "token count",
                ])

                is_retryable = any(code in error_str for code in [
                    "429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE",
                    "DEADLINE_EXCEEDED", "timeout", "Connection"
                ])

                if is_permanent or (not is_retryable) or attempt == self.MAX_RETRIES - 1:
                    print(f"  [FATAL] Error no recuperable en embedding: {e}")
                    raise

                delay = self.BASE_DELAY * (2 ** attempt)
                jitter = random.uniform(0, self.JITTER_MAX)
                wait = delay + jitter
                print(f"  [BACKOFF] Intento {attempt+1}/{self.MAX_RETRIES}, "
                      f"esperando {wait:.1f}s... ({error_str[:80]})")
                time.sleep(wait)

        raise RuntimeError("Agotados los reintentos de embedding")

    def create_faiss_from_documents(self, documents: list[Document]) -> FAISS:
        """Crea un indice FAISS desde documentos usando sub-batching seguro.

        A diferencia de FAISS.from_documents() que envia TODO de una vez,
        esta funcion vectoriza en batches de 200 y construye el indice
        incrementalmente.
        """
        if not documents:
            raise ValueError("No hay documentos para indexar")

        # Primer batch: crear el vectorstore
        first_batch = documents[:self.MAX_TEXTS_PER_CALL]
        texts = [d.page_content for d in first_batch]
        metadatas = [d.metadata for d in first_batch]
        embeddings = self.embed_documents_safe(texts)

        vectorstore = FAISS.from_embeddings(
            text_embeddings=list(zip(texts, embeddings)),
            embedding=self.embeddings,
            metadatas=metadatas
        )

        # Batches restantes: add incrementalmente
        remaining = documents[self.MAX_TEXTS_PER_CALL:]
        if remaining:
            num_batches = math.ceil(len(remaining) / self.MAX_TEXTS_PER_CALL)
            for i in range(num_batches):
                start = i * self.MAX_TEXTS_PER_CALL
                end = min(start + self.MAX_TEXTS_PER_CALL, len(remaining))
                batch = remaining[start:end]

                batch_texts = [d.page_content for d in batch]
                batch_metas = [d.metadata for d in batch]
                batch_embeddings = self.embed_documents_safe(batch_texts)

                vectorstore.add_embeddings(
                    text_embeddings=list(zip(batch_texts, batch_embeddings)),
                    metadatas=batch_metas
                )

        return vectorstore

    def add_documents_safe(self, vectorstore: FAISS, documents: list[Document]) -> FAISS:
        """Agrega documentos a un vectorstore existente con sub-batching."""
        num_batches = math.ceil(len(documents) / self.MAX_TEXTS_PER_CALL)
        for i in range(num_batches):
            start = i * self.MAX_TEXTS_PER_CALL
            end = min(start + self.MAX_TEXTS_PER_CALL, len(documents))
            batch = documents[start:end]

            texts = [d.page_content for d in batch]
            metas = [d.metadata for d in batch]
            embeddings = self.embed_documents_safe(texts)

            vectorstore.add_embeddings(
                text_embeddings=list(zip(texts, embeddings)),
                metadatas=metas
            )
        return vectorstore
