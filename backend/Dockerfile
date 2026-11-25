FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HOME=/home/ocr
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libglib2.0-0 libgl1 && rm -rf /var/lib/apt/lists/* && useradd --uid 10001 --create-home ocr
COPY requirements*.txt requirements-runtime.lock ./
RUN pip install -r requirements-runtime.lock
RUN mkdir -p /home/ocr/.paddlex /home/ocr/.cache /home/ocr/.paddle && chown -R ocr:ocr /home/ocr
COPY --chown=ocr:ocr app ./app
COPY --chown=ocr:ocr profiles ./profiles
USER ocr
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
