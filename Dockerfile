FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --upgrade pip
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py .
COPY config/ ./config/
RUN ls -l
COPY index.html .
COPY oc /usr/local/bin/oc
RUN chmod +x /usr/local/bin/oc
RUN apt-get update && apt-get install -y openssh-client bash && rm -rf /var/lib/apt/lists/*
EXPOSE 8000

CMD ["python", "simple_server.py"]