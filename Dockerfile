FROM python:3.11.18-slim-bookworm@sha256:a83ba18aef0f865b1a4a611c2cf460fe446f2795673bbb9fe43be570439e3b39

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PORT=8000
WORKDIR /srv/resumelens
RUN apt-get update \
    && apt-get install --no-install-recommends -y libmagic1 tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 resumelens \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin resumelens
COPY requirements.txt ./
RUN python -m pip install --require-hashes -r requirements.txt
COPY app ./app
COPY data/sample ./data/sample
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=4s --start-period=10s --retries=3 \
    CMD python -c 'import os, urllib.request; r = urllib.request.urlopen("http://127.0.0.1:" + os.environ["PORT"] + "/health", timeout=3); assert r.status == 200'
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 4 --timeout 75 --no-control-socket 'app:create_app()'"]
