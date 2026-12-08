FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY services/telemetry-consumer/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY services/telemetry-consumer/ ./
COPY shared/contracts /shared/contracts
COPY shared/python /shared-python
ENV PYTHONPATH=/shared-python
CMD ["python", "main.py"]
