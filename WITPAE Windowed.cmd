@echo off
rem War in the Pacific: Admiral's Edition - start in windowed mode without intro videos.
rem Put this file in the game folder (next to "War in the Pacific Admiral Edition.exe").
cd /d "%~dp0"
if not exist "War in the Pacific Admiral Edition.exe" (
  echo "War in the Pacific Admiral Edition.exe" was not found in this folder.
  pause
  exit /b 1
)
start "" "War in the Pacific Admiral Edition.exe" -w -skipVideo
