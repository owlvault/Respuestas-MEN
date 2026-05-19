"""
grant_drive_access.py
─────────────────────
Diagnóstico y corrección de permisos del Service Account sobre la carpeta de Google Drive.

USO:
  python grant_drive_access.py --check          # Solo verifica el acceso actual
  python grant_drive_access.py --grant          # Agrega el SA como lector de la carpeta
                                                 # (requiere que tú tengas Editor/Owner del Drive)

El Service Account que necesita acceso es:
  resp-men@respuestas-men.iam.gserviceaccount.com

La carpeta Drive objetivo es:
  ID: 1IgB1-z5kEZqouJ7fp5THQrLlTuErWX5C
"""

import os
import sys
import argparse
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# ─── CONFIGURACIÓN ─────────────────────────────────────────────
SA_KEY_FILE    = os.path.join(os.path.dirname(__file__), "resp-men-key.json")
SA_EMAIL       = "resp-men@respuestas-men.iam.gserviceaccount.com"
DRIVE_FOLDER_ID = "1IgB1-z5kEZqouJ7fp5THQrLlTuErWX5C"

SCOPES_SA    = ["https://www.googleapis.com/auth/drive.readonly"]
SCOPES_OWNER = ["https://www.googleapis.com/auth/drive"]


def build_service_sa():
    """Construye cliente Drive autenticado como Service Account."""
    creds = service_account.Credentials.from_service_account_file(SA_KEY_FILE, scopes=SCOPES_SA)
    return build("drive", "v3", credentials=creds)


def check_access():
    """Verifica si el Service Account puede ver la carpeta y su contenido."""
    print(f"\n{'='*60}")
    print(f" VERIFICACIÓN DE ACCESO — Service Account")
    print(f" SA:     {SA_EMAIL}")
    print(f" Folder: {DRIVE_FOLDER_ID}")
    print(f"{'='*60}")

    service = build_service_sa()

    # 1. Intentar obtener metadatos de la carpeta
    print("\n[1] Probando acceso a la carpeta raíz...")
    try:
        folder = service.files().get(
            fileId=DRIVE_FOLDER_ID,
            fields="name, id, mimeType",
            supportsAllDrives=True
        ).execute()
        print(f"    [OK] ACCESO OK - Carpeta: '{folder.get('name')}'")
    except HttpError as e:
        print(f"    [ERROR] SIN ACCESO - Error {e.status_code}: {e.reason}")
        print(f"\n    ACCION REQUERIDA:")
        print(f"    Abre Google Drive, localiza la carpeta y haz clic en 'Compartir'.")
        print(f"    Agrega el correo: {SA_EMAIL}")
        print(f"    Rol: Lector (Viewer) — el sistema solo lee, no escribe en fuentes.")
        return False

    # 2. Listar primer nivel
    print("\n[2] Listando contenido del primer nivel...")
    try:
        results = service.files().list(
            q=f"'{DRIVE_FOLDER_ID}' in parents and trashed=false",
            fields="files(id, name, mimeType)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
            pageSize=10
        ).execute()
        files = results.get("files", [])
        print(f"    [OK] {len(files)} archivo(s)/carpeta(s) visibles (mostrando hasta 10):")
        for f in files:
            tipo = "[DIR]" if "folder" in f["mimeType"] else "[DOC]"
            print(f"       {tipo} {f['name']}")
        if len(files) == 0:
            print("    [WARN] La carpeta esta vacia o el SA no tiene acceso a los elementos internos.")
        return True
    except HttpError as e:
        print(f"    ❌ Error listando contenido: {e}")
        return False


def grant_access_via_owner_oauth():
    """
    Agrega el SA como lector de la carpeta usando credenciales OAuth del propietario.
    REQUIERE que el usuario autentique con su cuenta de Google (propietario del Drive).
    """
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("[!] Instala google-auth-oauthlib: pip install google-auth-oauthlib")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f" CONCEDER ACCESO AL SERVICE ACCOUNT")
    print(f" SA: {SA_EMAIL}")
    print(f" Carpeta Drive ID: {DRIVE_FOLDER_ID}")
    print(f"{'='*60}")

    # Necesitarías un client_secrets.json de una app OAuth configurada en el proyecto
    CLIENT_SECRETS = os.path.join(os.path.dirname(__file__), "client_secrets.json")
    if not os.path.exists(CLIENT_SECRETS):
        print("\n[!] No se encontró client_secrets.json.")
        print("    Para conceder acceso programáticamente necesitas descargar las credenciales OAuth.")
        print("    Sin embargo, puedes hacerlo manualmente en 3 pasos sencillos:\n")
        print_instrucciones_manuales()
        return

    flow = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRETS, SCOPES_OWNER)
    creds = flow.run_local_server(port=0)
    service = build("drive", "v3", credentials=creds)

    permission = {
        "type": "user",
        "role": "reader",
        "emailAddress": SA_EMAIL
    }

    try:
        result = service.permissions().create(
            fileId=DRIVE_FOLDER_ID,
            body=permission,
            fields="id",
            sendNotificationEmail=False,
            supportsAllDrives=True
        ).execute()
        print(f"\n[OK] Acceso concedido exitosamente! Permission ID: {result.get('id')}")
        print(f"   El SA '{SA_EMAIL}' ahora puede leer la carpeta.")
    except HttpError as e:
        print(f"\n❌ Error concediendo acceso: {e}")


def print_instrucciones_manuales():
    print("  +======================================================+")
    print("  |  COMO COMPARTIR LA CARPETA MANUALMENTE EN 3 PASOS  |")
    print("  +======================================================+")
    print("  |                                                      |")
    print("  |  1. Abre Google Drive en tu navegador               |")
    print("  |     https://drive.google.com                        |")
    print("  |                                                      |")
    print("  |  2. Localiza la carpeta con las fuentes del MEN     |")
    print("  |     (la que contiene 'Fuentes', 'Preguntas', etc.)  |")
    print("  |                                                      |")
    print("  |  3. Clic derecho -> 'Compartir' -> Agrega el email: |")
    print(f"  |     {SA_EMAIL}     |")
    print("  |     Rol: Lector (Viewer)                            |")
    print("  |     Haz clic en 'Enviar' o 'Confirmar'              |")
    print("  |                                                      |")
    print("  |  NOTA: Si es un Shared Drive (Drive Compartido):    |")
    print("  |     Entra al Shared Drive -> Configuracion ->       |")
    print("  |     Administrar miembros -> Agrega el SA arriba     |")
    print("  |                                                      |")
    print("  +======================================================+")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Gestión de permisos Drive para el Service Account")
    parser.add_argument("--check", action="store_true", help="Verificar acceso actual del SA")
    parser.add_argument("--grant", action="store_true", help="Conceder acceso (requiere OAuth del propietario)")
    parser.add_argument("--instrucciones", action="store_true", help="Mostrar instrucciones manuales")
    args = parser.parse_args()

    if args.check:
        ok = check_access()
        if not ok:
            print("\n")
            print_instrucciones_manuales()
    elif args.grant:
        grant_access_via_owner_oauth()
    elif args.instrucciones:
        print_instrucciones_manuales()
    else:
        # Por defecto: verificar
        ok = check_access()
        if not ok:
            print("\n")
            print_instrucciones_manuales()
