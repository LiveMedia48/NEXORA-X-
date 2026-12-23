FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY . .
RUN python -m pip install --no-cache-dir .
EXPOSE 8000
CMD ["uvicorn","nexora.main:app","--host","0.0.0.0","--port","8000"]
