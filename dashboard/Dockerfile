FROM python:3.12-slim
WORKDIR /app
COPY dashboard/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY dashboard/ dashboard/
COPY railway/upload_results.py railway/
USER 65534
CMD ["sh","-c","exec gunicorn --bind 0.0.0.0:${PORT:-8080} --threads 4 --timeout 90 'dashboard.app:create_app()'"]
