FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
WORKDIR /opt/nexus-agent

COPY agent.py /opt/nexus-agent/agent.py

RUN useradd -r -u 10001 nexus
USER 10001

CMD ["python3", "/opt/nexus-agent/agent.py"]
