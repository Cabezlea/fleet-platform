FROM python:3.12-slim
RUN pip install --no-cache-dir cadquery-ocp-novtk==8.0.1.2.0
WORKDIR /app
COPY step_reader.py inspect_solids.py /app/backend/geometry/
USER 65534:65534
ENTRYPOINT ["python", "-B", "-m", "backend.geometry.inspect_solids"]
