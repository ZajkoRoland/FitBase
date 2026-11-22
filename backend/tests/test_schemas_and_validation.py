# FitBase - Pydantic adatsémák és bemeneti validáció tesztelése
# Pozitív és negatív esetek az API modellekre és hibakezelésre

import os
import sys
import unittest
import uuid
from datetime import datetime

# Backend gyökér hozzáadása
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from pydantic import ValidationError
from app.errors import AppError
from app.schemas import (
    ChangePasswordRequest,ForgotPasswordRequest,LoginRequest,
    ProfileOut, ProfileUpdate,RegisterRequest,ResetPasswordRequest,UserSettingsUpdate,
)


class TestSchemasAndValidation(unittest.TestCase):
    
    #  Bemeneti adatok validációjának ellenőrzése:
    #Pozitív tesztek (szabályos adatok átengedése) 
    #Negatív tesztek (hibás emailek, túl rövid jelszavak, tiltott mezők elutasítása).

    # regiszt és belépési tesztek

    def test_01_szabalyszeru_regisztracios_adatok(self):
        #Helyes regisztrációs adatok elfogadása
        req = RegisterRequest(
            email="roland.teszt@fitbase.hu",
            password="BiztonsagosJelszo2026!",
            username="roland99"
        )
        self.assertEqual(req.email, "roland.teszt@fitbase.hu")
        self.assertEqual(req.username, "roland99")

    def test_02_ervenytelen_email_elutasitasa(self):
        #Hibás formátumú email címek elutasítása ValidationError-ral
        hibas_emailek = [
            "nem-email-cim",
            "felhasznalo@",
            "@fitbase.hu",
            "roland@.hu",
            "szóköz az emailben@teszt.hu",
            "",
        ]
        for rossz_email in hibas_emailek:
            with self.subTest(email=rossz_email):
                with self.assertRaises(ValidationError):
                    RegisterRequest(
                        email=rossz_email,
                        password="BiztonsagosJelszo1!",
                        username="validuser"
                    )

    def test_03_tul_rovid_jelszo_elutasitasa(self):
        #8 karakternél rövidebb jelszó elutasítása regisztrációkor
        rovid_jelszavak = ["123", "abc", "pass12", "1234567"]
        for rovid in rovid_jelszavak:
            with self.subTest(jelszo=rovid):
                with self.assertRaises(ValidationError):
                    RegisterRequest(
                        email="teszt@fitbase.hu",
                        password=rovid,
                        username="validuser"
                    )

    def test_04_tul_rovid_vagy_ures_felhasznalonev(self):
        #2 karakternél rövidebb vagy csak szóközöket tartalmazó felhasználónév elutasítása
        rossz_nevek = ["a", " ", "   ", ""]
        for rossz in rossz_nevek:
            with self.subTest(nev=rossz):
                with self.assertRaises(ValidationError):
                    RegisterRequest(
                        email="teszt@fitbase.hu",
                        password="BiztonsagosJelszo1!",
                        username=rossz
                    )

    def test_05_jelszo_visszaallitas_kod_formatum(self):
        #A visszaállító kódnak pontosan 6 számjegynek kell lennie
        helyes_req = ResetPasswordRequest(
            email="teszt@fitbase.hu",
            code="123456",
            new_password="UjBiztonsagosJelszo1!"
        )
        self.assertEqual(helyes_req.code, "123456")

        #  Negatív esetek: betűk, rövidebb, hosszabb
        hibas_kodok = ["12345", "1234567", "abcdef", "12345a", " 12345"]
        for rossz_kod in hibas_kodok:
            with self.subTest(kod=rossz_kod):
                with self.assertRaises(ValidationError):
                    ResetPasswordRequest(
                        email="teszt@fitbase.hu",
                        code=rossz_kod,
                        new_password="UjBiztonsagosJelszo1!"
                    )

   #Profil és beállitási semák

    def test_06_profil_modositas_tiltott_extra_mezok(self):
        # nem definiált mezők elutasítása a ProfileUpdate sémánál (extra='forbid')
        with self.assertRaises(ValidationError):
            ProfileUpdate(
                display_name="Roland Új Név",
                nem_letezo_mezo="tamado_adat"
            )

    def test_07_beallitasok_modositas_ervenyes_adatok(self):
        # Felhasználói beállítások (nyelv, mértékegység, értesítések) helyes módosítása
        settings = UserSettingsUpdate(
            language="hu",
            units="metric",
            notifications_enabled=True,
            sound_enabled=False
        )
        self.assertEqual(settings.language, "hu")
        self.assertEqual(settings.units, "metric")
        self.assertTrue(settings.notifications_enabled)

    #hibamodel és apperror

    def test_08_app_error_osztaly_viselkedese(self):
        #Egyedi alkalmazáshiba létrehozása és attribútumai
        err = AppError(
            status_code=404,
            code="exercise_not_found",
            message="A megadott gyakorlat nem létezik a katalógusban."
        )
        self.assertEqual(err.status_code, 404)
        self.assertEqual(err.code, "exercise_not_found")
        self.assertEqual(err.message, "A megadott gyakorlat nem létezik a katalógusban.")


if __name__ == "__main__":
    unittest.main()
