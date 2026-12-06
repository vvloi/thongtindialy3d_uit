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
    && python -c "import fastapi, uvicorn, laspy, numpy, scipy, skimage, shapely, rasterio; print('DEPS_OK')"

COPY app ./app
COPY data/raw ./data/raw

# Pre-warm default MixedConifer (conifer) cache for fast first page load
RUN python -c "from app.pipeline.orchestrator import run_forest_pipeline; from app.schemas import ProcessRequest; b = run_forest_pipeline(ProcessRequest(dataset_id='mixed_conifer', biome='conifer', wood_density=0.45)); print('WARMED:', len(b.trees), 'trees')"

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-keep-alive", "75"]
