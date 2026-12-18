# Gemini Web Proxy - Podman/Docker image.
# Base image version must match the playwright pin in requirements.txt.
FROM mcr.microsoft.com/playwright/python:v1.48.0-jammy

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    GEMINI_HOST=0.0.0.0 \
    GEMINI_PORT=8080

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY *.py ./
COPY checks ./checks

# Login profile lives in $HOME/.gemini-service; mount a volume here.
VOLUME /root/.gemini-service
EXPOSE 8080
CMD ["python", "run.py"]
