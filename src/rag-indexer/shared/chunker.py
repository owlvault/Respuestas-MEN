"""
chunker.py — Estrategia de chunking unificada para todo el pipeline

UN SOLO punto de configuracion. Tanto el indexador cloud como el backend
deben importar de aqui para garantizar que los chunks sean identicos.
"""

from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document


# === CONFIGURACION UNICA ===
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200
SEPARATORS = ["\n\n", "\n", ". ", " ", ""]


def get_splitter() -> RecursiveCharacterTextSplitter:
    """Retorna la instancia configurada del splitter."""
    return RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=SEPARATORS,
        length_function=len,
    )


def chunk_text(text: str, metadata: dict = None) -> list[Document]:
    """Divide un texto en chunks con metadata uniforme.

    Args:
        text: Texto completo a dividir
        metadata: Dict de metadata a inyectar en cada chunk

    Returns:
        Lista de Document con page_content y metadata
    """
    if not text or not text.strip():
        return []

    splitter = get_splitter()
    doc = Document(page_content=text, metadata=metadata or {})
    return splitter.split_documents([doc])


def chunk_documents(documents: list[Document]) -> list[Document]:
    """Divide una lista de Documents existentes usando la config unificada."""
    if not documents:
        return []
    splitter = get_splitter()
    return splitter.split_documents(documents)
