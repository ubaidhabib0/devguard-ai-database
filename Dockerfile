FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /service
COPY requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock && useradd --system --create-home devguard
COPY --chown=devguard:devguard alembic.ini ./
COPY --chown=devguard:devguard migrations/ ./migrations/
USER devguard
ENTRYPOINT ["python", "-m", "alembic"]
CMD ["upgrade", "head"]
