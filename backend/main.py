import os
# Forzar variables de entorno local para evitar errores por olvido en powershell
os.environ.setdefault("GOOGLE_APPLICATION_CREDENTIALS", r"d:\Respuesta MEN\resp-men-key.json")
os.environ.setdefault("GCS_MOUNT_DIR", r"d:\Respuesta MEN")

from fastapi import FastAPI, HTTPException

from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from .drive_api import DriveManager
from .rag_engine import RAGEngine
from .pdf_generator import generar_oficio_pdf, generar_detalle_fuentes_pdf, generar_documento_afinamiento
import pymupdf
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

app = FastAPI(title="Respuestas MEN API", description="API para el sistema RAG 100% GCP")



MOUNT_DIR = os.environ.get("GCS_MOUNT_DIR", "/tmp/gcs_fuse")
FAISS_DIR = os.path.join(MOUNT_DIR, "faiss_db")

drive_mgr = DriveManager()

# Variables globales para rastreo de progreso en memoria
procesos = {}

class SyncRequest(BaseModel):
    folder_id: str

class GenerateRequest(BaseModel):
    folder_id: str
    requerimiento_id: str
    pregunta: str

class SearchRequest(BaseModel):
    query: str

@app.get("/api/health")
def health_check():
    return {"status": "ok", "cloud": "GCP"}

@app.get("/api/progress/{folder_id}")
def get_progress(folder_id: str):
    return procesos.get(folder_id, {
        "estado": "Inactivo",
        "docs_indexados": 0,
        "pst_detectados": 0,
        "pst_extraidos": 0,
        "emails_adjuntos_indexados": 0,
        "indicadores_generacion": ""
    })

@app.get("/api/debug/{folder_id}")
def debug_folder(folder_id: str):
    """Retorna todo el contenido de la carpeta para depurar qué está viendo el Service Account"""
    archivos = drive_mgr.buscar_y_filtrar_archivos(folder_id, query_filter="")
    return {"archivos_en_raiz": archivos}

@app.post("/api/sync_folder")
def sync_y_vectorizar(req: SyncRequest):
    procesos[req.folder_id] = {
        "estado": "Buscando carpeta Fuentes...",
        "docs_indexados": 0, "pst_detectados": 0, "pst_extraidos": 0, "emails_adjuntos_indexados": 0, "indicadores_generacion": ""
    }
    
    # Debug: Buscar todas las carpetas dentro para ver si es problema de nombres
    carpetas_todas = drive_mgr.buscar_y_filtrar_archivos(req.folder_id, query_filter="")
    print(f"[*] Contenido de {req.folder_id}: {carpetas_todas}")

    # Intentar buscar la carpeta Fuentes sin filtro estricto de mimeType por si es un acceso directo
    carpetas = drive_mgr.buscar_y_filtrar_archivos(
        req.folder_id, query_filter="name contains 'Fuente' or name contains 'fuente'"
    )
    if not carpetas:
        procesos[req.folder_id]["estado"] = "Error: Carpeta Fuentes no encontrada"
        raise HTTPException(status_code=404, detail="No se encontró la carpeta 'Fuentes' en el Drive compartido.")
    
    fuentes_id = carpetas[0]['id']
    procesos[req.folder_id]["estado"] = "Carpeta Fuentes encontrada. Buscando PDFs..."
    
    archivos = drive_mgr.buscar_y_filtrar_archivos(fuentes_id, query_filter="mimeType='application/pdf'")
    
    documentos_langchain = []
    procesos[req.folder_id]["estado"] = "Cargando Motor RAG y descargando Base Histórica del MEN (400+ MB). Toma ~1 min..."
    rag = RAGEngine(FAISS_DIR)
    
    os.makedirs(MOUNT_DIR, exist_ok=True)
    
    procesos[req.folder_id]["estado"] = f"Procesando {len(archivos)} PDFs encontrados..."
    
    for idx, arch in enumerate(archivos):
        local_path = os.path.join(MOUNT_DIR, arch['name'])
        try:
            drive_mgr.descargar_archivo_local(arch['id'], local_path)
            doc_pdf = pymupdf.open(local_path)
            texto_completo = ""
            for page in doc_pdf:
                texto_completo += page.get_text()
            doc_pdf.close()
            
            # Chunking semantico unificado (identico al indexador cloud)
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=1000, chunk_overlap=200,
                separators=["\n\n", "\n", ". ", " ", ""]
            )
            doc_lc = Document(
                page_content=texto_completo,
                metadata={
                    "source": arch['name'],
                    "tipo": arch['name'].rsplit('.', 1)[-1].lower(),
                    "fecha_documento": arch.get('modifiedTime', '')[:10],
                }
            )
            chunks = text_splitter.split_documents([doc_lc])
            documentos_langchain.extend(chunks)
            
            procesos[req.folder_id]["docs_indexados"] = idx + 1
            procesos[req.folder_id]["estado"] = f"Extrayendo texto de {arch['name']}..."
            
        except Exception as e:
            print(f"[!] Error procesando {arch['name']}: {e}")
        finally:
            if os.path.exists(local_path):
                os.remove(local_path)
                
    procesos[req.folder_id]["estado"] = "Indexando documentos con Vertex AI..."
    rag.indexar_documentos(documentos_langchain)
    
    procesos[req.folder_id]["estado"] = "Indexación completada."
    return {"status": "success", "archivos_procesados": len(archivos), "fragmentos": len(documentos_langchain)}

@app.post("/api/questions")
def extraer_preguntas(req: SyncRequest):
    carpetas = drive_mgr.buscar_y_filtrar_archivos(
        req.folder_id, query_filter="name contains 'Pregunta' or name contains 'pregunta'"
    )
    if not carpetas:
        raise HTTPException(status_code=404, detail="No se encontró la carpeta 'Pregunta'.")
        
    pregunta_id = carpetas[0]['id']
    archivos = drive_mgr.buscar_y_filtrar_archivos(pregunta_id, query_filter="mimeType='application/pdf'")
    
    if not archivos:
        raise HTTPException(status_code=404, detail="No se encontró ningún PDF en la carpeta Pregunta.")
        
    pdf_id = archivos[0]['id']
    pdf_bytes = drive_mgr.leer_archivo_en_memoria(pdf_id)
    
    doc_pdf = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    texto = ""
    for page in doc_pdf:
        texto += page.get_text()
    doc_pdf.close()
    
    rag = RAGEngine(FAISS_DIR)
    preguntas = rag.extraer_preguntas_men(texto)
    
    return {"status": "success", "preguntas": preguntas}

@app.post("/api/search")
def buscar_documentos(req: SearchRequest):
    rag = RAGEngine(FAISS_DIR)
    if rag.vectorstore is None:
        raise HTTPException(status_code=404, detail="No hay base de datos indexada en FAISS.")
    
    retriever = rag.vectorstore.as_retriever(search_kwargs={"k": 15})
    docs = retriever.invoke(req.query)
    
    resultados = []
    for doc in docs:
        resultados.append({
            "source": doc.metadata.get('source', 'Desconocido'),
            "tipo": doc.metadata.get('tipo', 'Desconocido'),
            "fecha": doc.metadata.get('fecha_documento', 'Desconocida'),
            "content": doc.page_content
        })
    return {"status": "success", "resultados": resultados}

@app.post("/api/generate_answer")
def generar_respuesta(req: GenerateRequest):
    if req.folder_id not in procesos:
        procesos[req.folder_id] = {}
        
    procesos[req.folder_id]["indicadores_generacion"] = f"Alistando Motor RAG y descargando Base de Datos Histórica (Toma ~1 minuto en frío)..."
    rag = RAGEngine(FAISS_DIR)
    
    procesos[req.folder_id]["indicadores_generacion"] = f"Generando respuesta para {req.requerimiento_id}..."
    
    respuesta_texto, documentos_contexto = rag.redactar_respuesta(req.pregunta)
    procesos[req.folder_id]["indicadores_generacion"] = f"Respuesta generada. Preparando PDFs..."
    
    carpetas_resp = drive_mgr.buscar_y_filtrar_archivos(
        req.folder_id, query_filter="(name contains 'Respuestas' or name contains 'respuestas') and mimeType='application/vnd.google-apps.folder'"
    )
    if not carpetas_resp:
        procesos[req.folder_id]["indicadores_generacion"] = "Creando carpeta Respuestas..."
        resp_id = drive_mgr.crear_carpeta("Respuestas", req.folder_id)
    else:
        resp_id = carpetas_resp[0]['id']
        
    subcarpetas = drive_mgr.buscar_y_filtrar_archivos(
        resp_id, query_filter="name contains 'oficios_MEN' and mimeType='application/vnd.google-apps.folder'"
    )
    if not subcarpetas:
        procesos[req.folder_id]["indicadores_generacion"] = "Creando subcarpeta oficios_MEN..."
        oficios_men_id = drive_mgr.crear_carpeta("oficios_MEN", resp_id)
    else:
        oficios_men_id = subcarpetas[0]['id']
    
    os.makedirs(MOUNT_DIR, exist_ok=True)
    pdf_oficio_path = os.path.join(MOUNT_DIR, f"oficio_{req.requerimiento_id}.pdf")
    pdf_fuentes_path = os.path.join(MOUNT_DIR, f"detalle_fuentes_{req.requerimiento_id}.pdf")
    txt_afinamiento_path = os.path.join(MOUNT_DIR, f"afinamiento_{req.requerimiento_id}.txt")
    
    generar_oficio_pdf(pdf_oficio_path, req.requerimiento_id, req.pregunta, respuesta_texto)
    generar_detalle_fuentes_pdf(pdf_fuentes_path, req.requerimiento_id, req.pregunta, documentos_contexto)
    generar_documento_afinamiento(txt_afinamiento_path, req.requerimiento_id, req.pregunta, documentos_contexto)
    
    procesos[req.folder_id]["indicadores_generacion"] = f"Subiendo archivos generados a Drive..."
    try:
        drive_mgr.guardar_archivo(pdf_oficio_path, oficios_men_id)
        drive_mgr.guardar_archivo(pdf_fuentes_path, oficios_men_id)
        drive_mgr.guardar_archivo(txt_afinamiento_path, oficios_men_id)
        
        # Solo borrar localmente si se subió con éxito
        os.remove(pdf_oficio_path)
        os.remove(pdf_fuentes_path)
        os.remove(txt_afinamiento_path)
        procesos[req.folder_id]["indicadores_generacion"] = f"Finalizado exitosamente."
        return {"status": "success", "mensaje": "PDFs generados y subidos a Drive exitosamente."}
    except Exception as e:
        print(f"Error subiendo a Drive (probablemente restricción de Mi Unidad): {e}")
        procesos[req.folder_id]["indicadores_generacion"] = f"Generado localmente. (Drive bloqueó la subida por cuota)"
        return {"status": "success", "mensaje": "PDFs generados localmente. Revisa la carpeta D:\\Respuesta MEN"}

app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")
