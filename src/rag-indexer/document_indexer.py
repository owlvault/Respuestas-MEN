import os
import glob
import json
from langchain_core.documents import Document
from langchain_community.document_loaders import PyMuPDFLoader, Docx2txtLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings

# Configuración de rutas
FUENTES_DIR = r"D:\Respuesta MEN\Fuentes"          # <-- La carpeta con los 7500 documentos
PST_JSONL_DIR = r"D:\Respuesta MEN\datos_extraidos" # <-- Carpeta donde pst_extractor guardó los correos
CHROMA_DB_DIR = r"D:\Respuesta MEN\faiss_db"       # <-- Donde se guardará la base de datos local

def index_documents():
    print("[*] Iniciando indexación de documentos locales...")
    
    # 1. Cargar modelo de embeddings local (Gratis, optimizado para varios idiomas incluyendo español)
    print("[*] Cargando modelo de embeddings (esto puede tardar la primera vez)...")
    embeddings = HuggingFaceEmbeddings(model_name="paraphrase-multilingual-MiniLM-L12-v2")
    
    # 2. Inicializar FAISS (Base de datos vectorial local)
    print(f"[*] Base de datos se guardará en: {CHROMA_DB_DIR}")
    vectorstore = None
    
    # 3. Configurar el fragmentador (Chunker)
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000, 
        chunk_overlap=200,
        length_function=len
    )
    
    # 4. Leer todos los PDFs de la carpeta (Puedes adaptar esto para Docx o recursivo)
    # Nota: Para 7500 archivos, en producción es mejor procesarlos en lotes (batches)
    pdf_files = glob.glob(os.path.join(FUENTES_DIR, "**", "*.pdf"), recursive=True)
    docx_files = glob.glob(os.path.join(FUENTES_DIR, "**", "*.docx"), recursive=True)
    jsonl_files = glob.glob(os.path.join(PST_JSONL_DIR, "**", "*.jsonl"), recursive=True)
    
    all_docs = pdf_files + docx_files + jsonl_files
    
    # --- MODO PRUEBA: Limitar a 15 archivos ---
    all_docs = all_docs[:15]
    
    print(f"[*] MODO PRUEBA: Se procesarán solo {len(all_docs)} documentos/correos de muestra.")
    
    # Procesar y añadir a la DB
    docs_to_insert = []
    
    for idx, filepath in enumerate(all_docs):
        print(f"  -> Procesando ({idx+1}/{len(all_docs)}): {os.path.basename(filepath)}")
        try:
            if filepath.endswith(".pdf"):
                loader = PyMuPDFLoader(filepath)
                raw_documents = loader.load()
            elif filepath.endswith(".docx"):
                loader = Docx2txtLoader(filepath)
                raw_documents = loader.load()
            elif filepath.endswith(".jsonl"):
                # Carga personalizada para correos
                raw_documents = []
                with open(filepath, 'r', encoding='utf-8') as f:
                    for line in f:
                        data = json.loads(line)
                        content = f"Asunto: {data.get('subject', '')}\nDe: {data.get('sender', '')}\nFecha: {data.get('date', '')}\n\n{data.get('body', '')}"
                        metadata = {"source": f"Correo: {data.get('subject', 'Sin Asunto')}"}
                        raw_documents.append(Document(page_content=content, metadata=metadata))
                # En modo prueba procesamos solo primeros 50 correos por archivo
                raw_documents = raw_documents[:50]
            else:
                continue
            
            # Limpiar metadatos incompatibles con ChromaDB y añadir contexto
            for doc in raw_documents:
                if "source" not in doc.metadata:
                    doc.metadata["source"] = os.path.basename(filepath)
                # Chroma solo acepta int, float, str, bool en metadata
                doc.metadata = {k: str(v) for k, v in doc.metadata.items()}
                
            chunks = text_splitter.split_documents(raw_documents)
            docs_to_insert.extend(chunks)
            
            # Guardar en la BD cada lote
            if len(docs_to_insert) >= 500:
                print(f"[*] Guardando lote de {len(docs_to_insert)} fragmentos en FAISS...")
                if vectorstore is None:
                    vectorstore = FAISS.from_documents(docs_to_insert, embeddings)
                else:
                    vectorstore.add_documents(docs_to_insert)
                docs_to_insert = [] # Limpiar lote
                
        except Exception as e:
            print(f"[!] Error procesando {filepath}: {e}")

    # Guardar el lote final
    if docs_to_insert:
        print(f"[*] Guardando último lote de {len(docs_to_insert)} fragmentos...")
        if vectorstore is None:
            vectorstore = FAISS.from_documents(docs_to_insert, embeddings)
        else:
            vectorstore.add_documents(docs_to_insert)

    if vectorstore is not None:
        vectorstore.save_local(CHROMA_DB_DIR)

    print("[*] ¡Indexación de documentos completada exitosamente!")
    
if __name__ == "__main__":
    index_documents()
