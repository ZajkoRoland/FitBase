const fs = require('fs');
const path = require('path');

const projectRoot = path.resolve(__dirname, '..');

// 1. Zárójelek ellenőrzése az elérési útban (Hermes/cmd.exe összeférhetetlenség)
if (/[\(\)]/.test(projectRoot)) {
  console.error('\n======================================================================');
  console.error('  [HIBA] Az eleresi utvonal zarojelet tartalmaz:');
  console.error('  ' + projectRoot);
  console.error('\n  A React Native es a Hermes fordito a Windows parancssor korlatja miatt');
  console.error('  nem tud lefordulni olyan mappaban, aminek a neveben zarojel van');
  console.error('  (pl. a bongeszo altal adott "FitBase-main(2)").');
  console.error('\n  MEGOLDAS:');
  console.error('  1. Nevezd at a mappat ugy, hogy ne legyen benne zarojel (pl. "FitBase-test").');
  console.error('  2. Vagy masold at pl. a "C:\\FitBase" helyre.');
  console.error('  3. Inditsd ujra a build-apk.bat fajlt!');
  console.error('======================================================================\n');
  process.exit(1);
}

// 2. android/app/build.gradle testreszabása Release fordításhoz
const appBuildGradle = path.join(projectRoot, 'android', 'app', 'build.gradle');
if (fs.existsSync(appBuildGradle)) {
  let content = fs.readFileSync(appBuildGradle, 'utf8');
  let changed = false;

  // Release signing ellenőrzése és beillesztése
  const hasReleaseSigning = /release\s*\{[^}]*signingConfig/.test(content);
  if (!hasReleaseSigning) {
    content = content.replace(
      /(release\s*\{)/,
      '$1\n            signingConfig signingConfigs.debug'
    );
    changed = true;
    console.log('  [OK] Release debug signing automatikusan beallitva.');
  }

  // CMAKE_OBJECT_PATH_MAX engedélyezése hosszú elérési utakhoz
  if (!content.includes('CMAKE_OBJECT_PATH_MAX')) {
    content = content.replace(
      /(defaultConfig\s*\{)/,
      '$1\n        externalNativeBuild {\n            cmake {\n                arguments "-DCMAKE_OBJECT_PATH_MAX=1024"\n            }\n        }'
    );
    changed = true;
    console.log('  [OK] CMAKE_OBJECT_PATH_MAX=1024 beallitva (hosszu eleresi ut hibak ellen).');
  }

  // Google services plugin kikapcsolása, ha nincs google-services.json
  const googleJson = path.join(projectRoot, 'android', 'app', 'google-services.json');
  if (!fs.existsSync(googleJson) && content.includes('com.google.gms.google-services')) {
    content = content.replace(/apply plugin:\s*['"]com\.google\.gms\.google-services['"]/g, '// google-services skipped');
    changed = true;
    console.log('  [OK] Hianyzo google-services.json miatt a plugin automatikusan kihagyva.');
  }

  if (changed) {
    fs.writeFileSync(appBuildGradle, content, 'utf8');
  }
}

// 3. Régi elavult gyorsítótárak törlése mappa-átnevezés után
const staleDirs = [
  path.join(projectRoot, 'android', '.gradle'),
  path.join(projectRoot, 'android', 'app', '.cxx'),
];

for (const dir of staleDirs) {
  if (fs.existsSync(dir)) {
    try {
      fs.rmSync(dir, { recursive: true, force: true });
    } catch {
      // Ha foglalt valamelyik fájl, folytatjuk
    }
  }
}

// node_modules alatti .cxx mappák takarítása (Ninja dirty loop megelőzése)
try {
  const nm = path.join(projectRoot, 'node_modules');
  if (fs.existsSync(nm)) {
    const modules = fs.readdirSync(nm);
    for (const mod of modules) {
      const cxxPath = path.join(nm, mod, 'android', '.cxx');
      if (fs.existsSync(cxxPath)) {
        try { fs.rmSync(cxxPath, { recursive: true, force: true }); } catch {}
      }
    }
  }
} catch {}

// 4. Architectures optimalizálása (felesleges régi 32-bites armeabi-v7a kihagyása a C++ hibák ellen)
const gradleProps = path.join(projectRoot, 'android', 'gradle.properties');
if (fs.existsSync(gradleProps)) {
  let gContent = fs.readFileSync(gradleProps, 'utf8');
  let gChanged = false;
  if (gContent.includes('reactNativeArchitectures=armeabi-v7a,arm64-v8a,x86,x86_64')) {
    gContent = gContent.replace(
      'reactNativeArchitectures=armeabi-v7a,arm64-v8a,x86,x86_64',
      'reactNativeArchitectures=arm64-v8a,x86_64'
    );
    gChanged = true;
    console.log('  [OK] Cél-architektúrák optimalizálva: arm64-v8a, x86_64');
  }
  if (!gContent.includes('android.overridePathCheck=true')) {
    gContent += '\nandroid.overridePathCheck=true\n';
    gChanged = true;
  }
  if (gChanged) {
    fs.writeFileSync(gradleProps, gContent, 'utf8');
  }
}

console.log('  [OK] Natív konfiguráció ellenőrizve és előkészítve.');
