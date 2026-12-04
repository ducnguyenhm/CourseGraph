FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

# Docker Compose builds with INSTALL_DEV=true so pytest runs in the
# container; the production image (Render) leaves the test tools out.
ARG INSTALL_DEV=false
COPY pyproject.toml ./
RUN if [ "$INSTALL_DEV" = "true" ]; then pip install --no-cache-dir -e ".[dev]"; \
    else pip install --no-cache-dir -e .; fi

COPY . .

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
# One worker on purpose: demo sessions live in this process's memory
# (app/api/plans.py), so a second worker would not know a visitor's session.
# PORT is set by the host (Render); Docker Compose overrides this command
# with --reload for development.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
