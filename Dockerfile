FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates ffmpeg libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY scripts/fetch_model.py scripts/fetch_model.py
RUN python scripts/fetch_model.py
COPY app.py voice.py ./
COPY static ./static
COPY tests ./tests
RUN useradd --create-home counter && mkdir -p /data && chown counter:counter /data
ENV DATABASE_PATH=/data/repairslip.db
USER counter
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
