# ===========================================================================
#  FitBase - Teljes automatikus build szkript
#  Futtatja: build-apk.bat
# ===========================================================================
param(
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"

# ---------------------------------------------------------------------------
# Segédfüggvények
# ---------------------------------------------------------------------------
function Write-Header($text) {
    Write-Host ""
    Write-Host "====================================================================" -ForegroundColor Cyan
    Write-Host "  $text" -ForegroundColor Cyan
    Write-Host "====================================================================" -ForegroundColor Cyan
    Write-Host ""
}

function Write-Step($n, $total, $text) {
    Write-Host "[$n/$total] $text" -ForegroundColor Yellow
}

function Write-OK($text)   { Write-Host "  [OK] $text" -ForegroundColor Green }
function Write-Info($text) { Write-Host "  [INFO] $text" -ForegroundColor Gray }
function Write-Warn($text) { Write-Host "  [FIGYELEM] $text" -ForegroundColor Yellow }
function Write-Fail($text) {
    Write-Host ""
    Write-Host "  [HIBA] $text" -ForegroundColor Red
    Write-Host ""
}

function Exit-WithError($msg) {
    Write-Fail $msg
    Write-Host "  Nyomj ENTER-t a bezarashoz..." -ForegroundColor Gray
    Read-Host | Out-Null
    exit 1
}

function Download-File($url, $dest, $desc) {
    Write-Info "Letoltes: $desc"
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $wc = New-Object System.Net.WebClient
        $wc.DownloadFile($url, $dest)
        Write-OK "Letoltve: $([System.IO.Path]::GetFileName($dest))"
    } catch {
        Exit-WithError "Letoltes sikertelen ($desc): $_. Ellenorizd az internetkapcsolatot."
    }
}

function Refresh-EnvPath {
    $paths = @(
        [System.Environment]::GetEnvironmentVariable("PATH", "Machine"),
        [System.Environment]::GetEnvironmentVariable("PATH", "User")
    ) | Where-Object { $_ }
    $env:PATH = ($paths -join ";")
}

# ---------------------------------------------------------------------------
# Projekt gyökerének meghatározása
# ---------------------------------------------------------------------------
$ScriptDir   = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir
$ToolsDir    = "$env:LOCALAPPDATA\FitBaseBuildTools"
# Ha LOCALAPPDATA nem irható (pl. korlátozott sandbox), fallback TEMP-be
try {
    if (-not (Test-Path $ToolsDir)) { New-Item -ItemType Directory -Path $ToolsDir -Force -ErrorAction Stop | Out-Null }
} catch {
    $ToolsDir = "$env:TEMP\FitBaseBuildTools"
    if (-not (Test-Path $ToolsDir)) { New-Item -ItemType Directory -Path $ToolsDir -Force | Out-Null }
}

Write-Header "FITBASE APK BUILD SYSTEM"

# Zárójelek az elérési útban
if ($ProjectRoot -match '[\(\)]') {
    Exit-WithError @"
Az eleresi utvonal zarojelet tartalmaz:
  $ProjectRoot

A React Native / Hermes nem tud lefordulni ilyen mappanev mellett.
Megoldas: Nevezd at a mappat zarojel nelkul (pl. C:\FitBase).
"@
}

Write-Info "Projekt: $ProjectRoot"

# Windows Long Paths engedélyezése a registry-ben, ha van rá jogosultság
try {
    Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -Name 'LongPathsEnabled' -Value 1 -ErrorAction SilentlyContinue
} catch {}

# Elérési út hosszának ellenőrzése (Windows 250/260 karakteres CMake/Ninja limit)
if ($ProjectRoot.Length -gt 45) {
    Write-Warn "A mappa eleresi utvonala hosszu ($($ProjectRoot.Length) karakter):"
    Write-Warn "  $ProjectRoot"
    Write-Warn "A Windows C++ forditoja (CMake/Ninja) tul hosszu eleresi ut eseten hibat dobhat."
    Write-Warn "A legstabilabb megoldas a mappa athelyezese rovides eleresre (pl. C:\FitBase)."
    Write-Host ""
}

$env:CI                = "1"
$env:EXPO_NO_TELEMETRY = "1"

if (-not (Test-Path $ToolsDir)) { New-Item -ItemType Directory -Path $ToolsDir -Force | Out-Null }

$TOTAL = 7

# ===========================================================================
# [1/7] NODE.JS
# ===========================================================================
Write-Step 1 $TOTAL "Node.js ellenorzese..."

$nodeOK = $false
try {
    $nodeVer = (node -v 2>$null).Trim()
    if ($nodeVer -match '^v(\d+)') {
        $nodeMajor = [int]$Matches[1]
        if ($nodeMajor -ge 18) {
            Write-OK "Node.js megtalalhato: $nodeVer"
            $nodeOK = $true
        } else {
            Write-Warn "Node.js verzio tul regi ($nodeVer), minimum v18 szukseges."
        }
    }
} catch {}

if (-not $nodeOK) {
    Write-Info "Node.js hordozhato (ZIP) valtozatanak letoltese es elokeszitese..."
    $nodeVersion    = "22.12.0"
    $nodeZip        = "$ToolsDir\node-v$nodeVersion-win-x64.zip"
    $nodeUrl        = "https://nodejs.org/dist/v$nodeVersion/node-v$nodeVersion-win-x64.zip"
    $nodeExtractDir = "$ToolsDir\nodejs"

    if (-not (Test-Path "$nodeExtractDir\node.exe")) {
        if (-not (Test-Path $nodeZip)) {
            Download-File $nodeUrl $nodeZip "Node.js v$nodeVersion LTS (Hordozhato ZIP)"
        }

        Write-Info "Node.js kicsomagolasa..."
        $tempExtract = "$ToolsDir\node-temp"
        if (Test-Path $tempExtract) { Remove-Item $tempExtract -Recurse -Force -ErrorAction SilentlyContinue }
        Expand-Archive -Path $nodeZip -DestinationPath $tempExtract -Force

        $sub = Get-ChildItem -Path $tempExtract -Directory | Select-Object -First 1
        if ($sub) {
            if (Test-Path $nodeExtractDir) { Remove-Item $nodeExtractDir -Recurse -Force -ErrorAction SilentlyContinue }
            Move-Item $sub.FullName $nodeExtractDir
        }
        Remove-Item $tempExtract -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item $nodeZip -Force -ErrorAction SilentlyContinue
    }

    if (Test-Path "$nodeExtractDir\node.exe") {
        $env:PATH = "$nodeExtractDir;$env:PATH"
        try {
            $nodeVer = (& "$nodeExtractDir\node.exe" -v 2>$null).Trim()
            Write-OK "Node.js sikeresen elokeszitve: $nodeVer"
        } catch {
            Exit-WithError "A kicsomagolt Node.js nem indithato el."
        }
    } else {
        Exit-WithError "A kicsomagolt Node.js nem talalhato ($nodeExtractDir\node.exe)."
    }
}

# ===========================================================================
# [2/7] JAVA JDK 17
# ===========================================================================
Write-Step 2 $TOTAL "Java JDK 17 ellenorzese..."

$javaHome = $null

# 1. JAVA_HOME környezeti változóból
if ($env:JAVA_HOME -and (Test-Path "$env:JAVA_HOME\bin\javac.exe")) {
    $ver = (& "$env:JAVA_HOME\bin\javac.exe" -version 2>&1) -join ""
    if ($ver -match '17\.') {
        $javaHome = $env:JAVA_HOME
        Write-OK "JDK 17 megtalalva (JAVA_HOME): $javaHome"
    }
}

# 2. PATH-ból
if (-not $javaHome) {
    $javacPath = Get-Command javac -ErrorAction SilentlyContinue
    if ($javacPath) {
        $ver = (& javac -version 2>&1) -join ""
        if ($ver -match '17\.') {
            $javaHome = Split-Path -Parent (Split-Path -Parent $javacPath.Source)
            Write-OK "JDK 17 megtalalva (PATH): $javaHome"
        }
    }
}

# 3. Ismert telepítési helyek keresése
if (-not $javaHome) {
    $searchPaths = @(
        "C:\Program Files\Eclipse Adoptium",
        "C:\Program Files\Microsoft",
        "C:\Program Files\Java",
        "$env:LOCALAPPDATA\Programs\Eclipse Adoptium",
        "$env:LOCALAPPDATA\Programs\Microsoft"
    )
    foreach ($base in $searchPaths) {
        if (Test-Path $base) {
            $found = Get-ChildItem $base -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "jdk-17*" }
            foreach ($d in $found) {
                if (Test-Path "$($d.FullName)\bin\javac.exe") {
                    $javaHome = $d.FullName
                    Write-OK "JDK 17 megtalalva: $javaHome"
                    break
                }
            }
        }
        if ($javaHome) { break }
    }
}

# 4. Letöltés és kicsomagolás (Hordozható ZIP változat - nincs MSI 1603 telepítői hiba!)
if (-not $javaHome) {
    Write-Info "JDK 17 nem talalhato. Hordozhato JDK 17 letoltese folyamatban..."
    $jdkZip = "$ToolsDir\openjdk17.zip"
    $jdkUrl = "https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jdk/hotspot/normal/eclipse"
    $jdkExtractDir = "$ToolsDir\jdk17"

    if (-not (Test-Path "$jdkExtractDir\*\bin\javac.exe")) {
        if (-not (Test-Path $jdkZip)) {
            Download-File $jdkUrl $jdkZip "Eclipse Temurin JDK 17 (ZIP)"
        }

        Write-Info "JDK 17 kicsomagolasa..."
        if (Test-Path $jdkExtractDir) { Remove-Item $jdkExtractDir -Recurse -Force -ErrorAction SilentlyContinue }
        Expand-Archive -Path $jdkZip -DestinationPath $jdkExtractDir -Force
        # Letöltött zip törlése helytakarékosságból
        Remove-Item $jdkZip -Force -ErrorAction SilentlyContinue
    }

    # Keresés a kicsomagolt javac.exe után
    $foundJavac = Get-ChildItem -Path $jdkExtractDir -Filter "javac.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($foundJavac) {
        $javaHome = Split-Path -Parent (Split-Path -Parent $foundJavac.FullName)
        Write-OK "JDK 17 sikeresen elokeszitve: $javaHome"
    } else {
        Exit-WithError "A kicsomagolt JDK-ban nem talalhato a javac.exe. Kerd meg a felhasznalot egy JDK 17 telepitesere."
    }
}

# JAVA_HOME beállítása a session-re
$env:JAVA_HOME = $javaHome
$env:PATH      = "$javaHome\bin;$env:PATH"
Write-Info "JAVA_HOME = $javaHome"

# ===========================================================================
# [3/7] ANDROID SDK
# ===========================================================================
Write-Step 3 $TOTAL "Android SDK ellenorzese..."

$sdkDir = $null

# Ismert helyek keresése
$sdkCandidates = @(
    "$env:LOCALAPPDATA\Android\Sdk",
    $env:ANDROID_HOME,
    $env:ANDROID_SDK_ROOT,
    "C:\Android\Sdk"
)
foreach ($c in $sdkCandidates) {
    if ($c -and (Test-Path "$c\platform-tools")) {
        $sdkDir = $c
        Write-OK "Android SDK megtalalva: $sdkDir"
        break
    }
}

if (-not $sdkDir) {
    Write-Info "Android SDK nem talalhato. Letoltes es telepites folyamatban..."
    $sdkDir     = "$env:LOCALAPPDATA\Android\Sdk"
    $cmdtoolsZip = "$ToolsDir\commandlinetools-win.zip"
    $cmdtoolsUrl = "https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip"

    if (-not (Test-Path $sdkDir)) { New-Item -ItemType Directory -Path $sdkDir -Force | Out-Null }

    $sdkmanager = "$sdkDir\cmdline-tools\latest\bin\sdkmanager.bat"
    if (-not (Test-Path $sdkmanager)) {
        if (-not (Test-Path $cmdtoolsZip)) {
            Download-File $cmdtoolsUrl $cmdtoolsZip "Android Command-line Tools"
        }

        Write-Info "Kicsomagolas..."
        $tempDir = "$sdkDir\cmdline-tools-temp"
        if (Test-Path $tempDir) { Remove-Item $tempDir -Recurse -Force }
        Expand-Archive -Path $cmdtoolsZip -DestinationPath $tempDir -Force

        $latestDir = "$sdkDir\cmdline-tools\latest"
        if (Test-Path $latestDir) { Remove-Item $latestDir -Recurse -Force }
        if (-not (Test-Path "$sdkDir\cmdline-tools")) { New-Item -ItemType Directory -Path "$sdkDir\cmdline-tools" -Force | Out-Null }
        Move-Item "$tempDir\cmdline-tools" $latestDir
        Remove-Item $tempDir -Recurse -Force -ErrorAction SilentlyContinue
        Write-OK "Command-line tools kicsomagolva."
    }

    # Android SDK licencek elore elfogadasa a lemezen (igy sosem akad el kerdesekkel)
    $licDir = "$sdkDir\licenses"
    if (-not (Test-Path $licDir)) { New-Item -ItemType Directory -Path $licDir -Force | Out-Null }
    $licHash = "24333f8a63b6825ea9c5514f83c2829b004d1fee`n8933bad161af4178b1185d1a37fbf41ea5269c55`nd56f5187479451eabf01fb78af6dfcb131a6481e"
    Set-Content -Path "$licDir\android-sdk-license" -Value $licHash -Force
    Set-Content -Path "$licDir\android-sdk-preview-license" -Value "84831b9409646a246e9273919b33a476cba932e0" -Force

    if (Test-Path $sdkmanager) {
        Write-Info "SDK komponensek letoltese es telepitese (platform-tools, build-tools, platforms, cmake)..."
        # Biztonsági okból lefuttatjuk a licenc-elfogadást is
        try { "y`ny`ny`ny`ny`ny`ny`ny" | & $sdkmanager --licenses 2>$null | Out-Null } catch {}
        & $sdkmanager "platform-tools" "build-tools;35.0.0" "platforms;android-35" "cmake;3.22.1"
        Write-OK "Android SDK komponensek telepitve."
    } else {
        Exit-WithError "sdkmanager nem talalhato: $sdkmanager"
    }
} else {
    # Meglévő SDK: hiányzó komponensek pótlása
    $sdkmanager = "$sdkDir\cmdline-tools\latest\bin\sdkmanager.bat"
    if (Test-Path $sdkmanager) {
        $needComponents = @()
        if (-not (Test-Path "$sdkDir\platform-tools\adb.exe"))  { $needComponents += "platform-tools" }
        if (-not (Test-Path "$sdkDir\build-tools\35.0.0"))       { $needComponents += "build-tools;35.0.0" }
        if (-not (Test-Path "$sdkDir\platforms\android-35"))     { $needComponents += "platforms;android-35" }

        if ($needComponents.Count -gt 0) {
            Write-Info "Hianyzo SDK komponensek telepitese: $($needComponents -join ', ')"
            "y`ny`ny`ny`ny`ny`ny`ny" | & $sdkmanager --licenses | Out-Null
            & $sdkmanager $needComponents
        }
    }
}

$env:ANDROID_HOME     = $sdkDir
$env:ANDROID_SDK_ROOT = $sdkDir
if (Test-Path "$sdkDir\platform-tools") {
    $env:PATH = "$sdkDir\platform-tools;$env:PATH"
}
Write-Info "ANDROID_HOME = $sdkDir"

# ===========================================================================
# [4/7] NODE MODULOK
# ===========================================================================
Write-Step 4 $TOTAL "Node modulok ellenorzese..."

Set-Location $ProjectRoot

if (-not (Test-Path "node_modules\expo\package.json")) {
    Write-Info "Fuggosegek telepitese (npm install --legacy-peer-deps)..."
    & npm install --legacy-peer-deps
    if ($LASTEXITCODE -ne 0) {
        Exit-WithError "npm install sikertelen (hibakod: $LASTEXITCODE). Ellenorizd a fenti uzeneteket."
    }
    Write-OK "Fuggosegek telepitve."
} else {
    Write-OK "Node modulok rendben."
}

# ===========================================================================
# [5/7] EXPO PREBUILD + KONFIGURACIO
# ===========================================================================
Write-Step 5 $TOTAL "Android nativ projekt elokeszitese..."

if (-not (Test-Path "android\gradlew.bat")) {
    Write-Info "android mappa nem letezik (normalis GitHub klonozas utan)."
    Write-Info "Expo prebuild futtatasa..."
    & npx expo prebuild --platform android --clean --no-install
    if ($LASTEXITCODE -ne 0) {
        Exit-WithError "Expo prebuild sikertelen (hibakod: $LASTEXITCODE). Ellenorizd a fenti uzeneteket."
    }
    Write-OK "Android nativ projekt legeneralva."
} else {
    Write-OK "Android nativ projekt elerheto."
}

# Nativ konfigurációs ellenőrzés Node scripttel
Write-Info "Nativ konfiguracio javitasa..."
& node "scripts\prepare-build.js" $sdkDir
if ($LASTEXITCODE -ne 0) {
    Exit-WithError "prepare-build.js sikertelen."
}

# ===========================================================================
# [6/7] APK FORDITAS
# ===========================================================================
Write-Step 6 $TOTAL "APK forditas (Gradle assembleRelease)..."
Write-Info "Ez az elso futaskor 3-8 percet vehet igenybe. Kerlek varj..."
Write-Host ""

# Régi APK törlése
$oldApks = @(
    "android\app\build\outputs\apk\release\app-release.apk",
    "android\app\build\outputs\apk\release\app-release-unsigned.apk"
)
foreach ($f in $oldApks) {
    if (Test-Path $f) { Remove-Item $f -Force }
}
$oldCache = "android\app\build\generated\assets\createBundleReleaseJsAndAssets"
if (Test-Path $oldCache) { Remove-Item $oldCache -Recurse -Force -ErrorAction SilentlyContinue }

# Esetleges korábbi beragadt / sérült CMake és Ninja gyorsítótárak törlése
Get-ChildItem -Path "$ProjectRoot" -Recurse -Filter ".cxx" -Directory -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

# Gradle lock fájlok törlése, ha bezárt process hagyta őket
$gradleWrapperDists = "$env:USERPROFILE\.gradle\wrapper\dists"
if (Test-Path $gradleWrapperDists) {
    Get-ChildItem $gradleWrapperDists -Recurse -Filter "*.lck" -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
}

# Gradle futtatása (JAVA_HOME környezeti változóval, cmd.exe-n keresztül a tiszta argumentum-átadásért)
Push-Location android
$env:JAVA_HOME = $javaHome
$env:PATH = "$javaHome\bin;$env:PATH"
cmd.exe /c "gradlew.bat app:assembleRelease --no-daemon"
$gradleCode = $LASTEXITCODE
Pop-Location

# APK keresés
$sourceApk = $null
if (Test-Path "android\app\build\outputs\apk\release\app-release.apk") {
    $sourceApk = "android\app\build\outputs\apk\release\app-release.apk"
} elseif (Test-Path "android\app\build\outputs\apk\release\app-release-unsigned.apk") {
    $sourceApk = "android\app\build\outputs\apk\release\app-release-unsigned.apk"
}

if (-not $sourceApk) {
    $msg = "Az APK fajl nem jott letre."
    if ($gradleCode -ne 0) { $msg += " (Gradle hibakod: $gradleCode)" }
    $msg += "`n`n  Ellenorizd a fenti Gradle uzeneteket.`n  Majd futtasd ujra a build-apk.bat fajlt."
    Exit-WithError $msg
}

if (-not (Test-Path "builds")) { New-Item -ItemType Directory -Path "builds" -Force | Out-Null }
Copy-Item $sourceApk "builds\FitBase.apk" -Force

Write-Host ""
Write-Host "====================================================================" -ForegroundColor Green
Write-Host "  [SIKER] FitBase.apk elkeszult!" -ForegroundColor Green
Write-Host "  Helye: $ProjectRoot\builds\FitBase.apk" -ForegroundColor Green
Write-Host "====================================================================" -ForegroundColor Green
Write-Host ""

# ===========================================================================
# [7/7] ADB TELEPITES (opcionalis)
# ===========================================================================
Write-Step 7 $TOTAL "Csatlakoztatott eszkoz keresese..."

$adb = $null
if (Get-Command adb -ErrorAction SilentlyContinue) {
    $adb = "adb"
} elseif (Test-Path "$sdkDir\platform-tools\adb.exe") {
    $adb = "$sdkDir\platform-tools\adb.exe"
}

if ($adb) {
    $state = & $adb get-state 2>$null
    if ($state -eq "device") {
        Write-Info "Eszkoz csatlakoztatva. FitBase.apk telepitese..."
        & $adb install -r "builds\FitBase.apk"
        if ($LASTEXITCODE -ne 0) {
            Write-Info "Kozvetlen frissites sikertelen. Tiszta ujratelepites..."
            & $adb uninstall com.emperor98s.fitbase 2>$null
            & $adb install "builds\FitBase.apk"
        }
        if ($LASTEXITCODE -eq 0) {
            Write-OK "FitBase sikeresen telepitve az eszkozre."
            & $adb shell monkey -p com.emperor98s.fitbase -c android.intent.category.LAUNCHER 1 2>$null | Out-Null
        } else {
            Write-Warn "Automatikus telepites sikertelen. Huzd ra kezzel a builds\FitBase.apk fajlt."
        }
    } else {
        Write-Info "Nincs csatlakoztatott eszkoz/emulator."
        Write-Host ""
        Write-Host "  Telepiteshez:" -ForegroundColor Gray
        Write-Host "    1. Inditsd el az Android emulatort VAGY csatlakoztass telefont USB-n." -ForegroundColor Gray
        Write-Host "    2. Huzd ra a builds\FitBase.apk fajlt az emulator ablakara." -ForegroundColor Gray
        Write-Host "    3. Vagy futtasd: adb install builds\FitBase.apk" -ForegroundColor Gray
    }
} else {
    Write-Info "ADB nem talalhato. A builds\FitBase.apk fajlt huzd az emulatorra."
}

Write-Host ""
Write-Host "====================================================================" -ForegroundColor Cyan
Write-Host "  A build folyamat befejezodott!" -ForegroundColor Cyan
Write-Host "====================================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Nyomj ENTER-t a bezarashoz..." -ForegroundColor Gray
Read-Host | Out-Null
