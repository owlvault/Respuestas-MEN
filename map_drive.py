import google.auth
from googleapiclient.discovery import build
from google.oauth2 import service_account

creds = service_account.Credentials.from_service_account_file(
    'resp-men-key.json',
    scopes=['https://www.googleapis.com/auth/drive.readonly']
)
service = build('drive', 'v3', credentials=creds)

FOLDER = '1IgB1-z5kEZqouJ7fp5THQrLlTuErWX5C'
EXTENSIONES = {'pdf', 'docx', 'doc', 'pst'}

def contar_archivos(folder_id, nombre_carpeta="raiz", nivel=0):
    results = service.files().list(
        q=f"'{folder_id}' in parents and trashed=false",
        fields='files(id, name, mimeType)',
        supportsAllDrives=True,
        includeItemsFromAllDrives=True,
        pageSize=1000
    ).execute()
    items = results.get('files', [])

    psts   = [f for f in items if f['name'].lower().endswith('.pst')]
    pdfs   = [f for f in items if f['name'].lower().endswith('.pdf')]
    docxs  = [f for f in items if f['name'].lower().endswith('.docx')]
    carpetas = [f for f in items if 'folder' in f['mimeType']]
    otros  = [f for f in items if not any([
        f['name'].lower().endswith(e) for e in ['.pdf','.pst','.docx','.doc']
    ]) and 'folder' not in f['mimeType']]

    indent = "  " * nivel
    print(f"{indent}[DIR] {nombre_carpeta}/")
    print(f"{indent}  PDFs   : {len(pdfs)}")
    print(f"{indent}  DOCXs  : {len(docxs)}")
    print(f"{indent}  PSTs   : {len(psts)}")
    print(f"{indent}  Otros  : {len(otros)}")
    print(f"{indent}  Subcarpetas: {len(carpetas)}")

    for p in psts:
        print(f"{indent}  --> PST: {p['name']}")

    for carpeta in carpetas:
        contar_archivos(carpeta['id'], carpeta['name'], nivel + 1)

contar_archivos(FOLDER, "Fuentes")
