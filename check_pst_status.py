import sys
from google.cloud import firestore

try:
    db = firestore.Client(project='respuestas-men')
    # Usar Keyword argument filter como sugeria el warning anterior
    docs = db.collection('indexer_files').where(filter=firestore.FieldFilter('tipo', '==', 'pst')).stream()

    print('--- ESTADO DE LOS ARCHIVOS PST ---')
    for doc in docs:
        data = doc.to_dict()
        nombre = data.get('name', 'Desconocido')
        status = data.get('status', 'PENDING')
        chunks = data.get('chunks_generated', 0)
        error = data.get('error_message', '')
        task = data.get('assigned_task', '?')
        
        estado_str = f"[{status}] {nombre} (Task {task}) - Chunks: {chunks}"
        if status == 'FAILED':
            estado_str += f"\n  -> Error: {error}"
        elif status == 'PROCESSING':
            estado_str += f" (Extrayendo correos...)"
            
        print(estado_str)
        
except Exception as e:
    print(f"Error: {e}")
