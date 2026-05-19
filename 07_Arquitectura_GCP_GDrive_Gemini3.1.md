# Arquitectura RAG en GCP (Google Drive + Gemini 3.1 Pro)

Este documento detalla el diseño de la solución RAG desplegada de forma nativa en Google Cloud Platform (GCP). El objetivo es automatizar la respuesta formal a los requerimientos del Ministerio de Educación Nacional (MEN), leyendo directamente desde Google Drive y minimizando los costos de infraestructura, pero utilizando **Gemini 3.1 Pro** para garantizar una redacción impecable y razonamiento jurídico avanzado.

---

## 1. Topología del Sistema

El flujo del sistema se compone de 3 grandes bloques:

1.  **Sincronización y Extracción (ETL Batch)**
2.  **Base de Datos Vectorial Serverless**
3.  **Orquestador de Generación de Oficios (Gemini 3.1 Pro)**

### A. Sincronización y Extracción (ETL)
*   **Origen:** Google Drive (Carpeta "Fuentes").
*   **Problema:** La API de Google Drive tiene límites de lectura. Leer 7500 archivos y extraer PSTs directamente desde la API en cada consulta colapsaría el sistema y sería muy lento.
*   **Solución en GCP:** 
    *   Se crea un **Google Cloud Storage (GCS) Bucket** (Costo: ~$0.02 / GB al mes).
    *   Se despliega un **Cloud Run Job** (Procesamiento por lotes). Este Job se conecta a la API de Drive, descarga los archivos nuevos, extrae el texto de los PDFs y los correos de los PSTs.
    *   **Vectorización:** Utilizaremos la API nativa de Google Vertex AI con el modelo `text-embedding-004`. Es increíblemente barato (aprox. $0.025 dólares por cada millón de tokens). Vectorizar toda tu biblioteca costará solo unos pocos dólares y es 100 veces más rápido que procesarlo localmente.

### B. Almacenamiento Vectorial (Control Extremo de Costos)
*   Las bases de datos vectoriales empresariales en la nube (como Vertex AI Vector Search o Pinecone) cobran una tarifa plana por hora solo por estar encendidas (pueden superar los $100 dólares mensuales).
*   **Nuestra solución "Low-Cost":** Utilizaremos la librería **FAISS**. El Cloud Run Job del paso anterior generará el archivo de índice FAISS (que pesa unos pocos Megabytes) y lo guardará estáticamente en tu bucket de Google Cloud Storage. 
*   **Costo de la base de datos:** **$0 mensuales**. Solo pagarás el almacenamiento del archivo estático en el Bucket.

### C. Generador Automático del Oficio (Gemini 3.1 Pro)
Se crea un segundo servicio en **Cloud Run** (o se ejecuta localmente apuntando a la nube) llamado `GeneradorOficios`. Este es el cerebro del sistema:

1.  **Análisis del Requerimiento:** El servicio lee el PDF de preguntas del MEN (`2026-EE-142198.pdf`) y le pide a **Gemini 3.1 Pro** que lo estructure y extraiga una lista exacta de las preguntas a responder.
2.  **Búsqueda en FAISS:** Para cada pregunta, el servicio descarga temporalmente a memoria el índice FAISS desde el Bucket de GCS y busca los 30 fragmentos de documentos/correos más relevantes.
3.  **Redacción Oficial:** Se ensambla un *Prompt* estricto exigiendo un tono gubernamental, oficial y sustentado.
4.  **Generación con Gemini 3.1 Pro:**
    *   Se utiliza la versión **3.1 Pro** por su altísima capacidad para hilar argumentos legales, corporativos y complejos sin perder el hilo conductor, manteniendo las citas intactas.
    *   **Control de Costos:** Aunque la versión Pro es más costosa por token que la versión Flash, la estamos utilizando **únicamente** en la fase final de redacción del documento (y no para vectorizar). El costo por redactar un informe completo de 10 páginas rondará apenas unos centavos de dólar.
5.  **Entrega:** El sistema junta todas las respuestas, ensambla un archivo Microsoft Word (`.docx`) y lo sube automáticamente a la carpeta de "Respuestas" en tu Google Drive.

---

## 2. Flujo de Costos Estimados (Para 7500 archivos)

Para mantener el presupuesto al mínimo, la arquitectura elude servicios administrados caros (Bases de datos continuas, máquinas virtuales siempre encendidas).

| Componente | Uso en GCP | Costo Estimado |
| :--- | :--- | :--- |
| **Almacenamiento (GCS)** | Guardar los textos y el índice FAISS. | **~$0.50 USD / mes** |
| **Cómputo (Cloud Run Jobs)** | Procesamiento y chunking de los 7500 archivos. | **~$0.50 USD** (Pago único por ejecución) |
| **Embeddings (Vertex AI)** | Convertir todo el texto a vectores con `text-embedding-004`. | **~$2.00 a $5.00 USD** (Pago único por indexar) |
| **Generación (Gemini 3.1 Pro)** | Leer contexto y redactar un informe oficial detallado. | **~$0.10 a $0.30 USD** (Por cada oficio generado) |
| **Vector DB Continua** | Descartado. Usamos FAISS alojado en Storage. | **$0.00** |

**Costo total inicial de indexación:** Menos de $10 USD.
**Costo mensual fijo de mantenimiento:** Menos de $1 USD.
**Costo por informe generado:** Centavos.

---

## 3. Próximos Pasos para Implementar

Para hacer esto realidad, los pasos técnicos serían:

1.  **Habilitar APIs en tu Proyecto GCP:**
    *   Habilitar `Google Drive API` (para leer la carpeta Fuentes).
    *   Habilitar `Vertex AI API` (Para acceder a los Embeddings y a Gemini 3.1 Pro).
2.  **Configurar Credenciales (Service Account):**
    *   Crear una Cuenta de Servicio en GCP y descargar su llave `.json`.
    *   Compartir la carpeta de Google Drive a ese correo de la Cuenta de Servicio (ej. `mi-bot@respuestas-men.iam.gserviceaccount.com`).
3.  **Programar el Pipeline:**
    *   Escribir el script que sincroniza Drive -> GCS.
    *   Escribir el `generador_oficio_gcp.py` que lee el PDF del MEN, consulta FAISS y le pasa el contexto a `gemini-3.1-pro` a través de Vertex AI.
