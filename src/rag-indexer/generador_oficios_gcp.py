import os
import json
from dotenv import load_dotenv
import docx
from google.cloud import storage
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import PromptTemplate
from langchain_community.document_loaders import PyMuPDFLoader

load_dotenv()

# --- CONFIGURACIÓN PARA GCP ---
BUCKET_NAME = "respuestas-men-fuentes"

# Rutas temporales en el contenedor (Cloud Run /tmp)
CHROMA_DB_DIR = "/tmp/faiss_db"
PDF_PREGUNTAS = "/tmp/2026-EE-142198.pdf"
DOCX_SALIDA = "/tmp/Borrador_Respuesta_Oficial.docx"

def sync_gcs_to_local():
    print("[*] Sincronizando recursos desde Google Cloud Storage...")
    client = storage.Client()
    bucket = client.bucket(BUCKET_NAME)
    
    # Descargar PDF
    blob_pdf = bucket.blob("Preguntas/2026-EE-142198-Correspondencia de salida-16078874.pdf_2026-EE-142198.pdf")
    blob_pdf.download_to_filename(PDF_PREGUNTAS)
    
    # Descargar FAISS DB
    os.makedirs(CHROMA_DB_DIR, exist_ok=True)
    bucket.blob("faiss_db/index.faiss").download_to_filename(os.path.join(CHROMA_DB_DIR, "index.faiss"))
    bucket.blob("faiss_db/index.pkl").download_to_filename(os.path.join(CHROMA_DB_DIR, "index.pkl"))
    print("[*] Descarga completada.")

def upload_to_gcs():
    print(f"[*] Subiendo el oficio final a gs://{BUCKET_NAME}/Respuestas/Borrador_Respuesta_Oficial.docx")
    client = storage.Client()
    bucket = client.bucket(BUCKET_NAME)
    blob = bucket.blob("Respuestas/Borrador_Respuesta_Oficial.docx")
    blob.upload_from_filename(DOCX_SALIDA)
    print("[*] Subida completada exitosamente.")

# Usamos el modelo solicitado: Gemini 1.5 Pro para razonamiento complejo y tono oficial
LLM_MODEL = "gemini-1.5-pro" 

def extraer_requerimientos(llm, pdf_path):
    print(f"[*] Analizando el documento de requerimientos del MEN: {os.path.basename(pdf_path)}")
    loader = PyMuPDFLoader(pdf_path)
    docs = loader.load()
    texto_pdf = "\n".join([doc.page_content for doc in docs])
    
    prompt = PromptTemplate(
        template="""
Eres un analista legal gubernamental. Tu tarea es leer el siguiente documento oficial de requerimientos y extraer UNA LISTA EXACTA de las preguntas, solicitudes o requerimientos que se deben responder.
Devuelve la lista en formato JSON, donde cada elemento tenga la estructura: {{"id": "REQ-1", "texto": "texto de la pregunta"}}. No agregues formato Markdown (```json), solo devuelve el texto plano del JSON.

DOCUMENTO:
{documento}
""",
        input_variables=["documento"]
    )
    
    respuesta = llm.invoke(prompt.format(documento=texto_pdf))
    # Limpieza básica por si el modelo incluye marcas markdown
    json_text = respuesta.content.replace("```json", "").replace("```", "").strip()
    try:
        requerimientos = json.loads(json_text)
        print(f"[*] Se encontraron {len(requerimientos)} requerimientos.")
        return requerimientos
    except json.JSONDecodeError as e:
        print("[!] Error decodificando la lista de requerimientos. El modelo no devolvió un JSON válido.")
        print("Respuesta cruda del modelo:\n", respuesta.content)
        return []

def redactar_respuesta(llm, vectorstore, requerimiento):
    print(f"\n  -> Buscando evidencias para: {requerimiento['texto'][:80]}...")
    
    # Buscar contexto en la base de datos de fuentes
    retriever = vectorstore.as_retriever(search_kwargs={"k": 20}) # Traer los 20 mejores fragmentos
    docs = retriever.invoke(requerimiento['texto'])
    
    context_text = ""
    for idx, doc in enumerate(docs):
        source = doc.metadata.get('source', 'Fuente Desconocida')
        context_text += f"\n--- Fragmento [{source}] ---\n{doc.page_content}\n"
        
    prompt = PromptTemplate(
        template="""
Eres el redactor oficial de respuestas gubernamentales del Ministerio. 
Se te ha asignado redactar la respuesta oficial y diplomática al siguiente requerimiento, utilizando ESTRICTA Y EXCLUSIVAMENTE las pruebas proporcionadas.

REGLAS INQUEBRANTABLES:
1. NO USES conocimiento externo ni de internet.
2. Si el contexto no contiene la respuesta, debes redactar: "Revisados los archivos a la fecha, no se cuenta con información en las fuentes documentales suministradas que permita dar respuesta a esta solicitud." No inventes excusas.
3. El tono debe ser altamente formal, corporativo y objetivo.
4. CITA SIEMPRE LA FUENTE. Al mencionar un hecho, al final de la oración pon el nombre del documento exacto entre corchetes, ej: [NombreArchivo.pdf].
5. Redacta la respuesta en uno o dos párrafos contundentes.

CONTEXTO (PRUEBAS DOCUMENTALES):
{context}

REQUERIMIENTO A RESPONDER:
{requerimiento}

REDACCIÓN DE LA RESPUESTA OFICIAL:
""",
        input_variables=["context", "requerimiento"]
    )
    
    print(f"  -> Redactando respuesta con Gemini 3.1 Pro...")
    respuesta = llm.invoke(prompt.format(context=context_text, requerimiento=requerimiento['texto']))
    return respuesta.content

def generar_documento_oficial():
    print("="*60)
    print(" ORQUESTADOR DE GENERACIÓN DE OFICIOS - RESPUESTAS MEN (GCP) ")
    print("="*60)
    
    # Preparar el entorno Cloud (Descargar archivos del Bucket)
    sync_gcs_to_local()
    
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        print("[!] ERROR FATAL: No se encontró la variable GOOGLE_API_KEY.")
        return
        
    llm = ChatGoogleGenerativeAI(model=LLM_MODEL, temperature=0.0, google_api_key=api_key) # Temperatura 0 = Sin alucinaciones
    
    # Cargar base de datos
    embeddings = HuggingFaceEmbeddings(model_name="paraphrase-multilingual-MiniLM-L12-v2")
    
    try:
        vectorstore = FAISS.load_local(CHROMA_DB_DIR, embeddings, allow_dangerous_deserialization=True)
    except Exception as e:
        print(f"[!] Error cargando la base de datos FAISS. Asegúrate de haber ejecutado document_indexer.py primero. Error: {e}")
        return

    # Paso 1: Extraer Preguntas
    requerimientos = extraer_requerimientos(llm, PDF_PREGUNTAS)
    if not requerimientos:
        return
        
    # Paso 2 y 3: Crear archivo de Word e iterar
    doc = docx.Document()
    doc.add_heading('Borrador de Respuesta a Requerimientos', 0)
    
    for req in requerimientos:
        doc.add_heading(f"Referencia: {req['id']}", level=2)
        doc.add_paragraph(req['texto'], style='Intense Quote')
        
        # Redactar usando RAG
        respuesta_oficial = redactar_respuesta(llm, vectorstore, req)
        
        # Agregar al documento
        doc.add_paragraph(respuesta_oficial)
        doc.add_paragraph("-" * 40)
        
    # Guardar documento localmente en /tmp
    doc.save(DOCX_SALIDA)
    
    # Subir documento de regreso al Bucket de GCS
    upload_to_gcs()
    
    print("="*60)
    print(f"[*] ¡OFICIO GENERADO EXITOSAMENTE Y SUBIDO A CLOUD STORAGE!")

if __name__ == "__main__":
    # Necesitamos instalar python-docx si no lo tienes
    generar_documento_oficial()
