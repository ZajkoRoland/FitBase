# FitBase - Mély Profilkezelés, Edzés Befejezés és AI Edző Tervezés Tesztek
# Edzésrögzítés, statisztika reset, edzésterv módosítások és email küldés

import os
import sys
import unittest
import uuid
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

# Backend gyökér hozzáadása
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.dialects.sqlite.base import SQLiteTypeCompiler
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request

if not hasattr(SQLiteTypeCompiler, "visit_ARRAY"):
    SQLiteTypeCompiler.visit_ARRAY = lambda self, type_, **kw: "JSON"

@event.listens_for(Engine, "connect")
def _set_sqlite_custom_functions(dbapi_conn, record):
    if hasattr(dbapi_conn, "create_function"):
        dbapi_conn.create_function("char_length", 1, len)

from app.db import Base
import app.models
from app.models import WeeklyPlanDay
import app.models_catalog

from app.errors import AppError
from app.routers import coach, plan, profile
from app.schemas import (
    CoachChatRequest,
    CoachChatResponse,
    PlanDay,
    PlanModification,
    PlanUpdate,
    WorkoutCompleteRequest,
)
from app.services.account_state_service import AccountStateService
from app.services.ai.base import BaseAIEngine
from app.services.email_service import EmailService
from app.security import auth_rate_limiter


class TestProfileAndCoachDeep(unittest.TestCase):
    
    #Részletes profilkezelési, edzésbefejezési és edzői logika tesztek.
    #Pozitív és negatív esetek a haladásmentésre és a heti terv szerkesztésére.
    

    def setUp(self):
        auth_rate_limiter.reset()
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)
        self.db = self.SessionLocal()

        self.user = app.models.User(email="mely.teszt@fitbase.hu")
        self.db.add(self.user)
        self.db.commit()

        AccountStateService.ensure_account_entities(self.db, self.user)
        AccountStateService.ensure_weekly_plan_days(self.db, self.user.id)
        self.mock_request = Request({"type": "http", "headers": []})

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

   #Edzés befejezés és aktivitas törtenet

    def test_01_complete_workout_sikeres_mentes(self):
        #Befejezett edzés elmentése, kalóriák és időtartam növelése
        req = WorkoutCompleteRequest(
            session_date="2026-11-21",
            workout_title="Felsőtest A",
            duration_minutes=45,
            calories_burned=320,
            exercise_details=[
                {"slug": "bench-press", "title": "Fekvenyomás", "sets": [{"reps": 10, "weight_kg": 80.0}]}
            ]
        )
        res = profile.complete_workout(req, self.user, self.db, self.mock_request)
        self.assertIsNotNone(res.profile)
        self.assertEqual(res.profile.total_workouts, 1)
        self.assertGreaterEqual(res.profile.streak, 1)

    def test_01b_complete_workout_idempotens_nem_duplaz_ugyanazon_a_napon(self):
        # Ha hálózati hiba miatt ugyanarra a napra kétszer megy el a kérés, a statisztika nem duplázódhat
        req = WorkoutCompleteRequest(
            session_date="2026-11-21",
            workout_title="Felsőtest A",
            duration_minutes=50,
            calories_burned=300,
        )
        elso = profile.complete_workout(req, self.user, self.db, self.mock_request)
        masodik = profile.complete_workout(req, self.user, self.db, self.mock_request)

        self.assertEqual(elso.profile.total_workouts, 1)
        self.assertEqual(masodik.profile.total_workouts, 1)
        self.assertEqual(masodik.profile.total_minutes, 50)
        self.assertEqual(masodik.profile.total_calories_burned, 300)

        sessions = profile.get_workout_sessions(self.user, self.db)
        self.assertEqual(len(sessions), 1)

    def test_01c_complete_workout_nulla_kaloria_es_ido_nem_kap_kitalalt_erteket(self):
        # 0 vagy hiányzó kalória/időtartam esetén None kerül az adatbázisba, nem fix 250 kcal / 45 perc
        req = WorkoutCompleteRequest(
            session_date="2026-11-22",
            workout_title="Gyors nyújtás",
            duration_minutes=0,
            calories_burned=0,
        )
        res = profile.complete_workout(req, self.user, self.db, self.mock_request)
        self.assertEqual(res.profile.total_workouts, 1)
        self.assertEqual(res.profile.total_minutes, 0)
        self.assertEqual(res.profile.total_calories_burned, 0)

        sessions = profile.get_workout_sessions(self.user, self.db)
        self.assertEqual(len(sessions), 1)
        self.assertIsNone(sessions[0].duration_minutes)
        self.assertIsNone(sessions[0].calories_burned)

    def test_02_get_activity_history(self):
        # 5 hetes aktivitási előzmények lekérése
        history = profile.get_activity_history(self.user, self.db, self.mock_request)
        self.assertIsInstance(history, list)
        self.assertGreater(len(history), 0)

    def test_03_reset_profile_stats(self):
        #Felhasználói statisztikák nullázása
        prof = profile.reset_profile_stats(self.user, self.db, self.mock_request)
        self.assertEqual(prof.total_workouts, 0)
        self.assertEqual(prof.streak, 0)

    def test_03b_osszesito_statisztika_workout_sessions_tablabol_szamolodik(self):
        # Ha a user_stats elcsúszna, a lekérdezés akkor is a workout_sessions tábla valós összegét adja vissza,
        # a total_hours pedig a total_minutes-ből számolódik
        self.db.add_all([
            app.models.WorkoutSession(
                user_id=self.user.id,
                session_date="2026-11-18",
                workout_title="Edzés 1",
                duration_minutes=60,
                calories_burned=400,
            ),
            app.models.WorkoutSession(
                user_id=self.user.id,
                session_date="2026-11-20",
                workout_title="Edzés 2",
                duration_minutes=65,
                calories_burned=450,
            ),
        ])
        _, stats, _ = AccountStateService.ensure_account_entities(self.db, self.user)
        # Szándékosan hibás/elcsúszott értékek a user_stats-ban
        stats.total_workouts = 99
        stats.total_minutes = 9999
        stats.total_calories_burned = 99999
        self.db.commit()

        prof = profile.get_profile(self.user, self.db, self.mock_request)
        self.assertEqual(prof.total_workouts, 2)
        self.assertEqual(prof.total_minutes, 125)
        self.assertEqual(prof.total_hours, 2)
        self.assertEqual(prof.total_calories_burned, 850)

    #heti edzésterv módosítás

    def test_04_upsert_plan_modositas(self):
        #Teljes heti terv felülírása és szinkronizálása
        uj_napok = [
            PlanDay(
                day_of_week=i,
                day_name=f"Nap {i}",
                type="workout" if i < 3 else "rest",
                workout_title=f"Edzés {i}" if i < 3 else None,
                workout_meta="3 exercises" if i < 3 else None,
                exercises=[]
            )
            for i in range(7)
        ]
        body = PlanUpdate(days=uj_napok)
        mentett = plan.upsert_plan(body, self.user, self.db)
        self.assertEqual(len(mentett), 7)

    #AI Coach részletes valtoztatas

    @patch("app.routers.coach.get_ai_engine")
    def test_05_coach_chat_update_exercise(self, mock_get_engine):
        #Gyakorlat ismétlésszámának és sorozatainak frissítése
        day0 = self.db.query(WeeklyPlanDay).filter(WeeklyPlanDay.user_id == self.user.id, WeeklyPlanDay.day_of_week == 0).first()
        day0.type = "workout"
        day0.exercises = [{"id": "ex-1", "slug": "bench-press", "title": "Fekvenyomás", "details": "3x10"}]
        self.db.commit()

        mock_engine = MagicMock(spec=BaseAIEngine)
        mock_engine.generate_coach_reply.return_value = CoachChatResponse(
            reply_text="Átírtam a sorozatokat 4x12-re!",
            quick_replies=["Köszönöm!"],
            plan_modification=PlanModification(
                action="update_exercise_parameters",
                day_of_week=0,
                target_slug="bench-press",
                sets=4,
                reps="12",
                rest_seconds=90
            )
        )
        mock_get_engine.return_value = mock_engine

        req = CoachChatRequest(message="Legyen 4x12 a fekvenyomás!")
        res = coach.coach_chat(req, self.user, self.db, self.mock_request)
        self.assertEqual(res.plan_modification.action, "update_exercise_parameters")

    def _ket_gyakorlatos_hetfo(self):
        day0 = self.db.query(WeeklyPlanDay).filter(
            WeeklyPlanDay.user_id == self.user.id, WeeklyPlanDay.day_of_week == 0
        ).first()
        day0.type = "workout"
        day0.exercises = [
            {"id": "ex-1", "slug": "bench-press", "title": "Fekvenyomás", "details": "3 x 10 · 60s rest"},
            {"id": "ex-2", "slug": "squat", "title": "Guggolás", "details": "3 x 10 · 60s rest"},
        ]
        self.db.commit()

    def _hetfo_reszletek(self):
        self.db.expire_all()
        day0 = self.db.query(WeeklyPlanDay).filter(
            WeeklyPlanDay.user_id == self.user.id, WeeklyPlanDay.day_of_week == 0
        ).first()
        return [ex["details"] for ex in day0.exercises]

    @patch("app.routers.coach.get_ai_engine")
    def test_05b_parametermodositas_cel_nelkul_elutasitva(self, mock_get_engine):
        # Ha a modell kihagyja a target_slug-ot és nincs apply_to_all, a nap gyakorlatai NEM változhatnak
        self._ket_gyakorlatos_hetfo()
        mock_engine = MagicMock(spec=BaseAIEngine)
        mock_engine.generate_coach_reply.return_value = CoachChatResponse(
            reply_text="Átírtam 5 sorozatra!",
            quick_replies=[],
            plan_modification=PlanModification(
                action="update_exercise_parameters", day_of_week=0, sets=5
            ),
        )
        mock_get_engine.return_value = mock_engine

        res = coach.coach_chat(
            CoachChatRequest(message="A fekvenyomás legyen 5 sorozat!"), self.user, self.db, self.mock_request
        )
        self.assertIsNone(res.plan_modification)
        self.assertIn("nem sikerült", res.reply_text.lower())
        self.assertEqual(self._hetfo_reszletek(), ["3 x 10 · 60s rest", "3 x 10 · 60s rest"])

    @patch("app.routers.coach.get_ai_engine")
    def test_05c_parametermodositas_csak_a_megnevezett_gyakorlatra_hat(self, mock_get_engine):
        # Megnevezett gyakorlatnál csak az az egy gyakorlat módosul, a többi érintetlen marad
        self._ket_gyakorlatos_hetfo()
        mock_engine = MagicMock(spec=BaseAIEngine)
        mock_engine.generate_coach_reply.return_value = CoachChatResponse(
            reply_text="A fekvenyomás mostantól 5 sorozat.",
            quick_replies=[],
            plan_modification=PlanModification(
                action="update_exercise_parameters", day_of_week=0, target_slug="bench-press", sets=5
            ),
        )
        mock_get_engine.return_value = mock_engine

        coach.coach_chat(
            CoachChatRequest(message="A fekvenyomás legyen 5 sorozat!"), self.user, self.db, self.mock_request
        )
        reszletek = self._hetfo_reszletek()
        self.assertTrue(reszletek[0].startswith("5 x 10"))
        self.assertEqual(reszletek[1], "3 x 10 · 60s rest")

    @patch("app.routers.coach.get_ai_engine")
    def test_05d_parametermodositas_apply_to_all_az_egesz_napra_hat(self, mock_get_engine):
        # Kifejezett apply_to_all jelzéssel a nap összes gyakorlata módosul
        self._ket_gyakorlatos_hetfo()
        mock_engine = MagicMock(spec=BaseAIEngine)
        mock_engine.generate_coach_reply.return_value = CoachChatResponse(
            reply_text="Minden hétfői gyakorlat 4 sorozat lett.",
            quick_replies=[],
            plan_modification=PlanModification(
                action="update_exercise_parameters", day_of_week=0, apply_to_all=True, sets=4
            ),
        )
        mock_get_engine.return_value = mock_engine

        coach.coach_chat(
            CoachChatRequest(message="Minden hétfői gyakorlat legyen 4 sorozat!"), self.user, self.db, self.mock_request
        )
        reszletek = self._hetfo_reszletek()
        self.assertTrue(all(r.startswith("4 x 10") for r in reszletek))

    @patch("app.routers.coach.get_ai_engine")
    def test_06_coach_chat_add_exercise(self, mock_get_engine):
        # gyakorlat hozzáadása egy meglévő edzésnaphoz
        mock_engine = MagicMock(spec=BaseAIEngine)
        mock_engine.generate_coach_reply.return_value = CoachChatResponse(
            reply_text="Hozzáadtam a tolódzkodást!",
            quick_replies=["Remek!"],
            plan_modification=PlanModification(
                action="add_exercise",
                day_of_week=0,
                exercise={"slug": "dips", "title": "Tolódzkodás", "details": "3x10"}
            )
        )
        mock_get_engine.return_value = mock_engine

        req = CoachChatRequest(message="Adj hozzá tolódzkodást a hétfőhöz!")
        res = coach.coach_chat(req, self.user, self.db, self.mock_request)
        self.assertEqual(res.plan_modification.action, "add_exercise")

    @patch("app.routers.coach.get_ai_engine")
    def test_07_coach_chat_rename_day(self, mock_get_engine):
        #Edzésnap címének átnevezése
        mock_engine = MagicMock(spec=BaseAIEngine)
        mock_engine.generate_coach_reply.return_value = CoachChatResponse(
            reply_text="Átneveztem a mai edzést 'Erőfejlesztés'-re!",
            quick_replies=["Oké!"],
            plan_modification=PlanModification(
                action="update_workout",
                day_of_week=0,
                workout_title="Erőfejlesztés"
            )
        )
        mock_get_engine.return_value = mock_engine

        req = CoachChatRequest(message="Nevezd át a hétfői napot Erőfejlesztésre!")
        res = coach.coach_chat(req, self.user, self.db, self.mock_request)
        self.assertEqual(res.plan_modification.action, "update_workout")

    def test_08_coach_clean_reply_text_markdown_eltavolitas(self):
        # Markdown jelölők (**vastag**, # címsorok) és szivárgott json kiszűrése
        nyers = "### Mai Edzésterv\n**Fekvenyomás** 4x8\n* Első sorozat\n{\"slug\": \"bench-press\"}"
        tiszta = coach._clean_reply_text(nyers)
        self.assertNotIn("###", tiszta)
        self.assertNotIn("**", tiszta)
        self.assertNotIn('{"slug"', tiszta)

    @patch("smtplib.SMTP")
    def test_09_email_service_send_smtp_sikeres(self, mock_smtp_cls):
        # Jelszóvisszaállító e-mail sikeres kiküldése SMTP-n
        mock_server = MagicMock()
        mock_smtp_cls.return_value.__enter__.return_value = mock_server

        with patch("app.services.email_service.get_settings") as mock_set:
            mock_set.return_value.smtp_host = "smtp.fitbase.hu"
            mock_set.return_value.smtp_port = 587
            mock_set.return_value.smtp_user = "noreply@fitbase.hu"
            mock_set.return_value.smtp_password = "jelszo"
            mock_set.return_value.brevo_api_key = ""
            mock_set.return_value.resend_api_key = ""
            mock_set.return_value.email_from = "noreply@fitbase.hu"
            mock_set.return_value.email_from_name = "FitBase"
            mock_set.return_value.smtp_from = "noreply@fitbase.hu"
            mock_set.return_value.smtp_tls = False

            EmailService.send_password_reset_code("user@fitbase.hu", "582910")
            mock_server.send_message.assert_called_once()


if __name__ == "__main__":
    unittest.main()
