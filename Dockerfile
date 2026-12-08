FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 AGRI_DATA_DIR=/data HOST=0.0.0.0 PORT=8000
WORKDIR /app
COPY requirements-lock.txt .
RUN pip install --no-cache-dir -r requirements-lock.txt && useradd --uid 10001 --create-home agri && mkdir /data && chown agri:agri /data
COPY --chown=agri:agri . .
USER agri
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/livez',timeout=3)"
CMD ["python","run.py"]
