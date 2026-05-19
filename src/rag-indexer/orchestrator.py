"""
orchestrator.py — Fase 1: Discovery + Registro en Firestore

Responsabilidades:
  1. Conecta a Google Drive API
  2. Lista recursivamente todos los archivos (PDF, DOCX, PST)
  3. Registra cada archivo en Firestore con status=PENDING
  4. Asigna cada archivo a una tarea (round-robin)
  5. NO DESCARGA NADA. Solo metadata.

Uso:
  python orchestrator.py

Variables de entorno:
  GDRIVE_FOLDER_ID — ID de la carpeta raiz en Drive
  TOTAL_WORKERS    — Numero de workers que procesaran (para asignar tareas)
"""

import os
import google.auth
from googleapiclient.discovery import build
from shared.firestore_tracker import FileTracker, RunTracker

# --- CONFIGURACION ---
GDRIVE_FOLDER_ID = os.environ.get("GDRIVE_FOLDER_ID", "1IgB1-z5kEZqouJ7fp5THQrLlTuErWX5C")
TOTAL_WORKERS = int(os.environ.get("TOTAL_WORKERS", "10"))

# Extensiones que procesamos
PROCESABLE_EXTS = {"pdf", "docx", "doc", "pst"}


def obtener_servicio_drive():
    credentials, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/drive.readonly"]
    )
    return build("drive", "v3", credentials=credentials)


def listar_archivos_recursivo(service, folder_id, ruta_actual=""):
    """Lista recursivamente TODOS los archivos con su ruta completa.

    Retorna una lista de dicts con: id, name, mimeType, size, ruta_carpeta
    """
    archivos = []
    page_token = None

    while True:
        results = service.files().list(
            q=f"'{folder_id}' in parents and trashed=false",
            spaces="drive",
            fields="nextPageToken, files(id, name, mimeType, size, modifiedTime, createdTime)",
            pageToken=page_token,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
            pageSize=1000,  # Max page size para minimizar calls API
        ).execute()

        for item in results.get("files", []):
            if item["mimeType"] == "application/vnd.google-apps.folder":
                # Recursion en subcarpetas
                sub_ruta = f"{ruta_actual}/{item['name']}" if ruta_actual else item['name']
                archivos.extend(listar_archivos_recursivo(service, item["id"], sub_ruta))
            else:
                ext = item["name"].rsplit(".", 1)[-1].lower() if "." in item["name"] else ""
                if ext in PROCESABLE_EXTS:
                    archivos.append({
                        "id": item["id"],
                        "name": item["name"],
                        "tipo": ext,
                        "size_bytes": int(item.get("size", 0)),
                        "ruta_carpeta": ruta_actual,
                        "modified_time": item.get("modifiedTime", ""),
                    })

        page_token = results.get("nextPageToken")
        if not page_token:
            break

    return archivos


def run_orchestrator():
    print("=" * 65)
    print(" ORCHESTRATOR — Discovery & Registro")
    print(f" Drive Folder: {GDRIVE_FOLDER_ID}")
    print(f" Workers asignados: {TOTAL_WORKERS}")
    print("=" * 65)

    # 1. Listar archivos
    service = obtener_servicio_drive()
    print("\n[1/3] Listando archivos en Drive (recursivo)...")
    archivos = listar_archivos_recursivo(service, GDRIVE_FOLDER_ID)
    print(f"       Encontrados: {len(archivos)} archivos procesables")

    # Estadisticas por tipo
    por_tipo = {}
    for a in archivos:
        por_tipo[a["tipo"]] = por_tipo.get(a["tipo"], 0) + 1
    for tipo, count in sorted(por_tipo.items()):
        print(f"       - {tipo.upper()}: {count}")

    # 2. Registrar en Firestore con asignacion round-robin
    print(f"\n[2/3] Registrando en Firestore y asignando tareas...")
    tracker = FileTracker()
    run_tracker = RunTracker()

    # Separar PSTs (se asignan a workers dedicados) de docs (round-robin)
    psts = [a for a in archivos if a["tipo"] == "pst"]
    docs = [a for a in archivos if a["tipo"] != "pst"]

    # Los PSTs van a los ultimos workers (dedicados)
    pst_workers = min(len(psts), max(1, TOTAL_WORKERS // 5))  # ~20% de workers para PSTs
    doc_workers = TOTAL_WORKERS - pst_workers

    registered = 0
    for idx, archivo in enumerate(docs):
        task_idx = idx % doc_workers
        tracker.register_file(
            file_id=archivo["id"],
            name=archivo["name"],
            tipo=archivo["tipo"],
            size_bytes=archivo["size_bytes"],
            ruta=archivo["ruta_carpeta"],
            assigned_task=task_idx,
        )
        registered += 1
        if registered % 500 == 0:
            print(f"       ... {registered}/{len(archivos)} registrados")

    for idx, pst in enumerate(psts):
        task_idx = doc_workers + (idx % pst_workers)
        tracker.register_file(
            file_id=pst["id"],
            name=pst["name"],
            tipo="pst",
            size_bytes=pst["size_bytes"],
            ruta=pst["ruta_carpeta"],
            assigned_task=task_idx,
        )
        registered += 1

    print(f"       Total registrados: {registered}")
    print(f"       Workers para docs: 0..{doc_workers-1} ({len(docs)} archivos)")
    print(f"       Workers para PSTs: {doc_workers}..{TOTAL_WORKERS-1} ({len(psts)} archivos)")

    # 3. Iniciar run
    run_tracker.start_run(total_files=len(archivos))

    print(f"\n[3/3] Orchestrator completado.")
    print(f"\n  Siguiente paso — ejecutar el worker pool:")
    print(f"  gcloud run jobs execute worker-pool \\")
    print(f"    --tasks={TOTAL_WORKERS} --parallelism={TOTAL_WORKERS} \\")
    print(f"    --region=us-central1 --project=respuestas-men")
    print(f"\n  Run ID: {run_tracker.run_id}")


if __name__ == "__main__":
    run_orchestrator()
