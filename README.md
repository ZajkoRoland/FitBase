# FitBase - Intelligens Edzéstervező Mobilalkalmazás

> **Szakdolgozat**  
> Készítette: **Zajkó Roland**  
> Technológia: **React Native (Expo)** + **Python FastAPI (Render.com)** + **PostgreSQL (Supabase)** + **Google Gemini 2.0 Flash & Groq LPU (Qwen 3.8 / GPT-OSS)**

### 1. Opció:Mobilalkalmazás azonnali kipróbálása (Kész Natív APK – Ajánlott)

Az alkalmazás natív modulokat használ (pl. natív Google-bejelentkezés: `@react-native-google-signin/google-signin`), amelyek az általános *Expo Go* keretalkalmazásban nem érhetők el. A teljes funkcionalitás (beleértve a Google-fiókos belépést is) az önálló natív APK-val vagy natív Development Builddel működik:

1. **Kész APK letöltése:** Töltse le a kész **`FitBase.apk`** telepítőcsomagot a GitHub repository **Releases** oldaláról (vagy a beadott szakdolgozati mellékletből). *(Megjegyzés: a `builds/` mappa a `.gitignore` szabályai szerint nem része a forráskód-tárolónak.)*
2. **Vagy helyi APK fordítása egyetlen paranccsal:**
   - **Windowson:** Futtassa a **`build-apk.bat`** fájlt (vagy `npm run build:apk`).
   - **macOS / Linuxon:** Futtassa az `npm run build:apk:unix` parancsot.
3. A `FitBase.apk` fájlt húzza rá egy Android emulátorra, vagy telepítse fel egy Androidos okostelefonra — az alkalmazás azonnal a felhős adatbázishoz és API-hoz kapcsolódik.

---
A projekt úgy lett kialakítva, hogy azonnal működőképes, mivel a backend és az adatbázis élesben, felhőben fut:
- **Felhős Backend:** [Render.com](https://render.com) (`https://fitbase-backend.onrender.com`)
- **Felhős Adatbázis:** [Supabase](https://supabase.com) (menedzselt felhős PostgreSQL)

A publikus backend API Swagger dokumentációja közvetlenül megtekinthető:  
👉 **[https://fitbase-backend.onrender.com/docs](https://fitbase-backend.onrender.com/docs)**

### 2. Opció: Natív fejlesztői build és szerver indítása (Expo Development Client)

> **Fontos:** Az alkalmazást ne *Expo Go*-ban, hanem mindig **natív Development Buildként (`--dev-client` / `run:android`)** indítsa, hogy a natív Google Sign-In és a biztonságos tároló teljes értékűen működjön!

- **Windows alatt:** Kattintson duplán a projekt gyökerében található **`start.bat`** fájlra (és első alkalommal válassza a `[2]`-es *Közvetlen futtatás Android Emulátoron* vagy `[3]`-as *APK készítés* opciót, majd a `[1]`-es Metro Bundlert).
- **Parancssorból (Windows / macOS / Linux):**
  ```bash
  npm install
  npm run android
  ```
  *(Ha a natív fejlesztői app már telepítve van az emulátorra/eszközre, a Metro szerver az `npm run start:clean` paranccsal is indítható.)*

---

## Architektúra és Technológiák

- **Kliens (Frontend):**
  - **Keretrendszer:** React Native 0.86, Expo 57 (Expo Router fájl-alapú navigáció)
  - **Nyelv:** TypeScript, szigorú típusbiztonság és objektumorientált (OOP) szerviz- és repository réteg
  - **Hitelesítés & Biztonság:** Natív Google Sign-In és hardveresen védett tokenkezelés (`expo-secure-store`)
  - **Dizájn:** Teljesen egyedi sötét/neon atlétikai felület, rendszer-navigációhoz adaptív mérőszámok (`NavigationBarMetrics`)
- **Szerver (Backend):**
  - **Hosztolás:** [Render.com](https://render.com) felhőszolgáltatás
  - **Keretrendszer:** Python 3.10+, FastAPI RESTful architektúra
  - **Adatbázis:** [Supabase](https://supabase.com) menedzselt felhős PostgreSQL (SQLAlchemy 2.0 ORM, Alembic migrációk, pooler-barát kapcsolatkezelés)
  - **AI Integráció és Edző Rendszer:** Hibrid többmodelles architektúra **Google Gemini 2.0 Flash** (elsődleges) és **Groq LPU (`qwen/qwen3.8-27b`, `openai/gpt-oss-20b`, `openai/gpt-oss-120b`)** motorral, automatikus hibatűréssel (Failover), konzultatív tervezéssel és `PlanModificationService` alapú granuláris adatbázis-módosításokkal.
  - **Biztonság:** JWT Bearer token autentikáció (Argon2 / BCrypt jelszótitkosítás, egyszer használatos forgatott refresh tokenek, végponti Rate Limiting, szigorú felhasználói adatelkülönítés)

---

## Adatforrások és Licencmegjegyzés

- **Saját forráskód licence:** A FitBase mobilalkalmazás és backend saját fejlesztésű forráskódja az **MIT-licenc** ([LICENSE](file:///c:/Users/Zajko/Desktop/FitBase%20v1.0.0/FitBase/LICENSE)) alatt áll.
- **Harmadik féltől származó gyakorlatadatok és képek (`backend/images/`):** A gyakorlatkatalógus adatai és illusztrációi a **[RepDB](https://repdb.co)** (650 gyakorlat, ingyenes oktatási/fejlesztői adatkészlet) forrásából származnak. Ezekre a médiafájlokra és gyakorlatleírásokra **nem az MIT-licenc**, hanem a RepDB saját felhasználási és licencfeltételei vonatkoznak. *(Külső tárhely használata esetén a képek a `MEDIA_BASE_URL` környezeti változóval külön szerverről/CDN-ről is kiszolgálhatók.)*
