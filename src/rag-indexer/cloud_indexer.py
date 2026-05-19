import os
import glob
import subprocess
from googleapiclient.discovery import build
import google.auth
from google.cloud import storage
from langchain_core.documents import Document
from langchain_community.document_loaders import PyMuPDFLoader, Docx2txtLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
from langchain_google_vertexai import VertexAIEmbeddings

# --- CONFIGURACIÓN ---
BUCKET_NAME      = os.environ.get("BUCKET_NAME", "respuestas-men-fuentes")
GCP_PROJECT      = os.environ.get("GOOGLE_CLOUD_PROJECT", "respuestas-men")
GCP_REGION       = os.environ.get("GCP_REGION", "us-central1")
GDRIVE_FOLDER_ID = os.environ.get("GDRIVE_FOLDER_ID", "1IgB1-z5kEZqouJ7fp5THQrLlTuErWX5C")
EMBEDDING_MODEL  = "text-embedding-004"
BATCH_SIZE       = 150

# Soporte para tareas paralelas (Cloud Run Jobs --tasks=N)
TASK_INDEX = int(os.environ.get("CLOUD_RUN_TASK_INDEX", "0"))
TASK_COUNT = int(os.environ.get("CLOUD_RUN_TASK_COUNT", "1"))

TMP_DIR      = "/tmp/processing"
FAISS_DB_DIR = f"/tmp/faiss_chunk_{TASK_INDEX}"

# --- TELEMETRÍA (opcional) ---
def get_firestore_ref():
    try:
        from google.cloud import firestore
        db = firestore.Client()
        return db.collection("system_status").document(f"indexer_task_{TASK_INDEX}")
    except Exception as e:
        print(f"[WARN] Firestore no disponible: {e}")
        return None

def fs_update(ref, data):
    if ref:
        try: ref.set(data, merge=True)
        except Exception: pass

# --- GOOGLE DRIVE ---
def obtener_servicio_drive():
    credentials, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/drive.readonly"]
    )
    return build("drive", "v3", credentials=credentials)

def listar_archivos_drive(service, folder_id):
    archivos, page_token = [], None
    while True:
        results = service.files().list(
            q=f"'{folder_id}' in parents and trashed=false",
            spaces="drive",
            fields="nextPageToken, files(id, name, mimeType)",
            pageToken=page_token,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True
        ).execute()
        for item in results.get("files", []):
            if item["mimeType"] == "application/vnd.google-apps.folder":
                archivos.extend(listar_archivos_drive(service, item["id"]))
            else:
                archivos.append(item)
        page_token = results.get("nextPageToken")
        if not page_token:
            break
    return archivos

def descargar_archivo_drive(service, file_id, file_name):
    os.makedirs(TMP_DIR, exist_ok=True)
    safe_name = os.path.basename(file_name.replace("/", "_"))
    file_path = os.path.join(TMP_DIR, safe_name)
    # Descarga en chunks para no saturar RAM
    request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
    with open(file_path, "wb") as f:
        downloader = request
        chunk = downloader.execute()
        f.write(chunk)
    return file_path

# --- VECTORIZACIÓN ---
def flush_batch(vectorstore, pending_docs, embeddings):
    if not pending_docs:
        return vectorstore
    if vectorstore is None:
        return FAISS.from_documents(pending_docs, embeddings)
    vectorstore.add_documents(pending_docs)
    return vectorstore

# --- MOTOR PRINCIPAL ---
def indexar_chunk():
    print("=" * 65)
    print(f" INDEXADOR PDF/DOCX — Tarea {TASK_INDEX + 1} de {TASK_COUNT}")
    print(f" Embeddings: {EMBEDDING_MODEL} | Batch: {BATCH_SIZE}")
    print("=" * 65)

    doc_ref = get_firestore_ref()

    service  = obtener_servicio_drive()
    print("[*] Listando archivos en Drive...")
    todos    = listar_archivos_drive(service, GDRIVE_FOLDER_ID)

    # Filtrar solo PDF/DOCX (no PST — el job dedicado los maneja)
    EXTS = {"pdf", "docx", "doc"}
    docs = [f for f in todos
            if f["name"].rsplit(".", 1)[-1].lower() in EXTS]
    total = len(docs)

    # Dividir la lista entre las tareas paralelas
    chunk_size = (total + TASK_COUNT - 1) // TASK_COUNT
    inicio     = TASK_INDEX * chunk_size
    fin        = min(inicio + chunk_size, total)
    mi_lista   = docs[inicio:fin]

    print(f"[*] Total PDFs/DOCXs: {total} | Esta tarea: [{inicio}:{fin}] = {len(mi_lista)} archivos")
    fs_update(doc_ref, {"status": "procesando", "total": len(mi_lista), "procesados": 0})

    embeddings    = VertexAIEmbeddings(model_name=EMBEDDING_MODEL, project=GCP_PROJECT, location=GCP_REGION)
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    vectorstore   = None
    pending_docs  = []
    total_chunks  = 0

    for idx, f in enumerate(mi_lista):
        file_id, file_name = f["id"], f["name"]
        ext = file_name.rsplit(".", 1)[-1].lower()
        pct = int((idx / max(len(mi_lista), 1)) * 100)
        print(f"  [{idx+1}/{len(mi_lista)}] ({pct}%) {file_name}")
        fs_update(doc_ref, {"current_file": file_name, "procesados": idx, "pct": pct})

        try:
            local_path = descargar_archivo_drive(service, file_id, file_name)
            LoaderCls  = PyMuPDFLoader if ext == "pdf" else Docx2txtLoader
            raw = LoaderCls(local_path).load()
            for d in raw:
                d.metadata.update({"source": file_name, "tipo": ext})
            pending_docs.extend(text_splitter.split_documents(raw))
            os.remove(local_path)

            if len(pending_docs) >= BATCH_SIZE:
                print(f"  [BATCH] Vectorizando {len(pending_docs)} chunks...")
                vectorstore   = flush_batch(vectorstore, pending_docs, embeddings)
                total_chunks += len(pending_docs)
                pending_docs  = []
                fs_update(doc_ref, {"total_chunks": total_chunks})

        except Exception as e:
            print(f"  [!] Error en {file_name}: {e}")

    # Flush final
    if pending_docs:
        vectorstore   = flush_batch(vectorstore, pending_docs, embeddings)
        total_chunks += len(pending_docs)

    # Subir chunk a GCS
    if vectorstore:
        dest = f"faiss_chunks/docs_task_{TASK_INDEX}"
        os.makedirs(FAISS_DB_DIR, exist_ok=True)
        vectorstore.save_local(FAISS_DB_DIR)
        print(f"[*] Subiendo chunk a gs://{BUCKET_NAME}/{dest}/ ...")
        bucket = storage.Client().bucket(BUCKET_NAME)
        for root, _, files in os.walk(FAISS_DB_DIR):
            for file in files:
                local_file = os.path.join(root, file)
                bucket.blob(f"{dest}/{file}").upload_from_filename(local_file)
        print(f"[*] Chunk {TASK_INDEX} subido. {total_chunks} chunks totales.")
        fs_update(doc_ref, {"status": "completado", "total_chunks": total_chunks, "pct": 100})
    else:
        print("[!] No se indexo ningun documento en esta tarea.")

if __name__ == "__main__":
    indexar_chunk()
