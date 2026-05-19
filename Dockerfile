# Usamos la imagen oficial ligera de Python 3.11 para evitar bugs de Pydantic en 3.12
FROM python:3.11-slim

# Configuraciones de Python
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Instalar dependencias del sistema (pst-utils es clave para leer archivos PST)
RUN apt-get update && apt-get install -y \
    build-essential \
    libgomp1 \
    libgl1 \
    pst-utils \
    && rm -rf /var/lib/apt/lists/*

# Copiamos primero el archivo de requisitos para cachear la capa de Docker
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copiamos todo el código fuente al contenedor
COPY . /app

# Cloud Run usa la variable de entorno $PORT (por defecto 8080)
CMD sh -c "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080}"
