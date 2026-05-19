from googleapiclient.discovery import build
import google.auth

try:
    credentials, project = google.auth.default()
    service = build('firebaserules', 'v1', credentials=credentials)
    project_name = "projects/respuestas-men"

    rules_content = """rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    match /{document=**} {
      allow read: if true;
      allow write: if false;
    }
  }
}"""

    ruleset = {
        "source": {
            "files": [
                {
                    "name": "firestore.rules",
                    "content": rules_content
                }
            ]
        }
    }

    print("[*] Creando Ruleset en GCP...")
    create_response = service.projects().rulesets().create(name=project_name, body=ruleset).execute()
    ruleset_name = create_response['name']
    print(f"[*] Ruleset creado exitosamente: {ruleset_name}")

    release_name = f"{project_name}/releases/cloud.firestore"
    release = {
        "name": release_name,
        "rulesetName": ruleset_name
    }
    
    print("[*] Aplicando (Release) el Ruleset a Firestore...")
    try:
        service.projects().releases().patch(name=release_name, body={"release": release}).execute()
        print("[*] Reglas actualizadas exitosamente mediante PATCH.")
    except Exception as e:
        print("[*] La release no existía. Creándola mediante CREATE...")
        service.projects().releases().create(name=project_name, body=release).execute()
        print("[*] Reglas publicadas exitosamente!")

except Exception as e:
    print(f"[!] Error: {e}")
