import sys
from google.cloud import firestore

try:
    db = firestore.Client(project='respuestas-men')
    docs = db.collection('indexer_files').stream()

    stats = {'PENDING': 0, 'PROCESSING': 0, 'COMPLETED': 0, 'FAILED': 0, 'TOTAL': 0, 'CHUNKS': 0}
    for doc in docs:
        data = doc.to_dict()
        status = data.get('status', 'PENDING')
        stats[status] = stats.get(status, 0) + 1
        stats['TOTAL'] += 1
        stats['CHUNKS'] += data.get('chunks_generated', 0)

    print('--- ESTADO DE PROCESAMIENTO (FIRESTORE) ---')
    print(f"Total Archivos: {stats['TOTAL']}")
    print(f"Completados:    {stats['COMPLETED']}")
    print(f"Procesando:     {stats['PROCESSING']}")
    print(f"Pendientes:     {stats['PENDING']}")
    print(f"Fallidos:       {stats['FAILED']}")
    print(f"Chunks totales: {stats['CHUNKS']}")
    
    pct = (stats['COMPLETED'] / stats['TOTAL']) * 100 if stats['TOTAL'] > 0 else 0
    print(f"Progreso Total: {pct:.2f}%")
except Exception as e:
    print(f"Error consultando Firestore: {e}", file=sys.stderr)
