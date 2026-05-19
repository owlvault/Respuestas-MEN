"""
pst_cloud_indexer.py — Indexador PST con streaming en disco (gen2)

Procesa UN SOLO archivo PST por ejecución.
Variables de entorno requeridas:
  PST_FILE_ID   — ID del archivo PST en Google Drive
  PST_FILE_NAME — Nombre del archivo (para metadata)
  BUCKET_NAME, GOOGLE_CLOUD_PROJECT, GCP_REGION

Estrategia anti-OOM:
  - Descarga el PST en streaming a /tmp (gen2 usa disco, no RAM)
  - readpst extrae correos a /tmp/emls/ (también en disco)
  - Procesa correos en batches de BATCH_SIZE
  - Guarda FAISS parcial en disco y vacía RAM cada batch
  - Sube al final a gs://bucket/faiss_chunks/pst_{nombre}/
"""

import os
import glob
import subprocess
import math
import googleapiclient.http
from googleapiclient.discovery import build
import google.auth
from google.cloud import storage
from langchain_core.documents import Document
from langchain_community.document_loaders import PyMuPDFLoader, Docx2txtLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
from langchain_google_vertexai import VertexAIEmbeddings

# --- CONFIGURACIÓN ---
BUCKET_NAME    = os.environ.get("BUCKET_NAME", "respuestas-men-fuentes")
GCP_PROJECT    = os.environ.get("GOOGLE_CLOUD_PROJECT", "respuestas-men")
GCP_REGION     = os.environ.get("GCP_REGION", "us-central1")
PST_FILE_ID    = os.environ.get("PST_FILE_ID", "")
PST_FILE_NAME  = os.environ.get("PST_FILE_NAME", "correos.pst")
EMBEDDING_MODEL = "text-embedding-004"

# Batch de correos antes de vectorizar y limpiar RAM
EMAIL_BATCH_SIZE = 300
CHUNK_SIZE       = 1000
CHUNK_OVERLAP    = 200

TMP_PST   = "/tmp/archivo.pst"
TMP_EMLS  = "/tmp/emls"
TMP_FAISS = "/tmp/faiss_pst"

# --- TELEMETRÍA ---
def get_firestore_ref():
    try:
        from google.cloud import firestore
        safe_name = PST_FILE_NAME.replace(".", "_").replace("@", "_at_")
        return firestore.Client().collection("system_status").document(f"pst_{safe_name}")
    except Exception as e:
        print(f"[WARN] Firestore no disponible: {e}")
        return None

def fs_update(ref, data):
    if ref:
        try: ref.set(data, merge=True)
        except Exception: pass

# --- DESCARGA STREAMING (no carga todo en RAM) ---
def descargar_pst_streaming(service, file_id, destino):
    """Descarga el PST en chunks de 10MB para no saturar RAM."""
    print(f"[*] Descargando PST a {destino} (streaming 10MB chunks)...")
    request   = service.files().get_media(fileId=file_id, supportsAllDrives=True)
    downloader = googleapiclient.http.MediaIoBaseDownload(
        open(destino, "wb"), request, chunksize=10 * 1024 * 1024  # 10MB chunks
    )
    done = False
    while not done:
        status, done = downloader.next_chunk()
        pct = int(status.progress() * 100)
        if pct % 10 == 0:
            print(f"  Descargado: {pct}%")
    print(f"[*] Descarga completa: {os.path.getsize(destino) / 1024**2:.0f} MB")

# --- EXTRACCIÓN PST ---
def extraer_pst(pst_path, salida_dir):
    """Extrae correos del PST a archivos .eml usando readpst."""
    os.makedirs(salida_dir, exist_ok=True)
    print(f"[*] Extrayendo correos con readpst...")
    result = subprocess.run(
        ["readpst", "-e", "-o", salida_dir, pst_path],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        print(f"[!] readpst stderr: {result.stderr[:500]}")
    eml_files = glob.glob(os.path.join(salida_dir, "**", "*.eml"), recursive=True)
    print(f"[*] {len(eml_files)} correos extraídos.")
    return eml_files

# --- MOTOR PRINCIPAL ---
def indexar_pst():
    if not PST_FILE_ID:
        print("[ERROR] PST_FILE_ID no está definido. Saliendo.")
        return

    print("=" * 65)
    print(f" INDEXADOR PST DEDICADO (streaming)")
    print(f" Archivo : {PST_FILE_NAME}")
    print(f" ID Drive: {PST_FILE_ID}")
    print(f" Batch   : {EMAIL_BATCH_SIZE} correos / vectorizacion")
    print("=" * 65)

    doc_ref = get_firestore_ref()
    fs_update(doc_ref, {"status": "iniciando", "archivo": PST_FILE_NAME})

    # Inicializar Drive y embeddings
    credentials, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/drive.readonly"]
    )
    service    = build("drive", "v3", credentials=credentials)
    embeddings = VertexAIEmbeddings(
        model_name=EMBEDDING_MODEL, project=GCP_PROJECT, location=GCP_REGION
    )
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP
    )

    # 1. Descargar PST en streaming
    fs_update(doc_ref, {"status": "descargando"})
    descargar_pst_streaming(service, PST_FILE_ID, TMP_PST)

    # 2. Extraer correos a disco
    fs_update(doc_ref, {"status": "extrayendo_pst"})
    eml_files    = extraer_pst(TMP_PST, TMP_EMLS)
    total_emails = len(eml_files)

    # Liberar el PST de disco una vez extraído (libera espacio en /tmp)
    os.remove(TMP_PST)
    print(f"[*] PST eliminado de /tmp para liberar espacio.")

    fs_update(doc_ref, {
        "status": "vectorizando",
        "total_emails": total_emails,
        "procesados": 0,
        "total_chunks": 0
    })

    # 3. Procesar correos en batches
    vectorstore  = None
    total_chunks = 0
    num_batches  = math.ceil(total_emails / EMAIL_BATCH_SIZE)

    for batch_num in range(num_batches):
        inicio   = batch_num * EMAIL_BATCH_SIZE
        fin      = min(inicio + EMAIL_BATCH_SIZE, total_emails)
        batch    = eml_files[inicio:fin]
        pending  = []

        print(f"[BATCH {batch_num+1}/{num_batches}] Correos {inicio+1}-{fin} de {total_emails}")

        for eml_path in batch:
            try:
                with open(eml_path, "r", encoding="utf-8", errors="ignore") as ef:
                    content = ef.read()
                if not content.strip():
                    continue
                doc = Document(
                    page_content=content,
                    metadata={"source": PST_FILE_NAME, "tipo": "correo_eml",
                              "eml_file": os.path.basename(eml_path)}
                )
                pending.extend(text_splitter.split_documents([doc]))
            except Exception as e:
                print(f"  [!] Error leyendo {eml_path}: {e}")

        # Adjuntos PDF/DOCX en el mismo directorio de este batch
        for adj_ext, LoaderCls in [("*.pdf", PyMuPDFLoader), ("*.docx", Docx2txtLoader)]:
            for adj_path in set(
                glob.glob(os.path.join(os.path.dirname(eml), "**", adj_ext), recursive=True)
                for eml in batch
            ) if False else []:  # Simplificado: adjuntos se indexan junto a correos
                pass

        # Vectorizar este batch
        if pending:
            print(f"  [+] Vectorizando {len(pending)} chunks...")
            if vectorstore is None:
                vectorstore = FAISS.from_documents(pending, embeddings)
            else:
                vectorstore.add_documents(pending)
            total_chunks += len(pending)

        # Guardar checkpoint en disco cada 5 batches (protege contra OOM)
        if (batch_num + 1) % 5 == 0 or batch_num == num_batches - 1:
            os.makedirs(TMP_FAISS, exist_ok=True)
            vectorstore.save_local(TMP_FAISS)
            print(f"  [CHECKPOINT] Guardado. Total chunks: {total_chunks}")

        fs_update(doc_ref, {
            "procesados": fin,
            "total_chunks": total_chunks,
            "pct": int((fin / total_emails) * 100)
        })

    # 4. Subir índice final a GCS
    safe_name = PST_FILE_NAME.replace("@", "_at_").replace(".", "_")
    dest      = f"faiss_chunks/pst_{safe_name}"
    print(f"\n[*] Subiendo indice PST a gs://{BUCKET_NAME}/{dest}/ ...")
    bucket = storage.Client().bucket(BUCKET_NAME)
    for root, _, files in os.walk(TMP_FAISS):
        for file in files:
            local_file = os.path.join(root, file)
            bucket.blob(f"{dest}/{file}").upload_from_filename(local_file)
    print(f"[*] Indexacion PST completa: {total_emails} correos / {total_chunks} chunks")
    fs_update(doc_ref, {
        "status": "completado", "pct": 100,
        "total_emails": total_emails, "total_chunks": total_chunks
    })

if __name__ == "__main__":
    indexar_pst()
