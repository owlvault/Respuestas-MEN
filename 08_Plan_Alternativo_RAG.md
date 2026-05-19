# Plan Alternativo: Solución al Motor RAG en Serverless

El problema de fondo ("Internal Server Error" o errores `KeyError: '__fields_set__'`) se debe a una **incompatibilidad arquitectónica** al usar FAISS dentro de un entorno Serverless (Cloud Run).

## Análisis del Problema de Fondo
Has intentado usar "Monkey-patching" en otros chats para arreglar los objetos `Document` de Langchain durante la deserialización de `pickle`. Esto falla o es muy frágil por las siguientes razones:
1. **Infierno de Serialización (Pickle + Pydantic):** El archivo `index.pkl` guarda el estado interno de la clase `Document` con una versión antigua de Pydantic/LangChain. Al hacer deploy en Cloud Run con versiones más recientes (Pydantic v2), el método `__setstate__` falla irremediablemente.
2. **Anti-patrón Serverless:** Descargar y cargar un archivo de 118MB (que se expande a >400MB en RAM) en cada "Cold Start" de Cloud Run agota la memoria del contenedor (OOM - Out of Memory) y genera tiempos muertos (Timeouts), lo que el balanceador de carga de GCP interpreta como un Error 500.
3. **Problema de Concurrencia:** Si una instancia de Cloud Run indexa nuevos PDFs en `/api/sync_folder` y sube el nuevo FAISS a GCS, las demás instancias activas no se enteran y se genera un "split-brain" (desincronización).

---

## El Plan Alternativo

He realizado una prueba de concepto creando un **Unpickler Personalizado** que esquiva la clase de Langchain/Pydantic por completo, y logré extraer exitosamente los **104,049 documentos** del archivo `index.pkl` que tienes localmente. 

El plan se divide en dos fases:

### Fase 1: Solución Inmediata (Desacoplar Pydantic de los Datos)
En lugar de forzar a Cloud Run a deserializar objetos obsoletos, vamos a extraer los textos puros y reconstruir el índice de forma agnóstica.

1. **Migración de Datos Offline:** Usar un script para leer `index.pkl` con el unpickler personalizado y exportar los 104,049 documentos a un formato estándar de texto plano: `docstore.json`.
2. **Parche en el Motor RAG (`backend/rag_engine.py`):**
   - El código en producción dejará de usar `FAISS.load_local()` con `allow_dangerous_deserialization=True`.
   - En su lugar, el backend cargará los vectores puros (`index.faiss` - que es un binario nativo C++) y el archivo `docstore.json`.
   - Reconstruiremos el mapeo de `Document` instanciándolos con la *versión actual* de LangChain en tiempo de ejecución.
   - **Resultado:** ¡Cero errores de Pickle/Pydantic!

### Fase 2: Solución Arquitectónica Definitiva (Adiós FAISS)
FAISS en memoria no es apto para Cloud Run si la base de datos supera los ~50MB. Para que la arquitectura "100% GCP Serverless" sea robusta:

1. **Migrar a Cloud SQL con `pgvector`:**
   Desplegar una instancia serverless de PostgreSQL en GCP y habilitar la extensión `pgvector`.
   - **Ventajas:** Cloud Run no tiene que descargar nada en el "cold start". Las consultas RAG (Similarity Search) se delegan al motor de base de datos SQL.
   - **Concurrencia:** Múltiples contenedores pueden insertar y consultar documentos en tiempo real sin desincronización.
2. **Alternativa:** Usar **Vertex AI Vector Search** (antiguo Matching Engine), que está nativamente integrado con los Vertex AI Embeddings que ya usas.
