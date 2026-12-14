FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/workspace \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 GDAL_CACHEMAX=64 \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_SERVER_HEADLESS=true STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
WORKDIR /workspace
RUN apt-get update && apt-get install -y --no-install-recommends git libexpat1 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt && pip check
ARG WITH_GCS=false
RUN if [ "$WITH_GCS" = "true" ]; then pip install --no-cache-dir "gcsfs==2025.7.0" && pip check; fi
COPY . .
# Standalone runtime for Cloud Run. Compose adds a first-run demo bootstrap.
CMD ["sh", "-c", "exec python -m streamlit run app/dashboard.py --server.port=${PORT:-8501}"]
