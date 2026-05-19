import os
import json
import pickle
from langchain_community.vectorstores import FAISS
from langchain_google_vertexai import ChatVertexAI
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_core.prompts import PromptTemplate
from langchain_core.documents import Document
from rank_bm25 import BM25Okapi

def tokenize(text):
    import re
    return re.findall(r'\w+', text.lower())

def reciprocal_rank_fusion(dense_docs, sparse_docs, k=60):
    doc_map = {}
    for rank, doc in enumerate(dense_docs, start=1):
        key = hash(doc.page_content + str(doc.metadata.get('source', '')))
        if key not in doc_map:
            doc_map[key] = {"doc": doc, "score": 0.0}
        doc_map[key]["score"] += 1.0 / (k + rank)
    for rank, doc in enumerate(sparse_docs, start=1):
        key = hash(doc.page_content + str(doc.metadata.get('source', '')))
        if key not in doc_map:
            doc_map[key] = {"doc": doc, "score": 0.0}
        doc_map[key]["score"] += 1.0 / (k + rank)
    sorted_docs = sorted(doc_map.values(), key=lambda x: x["score"], reverse=True)
    return [item["doc"] for item in sorted_docs]

# --- Eliminado: Parche obsoleto de Pickle/Pydantic ---
import faiss
from langchain_community.docstore.in_memory import InMemoryDocstore

# Modelos oficiales requeridos en la arquitectura GCP
EMBEDDING_MODEL = "all-MiniLM-L6-v2"
LLM_MODEL = "gemini-2.5-pro"

class RAGEngine:
    def __init__(self, vectorstore_path: str):
        """Inicializa los motores de IA usando Vertex AI de GCP y embeddings compatibles locales."""
        self.vectorstore_path = vectorstore_path
        print(f"[*] Iniciando Embeddings Compatibles ({EMBEDDING_MODEL})")
        
        # El índice histórico tiene 384 dimensiones, por lo que VertexAIEmbeddings (768d) falla.
        # Usamos HuggingFaceEmbeddings para compatibilidad con el índice existente.
        self.embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
        
        print(f"[*] Iniciando LLM Vertex AI ({LLM_MODEL})")
        self.llm = ChatVertexAI(
            model_name=LLM_MODEL, 
            temperature=0.1, 
            max_output_tokens=8192
        )
        
        # Descargar base de datos vectorial desde GCS si no esta local
        self._descargar_faiss_desde_gcs()

        if os.path.exists(os.path.join(self.vectorstore_path, "index.faiss")) and \
           os.path.exists(os.path.join(self.vectorstore_path, "docstore.json")):
            print("[*] Cargando FAISS de forma segura desde JSON (Sin Pickle)...")
            
            # 1. Cargar el índice nativo
            index = faiss.read_index(os.path.join(self.vectorstore_path, "index.faiss"))
            
            # 2. Cargar los datos puros
            with open(os.path.join(self.vectorstore_path, "docstore.json"), "r", encoding="utf-8") as f:
                raw_docs = json.load(f)
            with open(os.path.join(self.vectorstore_path, "index_to_docstore_id.json"), "r", encoding="utf-8") as f:
                raw_mapping = json.load(f)
                mapping = {int(k): v for k, v in raw_mapping.items()}
                
            # 3. Reconstruir objetos Langchain con la versión actual del entorno
            docs_dict = {}
            for doc_id, data in raw_docs.items():
                docs_dict[doc_id] = Document(page_content=data["page_content"], metadata=data["metadata"])
                
            docstore = InMemoryDocstore(docs_dict)
            
            # 4. Ensamblar FAISS
            self.vectorstore = FAISS(
                embedding_function=self.embeddings,
                index=index,
                docstore=docstore,
                index_to_docstore_id=mapping
            )
            
            # 5. Cargar BM25
            bm25_path = os.path.join(self.vectorstore_path, "index_sparse.pkl")
            if os.path.exists(bm25_path):
                print("[*] Cargando BM25 Sparse Index...")
                with open(bm25_path, "rb") as f:
                    self.bm25_index = pickle.load(f)
                self.bm25_docs = list(docs_dict.values())
            else:
                self.bm25_index = None
                self.bm25_docs = []

            print("[*] RAG Engine inicializado correctamente!")
        else:
            self.vectorstore = None
            self.bm25_index = None
            self.bm25_docs = []

    def _descargar_faiss_desde_gcs(self):
        try:
            from google.cloud import storage
            client = storage.Client()
            bucket_name = os.environ.get("BUCKET_NAME", "respuestas-men-fuentes")
            bucket = client.bucket(bucket_name)
            os.makedirs(self.vectorstore_path, exist_ok=True)
            
            for f in ["index.faiss", "docstore.json", "index_to_docstore_id.json", "index_sparse.pkl"]:
                blob = bucket.blob(f"faiss_db/{f}")
                local_path = os.path.join(self.vectorstore_path, f)
                if blob.exists():
                    if not os.path.exists(local_path):
                        print(f"[*] Descargando {f} desde GCS...")
                        blob.download_to_filename(local_path)
        except Exception as e:
            print(f"[!] Error descargando FAISS DB: {e}")

    def indexar_documentos(self, documentos: list[Document]):
        """Indexa una lista de documentos Langchain en FAISS usando Vertex AI Embeddings y también construye el índice BM25."""
        if not documentos:
            return
            
        print(f"[*] Indexando {len(documentos)} fragmentos con Vertex AI y BM25...")
        if self.vectorstore is None:
            self.vectorstore = FAISS.from_documents(documentos, self.embeddings)
            print("[*] Generando Índice Sparse (BM25)...")
            tokenized_corpus = [tokenize(doc.page_content) for doc in documentos]
            self.bm25_index = BM25Okapi(tokenized_corpus)
            self.bm25_docs = list(documentos)
        else:
            self.vectorstore.add_documents(documentos)
            print("[*] Actualizando Índice Sparse (BM25)...")
            if not hasattr(self, "bm25_docs") or self.bm25_docs is None:
                self.bm25_docs = []
            self.bm25_docs.extend(documentos)
            tokenized_corpus = [tokenize(doc.page_content) for doc in self.bm25_docs]
            self.bm25_index = BM25Okapi(tokenized_corpus)
            
        # Guardar localmente (ej. en el montaje FUSE de Cloud Storage)
        os.makedirs(self.vectorstore_path, exist_ok=True)
        self.vectorstore.save_local(self.vectorstore_path)
        
        # Guardar BM25
        if self.bm25_index is not None:
            with open(os.path.join(self.vectorstore_path, "index_sparse.pkl"), "wb") as f:
                pickle.dump(self.bm25_index, f)
            
        print("[*] Base de datos vectorial y léxica actualizada exitosamente.")

    def extraer_preguntas_men(self, texto_pdf: str) -> list[dict]:
        """Extrae la lista de preguntas del oficio usando Gemini."""
        prompt = PromptTemplate(
            template="""
Eres un analista legal gubernamental. Tu tarea es leer el siguiente documento oficial de requerimientos y extraer UNA LISTA EXACTA de las preguntas, solicitudes o requerimientos que se deben responder.
Devuelve la lista estrictamente en formato JSON válido, donde cada elemento tenga la estructura: {{"id": "REQ-1", "texto": "texto de la pregunta"}}. 
NO incluyas marcadores markdown como ```json.

DOCUMENTO:
{documento}
""",
            input_variables=["documento"]
        )
        
        respuesta = self.llm.invoke(prompt.format(documento=texto_pdf))
        try:
            texto_json = respuesta.content.replace("```json", "").replace("```", "").strip()
            return json.loads(texto_json)
        except Exception as e:
            print(f"[!] Error extrayendo requerimientos: {e}")
            return []

    def redactar_respuesta(self, pregunta: str) -> tuple[str, list]:
        """Busca contexto en FAISS y redacta la respuesta usando Gemini."""
        if self.vectorstore is None:
            return "No hay fuentes documentales indexadas para consultar.", []
            
        # Buscar el mejor contexto semántico (Aumentado para máxima cobertura)
        retriever = self.vectorstore.as_retriever(search_kwargs={"k": 100})
        dense_docs = retriever.invoke(pregunta)
        
        # Buscar contexto léxico (BM25)
        sparse_docs = []
        if getattr(self, "bm25_index", None) is not None and getattr(self, "bm25_docs", []):
            tokenized_query = tokenize(pregunta)
            sparse_docs = self.bm25_index.get_top_n(tokenized_query, self.bm25_docs, n=100)
            
        # Fusión RRF Híbrida
        if sparse_docs:
            print(f"[*] Aplicando RRF: {len(dense_docs)} dense docs vs {len(sparse_docs)} sparse docs")
            docs = reciprocal_rank_fusion(dense_docs, sparse_docs, k=60)[:150]
        else:
            docs = dense_docs[:150]
            
        context_text = ""
        for doc in docs:
            fuente = doc.metadata.get('source', 'Desconocido')
            context_text += f"\n--- Fragmento [{fuente}] ---\n{doc.page_content}\n"
            
        prompt = PromptTemplate(
            template="""
Eres el redactor oficial de respuestas gubernamentales del Ministerio. 
Se te ha asignado redactar la respuesta oficial y diplomática al siguiente requerimiento, utilizando ESTRICTAMENTE las pruebas documentales que sean pertinentes a la pregunta.

REGLAS:
1. No inventes información. Si el contexto no lo dice, responde: "Revisados los archivos, no se cuenta con información en las fuentes suministradas para responder."
2. El tono debe ser altamente formal y gubernamental.
3. La referencia a cada fuente documental utilizada en la respuesta DEBE ser estructurada y clara. Para CADA documento citado, incluye un bloque de referencia con el siguiente formato estricto:
   - Tipo: (Indica si es Email, Radicado, Contrato, etc.)
   - Fecha: (Extrae la fecha del documento)
   - Asunto: (Tema principal o asunto del documento)
   - Detalle: (Resumen breve de la información que aporta a la respuesta)
4. Tu respuesta DEBE estar asociada explícitamente y de manera exclusiva al tema del REQUERIMIENTO. Debes filtrar e ignorar cualquier tema o información presente en el contexto recuperado que no corresponda al requerimiento (ej. contratos de fábrica con ADA S.A.S. si no se preguntan).
5. SÍNTESIS EXHAUSTIVA: Es OBLIGATORIO que incluyas, menciones y referencies TODOS y cada uno de los documentos presentes en el CONTEXTO RECUPERADO que tengan relación con el requerimiento. No puedes omitir ninguna fuente documental que aporte información relevante.

Para garantizar esto, DEBES usar una "cadena de pensamiento" (Chain of Thought). Antes de tu redacción final, escribe un bloque con etiquetas <analisis> donde:
- Hagas un listado de TODOS los documentos mencionados en el CONTEXTO RECUPERADO.
- Descartas los que NO tienen relación explícita con el REQUERIMIENTO (ej. descartar contratos irrelevantes).
- Resumas brevemente lo que aporta cada documento válido.

Una vez finalices el </analisis>, procede a redactar la respuesta oficial asegurándote de haber incluido el 100% de los documentos válidos identificados.

CONTEXTO RECUPERADO:
{context}

REQUERIMIENTO:
{pregunta}

REDACCIÓN:
""",
            input_variables=["context", "pregunta"]
        )
        
        respuesta = self.llm.invoke(prompt.format(context=context_text, pregunta=pregunta))
        return respuesta.content, docs
