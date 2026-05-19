"""
worker.py — Worker unificado para procesamiento de archivos (PDF, DOCX, PST)

Cada instancia:
  1. Lee su CLOUD_RUN_TASK_INDEX
  2. Consulta Firestore por archivos asignados a ella con status=PENDING
  3. Procesa cada archivo uno a uno:
     - PDF/DOCX: descarga → PyMuPDF/Docx2txt → chunker → embedding_batcher → FAISS
     - PST: descarga streaming → readpst → email_parser por .eml → chunker → batcher → FAISS
  4. Checkpoints cada 500 chunks a disco
  5. Sube indice parcial a GCS al final

Variables de entorno:
  CLOUD_RUN_TASK_INDEX, CLOUD_RUN_TASK_COUNT
  GDRIVE_FOLDER_ID, BUCKET_NAME, GOOGLE_CLOUD_PROJECT, GCP_REGION
"""

import os
import glob
import math
import subprocess
import google.auth
import googleapiclient.http
from googleapiclient.discovery import build
from google.cloud import storage
from langchain_core.documents import Document
from langchain_community.document_loaders import PyMuPDFLoader, Docx2txtLoader

from shared.chunker import chunk_documents, chunk_text
from shared.embedding_batcher import EmbeddingBatcher
from shared.email_parser import parse_eml
from shared.firestore_tracker import FileTracker

# --- CONFIGURACION ---
BUCKET_NAME = os.environ.get("BUCKET_NAME", "respuestas-men-fuentes")
GCP_PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "respuestas-men")
GCP_REGION = os.environ.get("GCP_REGION", "us-central1")
GDRIVE_FOLDER_ID = os.environ.get("GDRIVE_FOLDER_ID", "1IgB1-z5kEZqouJ7fp5THQrLlTuErWX5C")

TASK_INDEX = int(os.environ.get("CLOUD_RUN_TASK_INDEX", "0"))
TASK_COUNT = int(os.environ.get("CLOUD_RUN_TASK_COUNT", "1"))

TMP_DIR = "/tmp/processing"
TMP_PST = "/tmp/pst_work"
FAISS_DIR = f"/tmp/faiss_task_{TASK_INDEX}"

CHECKPOINT_EVERY = 500  # Guardar FAISS cada N chunks


def obtener_servicio_drive():
    credentials, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/drive.readonly"]
    )
    return build("drive", "v3", credentials=credentials)


def listar_archivos_drive(service, folder_id):
    """Lista recursiva de TODOS los archivos procesables."""
    archivos, page_token = [], None
    EXTS = {"pdf", "docx", "doc", "pst"}
    while True:
        results = service.files().list(
            q=f"'{folder_id}' in parents and trashed=false",
            spaces="drive",
            fields="nextPageToken, files(id, name, mimeType, size, modifiedTime)",
            pageToken=page_token,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
            pageSize=1000,
        ).execute()
        for item in results.get("files", []):
            if item["mimeType"] == "application/vnd.google-apps.folder":
                archivos.extend(listar_archivos_drive(service, item["id"]))
            else:
                ext = item["name"].rsplit(".", 1)[-1].lower() if "." in item["name"] else ""
                if ext in EXTS:
                    archivos.append(item)
        page_token = results.get("nextPageToken")
        if not page_token:
            break
    return archivos


def descargar_archivo(service, file_id, file_name):
    """Descarga un archivo de Drive a disco local."""
    os.makedirs(TMP_DIR, exist_ok=True)
    safe_name = os.path.basename(file_name.replace("/", "_"))
    file_path = os.path.join(TMP_DIR, safe_name)
    request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
    with open(file_path, "wb") as f:
        downloader = googleapiclient.http.MediaIoBaseDownload(f, request, chunksize=10*1024*1024)
        done = False
        while not done:
            status, done = downloader.next_chunk()
    return file_path


def procesar_pdf_docx(service, file_info, batcher, tracker):
    """Procesa un PDF o DOCX: descarga → extraccion → chunking → embedding."""
    file_id = file_info["id"]
    file_name = file_info["name"]
    ext = file_name.rsplit(".", 1)[-1].lower()
    modified = file_info.get("modifiedTime", "")[:10]  # YYYY-MM-DD

    tracker.mark_processing(file_id)

    try:
        local_path = descargar_archivo(service, file_id, file_name)
        LoaderCls = PyMuPDFLoader if ext == "pdf" else Docx2txtLoader
        raw_docs = LoaderCls(local_path).load()

        # Enriquecer metadata
        for d in raw_docs:
            d.metadata.update({
                "source": file_name,
                "tipo": ext,
                "fecha_documento": modified,
                "ruta_carpeta": file_info.get("ruta_carpeta", ""),
            })

        chunks = chunk_documents(raw_docs)
        os.remove(local_path)

        if not chunks:
            tracker.mark_completed(file_id, 0)
            return []

        tracker.update_progress(file_id, len(chunks))
        return chunks

    except Exception as e:
        tracker.mark_failed(file_id, str(e))
        print(f"  [!] Error procesando {file_name}: {e}")
        return []


def procesar_pst(service, file_info, batcher, tracker):
    """Procesa un PST: descarga streaming → readpst → parse emails → chunk."""
    file_id = file_info["id"]
    file_name = file_info["name"]

    tracker.mark_processing(file_id)
    os.makedirs(TMP_PST, exist_ok=True)

    pst_path = os.path.join(TMP_PST, "archivo.pst")
    eml_dir = os.path.join(TMP_PST, "emls")

    try:
        # 1. Descargar PST en streaming
        print(f"  [PST] Descargando {file_name}...")
        request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
        with open(pst_path, "wb") as f:
            downloader = googleapiclient.http.MediaIoBaseDownload(
                f, request, chunksize=10*1024*1024
            )
            done = False
            while not done:
                status, done = downloader.next_chunk()
                pct = int(status.progress() * 100)
                if pct % 20 == 0:
                    print(f"    Descargado: {pct}%")

        size_mb = os.path.getsize(pst_path) / 1024**2
        print(f"  [PST] Descarga completa: {size_mb:.0f} MB")

        # 2. Extraer correos
        os.makedirs(eml_dir, exist_ok=True)
        print(f"  [PST] Extrayendo con readpst...")
        result = subprocess.run(
            ["readpst", "-e", "-o", eml_dir, pst_path],
            capture_output=True, text=True, timeout=3600
        )
        if result.returncode != 0:
            print(f"  [!] readpst stderr: {result.stderr[:300]}")

        # Liberar PST original
        os.remove(pst_path)

        eml_files = glob.glob(os.path.join(eml_dir, "**", "*.eml"), recursive=True)
        print(f"  [PST] {len(eml_files)} correos extraidos")

        # 3. Parsear y chunking email por email
        all_chunks = []
        for i, eml_path in enumerate(eml_files):
            parsed = parse_eml(eml_path)
            if not parsed:
                continue

            # Construir texto enriquecido para indexar
            header_text = (
                f"Asunto: {parsed['asunto']}\n"
                f"De: {parsed['de']}\n"
                f"Fecha: {parsed['fecha'] or 'desconocida'}\n\n"
            )
            full_text = header_text + parsed['cuerpo_limpio']

            metadata = {
                "source": file_name,
                "tipo": "correo_eml",
                "asunto": parsed["asunto"][:200],
                "remitente": parsed["de"][:100],
                "fecha_documento": parsed["fecha"] or "",
                "eml_file": os.path.basename(eml_path),
            }

            chunks = chunk_text(full_text, metadata)
            all_chunks.extend(chunks)

            # Eliminar .eml procesado para liberar disco
            os.remove(eml_path)

            if (i + 1) % 500 == 0:
                print(f"    Parseados {i+1}/{len(eml_files)} correos, "
                      f"{len(all_chunks)} chunks acumulados")

        tracker.update_progress(file_id, len(all_chunks))
        return all_chunks

    except Exception as e:
        tracker.mark_failed(file_id, str(e))
        print(f"  [!] Error procesando PST {file_name}: {e}")
        return []


def run_worker():
    print("=" * 65)
    print(f" WORKER v2 — Tarea {TASK_INDEX + 1} de {TASK_COUNT}")
    print(f" Bucket: {BUCKET_NAME} | Region: {GCP_REGION}")
    print("=" * 65)

    service = obtener_servicio_drive()
    batcher = EmbeddingBatcher(project=GCP_PROJECT, region=GCP_REGION)
    tracker = FileTracker()

    # Obtener lista de archivos y calcular mi slice
    print("\n[1/4] Listando archivos en Drive...")
    todos = listar_archivos_drive(service, GDRIVE_FOLDER_ID)
    EXTS = {"pdf", "docx", "doc", "pst"}
    procesables = [f for f in todos if f["name"].rsplit(".", 1)[-1].lower() in EXTS]
    total = len(procesables)

    chunk_size = math.ceil(total / TASK_COUNT)
    inicio = TASK_INDEX * chunk_size
    fin = min(inicio + chunk_size, total)
    mi_lista = procesables[inicio:fin]

    print(f"  Total archivos en Drive: {total} | Mi slice: [{inicio}:{fin}] = {len(mi_lista)}")

    # Deduplicar: si el orchestrator elimino duplicados de Firestore, respetarlo.
    # Tambien deduplicar por nombre (mismo archivo en dos carpetas).
    seen_names = set()
    mi_lista_dedup = []
    for f in mi_lista:
        fname = f["name"]
        if fname not in seen_names:
            seen_names.add(fname)
            mi_lista_dedup.append(f)
        else:
            print(f"  [SKIP] Duplicado por nombre: {fname}")
    mi_lista = mi_lista_dedup
    print(f"  Archivos unicos a procesar: {len(mi_lista)}")

    # Procesar archivos
    print(f"\n[2/4] Procesando {len(mi_lista)} archivos...")
    vectorstore = None
    total_chunks = 0
    pending_chunks = []
    completed = 0
    failed = 0

    for idx, file_info in enumerate(mi_lista):
        file_id = file_info["id"]
        file_name = file_info["name"]
        ext = file_name.rsplit(".", 1)[-1].lower()
        print(f"\n  [{idx+1}/{len(mi_lista)}] {file_name} ({ext})")

        status = tracker.get_status(file_id)
        if status in ("COMPLETED", "PROCESSING"):
            print(f"    -> [SKIP] Estado actual: {status}")
            continue

        if ext in ("pdf", "docx", "doc"):
            chunks = procesar_pdf_docx(service, file_info, batcher, tracker)
        elif ext == "pst":
            chunks = procesar_pst(service, file_info, batcher, tracker)
        else:
            continue

        if chunks:
            pending_chunks.extend(chunks)
            tracker.mark_completed(file_info["id"], len(chunks))
            completed += 1
        else:
            failed += 1

        # Checkpoint: vectorizar y guardar cada CHECKPOINT_EVERY chunks
        if len(pending_chunks) >= CHECKPOINT_EVERY:
            print(f"  [CHECKPOINT] Vectorizando {len(pending_chunks)} chunks...")
            if vectorstore is None:
                vectorstore = batcher.create_faiss_from_documents(pending_chunks)
            else:
                batcher.add_documents_safe(vectorstore, pending_chunks)
            total_chunks += len(pending_chunks)
            pending_chunks = []

            # Guardar a disco
            os.makedirs(FAISS_DIR, exist_ok=True)
            vectorstore.save_local(FAISS_DIR)
            print(f"  [CHECKPOINT] Guardado. Total chunks: {total_chunks}")

    # Flush final
    if pending_chunks:
        print(f"\n[3/4] Flush final: vectorizando {len(pending_chunks)} chunks...")
        if vectorstore is None:
            vectorstore = batcher.create_faiss_from_documents(pending_chunks)
        else:
            batcher.add_documents_safe(vectorstore, pending_chunks)
        total_chunks += len(pending_chunks)

    # Subir a GCS
    print(f"\n[4/4] Subiendo indice a GCS...")
    if vectorstore:
        os.makedirs(FAISS_DIR, exist_ok=True)
        vectorstore.save_local(FAISS_DIR)

        dest = f"faiss_chunks/task_{TASK_INDEX}"
        bucket = storage.Client().bucket(BUCKET_NAME)
        for root, _, files in os.walk(FAISS_DIR):
            for file in files:
                local_file = os.path.join(root, file)
                bucket.blob(f"{dest}/{file}").upload_from_filename(local_file)

        print(f"  Subido a gs://{BUCKET_NAME}/{dest}/")

    print(f"\n{'=' * 65}")
    print(f" WORKER {TASK_INDEX} COMPLETADO")
    print(f" Archivos: {completed} ok / {failed} fallidos")
    print(f" Chunks totales: {total_chunks}")
    print(f" API calls: {batcher.stats}")
    print(f"{'=' * 65}")


if __name__ == "__main__":
    run_worker()
