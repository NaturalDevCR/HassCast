FROM python:3.13-slim
WORKDIR /opt/hasscast
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY *.py ./
COPY static ./static/
CMD ["python", "-Bu", "server.py"]
