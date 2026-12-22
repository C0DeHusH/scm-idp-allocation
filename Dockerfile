FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY templates templates
COPY static static
ENV DB_PATH=/data/portal.db
CMD ["sh","-c","umask 077 && exec gunicorn --no-control-socket --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 4 app:app"]
