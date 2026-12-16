FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend backend
COPY courses courses
COPY templates templates
COPY media media
COPY frontend frontend
ENV KIDS_DB=/tmp/kids.db PYTHONUNBUFFERED=1
EXPOSE 8000
USER 10001
CMD ["python", "-m", "uvicorn", "backend.app.main:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000"]
