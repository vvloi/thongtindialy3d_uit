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
    && python -c "import fastapi, uvicorn, laspy, numpy, scipy, skimage, shapely, rasterio, psycopg, psycopg_pool; print('DEPS_OK')"

COPY app ./app
COPY db ./db
COPY data/raw ./data/raw

# Pre-warm default MixedConifer (conifer) cache for fast first page load
RUN python -c "from app.dependencies import get_forest_service; from app.schemas import ProcessRequest; b = get_forest_service().run_pipeline(ProcessRequest(dataset_id='mixed_conifer', biome='conifer', wood_density=0.45)); print('WARMED:', len(b.trees), 'trees')"

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-keep-alive", "75"]
