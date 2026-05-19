import os
import sys
import pickle
from rank_bm25 import BM25Okapi

# Añadir la carpeta backend al path para poder importar rag_engine
sys.path.append(os.path.join(os.path.dirname(__file__), "backend"))

from rag_engine import RAGEngine, tokenize

def main():
    print("Inicializando RAG Engine...")
    # Asumimos que la DB local está en "faiss_db" o en "local_data/faiss_db"
    # Verifiquemos si faiss_db existe
    db_path = "faiss_db"
    if not os.path.exists(os.path.join(db_path, "docstore.json")):
        # intentemos en "local_data/faiss_db"
        if os.path.exists(os.path.join("local_data", "faiss_db", "docstore.json")):
            db_path = os.path.join("local_data", "faiss_db")
            
    engine = RAGEngine(vectorstore_path=db_path)
    
    if engine.vectorstore is None:
        print(f"No se encontró base vectorial existente en {db_path}.")
        return
        
    print("Obteniendo documentos del docstore...")
    docstore_dict = engine.vectorstore.docstore._dict
    documentos = list(docstore_dict.values())
    print(f"Total de fragmentos (chunks): {len(documentos)}")
    
    if not documentos:
        print("No hay documentos para procesar.")
        return
        
    print("Tokenizando corpus para BM25...")
    tokenized_corpus = [tokenize(doc.page_content) for doc in documentos]
    
    print("Construyendo índice BM25...")
    bm25_index = BM25Okapi(tokenized_corpus)
    
    output_path = os.path.join(db_path, "index_sparse.pkl")
    with open(output_path, "wb") as f:
        pickle.dump(bm25_index, f)
        
    print(f"Índice Sparse BM25 guardado exitosamente en: {output_path}")

if __name__ == "__main__":
    main()
