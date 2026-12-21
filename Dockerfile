FROM python:3.13-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CASH_LENS_DB=/app/data/db/cash_lens.db

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY data/sample_payments.csv ./data/sample_payments.csv

# Run as a normal user, not root. data/db holds the SQLite file (a Docker volume in docker-compose.yml).
RUN mkdir -p data/db && useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
