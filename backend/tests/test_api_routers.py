# FitBase - REST API Router és Üzleti Logika Integrációs Egységtesztek
# Hitelesítés, profil, heti edzéstervek, kitüntetések és beállítások tesztelése

import os
import sys
import unittest
import uuid

# Backend gyökér hozzáadása
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.dialects.sqlite.base import SQLiteTypeCompiler
from sqlalchemy.orm import sessionmaker

# PostgreSQL array és char_length kompatibilitás SQLite-hoz
if not hasattr(SQLiteTypeCompiler, "visit_ARRAY"):
    SQLiteTypeCompiler.visit_ARRAY = lambda self, type_, **kw: "JSON"

@event.listens_for(Engine, "connect")
def _set_sqlite_custom_functions(dbapi_conn, record):
    if hasattr(dbapi_conn, "create_function"):
        dbapi_conn.create_function("char_length", 1, len)

from app.db import Base
import app.models
import app.models_catalog

from app.errors import AppError
from app.routers import achievements, auth, plan, profile, settings
from app.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    GoogleAuthRequest,
    LoginRequest,
    ProfileUpdate,
    RegisterRequest,
    ResetPasswordRequest,
    UserSettingsUpdate,
)
from app.security import auth_rate_limiter, hash_reset_code, reset_code_expiry


class TestApiRoutersDirect(unittest.TestCase):
    
    #API végpontok közvetlen router tesztjei tesztadatbázissal.
    #Pozitív és negatív esetek a szerveroldali biztonságra és üzleti logikára.
    

    def setUp(self):
        # Tiszta SQLite adatbázis és tiszta rate-limiter minden tesztesethez
        auth_rate_limiter.reset()
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)
        self.db = self.SessionLocal()

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    #regisztráció és bejelnetkezés

    def test_01_sikeres_regisztracio_es_profil_letrehozas(self):
        #  Új felhasználó sikeres regisztrációja, token és profil inicializálás
        req = RegisterRequest(
            email="roland.fejleszto@fitbase.hu",
            password="ErosJelszo2026!",
            username="roland_dev"
        )
        res = auth.register(req, self.db)
        self.assertIsNotNone(res.access_token)
        self.assertIsNotNone(res.refresh_token)
        self.assertEqual(res.user.email, "roland.fejleszto@fitbase.hu")

    def test_02_duplikalt_email_regisztracio_409_hiba(self):
        #Már létező email címmel való regisztrációs kísérlet azonnali 409-es hiba
        req = RegisterRequest(
            email="duplikalt.user@fitbase.hu",
            password="ErosJelszo2026!",
            username="user_elso"
        )
        auth.register(req, self.db)

        # Második regisztráció ugyanazzal az emaillel
        masodik_req = RegisterRequest(
            email="duplikalt.user@fitbase.hu",
            password="MasikJelszo2026!",
            username="user_masodik"
        )
        with self.assertRaises(AppError) as ctx:
            auth.register(masodik_req, self.db)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.code, "user_already_exists")

    def test_03_sikeres_bejelentkezes(self):
        #Helyes hitelesítő adatokkal a bejelentkezés sikeres és tokent ad
        auth.register(RegisterRequest(
            email="belep.user@fitbase.hu",
            password="TitkosJelszo2026!",
            username="belep_user"
        ), self.db)

        login_req = LoginRequest(
            email="belep.user@fitbase.hu",
            password="TitkosJelszo2026!"
        )
        res = auth.login(login_req, self.db)
        self.assertIsNotNone(res.access_token)
        self.assertEqual(res.user.email, "belep.user@fitbase.hu")

    def test_04_bejelentkezes_rossz_jelszoval_401_hiba(self):
        #Helytelen jelszó esetén 401 Unauthorized hiba keletkezik
        auth.register(RegisterRequest(
            email="vedett.user@fitbase.hu",
            password="HelyesJelszo2026!",
            username="vedett_user"
        ), self.db)

        login_req = LoginRequest(
            email="vedett.user@fitbase.hu",
            password="RosszJelszo123!"
        )
        with self.assertRaises(AppError) as ctx:
            auth.login(login_req, self.db)
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(ctx.exception.code, "invalid_credentials")

    def test_05_bejelentkezes_nem_letezo_emaillel_401_hiba(self):
        #Nem regisztrált email cím esetén szintén 401-es hiba
        login_req = LoginRequest(
            email="nemletezo@fitbase.hu",
            password="BarmilyenJelszo123!"
        )
        with self.assertRaises(AppError) as ctx:
            auth.login(login_req, self.db)
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(ctx.exception.code, "invalid_credentials")

    def test_06_inaktiv_fiok_bejelentkezes_megtagadva(self):
        #Felfüggesztett vagy inaktív (is_active=False) fiók esetén a belépés tiltott (403)
        res = auth.register(RegisterRequest(
            email="inaktiv.user@fitbase.hu",
            password="Jelszo2026!",
            username="inaktiv_user"
        ), self.db)
        user = self.db.get(app.models.User, res.user.id)
        user.is_active = False
        self.db.commit()

        login_req = LoginRequest(
            email="inaktiv.user@fitbase.hu",
            password="Jelszo2026!"
        )
        with self.assertRaises(AppError) as ctx:
            auth.login(login_req, self.db)
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.code, "user_banned")

    # Profil és súly

    def test_07_profil_lekeres_es_modositas(self):
        #Felhasználói profil lekérése és módosítása (súly, magasság, név)
        from starlette.requests import Request
        mock_req = Request({"type": "http", "headers": []})

        reg = auth.register(RegisterRequest(
            email="profil.teszt@fitbase.hu",
            password="Jelszo2026!",
            username="profil_teszt"
        ), self.db)
        user = self.db.get(app.models.User, reg.user.id)

        # Lekérés
        prof = profile.get_profile(user, self.db, mock_req)
        self.assertEqual(prof.username, "profil_teszt")
        self.assertEqual(prof.streak, 0)

        # Módosítás
        frissites = ProfileUpdate(
            display_name="Roland Új Név",
            weight=84.2,
            height=181.5
        )
        up = profile.update_profile(frissites, user, self.db, mock_req)
        self.assertEqual(up.display_name, "Roland Új Név")
        self.assertEqual(up.weight, 84.2)
        self.assertEqual(up.height, 181.5)

    def test_08_beallitasok_lekerese_es_modositasa(self):
        #nyelvi beállítás és értesítések módosítása
        reg = auth.register(RegisterRequest(
            email="beallitas.teszt@fitbase.hu",
            password="Jelszo2026!",
            username="beallitas_teszt"
        ), self.db)
        user = self.db.get(app.models.User, reg.user.id)

        sett = settings.get_settings(user, self.db)
        self.assertIn(sett.language, ("auto", "hu", "en"))

        modositas = UserSettingsUpdate(language="hu", notifications_enabled=False)
        sett_up = settings.update_settings(modositas, user, self.db)
        self.assertEqual(sett_up.language, "hu")
        self.assertFalse(sett_up.notifications_enabled)

   #edzésterv és badge-k

    def test_09_heti_edzesterv_lekerese(self):
        #Felhasználó heti 7 napos edzéstervének lekérése
        reg = auth.register(RegisterRequest(
            email="terv.user@fitbase.hu",
            password="Jelszo2026!",
            username="terv_user"
        ), self.db)
        user = self.db.get(app.models.User, reg.user.id)

        edzesterv = plan.get_plan(user, self.db)
        self.assertEqual(len(edzesterv), 7)

    def test_10_felhasznaloi_jelvenyek_lekerese(self):
        #  Felhasználói kitüntetések és játékos rang sikeres lekérése
        reg = auth.register(RegisterRequest(
            email="badge.user@fitbase.hu",
            password="Jelszo2026!",
            username="badge_user"
        ), self.db)
        user = self.db.get(app.models.User, reg.user.id)

        eredmeny = achievements.get_achievements(user, self.db)
        self.assertGreater(len(eredmeny.achievements), 0)
        self.assertEqual(eredmeny.rank.level, 1)

    def test_11_jelszo_valtoztatas_hibas_jelenlegi_jelszoval(self):
        #Jelszómódosítás hibás jelenlegi jelszóval 400 Bad Request hibát dob
        reg = auth.register(RegisterRequest(
            email="jelszovalto.user@fitbase.hu",
            password="RegiJelszo2026!",
            username="jelszo_valto"
        ), self.db)
        user = self.db.get(app.models.User, reg.user.id)

        rossz_valtas = ChangePasswordRequest(
            current_password="NemARegiJelszo!",
            new_password="UjBiztonsagosJelszo2026!"
        )
        with self.assertRaises(AppError) as ctx:
            auth.change_password(rossz_valtas, user, self.db)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.code, "invalid_current_password")

    def test_12_reset_password_max_5_probalkozas_utan_kod_ervenytelen(self):
        # Egy visszaállító kóddal legfeljebb 5 próbálkozás engedett, az 5. hibás után a helyes kód is érvénytelen
        reg = auth.register(RegisterRequest(
            email="reset.limit@fitbase.hu",
            password="RegiJelszo2026!",
            username="reset_limit_user"
        ), self.db)

        valodi_kod = "739204"
        reset_entry = app.models.PasswordResetCode(
            user_id=reg.user.id,
            email="reset.limit@fitbase.hu",
            code_hash=hash_reset_code(valodi_kod),
            failed_attempts=0,
            expires_at=reset_code_expiry(),
        )
        self.db.add(reset_entry)
        self.db.commit()

        # 5 hibás próbálkozás
        for i in range(5):
            with self.assertRaises(AppError) as ctx:
                auth.reset_password(ResetPasswordRequest(
                    email="reset.limit@fitbase.hu",
                    code=f"00000{i}",
                    new_password="UjBiztonsagosJelszo2026!"
                ), self.db)
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertEqual(ctx.exception.code, "invalid_reset_code")

        self.db.refresh(reset_entry)
        self.assertEqual(reset_entry.failed_attempts, 5)
        self.assertIsNotNone(reset_entry.used_at)

        # A 6. próbálkozásnak még a VALÓDI kóddal is el kell buknia, mert a kód már érvénytelenített
        with self.assertRaises(AppError) as ctx:
            auth.reset_password(ResetPasswordRequest(
                email="reset.limit@fitbase.hu",
                code=valodi_kod,
                new_password="UjBiztonsagosJelszo2026!"
            ), self.db)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.code, "invalid_reset_code")

    def test_13_login_brute_force_korlat_5_hibas_jelszo_utan_429(self):
        # 5 egymást követő hibás bejelentkezés után a fiók átmenetileg zárolásra kerül (429 Too Many Requests)
        auth.register(RegisterRequest(
            email="bruteforce.teszt@fitbase.hu",
            password="HelyesJelszo2026!",
            username="bruteforce_user"
        ), self.db)

        for _ in range(5):
            with self.assertRaises(AppError) as ctx:
                auth.login(LoginRequest(
                    email="bruteforce.teszt@fitbase.hu",
                    password="RosszJelszo123!"
                ), self.db)
            self.assertEqual(ctx.exception.status_code, 401)

        # A 6. próbálkozásnál már 429-es túl sok próbálkozás hibát kapunk
        with self.assertRaises(AppError) as ctx:
            auth.login(LoginRequest(
                email="bruteforce.teszt@fitbase.hu",
                password="HelyesJelszo2026!"
            ), self.db)
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertEqual(ctx.exception.code, "too_many_login_attempts")

    def test_14_forgot_password_rate_limit_429(self):
        # Ugyanarra az e-mail-címre túl sok jelszó-visszaállító kérés esetén 429-es korlátozás lép életbe
        for _ in range(5):
            auth.forgot_password(ForgotPasswordRequest(email="flood.teszt@fitbase.hu"), self.db)

        with self.assertRaises(AppError) as ctx:
            auth.forgot_password(ForgotPasswordRequest(email="flood.teszt@fitbase.hu"), self.db)
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertEqual(ctx.exception.code, "rate_limit_exceeded")

    def test_15_google_login_igazolatlan_email_elutasitva_401(self):
        # Ha a Google-tokenben az email_verified hamis vagy hiányzik, a szerver nem enged belépni és nem kapcsol össze fiókot
        from unittest.mock import patch

        auth.register(RegisterRequest(
            email="aldozat.fiok@fitbase.hu",
            password="ErosJelszo2026!",
            username="aldozat_user"
        ), self.db)

        with patch("app.routers.auth.get_settings") as mock_settings, \
             patch("app.routers.auth.google_id_token.verify_oauth2_token") as mock_verify:
            mock_settings.return_value.google_client_id = "google-test-client-id"
            mock_verify.return_value = {
                "email": "aldozat.fiok@fitbase.hu",
                "email_verified": False,
                "name": "Támadó"
            }

            with self.assertRaises(AppError) as ctx:
                auth.login_with_google(GoogleAuthRequest(id_token="fake-google-token"), self.db)
            self.assertEqual(ctx.exception.status_code, 401)
            self.assertEqual(ctx.exception.code, "email_not_verified")

    def test_16_google_login_igazolt_email_sikeres_belepes(self):
        # Igazolt (email_verified=True) Google-fiókkal a belépés és automatikus profil-létrehozás sikeres
        from unittest.mock import patch

        with patch("app.routers.auth.get_settings") as mock_settings, \
             patch("app.routers.auth.google_id_token.verify_oauth2_token") as mock_verify:
            mock_settings.return_value.google_client_id = "google-test-client-id"
            mock_verify.return_value = {
                "email": "igazolt.google@fitbase.hu",
                "email_verified": True,
                "name": "Google Felhasználó"
            }

            res = auth.login_with_google(GoogleAuthRequest(id_token="valid-google-token"), self.db)
            self.assertIsNotNone(res.access_token)
            self.assertEqual(res.user.email, "igazolt.google@fitbase.hu")


if __name__ == "__main__":
    unittest.main()
