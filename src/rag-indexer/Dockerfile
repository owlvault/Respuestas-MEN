FROM python:3.11-slim

# Dependencias del sistema
# pst-utils: readpst para extraer .eml de archivos PST
# libmupdf-dev: PyMuPDF para PDFs
RUN apt-get update && apt-get install -y \
    pst-utils \
    libmupdf-dev \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Instalar dependencias Python (cacheado por Docker)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copiar shared library primero (raramente cambia)
COPY shared/ shared/

# Copiar scripts del pipeline
COPY orchestrator.py .
COPY worker.py .
COPY merge_indexes.py .

# CMD por defecto: worker (override con --args en el job)
CMD ["python", "worker.py"]
