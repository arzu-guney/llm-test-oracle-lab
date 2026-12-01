# Sandbox image skeleton.
#
# Building this image does not isolate test execution. There is no runner,
# and this file does not copy or execute generated tests.
#
# A future runner, which does not exist yet, must start a container from
# this image with at least:
#   --network=none
#   --read-only
#   --cap-drop=ALL
#   --security-opt no-new-privileges
#   --memory=<limit>
#   --pids-limit=<limit>
#   a non-root user (the image already defines uid 10001)
#   a tmpfs only for the writable work directory the runner creates
#   no Docker socket and no host credentials mounted
#
# See docker/README.md.

FROM python:3.11-slim

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin sandbox

USER sandbox
WORKDIR /home/sandbox

# Placeholder process. It does not import project code or generated tests.
CMD ["python", "-c", "print('sandbox image skeleton; test execution is not implemented')"]
