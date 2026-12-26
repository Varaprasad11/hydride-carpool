FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt
COPY . /app

ENV HYDRIDE_HOST=0.0.0.0
ENV PORT=8080

EXPOSE 8080

CMD ["python", "app.py"]
