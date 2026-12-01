# Sandbox image for `python -m oracle_lab execute`.
#
# This image installs pytest and defines uid 10001. It does not copy the
# repository, the sample projects, or generated tests. The runner applies
# network, capability, read-only, and resource limits when it starts a
# container. Building the image does not by itself execute any tests.
# See docker/README.md.

FROM python:3.11-slim

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin sandbox \
    && pip install --no-cache-dir "pytest==8.3.5"

USER sandbox
WORKDIR /home/sandbox

CMD ["python", "-c", "print('oracle-lab sandbox ready; the runner supplies the command')"]
