# Build context must be the OMRChecker repo root:
#   docker build -f web/backend/Dockerfile -t omrchecker-web-backend .
# (docker-compose.yml already sets this context.)
FROM python:3.11-slim

# System libraries required by OpenCV.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /omrchecker

# Install OMRChecker + web backend dependencies first (better layer caching).
COPY requirements.txt ./omr-requirements.txt
COPY web/backend/requirements.txt ./web-requirements.txt
RUN pip install --no-cache-dir -r omr-requirements.txt -r web-requirements.txt

# Copy the full repo (OMRChecker source + web backend).
COPY . /omrchecker

WORKDIR /omrchecker/web/backend
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
