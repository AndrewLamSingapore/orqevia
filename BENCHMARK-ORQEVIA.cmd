@echo off
setlocal EnableExtensions EnableDelayedExpansion
title ORQEVIA Local Model Benchmark

set "SCRIPT=%~dp0scripts\benchmark_local_models.py"
set "REPORT=%~dp0local-model-benchmark.json"
set "CONTAINER="
set "PROJECT=orqevia"
if defined COMPOSE_PROJECT_NAME set "PROJECT=!COMPOSE_PROJECT_NAME!"

if not exist "%SCRIPT%" (
  echo ERROR: Benchmark script is missing. Keep this file in the ORQEVIA Operations Pack.
  pause
  exit /b 1
)

for /f "usebackq delims=" %%C in (`docker ps --filter "label=com.docker.compose.project=!PROJECT!" --filter "label=com.docker.compose.service=backend" --filter "label=com.orqevia.managed=true" --filter "label=com.orqevia.role=backend" --format "{{.Names}}"`) do (
  if defined CONTAINER (
    echo ERROR: More than one canonical ORQEVIA backend container is running.
    pause
    exit /b 1
  )
  set "CONTAINER=%%C"
)

if not defined CONTAINER (
  echo ERROR: The canonical ORQEVIA backend container is not running.
  pause
  exit /b 1
)

echo Copying the private benchmark into !CONTAINER!...
docker cp "%SCRIPT%" "!CONTAINER!:/tmp/benchmark_local_models.py" >nul
if errorlevel 1 goto :failed

echo Running benchmark against the Docker-internal Ollama service...
docker exec -e PYTHONPATH=/app "!CONTAINER!" python /tmp/benchmark_local_models.py --base-url http://ollama:11434 --allow-docker-internal --output /tmp/local-model-benchmark.json
if errorlevel 1 goto :failed

docker cp "!CONTAINER!:/tmp/local-model-benchmark.json" "%REPORT%" >nul
if errorlevel 1 goto :failed

echo.
echo ORQEVIA local model benchmark completed successfully.
echo Report: %REPORT%
echo Requested only the Docker-internal endpoint. Inference egress was not independently measured.
echo.
pause
exit /b 0

:failed
echo.
echo ERROR: Benchmark stopped with exit code !ERRORLEVEL!.
echo ORQEVIA and its Docker volumes were not changed.
echo.
pause
exit /b 1
