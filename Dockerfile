FROM python:3.10-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /service
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --create-home devguard
COPY --chown=devguard:devguard alembic.ini ./
COPY --chown=devguard:devguard migrations/ ./migrations/
USER devguard
ENTRYPOINT ["python", "-m", "alembic"]
CMD ["upgrade", "head"]
