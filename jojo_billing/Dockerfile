ARG BUILD_FROM
FROM ${BUILD_FROM}

ENV LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1

RUN apk add --no-cache python3 py3-pip ttf-dejavu \
    && pip install --no-cache-dir --break-system-packages \
       fastapi uvicorn jinja2 pydantic matplotlib numpy fpdf2 httpx

WORKDIR /app
COPY app/ /app/
COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD ["/run.sh"]
