# Sandbox for a team's own Java tests (Maven projects). See app/pipeline/sandbox.py.
FROM maven:3.9-eclipse-temurin-21
COPY maven-settings.xml /usr/share/maven/conf/settings.xml
RUN (id 1000 >/dev/null 2>&1 || useradd --uid 1000 --create-home runner) && mkdir -p /work
ENV MAVEN_CONFIG=/home/runner/.m2 MAVEN_OPTS="-Xmx512m"
USER 1000:1000
WORKDIR /work
