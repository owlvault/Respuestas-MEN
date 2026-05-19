import os
import sys

# Añadir backend al path
sys.path.append(os.path.join(os.path.dirname(__file__), "backend"))
from rag_engine import RAGEngine, tokenize

def print_top_docs(docs, name):
    print(f"\n--- Top 3 Resultados ({name}) ---")
    for i, doc in enumerate(docs[:3]):
        fuente = doc.metadata.get('source', 'Desconocido')
        # Snippet corto
        snippet = doc.page_content.replace('\n', ' ')[:150] + "..."
        print(f"[{i+1}] Fuente: {fuente}\n    Extracto: {snippet}")

def main():
    print("=== Iniciando Prueba A/B: RAG Dense vs RAG Híbrido ===")
    
    # 1. Inicializar Engine (Cargará FAISS y BM25)
    db_path = "faiss_db"
    if not os.path.exists(os.path.join(db_path, "docstore.json")):
        db_path = os.path.join("local_data", "faiss_db")
        
    engine = RAGEngine(vectorstore_path=db_path)
    
    if engine.vectorstore is None:
        print("Error: No se cargó la base de datos.")
        return
        
    preguntas_prueba = [
        "¿Cuáles son las obligaciones específicas y fechas de entrega estipuladas en el contrato con ADA S.A.S.?",
        "Detalle del contrato de concesión ADA-2023-091 y sus responsabilidades."
    ]

    # Guardamos temporalmente el indice BM25 real para poder hacer la prueba Dense (sin BM25)
    bm25_index_real = engine.bm25_index
    
    for idx, pregunta in enumerate(preguntas_prueba, 1):
        print(f"\n\n{'='*60}")
        print(f"CASO DE PRUEBA {idx}: {pregunta}")
        print(f"{'='*60}")
        
        # --- MODO A: DENSE RAG PUDO (Desactivamos BM25) ---
        print("\n>>> EJECUTANDO MODO A: SEMÁNTICO PURO (Anterior) <<<")
        engine.bm25_index = None # Forzar Dense Only
        retriever = engine.vectorstore.as_retriever(search_kwargs={"k": 20})
        docs_dense = retriever.invoke(pregunta)
        print_top_docs(docs_dense, "Dense/Semántico")
        
        # --- MODO B: HYBRID RAG (Restauramos BM25) ---
        print("\n>>> EJECUTANDO MODO B: HÍBRIDO RRF (Nuevo) <<<")
        engine.bm25_index = bm25_index_real
        docs_sparse = engine.bm25_index.get_top_n(tokenize(pregunta), engine.bm25_docs, n=20)
        
        # Simulamos la función interna de rag_engine para obtener los híbridos
        # Importamos the local function
        from backend.rag_engine import reciprocal_rank_fusion
        docs_hybrid = reciprocal_rank_fusion(docs_dense, docs_sparse, k=60)[:20]
        
        print_top_docs(docs_hybrid, "Híbrido RRF")

if __name__ == "__main__":
    # Reducimos warnings de TensorFlow/Langchain
    import warnings
    warnings.filterwarnings("ignore")
    main()
