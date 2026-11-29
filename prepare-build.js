/**
 * prepare-build.js — FitBase build előkészítő szkript
 *
 * Feladatai:
 *   1. Zárójelek ellenőrzése az elérési útban (Hermes/cmd.exe inkompatibilitás)
 *   2. android/app/build.gradle testreszabása (release signing, google-services)
 *   3. Elavult Gradle gyorsítótárak törlése (mappa-átnevezés utáni hibák megelőzése)
 *   4. android/local.properties SDK útvonal beállítása
 */

const fs = require('fs');
const path = require('path');

const projectRoot = path.resolve(__dirname, '..');

  // ────────────────────────────────────────────────────────────────
  // 1. Zárójelek ellenőrzése az elérési útban
  // ────────────────────────────────────────────────────────────────
  if (/[()]/.test(projectRoot)) {
    console.error('');
    console.error('======================================================================');
    console.error('  [HIBA] Az eleresi utvonal zarojelet tartalmaz:');
    console.error('  ' + projectRoot);
    console.error('');
    console.error('  A React Native / Hermes fordito a Windows parancssor korlatja miatt');
    console.error('  nem tud lefordulni olyan mappaban, aminek a neveben zarojel van');
    console.error('  (pl. a bongeszo altal adott "FitBase-main(2)").');
    console.error('');
    console.error('  MEGOLDAS:');
    console.error('  1. Nevezd at a mappat ugy, hogy ne legyen benne zarojel');
    console.error('     (pl. "FitBase" vagy "FitBase-main").');
    console.error('  2. Vagy masold at pl. a "C:\\FitBase" helyre.');
    console.error('  3. Inditsd ujra a build-apk.bat fajlt!');
    console.error('======================================================================');
    console.error('');
    process.exit(1);
  }

  // ────────────────────────────────────────────────────────────────
  // 2. android/app/build.gradle testreszabása
  // ────────────────────────────────────────────────────────────────
  const appBuildGradle = path.join(projectRoot, 'android', 'app', 'build.gradle');
  if (fs.existsSync(appBuildGradle)) {
    let content = fs.readFileSync(appBuildGradle, 'utf8');
    let changed = false;

      // 2a. Release signing: ha a release blokk nem tartalmaz signingConfig-ot
      if (!/release\s*\{[^}]*signingConfig/.test(content)) {
        content = content.replace(
          /(release\s*\{)/,
          '$1\n            signingConfig signingConfigs.debug'
        );
        changed = true;
        console.log('  [OK] Release debug signing automatikusan beallitva.');
      }

      // 2b. Google Services plugin kikapcsolása ha nincs google-services.json
      const googleJson = path.join(projectRoot, 'android', 'app', 'google-services.json');
      if (!fs.existsSync(googleJson) && content.includes('com.google.gms.google-services')) {
        content = content.replace(
          /apply plugin:\s*['"]com\.google\.gms\.google-services['"]/g,
          '// google-services skipped (no google-services.json)'
        );
        changed = true;
        console.log('  [OK] Hianyzo google-services.json miatt a plugin automatikusan kihagyva.');
      }

      if (changed) {
        fs.writeFileSync(appBuildGradle, content, 'utf8');
      }
    } else {
      console.log('  [INFO] android/app/build.gradle meg nem letezik (prebuild szukseges).');
    }

    // ────────────────────────────────────────────────────────────────
    // 3. Elavult Gradle gyorsítótárak törlése
    // ────────────────────────────────────────────────────────────────
    const staleDirs = [
      path.join(projectRoot, 'android', '.gradle'),
      path.join(projectRoot, 'android', 'app', '.cxx'),
    ];

    for (const dir of staleDirs) {
      if (fs.existsSync(dir)) {
        try {
          fs.rmSync(dir, { recursive: true, force: true });
          console.log('  [OK] Elavult gyorsitotarat torolve: ' + path.basename(dir));
        } catch (e) {
          // Ha foglalt valamelyik fájl, folytatjuk
          console.log('  [WARN] Nem sikerult torolni: ' + dir + ' (' + e.message + ')');
        }
      }
    }

    // ────────────────────────────────────────────────────────────────
    // 4. Android SDK útvonal beállítása (local.properties)
    // ────────────────────────────────────────────────────────────────
    const androidDir = path.join(projectRoot, 'android');
    if (fs.existsSync(androidDir)) {
      // SDK keresés: parancssorból kapott argumentum, vagy ismert helyek
      let sdkDir = process.argv[2] || ''; // A BAT fájl paraméterként adhatja
      if (!sdkDir) {
        const candidates = [
          process.env.ANDROID_HOME,
          process.env.ANDROID_SDK_ROOT,
          path.join(process.env.LOCALAPPDATA || '', 'Android', 'Sdk'),
          'C:\\Android\\Sdk',
        ];
        for (const c of candidates) {
          if (c && fs.existsSync(c)) {
            sdkDir = c;
            break;
          }
        }
      }
      if (sdkDir) {
        const sdkDirProp = sdkDir.replace(/\\/g, '/');
        const localProps = path.join(androidDir, 'local.properties');
        fs.writeFileSync(localProps, 'sdk.dir=' + sdkDirProp + '\n', 'utf8');
        console.log('  [OK] Android SDK konfigurálva: ' + sdkDir);
      }
    }

    console.log('  [OK] Nativ konfiguracio ellenorizve es elokeszitve.');
