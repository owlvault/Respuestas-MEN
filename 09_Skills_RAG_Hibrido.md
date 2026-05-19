# Matriz de Skills: Diseño e Implementación de RAG Híbrido

Este documento define las capacidades técnicas necesarias ("skills") para diseñar, implementar y operar un modelo RAG Híbrido en la plataforma Respuestas-MEN. El objetivo de este modelo es:
1. **Mejorar la calidad de las respuestas**.
2. **Asegurar la capacidad de búsqueda en TODAS las fuentes** para determinar cuáles se deben incluir en una respuesta.
3. **Optimizar la calidad de las respuestas** que genera la plataforma.

Las habilidades están organizadas por capa de la solución, distinguiendo entre lo **crítico** (indispensable para arrancar) y lo **deseable** (eleva la calidad y robustez del sistema).

---

## 1. Fundamentos de IA/ML aplicada

**Crítico:**
*   **Embeddings y Espacio Vectorial:** Entender qué son los embeddings, el espacio vectorial, la similitud coseno vs. producto punto, y por qué importa la dimensionalidad de los vectores.
*   **Limitaciones de LLMs:** Dominar conceptos de tokenización, ventana de contexto (context window), alucinaciones y límite de conocimiento (knowledge cutoff).
*   **Búsqueda Léxica vs Semántica:** Diferenciar entre búsqueda léxica (BM25, TF-IDF) y semántica (Embeddings), y comprender por qué una aproximación híbrida funciona mejor.
*   **Prompt Engineering:** Aplicación avanzada de prompts de sistema, *few-shot prompting*, *chain-of-thought*, y forzado de salidas estructuradas (structured outputs).

**Deseable:**
*   **Métricas de Evaluación RAG:** Conocer y aplicar precision@k, recall@k, MRR, NDCG, *faithfulness* (fidelidad), y *answer relevancy* (relevancia de respuesta).
*   **Modelos de Codificación:** Entender la diferencia entre *cross-encoders* y *bi-encoders* (conocimiento clave para implementar *rerankers*).

---

## 2. Stack de desarrollo

**Crítico:**
*   **Python Intermedio-Avanzado:** Programación asíncrona (`async`/`await`) ya que las llamadas a LLMs son I/O bound. Uso de *type hints*, manejo de errores robusto y *logging* estructurado. Es necesario escribir *pipelines* mantenibles.
*   **Frameworks RAG:** Dominar LangChain o LlamaIndex. (LlamaIndex es altamente recomendado para RAG puro; LangChain si se proyecta evolucionar a flujos *agentic* con LangGraph, similar a DigiKawsay).
*   **APIs de LLMs:** Experiencia con Anthropic, OpenAI o Google Gemini. Saber manejar *rate limits*, *retries* con *backoff* exponencial, *streaming*, *function calling* y *context caching*.

---

## 3. Procesamiento de documentos (Capa Fundamental)
*Nota: Esta capa decide el 60% de la calidad final del sistema. Fundamental para procesar miles de documentos heterogéneos.*

**Crítico:**
*   **Parsing por tipo:** Procesamiento de PDFs nativos (PyMuPDF, pdfplumber), PDFs escaneados (OCR con Tesseract, AWS Textract o Azure Document Intelligence), Word (python-docx), Excel, HTML.
*   **Layout-aware parsing:** Para documentos complejos (típico en regulación). Herramientas como Unstructured.io, LlamaParse o Docling (IBM). Crítico para tablas, formularios y estructuras complejas.
*   **Estrategias de Chunking:** Dominar *recursive character splitting*, *semantic chunking*, patrón *parent-child*, y *document-aware chunking* (respetar secciones/capítulos). Saber cuándo aplicar cada uno.
*   **Extracción de Metadata:** Captura de fechas, autores, tipo de documento, jurisdicción, vigencia. Vital para el filtrado en la base de datos vectorial (*metadata filtering*).

---

## 4. Bases de datos vectoriales

**Crítico:** Dominar al menos una tecnología a profundidad.
*   **Opciones:**
    *   **pgvector (Postgres):** Ideal para sector público y simplicidad operacional si ya se usa Postgres.
    *   **Qdrant o Weaviate:** Si se requiere alto rendimiento y filtros complejos.
    *   **Pinecone:** Para un enfoque SaaS puro sin operar infraestructura.
*   **Conceptos Clave:** Entender indexación HNSW, el *trade-off* entre recall y latencia, *sharding*, *payload filtering*, y cómo ejecutar una búsqueda híbrida nativa (sparse + dense vectors).

---

## 5. Retrieval y Ranking

**Crítico:**
*   **Búsqueda Sparse (Léxica):** Implementación de BM25 vía Elasticsearch, OpenSearch o implementaciones nativas en Python (`rank_bm25`).
*   **Fusión de Resultados:** Aplicación de *Reciprocal Rank Fusion* (RRF) — algoritmo simple pero fundamental para combinar búsquedas semánticas y léxicas.
*   **Rerankers:** Integración de modelos de *re-ranking* como Cohere Rerank, Voyage Rerank, o modelos open-source como `BGE-reranker-v2-m3`.
*   **Query Transformation:** Técnicas avanzadas como HyDE (Hypothetical Document Embeddings), *multi-query*, *query decomposition*, y *step-back prompting*.

---

## 6. Evaluación y Observabilidad
*Nota: Esto separa un POC (Prueba de Concepto) de un sistema en producción. Sin evaluación rigurosa no hay mejora continua.*

**Crítico:**
*   **Frameworks de Evaluación:** Uso de herramientas como Ragas, DeepEval, TruLens, Phoenix de Arize, o LangSmith.
*   **Golden Dataset:** Construcción de 100-300 preguntas representativas con respuestas validadas por expertos del dominio (analistas regulatorios).
*   **Métricas Core:** Medición de retrieval (precision, recall, MRR) y generación (*faithfulness*, *answer relevancy*, *context precision*).
*   **Tracing y Observabilidad:** Implementación de LangSmith, Langfuse o Phoenix para auditar y *debuggear* cadenas (chains), monitorear latencias y controlar costos por consulta.

---

## 7. Ingeniería de software y operaciones

**Crítico:**
*   **DevOps Básico:** Git, CI/CD, Docker. Los *pipelines* de ingestión deben ser 100% reproducibles.
*   **API Design:** FastAPI como estándar de facto.
*   **Manejo de Secretos:** Vault, GCP Secret Manager, o AWS Secrets Manager.
*   **Cloud Fundamentals:** Experiencia en GCP (actual), AWS o Azure (Storage, Compute, IAM).

**Deseable:**
*   **Orquestación:** Airflow, Prefect o Dagster para *pipelines* de ingestión recurrentes.
*   **Caching:** Redis para almacenamiento de respuestas frecuentes y caché de contexto.
*   **Monitoreo:** Prometheus, Grafana, OpenTelemetry.

---

## 8. Seguridad y Gobierno
*Nota: Componente no opcional en el sector público.*

**Crítico:**
*   **Clasificación y PII:** Clasificación de información y manejo seguro de datos personales (PII).
*   **Control de Acceso:** Implementación de seguridad a nivel de documento o sección (*row-level security*).
*   **Audit Logs:** Trazabilidad completa de qué preguntó cada usuario y a qué documentos accedió.
*   **Cumplimiento Legal:** Adherencia a la Ley 1581 de Protección de Datos (Colombia) y políticas de seguridad del MinTIC.
*   **Ciberseguridad en LLMs:** Estrategias robustas para mitigar riesgos de *prompt injection* y *data exfiltration*.

---

## 9. Habilidades blandas críticas

**Crítico:**
*   **Colaboración con Expertos de Dominio:** Capacidad de trabajo conjunto con analistas regulatorios (esenciales para el *golden dataset* y validación). Sin ellos, el proyecto carece de validación de negocio.
*   **Gestión de Expectativas:** RAG no es infalible; fallará en ciertos casos extremos y es vital comunicarlo claramente a los stakeholders.
*   **Diseño Iterativo:** Mentalidad de medir, iterar y mejorar un componente a la vez, evitando refactorizaciones completas innecesarias.

---

## Composición de Equipo Sugerida

Para la ejecución exitosa y profesional de este modelo, se recomienda el siguiente equipo mínimo:

1.  **AI/ML Engineer (Líder Técnico):** Responsable de las capas 1 a la 6.
2.  **Backend Engineer / Full-Stack:** Responsable de la capa 7, diseño de APIs y desarrollo frontend (Dashboards).
3.  **DevOps / SRE (Part-time):** Apoyo experto en infraestructura, despliegues y observabilidad (Capa 7).
4.  **1-2 Expertos de Dominio (Part-time):** Vitales para la creación del *Golden Dataset* y la validación de resultados.
5.  **Product Manager (PM) o Líder Funcional:** Enlace entre el negocio y la tecnología, gestión de prioridades y expectativas (Rol natural del líder del proyecto).
