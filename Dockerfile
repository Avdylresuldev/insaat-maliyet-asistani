FROM python:3.13-slim
WORKDIR /uygulama
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY maliyet maliyet
COPY ornekler ornekler
RUN useradd --system program && mkdir /kayitlar && chown program /kayitlar
USER program
ENV VERI_KLASORU=/kayitlar TZ=Europe/Istanbul PYTHONUNBUFFERED=1
VOLUME /kayitlar
EXPOSE 5006
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:5006/saglik', timeout=3)"
CMD ["python", "-m", "maliyet", "--acik"]
