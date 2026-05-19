from google.oauth2 import service_account
from googleapiclient.discovery import build

creds = service_account.Credentials.from_service_account_file(
    'resp-men-key.json',
    scopes=['https://www.googleapis.com/auth/drive.readonly']
)
service = build('drive', 'v3', credentials=creds)

ROOT = '1IgB1-z5kEZqouJ7fp5THQrLlTuErWX5C'

# Buscar subcarpetas en la raiz
results = service.files().list(
    q=f"'{ROOT}' in parents and trashed=false and mimeType='application/vnd.google-apps.folder'",
    fields='files(id, name)',
    supportsAllDrives=True,
    includeItemsFromAllDrives=True
).execute()

for folder in results.get('files', []):
    print(f"ID: {folder['id']}  NOMBRE: {folder['name']}")

    # Buscar PSTs dentro de cada subcarpeta
    sub = service.files().list(
        q=f"'{folder['id']}' in parents and trashed=false and name contains '.pst'",
        fields='files(id, name, size)',
        supportsAllDrives=True,
        includeItemsFromAllDrives=True
    ).execute()
    for pst in sub.get('files', []):
        size_mb = int(pst.get('size', 0)) // 1024 // 1024
        print(f"   -> PST: {pst['name']} ({size_mb} MB) | ID: {pst['id']}")
