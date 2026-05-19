"""
firestore_tracker.py — Tracking de estado por archivo con tolerancia a fallos

Esquema Firestore:
  Collection: indexer_files/{file_drive_id}
  Collection: indexer_runs/{run_id}

Si Firestore no esta disponible, degrada silenciosamente a logs.
"""

import os
from datetime import datetime, timezone
from typing import Optional


def _get_client():
    """Lazy init del cliente Firestore."""
    try:
        from google.cloud import firestore
        return firestore.Client()
    except Exception as e:
        print(f"[WARN] Firestore no disponible: {e}")
        return None


class FileTracker:
    """Registra y actualiza el estado de procesamiento por archivo."""

    COLLECTION = "indexer_files"

    def __init__(self):
        self._client = _get_client()

    def register_file(self, file_id: str, name: str, tipo: str,
                      size_bytes: int, ruta: str, assigned_task: int = 0):
        """Registra un archivo como PENDING si no existe o estaba FAILED."""
        if not self._client:
            return
        try:
            ref = self._client.collection(self.COLLECTION).document(file_id)
            doc = ref.get()
            if doc.exists:
                data = doc.to_dict()
                if data.get("status") == "COMPLETED":
                    return  # Ya procesado, idempotente
            ref.set({
                "name": name,
                "tipo": tipo,
                "size_bytes": size_bytes,
                "ruta_carpeta": ruta,
                "status": "PENDING",
                "assigned_task": assigned_task,
                "chunks_generated": 0,
                "error_message": None,
                "registered_at": datetime.now(timezone.utc).isoformat(),
            }, merge=True)
        except Exception as e:
            print(f"[WARN] Error registrando archivo en Firestore: {e}")

    def mark_processing(self, file_id: str):
        self._update(file_id, {
            "status": "PROCESSING",
            "started_at": datetime.now(timezone.utc).isoformat(),
        })

    def mark_completed(self, file_id: str, chunks: int):
        self._update(file_id, {
            "status": "COMPLETED",
            "chunks_generated": chunks,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })

    def mark_failed(self, file_id: str, error: str):
        self._update(file_id, {
            "status": "FAILED",
            "error_message": error[:500],
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })

    def update_progress(self, file_id: str, chunks_so_far: int):
        self._update(file_id, {"chunks_generated": chunks_so_far})

    def get_pending_files(self, task_index: int = None) -> list[dict]:
        """Retorna archivos pendientes, opcionalmente filtrados por tarea."""
        if not self._client:
            return []
        try:
            query = self._client.collection(self.COLLECTION).where(
                "status", "in", ["PENDING", "FAILED"]
            )
            if task_index is not None:
                query = query.where("assigned_task", "==", task_index)
            return [{"id": doc.id, **doc.to_dict()} for doc in query.stream()]
        except Exception as e:
            print(f"[WARN] Error consultando Firestore: {e}")
            return []

    def get_status(self, file_id: str) -> str:
        """Obtiene el status de un archivo. Retorna 'UNKNOWN' si falla."""
        if not self._client:
            return "UNKNOWN"
        try:
            doc = self._client.collection(self.COLLECTION).document(file_id).get()
            if doc.exists:
                return doc.to_dict().get("status", "UNKNOWN")
        except Exception as e:
            pass
        return "UNKNOWN"

    def _update(self, file_id: str, data: dict):
        if not self._client:
            return
        try:
            self._client.collection(self.COLLECTION).document(file_id).set(
                data, merge=True
            )
        except Exception as e:
            print(f"[WARN] Error actualizando Firestore: {e}")


class RunTracker:
    """Registra y actualiza el estado global de una ejecucion del pipeline."""

    COLLECTION = "indexer_runs"

    def __init__(self):
        self._client = _get_client()
        self.run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    def start_run(self, total_files: int):
        if not self._client:
            return
        try:
            self._client.collection(self.COLLECTION).document(self.run_id).set({
                "started_at": datetime.now(timezone.utc).isoformat(),
                "total_files": total_files,
                "completed": 0,
                "failed": 0,
                "status": "RUNNING",
            })
        except Exception:
            pass

    def update_run(self, completed: int, failed: int):
        if not self._client:
            return
        try:
            self._client.collection(self.COLLECTION).document(self.run_id).set({
                "completed": completed,
                "failed": failed,
            }, merge=True)
        except Exception:
            pass

    def finish_run(self, completed: int, failed: int):
        if not self._client:
            return
        try:
            self._client.collection(self.COLLECTION).document(self.run_id).set({
                "completed": completed,
                "failed": failed,
                "status": "COMPLETED",
                "finished_at": datetime.now(timezone.utc).isoformat(),
            }, merge=True)
        except Exception:
            pass
