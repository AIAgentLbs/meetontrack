FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
COPY templates templates
RUN useradd --system --uid 10001 app && mkdir -p /data && chown app /data
USER app
CMD ["gunicorn", "--no-control-socket", "-b", "0.0.0.0:8000", "--threads", "32", "--timeout", "600", "service:create_app()"]
