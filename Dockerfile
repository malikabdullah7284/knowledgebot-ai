FROM python:3.12-slim
WORKDIR /app
# Copy the whole modular project (app.py + modules + static/).
# No pip install step: the project uses only the Python standard library.
COPY *.py ./
COPY static ./static
ENV PORT=8000 DB_PATH=/data/knowledgebot.db
RUN mkdir -p /data
VOLUME ["/data"]
EXPOSE 8000
CMD ["python3", "app.py"]
