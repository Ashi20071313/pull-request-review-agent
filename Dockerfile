FROM python:3.12-slim
WORKDIR /app
COPY app.py reviewer.py samples.py ./
COPY static ./static
ENV PYTHONDONTWRITEBYTECODE=1 PORT=8000
USER 65534:65534
EXPOSE 8000
CMD ["python", "app.py", "--host", "0.0.0.0"]
