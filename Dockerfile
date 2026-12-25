FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN python -m pip install --timeout 120 --no-cache-dir -r requirements.txt
COPY app app
COPY db db
COPY tests tests
COPY scripts scripts
EXPOSE 8000
CMD ["sh","-c","python -m db.init && exec uvicorn app.main:app --host 0.0.0.0 --no-access-log"]
