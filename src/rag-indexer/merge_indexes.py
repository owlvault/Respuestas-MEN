"""
merge_indexes.py v2 — Fusiona todos los chunks FAISS paralelos en un indice unico

Lee todos los indices parciales de gs://bucket/faiss_chunks/*/
Los fusiona con FAISS.merge_from() uno por uno (liberando RAM despues de cada merge)
Sube el indice final a gs://bucket/faiss_db/
Valida la integridad del indice resultante
"""

import os
import shutil
from google.cloud import storage
from langchain_community.vectorstores import FAISS
from langchain_google_vertexai import VertexAIEmbeddings
from shared.firestore_tracker import RunTracker

BUCKET_NAME = os.environ.get("BUCKET_NAME", "respuestas-men-fuentes")
GCP_PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "respuestas-men")
GCP_REGION = os.environ.get("GCP_REGION", "us-central1")
EMBEDDING_MODEL = "text-embedding-004"

TMP_BASE = "/tmp/merge"
TMP_FINAL = "/tmp/faiss_final"


def descargar_chunk(bucket, prefix, local_dir):
    """Descarga un chunk de GCS a directorio local."""
    os.makedirs(local_dir, exist_ok=True)
    blobs = [b for b in bucket.list_blobs(prefix=prefix)
             if not b.name.endswith("/")]  # Excluir "directorios" vacios
    if not blobs:
        return False
    for blob in blobs:
        filename = os.path.basename(blob.name)
        if not filename:
            continue
        local_path = os.path.join(local_dir, filename)
        blob.download_to_filename(local_path)
    return True


def merge_indexes():
    print("=" * 65)
    print(" MERGE DE INDICES FAISS v2")
    print(f" Bucket: {BUCKET_NAME}")
    print("=" * 65)

    client = storage.Client()
    bucket = client.bucket(BUCKET_NAME)
    embeddings = VertexAIEmbeddings(
        model_name=EMBEDDING_MODEL, project=GCP_PROJECT, location=GCP_REGION
    )
    run_tracker = RunTracker()

    # Listar todos los chunks disponibles
    blobs = list(bucket.list_blobs(prefix="faiss_chunks/"))
    prefixes = set()
    for blob in blobs:
        parts = blob.name.split("/")
        if len(parts) >= 2 and parts[1]:
            prefixes.add(f"{parts[0]}/{parts[1]}/")
    chunks = sorted(prefixes)

    print(f"\n[*] Chunks encontrados: {len(chunks)}")
    for c in chunks:
        print(f"    - {c}")

    if not chunks:
        print("[!] No hay chunks para fusionar.")
        return

    # Descargar y fusionar uno por uno
    vectorstore = None
    total_vectors = 0
    merged_count = 0

    for i, prefix in enumerate(chunks):
        local_dir = os.path.join(TMP_BASE, f"chunk_{i}")
        print(f"\n[{i+1}/{len(chunks)}] Descargando {prefix}...")

        ok = descargar_chunk(bucket, prefix, local_dir)
        if not ok:
            print(f"  [!] Chunk vacio: {prefix}")
            continue

        # Verificar que existen los archivos necesarios
        has_index = os.path.exists(os.path.join(local_dir, "index.faiss"))
        has_pkl = os.path.exists(os.path.join(local_dir, "index.pkl"))
        if not (has_index and has_pkl):
            print(f"  [!] Chunk incompleto (falta index.faiss o index.pkl): {prefix}")
            shutil.rmtree(local_dir, ignore_errors=True)
            continue

        try:
            chunk_vs = FAISS.load_local(
                local_dir, embeddings, allow_dangerous_deserialization=True
            )
            chunk_size = chunk_vs.index.ntotal
            print(f"  [+] Cargado: {chunk_size} vectores")

            if vectorstore is None:
                vectorstore = chunk_vs
            else:
                vectorstore.merge_from(chunk_vs)
                del chunk_vs  # Liberar RAM

            total_vectors += chunk_size
            merged_count += 1

            # Limpiar disco del chunk ya procesado
            shutil.rmtree(local_dir, ignore_errors=True)

        except Exception as e:
            print(f"  [!] Error cargando {prefix}: {e}")
            shutil.rmtree(local_dir, ignore_errors=True)

    if vectorstore is None:
        print("\n[!] No se pudo crear el indice fusionado.")
        return

    # Validar integridad
    final_count = vectorstore.index.ntotal
    print(f"\n[*] Validacion de integridad:")
    print(f"    Vectores esperados (suma): {total_vectors}")
    print(f"    Vectores en indice final:  {final_count}")
    if final_count != total_vectors:
        print(f"    [WARN] Discrepancia de {abs(final_count - total_vectors)} vectores")

    # Guardar indice final
    os.makedirs(TMP_FINAL, exist_ok=True)
    vectorstore.save_local(TMP_FINAL)
    final_size_mb = sum(
        os.path.getsize(os.path.join(TMP_FINAL, f))
        for f in os.listdir(TMP_FINAL)
    ) / 1024**2
    print(f"    Tamano en disco: {final_size_mb:.1f} MB")

    # Subir a gs://bucket/faiss_db/
    print(f"\n[*] Subiendo indice final a gs://{BUCKET_NAME}/faiss_db/ ...")
    for root, _, files in os.walk(TMP_FINAL):
        for file in files:
            local_file = os.path.join(root, file)
            blob_path = f"faiss_db/{file}"
            bucket.blob(blob_path).upload_from_filename(local_file)
            print(f"    Subido: {blob_path}")

    print(f"\n{'=' * 65}")
    print(f" MERGE COMPLETADO")
    print(f" Chunks fusionados: {merged_count}")
    print(f" Vectores totales:  {final_count}")
    print(f" Tamano:            {final_size_mb:.1f} MB")
    print(f" Ubicacion:         gs://{BUCKET_NAME}/faiss_db/")
    print(f"{'=' * 65}")


if __name__ == "__main__":
    merge_indexes()
