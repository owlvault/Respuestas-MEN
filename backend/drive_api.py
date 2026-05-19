import os
import io
from typing import List, Dict, Any, Optional
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaFileUpload
import google.auth

class DriveManager:
    """Manejador para interactuar con la API de Google Drive desde GCP."""
    
    def __init__(self):
        # En Cloud Run asume las credenciales por defecto (Service Account)
        try:
            self.credentials, self.project = google.auth.default(
                scopes=['https://www.googleapis.com/auth/drive']
            )
            self.service = build('drive', 'v3', credentials=self.credentials)
        except Exception as e:
            print(f"[!] Error de autenticación con Google: {e}")
            self.service = None

    def compartir_carpeta(self, folder_id: str, email: str, role: str = 'writer') -> dict:
        """Comparte una carpeta de Drive con un correo específico."""
        user_permission = {
            'type': 'user',
            'role': role,
            'emailAddress': email
        }
        return self.service.permissions().create(
            fileId=folder_id,
            body=user_permission,
            fields='id',
            sendNotificationEmail=False
        ).execute()

    def buscar_y_filtrar_archivos(self, folder_id: str, query_filter: str = "", order_by: str = "name") -> List[dict]:
        """
        Busca, filtra y ordena archivos dentro de una carpeta de Drive.
        Ejemplo de query_filter: "mimeType='application/pdf'" o "name contains 'PST'"
        """
        archivos = []
        page_token = None
        base_query = f"'{folder_id}' in parents and trashed=false"
        
        if query_filter:
            base_query += f" and {query_filter}"

        while True:
            results = self.service.files().list(
                q=base_query,
                spaces='drive',
                fields='nextPageToken, files(id, name, mimeType, modifiedTime, size)',
                orderBy=order_by,
                pageToken=page_token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True
            ).execute()
            
            items = results.get('files', [])
            archivos.extend(items)
                
            page_token = results.get('nextPageToken', None)
            if page_token is None:
                break
        return archivos

    def leer_archivo_en_memoria(self, file_id: str) -> bytes:
        """Descarga un archivo (ej. PDF) directamente a la memoria."""
        request = self.service.files().get_media(fileId=file_id, supportsAllDrives=True)
        file_stream = io.BytesIO()
        downloader = MediaIoBaseDownload(file_stream, request)
        done = False
        while done is False:
            status, done = downloader.next_chunk()
        return file_stream.getvalue()

    def descargar_archivo_local(self, file_id: str, dest_path: str):
        """Descarga un archivo de Drive a una ruta local (ej. FUSE montado)."""
        request = self.service.files().get_media(fileId=file_id)
        with open(dest_path, "wb") as f:
            downloader = MediaIoBaseDownload(f, request)
            done = False
            while done is False:
                status, done = downloader.next_chunk()

    def guardar_archivo(self, local_path: str, parent_folder_id: str, mime_type: str = 'application/pdf') -> dict:
        """Sube un archivo local a una carpeta específica de Google Drive."""
        file_metadata = {
            'name': os.path.basename(local_path),
            'parents': [parent_folder_id]
        }
        media = MediaFileUpload(local_path, mimetype=mime_type, resumable=True)
        file = self.service.files().create(
            body=file_metadata,
            media_body=media,
            fields='id, name',
            supportsAllDrives=True
        ).execute()
        return file

    def crear_carpeta(self, folder_name: str, parent_folder_id: str) -> str:
        """Crea una carpeta en Google Drive y devuelve su ID."""
        file_metadata = {
            'name': folder_name,
            'mimeType': 'application/vnd.google-apps.folder',
            'parents': [parent_folder_id]
        }
        file = self.service.files().create(body=file_metadata, fields='id', supportsAllDrives=True).execute()
        return file.get('id')

    def eliminar_archivo(self, file_id: str):
        """Mueve un archivo a la papelera o lo elimina definitivamente."""
        self.service.files().delete(fileId=file_id).execute()

    def obtener_metadata_archivo(self, file_id: str) -> dict:
        """Permite ver los detalles (metadata) de un archivo en Drive."""
        return self.service.files().get(
            fileId=file_id, 
            fields="id, name, mimeType, webViewLink, createdTime"
        ).execute()
