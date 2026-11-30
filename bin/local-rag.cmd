@echo off
setlocal
set "RAG_DIR=%~dp0.."
if not exist "%RAG_DIR%\.venv\Scripts\python.exe" (
  echo [local-rag] Not installed on this PC yet, or this folder came from another PC. Ask your AI tool to install local-rag, or run install.ps1 - see https://github.com/ParkYoungWoong/local-rag 1>&2
  exit /b 1
)
rem install and update replace this file while it runs. cmd reads batch files line by line, but goto looks the label up
rem in the current file, so every version keeps the :finish label and the exit code of python.
"%RAG_DIR%\.venv\Scripts\python.exe" "%RAG_DIR%\local_rag\cli.py" %* & goto :finish
:finish
exit /b %ERRORLEVEL%
