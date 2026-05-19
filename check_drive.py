import google.auth
from googleapiclient.discovery import build

def main():
    try:
        creds, project = google.auth.default(scopes=['https://www.googleapis.com/auth/drive'])
        service = build('drive', 'v3', credentials=creds)

        folder_id = '1IgB1-z5kEZqouJ7fp5THQrLlTuErWX5C'
        
        # Primero ver si tenemos acceso a la carpeta en si
        try:
            folder = service.files().get(fileId=folder_id, fields="name").execute()
            print(f"Carpeta principal encontrada: {folder.get('name')}")
        except Exception as e:
            print(f"ERROR: No se pudo acceder a la carpeta padre. {e}")
            return

        results = service.files().list(
            q=f"'{folder_id}' in parents and trashed=false",
            fields='files(id, name, mimeType)'
        ).execute()

        files = results.get('files', [])
        print(f"Archivos encontrados: {len(files)}")
        for f in files:
            print(f"- {f['name']} ({f['mimeType']})")
    except Exception as e:
        print(f"Error general: {e}")

if __name__ == '__main__':
    main()
