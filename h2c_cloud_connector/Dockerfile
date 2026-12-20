ARG BUILD_ARCH
ARG BUILD_VERSION
FROM ghcr.io/home-assistant/${BUILD_ARCH}-base-python:3.13-alpine3.21
ARG BUILD_VERSION
ENV APP_VERSION=${BUILD_VERSION}

WORKDIR /app

LABEL io.hass.type="app" io.hass.version="${BUILD_VERSION}" io.hass.arch="${BUILD_ARCH}"

COPY requirements.txt .
RUN pip install --no-cache-dir --no-compile -r requirements.txt

COPY app ./app
COPY web ./app/web
COPY run.sh /

RUN chmod a+x /run.sh

CMD [ "/run.sh" ]

