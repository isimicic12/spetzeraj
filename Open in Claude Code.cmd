@echo off
rem Opens Claude Code in this folder. The first time it also types "start" (see CLAUDE.md).
cd /d "%~dp0"
where claude >nul 2>nul
if errorlevel 1 (
  echo.
  echo Claude Code is not installed on this computer yet.
  echo Install it with the steps at https://code.claude.com/docs/en/quickstart
  echo and then double-click this file again.
  echo.
  pause
  exit /b 1
)
if exist ".git\" (
  claude
) else (
  claude "start"
)
