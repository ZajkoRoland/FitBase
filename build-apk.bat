@echo off
chcp 65001 >nul 2>&1
setlocal enabledelayedexpansion
title FitBase APK Build System
color 0B

echo.
echo ========================================
echo        FITBASE APK BUILD SYSTEM
echo ========================================
echo.

cd /d "%~dp0"

REM --- Zárójel-ellenőrzés az elérési útban ---
echo %~dp0 | findstr /R /C:"[()]" >nul 2>&1
if !ERRORLEVEL! equ 0 (
    echo [HIBA] Az eleresi utvonal zarojelet tartalmaz:
    echo   %~dp0
    echo.
    echo   A React Native / Hermes nem tud lefordulni ilyen mappanev mellett.
    echo   MEGOLDAS: Nevezd at a mappat zarojel nelkul ^(pl. "FitBase"^).
    echo.
    pause
    exit /b 1
)

REM --- Környezeti változók ---
set "CI=1"
set "EXPO_NO_TELEMETRY=1"
set "TOOLS_DIR=%LOCALAPPDATA%\FitBaseBuildTools"
set "STEP=0"
set "TOTAL_STEPS=7"

REM ============================================================
REM [1/7] NODE.JS ELLENORZESE
REM ============================================================
set /a STEP+=1
echo [!STEP!/!TOTAL_STEPS!] Node.js ellenorzese...

set "NODE_OK=0"
where node >nul 2>&1
if !ERRORLEVEL! equ 0 (
    for /f "tokens=1 delims=v" %%v in ('node -v 2^>nul') do set "NODE_VER=%%v"
    for /f "tokens=1 delims=." %%m in ("!NODE_VER!") do set "NODE_MAJOR=%%m"
    if !NODE_MAJOR! geq 18 (
        set "NODE_OK=1"
        echo   [OK] Node.js megtalalhato: v!NODE_VER!
    ) else (
        echo   [WARN] Node.js verzio tul regi: v!NODE_VER! ^(minimum v18 szukseges^)
    )
)

if !NODE_OK! equ 0 (
    echo   [INFO] Node.js nem talalhato vagy tul regi. Telepites folyamatban...
    echo.

    if not exist "!TOOLS_DIR!" mkdir "!TOOLS_DIR!"

    set "NODE_VERSION=22.12.0"
    set "NODE_MSI=node-v!NODE_VERSION!-x64.msi"
    set "NODE_URL=https://nodejs.org/dist/v!NODE_VERSION!/!NODE_MSI!"
    set "NODE_DL=!TOOLS_DIR!\!NODE_MSI!"

    echo   Letoltes: !NODE_URL!
    powershell -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '!NODE_URL!' -OutFile '!NODE_DL!' -UseBasicParsing } catch { Write-Error $_.Exception.Message; exit 1 }"
    if !ERRORLEVEL! neq 0 (
        echo   [HIBA] Node.js letoltese sikertelen. Ellenorizd az internetkapcsolatot.
        pause
        exit /b 1
    )

    echo   Telepites folyamatban... ^(msiexec^)
    msiexec /i "!NODE_DL!" /qn /norestart
    if !ERRORLEVEL! neq 0 (
        echo   [HIBA] Node.js telepitese sikertelen.
        echo   Probalj rendszergazdakent futtatni, vagy telepitsd kezzel:
        echo   https://nodejs.org/en/download/
        pause
        exit /b 1
    )

    REM PATH frissítése az aktuális session-ben
    set "NODE_DEFAULT_DIR=C:\Program Files\nodejs"
    if exist "!NODE_DEFAULT_DIR!\node.exe" (
        set "PATH=!NODE_DEFAULT_DIR!;!PATH!"
    )

    REM Ellenőrzés
    where node >nul 2>&1
    if !ERRORLEVEL! neq 0 (
        echo   [HIBA] Node.js telepult, de a PATH-ban nem talalhato.
        echo   Lehetseges, hogy a PC ujrainditasa szukseges.
        echo   Telepitsd kezzel: https://nodejs.org/en/download/
        pause
        exit /b 1
    )

    for /f "tokens=1 delims=v" %%v in ('node -v 2^>nul') do set "NODE_VER=%%v"
    echo   [OK] Node.js sikeresen telepitve: v!NODE_VER!
)

REM ============================================================
REM [2/7] JAVA JDK 17 ELLENORZESE
REM ============================================================
set /a STEP+=1
echo.
echo [!STEP!/!TOTAL_STEPS!] Java JDK 17 ellenorzese...

set "JAVA_OK=0"

REM Először megnézzük van-e JAVA_HOME beállítva, és ott JDK 17 van-e
if defined JAVA_HOME (
    if exist "!JAVA_HOME!\bin\javac.exe" (
        for /f "tokens=3" %%v in ('"!JAVA_HOME!\bin\javac.exe" -version 2^>^&1') do set "JAVAC_VER=%%v"
        echo !JAVAC_VER! | findstr /B "17." >nul 2>&1
        if !ERRORLEVEL! equ 0 (
            set "JAVA_OK=1"
            echo   [OK] JDK 17 megtalalhato JAVA_HOME-ban: !JAVA_HOME!
        )
    )
)

REM Ha JAVA_HOME nem jó, keresünk javac-ot a PATH-ban
if !JAVA_OK! equ 0 (
    where javac >nul 2>&1
    if !ERRORLEVEL! equ 0 (
        for /f "tokens=3" %%v in ('javac -version 2^>^&1') do set "JAVAC_VER=%%v"
        echo !JAVAC_VER! | findstr /B "17." >nul 2>&1
        if !ERRORLEVEL! equ 0 (
            REM javac v17 van a PATH-ban, de JAVA_HOME nincs jól beállítva
            for /f "delims=" %%p in ('where javac') do set "JAVAC_PATH=%%~dpp"
            for %%d in ("!JAVAC_PATH!\..") do set "JAVA_HOME=%%~fd"
            set "JAVA_OK=1"
            echo   [OK] JDK 17 megtalalhato PATH-ban: !JAVA_HOME!
        )
    )
)

REM Ismert telepítési helyek keresése
if !JAVA_OK! equ 0 (
    for %%d in (
        "C:\Program Files\Eclipse Adoptium\jdk-17*"
        "C:\Program Files\Microsoft\jdk-17*"
        "C:\Program Files\Java\jdk-17*"
        "C:\Program Files\Eclipse Adoptium\jdk-17.*-hotspot"
        "%LOCALAPPDATA%\Programs\Eclipse Adoptium\jdk-17*"
    ) do (
        if exist "%%~d\bin\javac.exe" (
            if !JAVA_OK! equ 0 (
                set "JAVA_HOME=%%~d"
                set "JAVA_OK=1"
                echo   [OK] JDK 17 megtalalhato: %%~d
            )
        )
    )
)

if !JAVA_OK! equ 0 (
    echo   [INFO] JDK 17 nem talalhato. Telepites folyamatban...
    echo.

    if not exist "!TOOLS_DIR!" mkdir "!TOOLS_DIR!"

    set "JDK_MSI=!TOOLS_DIR!\temurin-jdk17.msi"
    set "JDK_URL=https://api.adoptium.net/v3/installer/latest/17/ga/windows/x64/jdk/hotspot/normal/eclipse"

    echo   Letoltes: Eclipse Temurin JDK 17...
    powershell -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '!JDK_URL!' -OutFile '!JDK_MSI!' -UseBasicParsing } catch { Write-Error $_.Exception.Message; exit 1 }"
    if !ERRORLEVEL! neq 0 (
        echo   [HIBA] JDK 17 letoltese sikertelen.
        echo   Telepitsd kezzel: https://adoptium.net/temurin/releases/
        pause
        exit /b 1
    )

    echo   Telepites folyamatban... ^(ez 1-2 percet vehet igenybe^)
    msiexec /i "!JDK_MSI!" ADDLOCAL=FeatureMain,FeatureJavaHome,FeaturePath /qn /norestart
    if !ERRORLEVEL! neq 0 (
        echo   [HIBA] JDK 17 telepitese sikertelen.
        echo   Probalj rendszergazdakent futtatni, vagy telepitsd kezzel.
        pause
        exit /b 1
    )

    REM Keresés a telepített JDK után
    set "JAVA_HOME="
    for /d %%d in ("C:\Program Files\Eclipse Adoptium\jdk-17*") do (
        set "JAVA_HOME=%%d"
    )
    if not defined JAVA_HOME (
        for /d %%d in ("%LOCALAPPDATA%\Programs\Eclipse Adoptium\jdk-17*") do (
            set "JAVA_HOME=%%d"
        )
    )

    if not defined JAVA_HOME (
        echo   [HIBA] JDK 17 telepult, de nem talalhato az alapertelmezett helyen.
        echo   Telepitsd kezzel: https://adoptium.net/temurin/releases/
        pause
        exit /b 1
    )

    echo   [OK] JDK 17 sikeresen telepitve: !JAVA_HOME!
)

REM JAVA_HOME és PATH beállítása a jelenlegi session-re
set "PATH=!JAVA_HOME!\bin;!PATH!"
echo   JAVA_HOME = !JAVA_HOME!

REM ============================================================
REM [3/7] ANDROID SDK ELLENORZESE
REM ============================================================
set /a STEP+=1
echo.
echo [!STEP!/!TOTAL_STEPS!] Android SDK ellenorzese...

set "SDK_DIR="

REM Keresés ismert helyeken
if exist "%LOCALAPPDATA%\Android\Sdk\platform-tools" set "SDK_DIR=%LOCALAPPDATA%\Android\Sdk"
if not defined SDK_DIR if defined ANDROID_HOME if exist "!ANDROID_HOME!\platform-tools" set "SDK_DIR=!ANDROID_HOME!"
if not defined SDK_DIR if defined ANDROID_SDK_ROOT if exist "!ANDROID_SDK_ROOT!\platform-tools" set "SDK_DIR=!ANDROID_SDK_ROOT!"
if not defined SDK_DIR if exist "C:\Android\Sdk\platform-tools" set "SDK_DIR=C:\Android\Sdk"

REM Ha nincs SDK, letöltjük a command-line tools-t
if not defined SDK_DIR (
    echo   [INFO] Android SDK nem talalhato. Telepites folyamatban...
    echo.

    set "SDK_DIR=%LOCALAPPDATA%\Android\Sdk"
    if not exist "!SDK_DIR!" mkdir "!SDK_DIR!"

    set "CMDTOOLS_ZIP=!TOOLS_DIR!\commandlinetools-win.zip"
    set "CMDTOOLS_URL=https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip"

    if not exist "!SDK_DIR!\cmdline-tools\latest\bin\sdkmanager.bat" (
        echo   Letoltes: Android Command-line Tools...
        if not exist "!TOOLS_DIR!" mkdir "!TOOLS_DIR!"
        powershell -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '!CMDTOOLS_URL!' -OutFile '!CMDTOOLS_ZIP!' -UseBasicParsing } catch { Write-Error $_.Exception.Message; exit 1 }"
        if !ERRORLEVEL! neq 0 (
            echo   [HIBA] Android Command-line Tools letoltese sikertelen.
            pause
            exit /b 1
        )

        echo   Kicsomagolas...
        powershell -Command "Expand-Archive -Path '!CMDTOOLS_ZIP!' -DestinationPath '!SDK_DIR!\cmdline-tools-temp' -Force"
        if !ERRORLEVEL! neq 0 (
            echo   [HIBA] Kicsomagolas sikertelen.
            pause
            exit /b 1
        )

        REM A ZIP-ben cmdline-tools/ alkönyvtár van — áthelyezzük latest-ként
        if not exist "!SDK_DIR!\cmdline-tools" mkdir "!SDK_DIR!\cmdline-tools"
        if exist "!SDK_DIR!\cmdline-tools\latest" rd /s /q "!SDK_DIR!\cmdline-tools\latest"
        move "!SDK_DIR!\cmdline-tools-temp\cmdline-tools" "!SDK_DIR!\cmdline-tools\latest" >nul 2>&1
        rd /s /q "!SDK_DIR!\cmdline-tools-temp" >nul 2>&1

        echo   [OK] Android Command-line Tools kicsomagolva.
    )

    REM SDK komponensek telepítése sdkmanager-rel
    set "SDKMANAGER=!SDK_DIR!\cmdline-tools\latest\bin\sdkmanager.bat"

    if exist "!SDKMANAGER!" (
        echo   SDK licenszek elfogadasa...
        echo y| call "!SDKMANAGER!" --licenses >nul 2>&1

        echo   SDK komponensek telepitese... ^(ez 3-5 percet vehet igenybe^)
        call "!SDKMANAGER!" "platform-tools" "build-tools;35.0.0" "platforms;android-35"
        if !ERRORLEVEL! neq 0 (
            echo   [WARN] Egyes SDK komponensek telepitese sikertelen.
            echo   Probalj rendszergazdakent futtatni.
        ) else (
            echo   [OK] Android SDK komponensek telepitve.
        )
    ) else (
        echo   [HIBA] sdkmanager nem talalhato: !SDKMANAGER!
        pause
        exit /b 1
    )
) else (
    echo   [OK] Android SDK megtalalhato: !SDK_DIR!
)

REM Hiányzó SDK komponensek pótlása meglévő SDK-nál is
if exist "!SDK_DIR!\cmdline-tools\latest\bin\sdkmanager.bat" (
    set "NEED_COMPONENTS=0"
    if not exist "!SDK_DIR!\platform-tools\adb.exe" set "NEED_COMPONENTS=1"
    if not exist "!SDK_DIR!\build-tools\35.0.0" set "NEED_COMPONENTS=1"
    if not exist "!SDK_DIR!\platforms\android-35" set "NEED_COMPONENTS=1"

    if !NEED_COMPONENTS! equ 1 (
        echo   Hianyzo SDK komponensek telepitese...
        echo y| call "!SDK_DIR!\cmdline-tools\latest\bin\sdkmanager.bat" --licenses >nul 2>&1
        call "!SDK_DIR!\cmdline-tools\latest\bin\sdkmanager.bat" "platform-tools" "build-tools;35.0.0" "platforms;android-35"
    )
)

REM ANDROID_HOME beállítása a session-re
set "ANDROID_HOME=!SDK_DIR!"
set "ANDROID_SDK_ROOT=!SDK_DIR!"
set "PATH=!SDK_DIR!\platform-tools;!SDK_DIR!\cmdline-tools\latest\bin;!PATH!"
echo   ANDROID_HOME = !SDK_DIR!

REM ============================================================
REM [4/7] NODE MODULOK TELEPITESE
REM ============================================================
set /a STEP+=1
echo.
echo [!STEP!/!TOTAL_STEPS!] Node modulok ellenorzese es telepitese...

if not exist "node_modules\expo\package.json" (
    echo   Fuggosegek telepitese... ^(npm install --legacy-peer-deps^)
    echo   Ez az elso alkalommal 2-3 percet vehet igenybe.
    call npm install --legacy-peer-deps
    if !ERRORLEVEL! neq 0 (
        echo.
        echo   [HIBA] A fuggosegek telepitese nem sikerult.
        echo   Probalj ujra, vagy futtasd kezzel: npm install --legacy-peer-deps
        pause
        exit /b 1
    )
    echo   [OK] Fuggosegek sikeresen telepitve.
) else (
    echo   [OK] Node modulok mar telepitve vannak.
)

REM ============================================================
REM [5/7] EXPO PREBUILD (Android natív projekt generálása)
REM ============================================================
set /a STEP+=1
echo.
echo [!STEP!/!TOTAL_STEPS!] Android nativ projekt ellenorzese...

if not exist "android\gradlew.bat" (
    echo   Az android mappa nem letezik ^(ez normalis GitHub klonozas utan^).
    echo   Expo prebuild futtatasa folyamatban...
    call npx expo prebuild --platform android --clean --no-install
    if !ERRORLEVEL! neq 0 (
        echo.
        echo   [HIBA] Az Expo prebuild nem tudta legeneralni az android mappat.
        echo   Ellenorizd a fenti hibauzeneteket.
        pause
        exit /b 1
    )
    echo   [OK] Android nativ projekt legeneralva.
) else (
    echo   [OK] Android nativ projekt mar letezik.
)

REM --- Natív konfigurációs ellenőrzés Node scripttel ---
echo   Nativ konfiguracio ellenorzese...
call node scripts\prepare-build.js "!SDK_DIR!"
if !ERRORLEVEL! neq 0 (
    pause
    exit /b 1
)

REM ============================================================
REM [6/7] APK FORDÍTÁS (Gradle assembleRelease)
REM ============================================================
set /a STEP+=1
echo.
echo [!STEP!/!TOTAL_STEPS!] APK forditas folyamatban...
echo   Ez az elso alkalommal 3-8 percet vehet igenybe.
echo   Kerlek varj turelmessel...
echo.

REM Régi APK törlése, hogy biztosan detektáljuk az újat
if exist "android\app\build\outputs\apk\release\app-release.apk" (
    del /f /q "android\app\build\outputs\apk\release\app-release.apk" >nul 2>&1
)
if exist "android\app\build\outputs\apk\release\app-release-unsigned.apk" (
    del /f /q "android\app\build\outputs\apk\release\app-release-unsigned.apk" >nul 2>&1
)

REM Régi bundle cache törlése a tiszta újrafordításhoz
if exist "android\app\build\generated\assets\createBundleReleaseJsAndAssets" (
    rd /s /q "android\app\build\generated\assets\createBundleReleaseJsAndAssets" >nul 2>&1
)

cd android
call .\gradlew.bat app:assembleRelease --no-daemon -Dorg.gradle.java.home="!JAVA_HOME!"
set "GRADLE_EXIT=!ERRORLEVEL!"
cd ..

REM APK keresés
set "SOURCE_APK="
if exist "android\app\build\outputs\apk\release\app-release.apk" (
    set "SOURCE_APK=android\app\build\outputs\apk\release\app-release.apk"
) else if exist "android\app\build\outputs\apk\release\app-release-unsigned.apk" (
    set "SOURCE_APK=android\app\build\outputs\apk\release\app-release-unsigned.apk"
)

if not defined SOURCE_APK (
    echo.
    echo ========================================
    echo   [HIBA] Az APK fajl nem jott letre.
    echo.
    if !GRADLE_EXIT! neq 0 (
        echo   A Gradle forditas hibakod: !GRADLE_EXIT!
    )
    echo   Ellenorizd a fenti Gradle uzeneteket.
    echo.
    echo   Gyakori okok:
    echo   - Hianyzo Android SDK komponens
    echo   - Java verzio inkompatibilitas
    echo   - Halozati hiba a Gradle fuggosegek letoltesekor
    echo.
    echo   Probald ujrafuttatni a build-apk.bat fajlt.
    echo ========================================
    pause
    exit /b 1
)

REM APK másolás a builds/ mappába
if not exist "builds" mkdir builds
copy /y "!SOURCE_APK!" "builds\FitBase.apk" >nul
if !ERRORLEVEL! neq 0 (
    echo   [HIBA] Az APK masolasa sikertelen.
    pause
    exit /b 1
)

echo.
echo ========================================
echo   [SIKER] FitBase.apk elkeszult!
echo   Helye: builds\FitBase.apk
echo ========================================
echo.

REM ============================================================
REM [7/7] ADB TELEPÍTÉS (opcionális)
REM ============================================================
set /a STEP+=1
echo [!STEP!/!TOTAL_STEPS!] Csatlakoztatott eszkoz keresese...

set "ADB_CMD="
where adb >nul 2>&1
if !ERRORLEVEL! equ 0 (
    set "ADB_CMD=adb"
) else if exist "!SDK_DIR!\platform-tools\adb.exe" (
    set "ADB_CMD=!SDK_DIR!\platform-tools\adb.exe"
)

if defined ADB_CMD (
    "!ADB_CMD!" get-state >nul 2>&1
    if !ERRORLEVEL! equ 0 (
        echo   Eszkoz csatlakoztatva. FitBase.apk telepitese...
        "!ADB_CMD!" install -r "builds\FitBase.apk"
        if !ERRORLEVEL! neq 0 (
            echo   Kozvetlen frissites sikertelen. Tiszta ujratelepites...
            "!ADB_CMD!" uninstall com.emperor98s.fitbase >nul 2>&1
            "!ADB_CMD!" install "builds\FitBase.apk"
        )
        if !ERRORLEVEL! equ 0 (
            echo   [SIKER] FitBase sikeresen telepitve az eszkozre.
            "!ADB_CMD!" shell monkey -p com.emperor98s.fitbase -c android.intent.category.LAUNCHER 1 >nul 2>&1
        ) else (
            echo   [INFO] Automatikus telepites sikertelen.
            echo   Huzd ra kezzel a builds\FitBase.apk fajlt az emulatorra.
        )
    ) else (
        echo   Nincs csatlakoztatott eszkoz vagy emulator.
        echo.
        echo   Telepiteshez:
        echo   1. Inditsd el az Android emulatort VAGY csatlakoztass telefont USB-n.
        echo   2. Huzd ra a builds\FitBase.apk fajlt az emulator ablakara.
        echo   3. Vagy futtasd: adb install builds\FitBase.apk
    )
) else (
    echo   [INFO] ADB nem talalhato.
    echo   A builds\FitBase.apk fajlt kezzel huzd ra az emulatorra.
)

echo.
echo ========================================
echo   A build folyamat befejezodott.
echo   APK: builds\FitBase.apk
echo ========================================
echo.
pause
