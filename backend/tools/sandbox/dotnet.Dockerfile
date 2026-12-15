# Sandbox for a team's .NET (C#) tests and for starting ASP.NET apps. See app/pipeline/sandbox.py and apprun.py.
# The .NET 11 SDK builds projects that target .NET 6 to 11; DOTNET_ROLL_FORWARD lets older ones run on its runtime.
FROM mcr.microsoft.com/dotnet/sdk:11.0
RUN (id 1000 >/dev/null 2>&1 || useradd --uid 1000 --create-home runner) && mkdir -p /work
ENV DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1 DOTNET_GENERATE_ASPNET_CERTIFICATE=false \
    DOTNET_ROLL_FORWARD=Major NUGET_PACKAGES=/home/runner/.nuget/packages DOTNET_CLI_HOME=/home/runner
USER 1000:1000
WORKDIR /work
