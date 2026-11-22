# FitBase - Felhasználói fiókállapot és AI Rendszerprompt Szolgáltatás Tesztek
# BMI kalkuláció, profil entitások inicializálása, heti edzésterv szinkron és AI kontextus

import os
import sys
import unittest
import uuid
from datetime import UTC, datetime

# Backend gyökér hozzáadása
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.dialects.sqlite.base import SQLiteTypeCompiler
from sqlalchemy.orm import sessionmaker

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
from app.routers import auth
from app.schemas import ForgotPasswordRequest, ResetPasswordRequest
from app.services.account_state_service import AccountStateService
from app.services.ai.base import BaseAIEngine, CoachChatMessage, CoachChatResponse
from app.services.ai.exercise_catalog import resolve_and_enrich_exercise
from app.services.media import MediaUrls


class MockAIEngine(BaseAIEngine):
    #Egyszerű mock AI motor a BaseAIEngine rendszerpromptjának teszteléséhez
    def generate_coach_reply(self, user_context, message, history, language=None):
        return CoachChatResponse(reply_text="Mock válasz", quick_replies=[])


class TestAccountAndAIServices(unittest.TestCase):
   
    #Fiókállapot és AI motor integrációs tesztjei.
    #Pozitív és negatív esetek a statisztikákra, a heti napokra és a prompt generálásra.
    

    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)
        self.db = self.SessionLocal()

        # Teszt felhasználó
        self.user = app.models.User(email="szolgaltatas.teszt@fitbase.hu")
        self.db.add(self.user)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    #BMI és test kalkuláció

    def test_01_bmi_kalkulacio_normal_testsuly(self):
        #80 kg és 180 cm esetén a BMI ~24.7 (Normal weight)
        info = AccountStateService.compute_bmi_info(80.0, 180.0)
        self.assertEqual(info["bmi"], 24.7)
        self.assertEqual(info["category"], "Normal weight")

    def test_02_bmi_kalkulacio_tulsuly_kategoria(self):
        #95 kg és 175 cm esetén elhízott (Obese) kategória
        info = AccountStateService.compute_bmi_info(95.0, 175.0)
        self.assertGreater(info["bmi"], 25.0)
        self.assertEqual(info["category"], "Obese")

    def test_03_bmi_kalkulacio_nulla_es_negativ_ertekek(self):
        #0 magasság miatti ZeroDivisionError kivédése, None és negatív kezelése
        self.assertEqual(AccountStateService.compute_bmi_info(80.0, 0)["bmi"], None)
        self.assertEqual(AccountStateService.compute_bmi_info(None, 180.0)["bmi"], None)
        self.assertEqual(AccountStateService.compute_bmi_info(-80.0, 180.0)["bmi"], None)
        self.assertEqual(AccountStateService.compute_bmi_info(80.0, -180.0)["bmi"], None)

    #Fiók és heti edzéterv napok

    def test_04_ensure_account_entities_inicializalas(self):
        # Profil, UserStats és UserSettings automatikus létrehozása ha hiányoznak
        profile, stats, settings = AccountStateService.ensure_account_entities(self.db, self.user)
        self.assertIsNotNone(profile)
        self.assertIsNotNone(stats)
        self.assertIsNotNone(settings)
        self.assertEqual(profile.username, "szolgaltatas.teszt")

    def test_05_ensure_weekly_plan_days_pontosan_het_nap(self):
        # A heti edzéstervnek pontosan 7 napot kell tartalmaznia
        days = AccountStateService.ensure_weekly_plan_days(self.db, self.user.id)
        self.assertEqual(len(days), 7)
        self.assertEqual(days[0].day_of_week, 0)
        self.assertEqual(days[6].day_of_week, 6)

    def test_06_sync_weekly_target_from_plan(self):
        #A heti edzéscél szinkronizálása a tervben szereplő aktív napok száma alapján
        AccountStateService.ensure_weekly_plan_days(self.db, self.user.id)
        target = AccountStateService.sync_weekly_target_from_plan(self.db, self.user.id)
        self.assertGreater(target, 0)

   #AI edző rendszer prompt

    def test_07_build_system_prompt_felhasznaloi_adatokkal(self):
        #Személyre szabott AI rendszerprompt felépítése kontextus alapján
        ai_engine = MockAIEngine()
        user_context = {
            "name": "Roland",
            "fitness_goal": "Izomtömeg növelés",
            "fitness_level": "Haladó",
            "streak": 5,
            "best_streak": 12,
            "weight": 82.0,
            "height": 180.0,
            "bmi": 25.3,
            "weekly_schedule": [
                {"day_index": 0, "day_name": "Hétfő", "type": "workout", "workout_title": "Mell-Tricepsz"}
            ]
        }
        prompt = ai_engine.build_system_prompt(user_context, language="hu")
        self.assertIn("Roland", prompt)
        self.assertIn("Izomtömeg növelés", prompt)
        self.assertIn("Hétfő", prompt)
        self.assertIn("FitBase", prompt)

    def test_08_build_system_prompt_ures_kontextus_fallback(self):
        #Teljesen üres kontextus esetén sem omlik össze, alapértelmezett értékeket használ
        ai_engine = MockAIEngine()
        prompt = ai_engine.build_system_prompt({}, language="en")
        self.assertIn("Athlete", prompt)
        self.assertIn("FitBase", prompt)

    #gyakorlat feloldása és jelszovissza

    def test_09_resolve_and_enrich_exercise_fallback(self):
        #Ismeretlen slug esetén automatikus javítás vagy fallback létrehozása
        media = MediaUrls(base_url="http://localhost:8000")
        nyers_ex = {
            "slug": "bench-press",
            "title": "Fekvenyomás",
            "details": "4 x 8 · 90s rest"
        }
        eredmeny = resolve_and_enrich_exercise(self.db, media, nyers_ex, fallback_index=1, strict=False)
        self.assertEqual(eredmeny["slug"], "bench-press")
        self.assertIn("details", eredmeny)

    def test_10_auth_forgot_password_nem_letezo_email(self):
        # Elfelejtett jelszó nem létező email esetén nem fedheti fel a felhasználó hiányát (adatvédelem)
        req = ForgotPasswordRequest(email="nemletezo.user@fitbase.hu")
        res = auth.forgot_password(req, self.db)
        self.assertIn("message", res.__dict__)

    def test_11_auth_reset_password_hibas_kod_elutasitasa(self):
        # Érvénytelen visszaállító kód esetén 400 Bad Request hiba jár
        req = ResetPasswordRequest(
            email=self.user.email,
            code="999999",  # nem létező kód
            new_password="UjBiztonsagosJelszo2026!"
        )
        with self.assertRaises(AppError) as ctx:
            auth.reset_password(req, self.db)
        self.assertEqual(ctx.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
