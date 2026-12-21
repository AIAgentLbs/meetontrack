FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY service.py .
COPY templates templates
RUN useradd --system --uid 10001 app && mkdir -p /data && chown app /data
USER app
CMD ["gunicorn", "-b", "0.0.0.0:8000", "--threads", "4", "--timeout", "600", "service:create_app()"]
