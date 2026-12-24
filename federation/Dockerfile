FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
COPY federation/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir /data && chown 1000:1000 /data
# Règles et générateur viennent de leur source unique, sans copie dans federation/.
COPY api/game.py api/rules.py spark/familles.py ./
COPY federation/ ./
USER 1000
ENTRYPOINT ["python"]
CMD ["server.py"]
