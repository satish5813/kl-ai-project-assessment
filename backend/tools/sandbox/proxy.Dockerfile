# The only way out of the sandbox network: HTTPS tunnels to the npm, Maven Central and Gradle plugin registries, nothing else.
FROM python:3.12-slim
COPY proxy.py /proxy.py
USER 1000:1000
CMD ["python", "-u", "/proxy.py"]
