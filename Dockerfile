# One image for every Python service. docker-compose.yml chooses the command.
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY payrekha payrekha
RUN pip install --no-cache-dir .
COPY alembic.ini ./
COPY core core
COPY apps apps
COPY attacks attacks
COPY ml ml
COPY migrations migrations
COPY scripts scripts
RUN rm -rf apps/web && useradd --system app && mkdir /data && chown app /data
USER app
ENV PYTHONUNBUFFERED=1
