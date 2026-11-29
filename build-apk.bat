@echo off
setlocal enabledelayedexpansion
title FitBase APK Build System
color 0B

echo ======================================================================
echo                  FITBASE - APK BUILD SYSTEM
echo ======================================================================
echo.

set "ORIG_DIR=%~dp0"
if "%ORIG_DIR:~-1%"=="\" set "ORIG_DIR=%ORIG_DIR:~0,-1%"

REM Virtualis rovid meghajto keresese a Windows 250 karakteres CMake/Ninja korlatja ellen
set "VDRIVE="
for %%D in (Z Y X W V U T S R Q P) do (
    if not exist "%%D:\" (
        if not defined VDRIVE (
            subst %%D: "%ORIG_DIR%" >nul 2>&1
            if !ERRORLEVEL! equ 0 (
                set "VDRIVE=%%D:"
            )
        )
    )
)

if defined VDRIVE (
    echo [INFO] Rovid virtualis meghajto aktivalva: !VDRIVE!\
    cd /d "!VDRIVE!\"
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "!VDRIVE!\scripts\setup-and-build.ps1"
    set "BUILD_RET=!ERRORLEVEL!"
    cd /d "%~dp0"
    subst !VDRIVE! /d >nul 2>&1
    exit /b !BUILD_RET!
) else (
    cd /d "%~dp0"
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup-and-build.ps1"
)
