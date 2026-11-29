@echo off
title FitBase APK Build System
echo.
echo Inditom a FitBase build rendszert...
echo.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup-and-build.ps1"
