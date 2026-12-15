FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e
WORKDIR /app
COPY LICENSE THIRD_PARTY_NOTICES ./
COPY schema/event-v1.json ./schema/
COPY src/bancartero/ ./bancartero/
USER 65532:65532
ENTRYPOINT ["python", "-B", "-m", "bancartero"]
