FROM python:3.13-slim
WORKDIR /srv
RUN pip install --no-cache-dir fastapi uvicorn
COPY app/ /srv/app/
ENV DATA_DIR=/data
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
