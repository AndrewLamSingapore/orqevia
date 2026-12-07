FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --system --uid 10001 oq
USER 10001
# Development/qualification only; replace runserver with a production WSGI server before deployment.
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000", "--noreload"]
