FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && python -c "import fastapi, uvicorn, dotenv, laspy, numpy, scipy, skimage, shapely, rasterio, psycopg, psycopg_pool; print('DEPS_OK')"

COPY app ./app
COPY db ./db
# Read-only built-in r-lidar/lidR seed fixtures (GPL-3) imported once into PostgreSQL on startup
COPY data/raw ./data/raw

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-keep-alive", "75"]
