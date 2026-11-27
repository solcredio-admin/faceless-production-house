# Build context: repo root (needs database/migrations).
FROM python:3.12-slim
WORKDIR /app
COPY backend/worker/requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt
COPY backend/worker/*.py ./
COPY database/migrations ./migrations
RUN useradd -u 1000 -m fphouse
USER fphouse
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
