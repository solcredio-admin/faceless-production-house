# Build context: repo root (needs database/migrations).
FROM python:3.12-slim
# FFmpeg (with libass for burned-in subtitles) and fonts: DejaVu for subtitles, Anton (OFL) for on-screen headlines.
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /usr/share/fonts/fphouse \
 && python -c "import urllib.request; urllib.request.urlretrieve('https://github.com/google/fonts/raw/main/ofl/anton/Anton-Regular.ttf', '/usr/share/fonts/fphouse/Anton-Regular.ttf')" \
 && fc-cache -f >/dev/null
WORKDIR /app
COPY backend/worker/requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt
COPY backend/worker/*.py ./
COPY backend/worker/assets ./assets
COPY scripts/style_from_reference.py ./
COPY database/migrations ./migrations
COPY styles ./styles
COPY schemas ./schemas
COPY prompts ./prompts
COPY sfx ./sfx
RUN useradd -u 1000 -m fphouse
USER fphouse
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
