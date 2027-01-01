# UNVERIFIED in this environment (no Docker available to build/run).
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY surveyflow ./surveyflow
COPY backend ./backend
COPY cli ./cli
COPY mcp_server ./mcp_server
RUN pip install --no-cache-dir .
ENV SURVEYFLOW_DATA_DIR=/app/data SURVEYFLOW_HOST=0.0.0.0 SURVEYFLOW_PORT=8000
VOLUME ["/app/data"]
EXPOSE 8000
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
