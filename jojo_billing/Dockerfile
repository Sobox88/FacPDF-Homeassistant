ARG BUILD_FROM
FROM ${BUILD_FROM}

ENV LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1 \
    MPLCONFIGDIR=/tmp/mpl

RUN apk add --no-cache python3 py3-pip py3-numpy py3-matplotlib py3-pillow ttf-dejavu poppler-utils \
    && pip install --no-cache-dir --break-system-packages \
       fastapi uvicorn httpx websockets fpdf2 python-multipart

WORKDIR /app
COPY app/ /app/
COPY run.sh /run.sh
RUN sed -i 's/\r$//' /run.sh && chmod a+x /run.sh

CMD ["/run.sh"]
