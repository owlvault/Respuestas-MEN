# Arquitectura RAG Híbrido (Fase 1 - Mejoras HRAG)

Este documento detalla la evolución de la arquitectura base (basada puramente en búsqueda semántica con FAISS) hacia un **Sistema RAG Híbrido**. El objetivo principal es **asegurar la recuperación de información exacta** (nombres propios, IDs de contratos, artículos de ley específicos) combinada con el contexto semántico, mejorando radicalmente la calidad del contexto entregado a Gemini 3.1 Pro.

---

## 1. El Problema de la Arquitectura RAG Pura (Dense Retrieval)

En la arquitectura original, utilizábamos únicamente embeddings (`text-embedding-004`) y FAISS.
*   **Fortaleza:** Excelente para entender el "significado" de una pregunta (ej. "normas sobre teletrabajo" encuentra documentos que hablan de "trabajo remoto" aunque no usen la palabra exacta).
*   **Debilidad (El problema actual):** Pésimo para búsquedas exactas. Si el MEN pregunta por el "Contrato de Concesión ADA-2023-091", la búsqueda semántica puede traer otros contratos "similares" y perder el contrato exacto, generando respuestas con información irrelevante o alucinada.

---

## 2. Solución: Arquitectura de Doble Torre (Two-Tower) + Fusión

El RAG Híbrido combina lo mejor de ambos mundos. La nueva arquitectura integrará **dos motores de búsqueda corriendo en paralelo**, cuyos resultados se fusionan antes de pasarlos al LLM.

### A. Motor 1: Búsqueda Semántica (Dense Retrieval)
*   **Tecnología:** FAISS + Vertex AI Embeddings (Mantenemos la infraestructura actual por su bajo costo).
*   **Función:** Entender la intención de la pregunta, buscar conceptos abstractos, temas y relaciones lógicas.
*   **Artefacto:** `index_dense.pkl` (Base vectorial almacenada en GCS/Local).

### B. Motor 2: Búsqueda Léxica (Sparse Retrieval / Keyword) - NUEVO COMPONENTE
*   **Tecnología:** `rank_bm25` (Librería nativa de Python, ideal para mantener el enfoque *serverless* sin pagar bases de datos adicionales) o SQLite FTS5 (Full Text Search).
*   **Función:** Búsqueda exacta de palabras clave, números de radicado, fechas, acrónimos y nombres propios. Funciona como un motor clásico estilo Google.
*   **Artefacto:** `index_sparse.pkl` (Objeto BM25 precalculado con las frecuencias de palabras de todo el corpus).

### C. Fusión de Resultados (RRF - Reciprocal Rank Fusion) - NUEVO COMPONENTE
*   **Tecnología:** Algoritmo implementado en Python dentro de `rag_engine.py`.
*   **Mecanismo:** 
    1. FAISS retorna el Top 30 de fragmentos (Score de Similitud Coseno).
    2. BM25 retorna el Top 30 de fragmentos (Score Léxico).
    3. El algoritmo **RRF** consolida ambas listas penalizando el rango en lugar del score puro. 
    4. **Resultado:** Un Top 30 final y altamente refinado que contiene la respuesta exacta (vía BM25) y el contexto general (vía FAISS).

---

## 3. Topología del Pipeline de Ingestión (Actualizado)

Para que el RAG Híbrido funcione, el proceso de indexación (`cloud_indexer.py` o equivalente) debe modificarse:

1.  **Extracción de Texto:** (Sin cambios) Leer PDFs, DOCX y PSTs.
2.  **Chunking Inteligente:** (Mejora) Al dividir el texto, se debe extraer e inyectar *metadata* (Nombre del archivo original, fecha, tipo de documento).
3.  **Doble Indexación:**
    *   *Ruta A:* Llamar a Vertex AI para crear los vectores y guardarlos en FAISS.
    *   *Ruta B:* Tokenizar el texto exacto (eliminar *stopwords*, aplicar *stemming*) e insertarlo en el índice BM25.
4.  **Almacenamiento Dual:** Guardar de forma sincronizada ambos índices (`dense` y `sparse`) y el mapeo de `Document` unificado para no duplicar el almacenamiento del texto crudo.

---

## 4. Orquestación del Generador de Respuestas (Mejorado)

El flujo de generación de `GeneradorOficios` (llamadas a Gemini 3.1 Pro) se vuelve más robusto:

1.  **Parseo del PDF del MEN:** Gemini extrae las preguntas y genera **queries optimizadas** (Ej. Query Semántica: "responsabilidades del proveedor", Query Léxica: "ADA-2023-091").
2.  **Ejecución Paralela:** Se lanzan ambas búsquedas (BM25 y FAISS) de forma asíncrona.
3.  **Fusión (RRF):** Se combinan los resultados.
4.  **Reranking (Opcional - Fase 2):** Pasar el top combinado por un modelo *Cross-Encoder* para ordenamiento definitivo.
5.  **Generación de la Respuesta:** Gemini 3.1 Pro redacta el oficio final utilizando un contexto **100% pertinente**.

---

## 5. Pasos de Implementación en Código (Próximas Tareas)

1.  **Instalar dependencias clave:** `pip install rank-bm25` (Librería súper ligera).
2.  **Refactorizar `rag_engine.py`:**
    *   Crear clase `HybridRetriever`.
    *   Implementar carga/guardado de índice BM25 junto a FAISS.
    *   Implementar función `reciprocal_rank_fusion(dense_results, sparse_results)`.
3.  **Refactorizar Ingestión:** Asegurar que el script que construye `index.pkl` también construya el índice Sparse.
4.  **Prueba de A/B:** Correr consultas problemáticas pasadas (como las del contrato ADA S.A.S.) con y sin modo híbrido para validar la supresión de alucinaciones documentales.
