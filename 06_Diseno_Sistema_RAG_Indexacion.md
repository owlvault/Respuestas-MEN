# Diseño del Sistema RAG: Indexación Documental y Correos (.pst)

Este documento presenta el diseño de un sistema de Generación Aumentada por Recuperación (RAG) diseñado para procesar de forma masiva más de 7500 documentos y múltiples archivos `.pst`, garantizando **el mínimo costo posible de utilización de API**, mediante el uso estratégico de modelos locales y la API de Google Gemini.

## 1. Arquitectura General del Sistema

El sistema se divide en dos fases principales: **Pipeline de Ingesta (Indexación)** y **Pipeline de Consulta (Generación de Respuestas/Informes)**.

### A. Pipeline de Ingesta (Costos de API: $0)
Todo el procesamiento, extracción y vectorización de los documentos y correos se realizará **localmente** para evitar cobros masivos por tokens de entrada en la creación de la base de datos.

1.  **Extracción de Datos (ETL):**
    *   **Archivos Documentales (7500+):** Uso de librerías en Python como `PyMuPDF` (para PDFs), `python-docx` (para Word) y `pandas` (para Excel/CSV).
    *   **Archivos PST:** Uso de `win32com.client` (aprovechando que el sistema operativo es Windows con Outlook instalado) o la librería `librdf` / `pypff` en Python para iterar sobre las carpetas del PST y extraer el cuerpo del correo, los metadatos (De, Para, Asunto, Fecha) y los archivos adjuntos.
2.  **Fragmentación (Chunking):**
    *   Los textos extraídos se dividirán en fragmentos (chunks) de aproximadamente 500-1000 tokens usando `RecursiveCharacterTextSplitter` de LangChain.
    *   **Crucial:** A cada chunk se le inyectarán metadatos precisos (nombre del archivo original, fecha, asunto del correo, número de página) para que el LLM pueda citar las fuentes más adelante.
3.  **Generación de Embeddings Locales:**
    *   En lugar de usar un servicio de pago para generar los vectores semánticos, utilizaremos un modelo de embeddings de código abierto y gratuito ejecutado localmente, como `paraphrase-multilingual-MiniLM-L12-v2` o `BAAI/bge-m3` (excelente para español).
4.  **Base de Datos Vectorial Local:**
    *   Los vectores y sus metadatos se almacenarán en una base de datos vectorial local como **ChromaDB** o **FAISS**. Estas bases de datos viven en disco (SQLite/Archivos binarios) y no requieren infraestructura en la nube ni pagos mensuales.

### B. Pipeline de Consulta y Generación (Costo de API: Muy Bajo)
Aquí es donde interviene la API de Google Gemini para redactar las respuestas o generar los informes.

1.  **Consulta del Usuario:** El usuario solicita un informe sobre un tema específico.
2.  **Búsqueda Semántica:** La pregunta se vectoriza (usando el mismo modelo local) y se buscan los *Top-K* (ej. 20-30) fragmentos más relevantes en la base de datos local.
3.  **Contextualización (Prompt Engineering):** Se construye un prompt que incluye la pregunta del usuario y todos los fragmentos recuperados, asegurando que cada fragmento incluya sus metadatos fuente.
4.  **Llamada a la API de Gemini (LLM):**
    *   **Modelo Sugerido:** `Gemini 1.5 Flash`.
    *   **¿Por qué?:** Gemini 1.5 Flash tiene un costo por token extremadamente bajo (fracciones de centavo) en comparación con las versiones "Pro", es increíblemente rápido, y cuenta con una **ventana de contexto de 1 a 2 millones de tokens**. Esto permite pasarle muchísimos fragmentos de texto (o incluso documentos enteros) en una sola llamada sin perder información.
    *   **Instrucción al Modelo (System Prompt):** Se le instruye estrictamente a Gemini que responda *solo* utilizando el contexto proporcionado y que utilice el formato `[Nombre del Documento/Correo, Página/Fecha]` para sustentar cada afirmación.

---

## 2. Estrategias de Minimización de Costos (Resumen)

Para cumplir el requerimiento de "mínimo costo de utilización de API", el diseño aplica las siguientes medidas:

| Componente | Tecnología Elegida | Justificación de Costo |
| :--- | :--- | :--- |
| **Embeddings** | HuggingFace (Local: `bge-m3`) | **$0.** Vectorizar 7500 documentos y 3 PSTs con APIs de pago (OpenAI/Google) costaría decenas de dólares. Hacerlo localmente es gratis. |
| **Base de Datos** | ChromaDB (Local) | **$0.** Almacenamiento local en disco sin costos de servicios gestionados en la nube (ej. Pinecone). |
| **Generación (LLM)** | Google `Gemini 1.5 Flash` | **Costo Mínimo.** Optimizado para tareas de síntesis y lectura rápida de grandes contextos. Costos drásticamente menores que Gemini 1.5 Pro o GPT-4o. |

---

## 3. Generación de Informes Detallados por Tema

Dado que se requiere generar informes completos sobre temas específicos referenciando fuentes, el sistema se diseñará con un **Flujo de Investigación Multi-Agente (Iterativo)**:

1.  **Descomposición del Tema:** Cuando se solicita un informe complejo, Gemini recibe el tema central y lo desglosa en sub-preguntas (ej: "Informe sobre contrataciones 2025" -> Sub-preguntas: "Contratos firmados en enero", "Problemas reportados en correos", etc.).
2.  **Recuperación Iterativa:** El sistema consulta ChromaDB para cada sub-pregunta, recopilando una base de conocimiento mucho más rica.
3.  **Redacción de Secciones:** Gemini redacta sección por sección del informe utilizando el contexto específico de cada sub-pregunta, insertando las citas (ej. *"Según el correo de X a Y [Correo_Aprobacion_2025.msg], se acordó..."*).
4.  **Ensamblaje Final:** Se unen las secciones y se añade una bibliografía o índice de fuentes referenciadas al final del documento Markdown o Word generado.

---

## 4. Requisitos Técnicos e Instalación Propuesta

Para implementar este diseño en tu entorno Windows, necesitarás:
*   **Python 3.10+**
*   **Librerías Core:** `langchain`, `langchain-google-genai` (para la API de Gemini), `chromadb` (vector DB), `sentence-transformers` (para embeddings locales).
*   **Procesamiento de Archivos:** `pymupdf` (pdf), `python-docx` (word), `extract-msg` o `pywin32` (para leer los .pst/correos).
*   **Llave de API:** Una clave de API de Google AI Studio o Google Cloud Vertex AI habilitada para el modelo Gemini 1.5 Flash.
