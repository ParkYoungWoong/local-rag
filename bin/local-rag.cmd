@echo off
setlocal
set "RAG_DIR=%~dp0.."
if not exist "%RAG_DIR%\.venv\Scripts\python.exe" (
  echo [local-rag] Not installed on this PC yet, or this folder came from another PC. Ask your AI tool to install local-rag, or run install.ps1 - see https://github.com/ParkYoungWoong/local-rag 1>&2
  exit /b 1
)
rem Run and exit on the same line: install and update replace this file while it runs, and cmd reads batch files line by line.
"%RAG_DIR%\.venv\Scripts\python.exe" "%RAG_DIR%\local_rag\cli.py" %* & exit /b
