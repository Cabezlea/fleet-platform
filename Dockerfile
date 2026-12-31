FROM node:24-bookworm-slim AS frontend

WORKDIR /build

COPY frontend/package*.json ./
RUN npm ci

COPY frontend/ .
RUN npm run build


FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FLEET_DATA_DIR=/tmp/fleet

RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' \
    /etc/apt/sources.list.d/debian.sources \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 install -y --no-install-recommends \
        libgl1 \
        libgomp1 \
        libx11-6 \
        libexpat1 \
        libstdc++6 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt \
    && python -c 'from OCP.BRepAlgoAPI import BRepAlgoAPI_Common'


FROM runtime AS geometry

COPY backend/geometry/ backend/geometry/

USER 65534:65534

CMD ["gunicorn","--no-control-socket","--bind=0.0.0.0:8080","--workers=1","--timeout=140","backend.geometry.worker:application"]


FROM runtime AS web

COPY backend/ backend/
COPY manage.py .
COPY --from=frontend /build/dist frontend/dist/

RUN FLEET_SECRET=build-only python manage.py collectstatic --noinput

USER 65534:65534

CMD ["gunicorn","--no-control-socket","--bind=0.0.0.0:8000","--workers=3","--threads=3","--timeout=160","--graceful-timeout=150","backend.wsgi:application"]