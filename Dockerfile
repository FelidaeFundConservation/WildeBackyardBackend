# Phase 2 of the Python 3.14 migration: django-allauth 65 requires Python >= 3.11,
# so the floor moved from 3.10 to 3.12. Phase 3 flips this to python:3.14-slim.
FROM python:3.12-slim

# Install system dependencies including GDAL
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    gdal-bin \
    libgdal-dev \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Set GDAL environment variables
ENV GDAL_CONFIG=/usr/bin/gdal-config
ENV CPLUS_INCLUDE_PATH=/usr/include/gdal
ENV C_INCLUDE_PATH=/usr/include/gdal

# Set working directory
WORKDIR /app

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Use staging settings so static collection does not initialize Google Cloud
# Logging (which requires application credentials unavailable during image builds).
RUN CLOUD_SQL_DATABASE_URL_STAGING="postgres://dummy:dummy@localhost/dummy" \
    DJANGO_SECRET_KEY="build-only-static-collection-key" \
    python manage.py collectstatic --noinput --settings=config.settings.staging

# Run gunicorn
CMD exec gunicorn -t 2400 -b :$PORT config.wsgi.wildebackyard_api:application
