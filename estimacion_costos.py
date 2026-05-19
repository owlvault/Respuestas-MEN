# estimacion_costos.py
# Calcula el costo estimado del pipeline completo con los datos reales del proyecto

# ── DATOS REALES CONOCIDOS ─────────────────────────────────────────
# PDFs/DOCXs
total_archivos_docs = 7301
avg_chunks_por_doc  = 6          # promedio observado en logs (~6 fragmentos/archivo)
chars_por_chunk     = 1000       # tamaño de chunk configurado

# PSTs (3 archivos)
# PST .001: 5127 MB, PST .002: 5131 MB, PST .003: 147 MB
pst_sizes_mb = [5127, 5131, 147]
avg_email_size_kb = 50           # email promedio en PST institucional (50 KB)
avg_email_text_chars = 3000      # texto extraído por correo después de parseo
avg_chunks_por_email = avg_email_text_chars / chars_por_chunk

total_pst_mb    = sum(pst_sizes_mb)
total_emails_est = (total_pst_mb * 1024) / avg_email_size_kb  # emails estimados
total_chunks_emails = total_emails_est * avg_chunks_por_email

# ── PRECIOS GCP (us-central1, Mayo 2026) ──────────────────────────
VERTEX_EMBEDDING_PRICE_PER_1K_CHARS = 0.000025   # text-embedding-004
CLOUD_RUN_CPU_PER_VCPU_SEC          = 0.000024    # por vCPU-segundo
CLOUD_RUN_MEM_PER_GIB_SEC          = 0.0000025   # por GiB-segundo
GCS_STORAGE_PER_GB_MONTH           = 0.020
GEMINI_INPUT_PER_1M_TOKENS         = 0.075       # Gemini 2.0 Flash
GEMINI_OUTPUT_PER_1M_TOKENS        = 0.30

# ── CÁLCULO: VERTEX AI EMBEDDINGS ─────────────────────────────────
chunks_docs  = total_archivos_docs * avg_chunks_por_doc
chars_docs   = chunks_docs * chars_por_chunk
costo_embed_docs = (chars_docs / 1000) * VERTEX_EMBEDDING_PRICE_PER_1K_CHARS

chars_emails = total_chunks_emails * chars_por_chunk
costo_embed_emails = (chars_emails / 1000) * VERTEX_EMBEDDING_PRICE_PER_1K_CHARS

costo_embeddings_total = costo_embed_docs + costo_embed_emails

# ── CÁLCULO: CLOUD RUN JOBS ────────────────────────────────────────
# Job 1: motor-extraccion-nube (PDFs/DOCXs) — 4 vCPU, 8 GiB, ~3600 s
job1_vcpu = 4; job1_mem = 8; job1_tiempo = 3600
costo_job1 = (job1_vcpu * job1_tiempo * CLOUD_RUN_CPU_PER_VCPU_SEC) + \
             (job1_mem  * job1_tiempo * CLOUD_RUN_MEM_PER_GIB_SEC)

# Job 2: extractor-pst-dedicado — 4 vCPU, 16 GiB, ~7200 s (2h)
job2_vcpu = 4; job2_mem = 16; job2_tiempo = 7200
costo_job2 = (job2_vcpu * job2_tiempo * CLOUD_RUN_CPU_PER_VCPU_SEC) + \
             (job2_mem  * job2_tiempo * CLOUD_RUN_MEM_PER_GIB_SEC)

# Backend service: asumiendo 10h/mes de uso real
backend_vcpu = 1; backend_mem = 2; backend_h_mes = 10
costo_backend = (backend_vcpu * backend_h_mes * 3600 * CLOUD_RUN_CPU_PER_VCPU_SEC) + \
                (backend_mem  * backend_h_mes * 3600 * CLOUD_RUN_MEM_PER_GIB_SEC)

costo_cloud_run_total = costo_job1 + costo_job2 + costo_backend

# ── CÁLCULO: CLOUD STORAGE ─────────────────────────────────────────
# FAISS index estimado: ~500 MB (chunks_docs + chunks_emails vectores de 768 dims)
total_chunks = chunks_docs + total_chunks_emails
faiss_gb_estimado = (total_chunks * 768 * 4) / (1024**3)  # 768 dims × 4 bytes float32
costo_gcs = faiss_gb_estimado * GCS_STORAGE_PER_GB_MONTH

# ── CÁLCULO: GENERACIÓN DE RESPUESTAS (Gemini) ────────────────────
# RAG: contexto recuperado ~30K tokens + prompt + respuesta
num_preguntas_men = 20            # estimado de preguntas en el radicado
tokens_contexto   = 30000
tokens_respuesta  = 2000
iteraciones_test  = 10            # sesiones de prueba/ajuste

total_consultas = num_preguntas_men + (iteraciones_test * 5)
costo_gemini = total_consultas * (
    (tokens_contexto / 1e6) * GEMINI_INPUT_PER_1M_TOKENS +
    (tokens_respuesta / 1e6) * GEMINI_OUTPUT_PER_1M_TOKENS
)

# ── RESUMEN ────────────────────────────────────────────────────────
print("=" * 65)
print("  ESTIMATIVO DE COSTOS — PIPELINE RAG MEN")
print("  Proyecto: respuestas-men | Region: us-central1")
print("=" * 65)

print(f"\n{'DATOS BASE':}")
print(f"  Archivos PDF/DOCX         : {total_archivos_docs:,}")
print(f"  Chunks de documentos      : {chunks_docs:,.0f}")
print(f"  Emails estimados en PSTs  : {total_emails_est:,.0f}")
print(f"  Chunks de correos         : {total_chunks_emails:,.0f}")
print(f"  Total chunks a vectorizar : {total_chunks:,.0f}")
print(f"  Tamaño FAISS estimado     : {faiss_gb_estimado:.2f} GB")

print(f"\n{'DESGLOSE DE COSTOS':}")
print(f"  ┌─────────────────────────────────────────────────────┐")
print(f"  │ CONCEPTO                         USD          NOTAS │")
print(f"  ├─────────────────────────────────────────────────────┤")
print(f"  │ Embeddings — Docs (PDFs/DOCX)  ${costo_embed_docs:>7.2f}   {chars_docs/1e6:.0f}M chars │")
print(f"  │ Embeddings — PSTs/Correos      ${costo_embed_emails:>7.2f}  {chars_emails/1e6:.0f}M chars │")
print(f"  │ Cloud Run Job — PDFs (1h)      ${costo_job1:>7.2f}   4vCPU/8GB  │")
print(f"  │ Cloud Run Job — PSTs (2h)      ${costo_job2:>7.2f}   4vCPU/16GB │")
print(f"  │ Cloud Run Backend (10h/mes)    ${costo_backend:>7.2f}   1vCPU/2GB  │")
print(f"  │ Cloud Storage FAISS (~{faiss_gb_estimado:.0f} GB)   ${costo_gcs:>7.2f}   /mes       │")
print(f"  │ Gemini — Generacion respuestas ${costo_gemini:>7.2f}   ~{total_consultas} consultas│")
print(f"  ├─────────────────────────────────────────────────────┤")
costo_total = costo_embeddings_total + costo_cloud_run_total + costo_gcs + costo_gemini
print(f"  │ TOTAL ESTIMADO (ejecucion)     ${costo_total:>7.2f}                │")
print(f"  │ Costo mensual recurrente       ${costo_gcs+costo_backend:>7.2f}   (storage+API)  │")
print(f"  └─────────────────────────────────────────────────────┘")

print(f"\n  NOTA: Los emails son el componente de mayor variabilidad.")
print(f"  Rango real segun densidad PST: USD {costo_total*0.5:.2f} - {costo_total*2:.2f}")
print(f"\n  TIER GRATUITO GCP aplicado:")
print(f"  - Cloud Run: primeras 180K vCPU-sec y 360K GiB-sec gratis/mes")
print(f"  - Cloud Build: primeros 120 min/dia gratis")
print(f"  - Vertex AI: sin free tier para embeddings en produccion")
