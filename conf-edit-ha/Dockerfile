FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

LABEL \
  org.opencontainers.image.title="Configuration Editor" \
  org.opencontainers.image.description="Lightweight YAML and JSON editor for Home Assistant" \
  org.opencontainers.image.source="https://github.com/roman-pinchuk/conf-edit-ha"

# Set working directory
WORKDIR /app

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

# Copy Flask app
COPY app.py .

# Copy built frontend
COPY static ./static

# Copy run script
COPY run.sh /
RUN chmod a+x /run.sh

# Expose port
EXPOSE 8099

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s \
  CMD wget --no-verbose --tries=1 --spider http://127.0.0.1:8099/health || exit 1

# Run via s6 supervisor
CMD ["/run.sh"]
