FROM python:3.12-slim
WORKDIR /app
COPY gate.py server.py ./
COPY site/report.json ./site/report.json
ENV BIND=0.0.0.0 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=2s --start-period=3s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/health',timeout=1).read()"]
CMD ["python", "server.py"]
