FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY configs ./configs
ENV NANODESK_TENANTS_DIR=/app/configs/tenants
EXPOSE 8080
CMD ["sh", "-c", "uvicorn nanodesk.api.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8080}"]
