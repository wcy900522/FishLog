FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN install -d -o 10001 -g 10001 /app
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt 'bcrypt==4.3.0'

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./

USER 10001:10001
EXPOSE 8000
# The published port is loopback-only. Host Nginx overwrites forwarded headers.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
