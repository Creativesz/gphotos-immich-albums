FROM python:3.13-slim
COPY sync.py /app/sync.py
USER nobody
CMD ["python", "/app/sync.py"]
