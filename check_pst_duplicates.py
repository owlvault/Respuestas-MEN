"""Elimina los PSTs duplicados de Firestore (mantiene solo los de la carpeta 'Exchange')."""
from google.cloud import firestore

db = firestore.Client(project="respuestas-men")

# IDs de los duplicados en 'Archivos_PST' (mantener solo los de 'Exchange')
duplicados_a_eliminar = [
    "1WVE8DGtieP6xFuZn5-TCUTBSm3LFTakQ",  # 001.pst en Archivos_PST
    "1xAcfoyARG1IKpUMPC4Tq3ttAbIrLmL_A",   # 002.pst en Archivos_PST
    "1q7txMIuehbZZWPOBcA8Emph8deCXkv4k",   # 003.pst en Archivos_PST
]

for doc_id in duplicados_a_eliminar:
    ref = db.collection("indexer_files").document(doc_id)
    doc = ref.get()
    if doc.exists:
        data = doc.to_dict()
        print(f"Eliminando duplicado: {data['name']} (ruta: {data.get('ruta_carpeta', '?')})")
        ref.delete()
    else:
        print(f"No encontrado: {doc_id}")

print("\nVerificacion:")
remaining = list(db.collection("indexer_files").where(
    filter=firestore.FieldFilter("tipo", "==", "pst")
).stream())
print(f"PSTs restantes en Firestore: {len(remaining)}")
for doc in remaining:
    d = doc.to_dict()
    print(f"  {d['name']} → {d.get('ruta_carpeta', '?')} (status: {d.get('status')})")
