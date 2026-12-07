# The micro-benchmark generator, for the jbr experiment jbr-experiment-fedshop-discovery-micro: it runs
#   docker run --rm --user "$(id -u):$(id -g)" -v "$GENERATED:/generated" rubeneschauzier/microgen:dev data ... --out /generated
# Build: docker build -t rubeneschauzier/microgen:dev .
# microgen uses only Python's standard library.
FROM python:3.12-slim
WORKDIR /opt/microgen
COPY microgen/ microgen/
ENV PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python3", "-m", "microgen"]
