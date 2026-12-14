# Sandbox for a team's own Java and Kotlin tests in Gradle projects. See app/pipeline/sandbox.py.
# The official image already has a non-root user with uid 1000. The project's own Gradle wrapper is not used.
FROM gradle:8-jdk21
RUN mkdir -p /work /home/runner
USER 1000:1000
WORKDIR /work
