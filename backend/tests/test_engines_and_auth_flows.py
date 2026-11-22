# FitBase - AI Motorok (Gemini, Groq, Hibrid) és Hitelesítési Folyamatok Tesztjei
# Token megújítás, kijelentkezés, felhasználónév ellenőrzés és hibatűrő AI motorok

import os
import sys
import unittest
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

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

from app.deps import get_current_user
from app.errors import AppError
from app.main import health
from app.routers import auth
from app.schemas import ( CoachChatMessage,CoachChatResponse,RefreshRequest,RegisterRequest,
)
from app.security import create_access_token
from app.services.ai.gemini_engine import GeminiAIEngine
from app.services.ai.groq_engine import GroqAIEngine
from app.services.ai.hybrid_engine import HybridAIEngine
from fastapi.security import HTTPAuthorizationCredentials


class TestEnginesAndAuthFlows(unittest.TestCase):
    
    #AI motorok és kibővített Auth router folyamatok tesztjei, tokenfrissítésre és a fallback logikákra.
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)
        self.db = self.SessionLocal()

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    #Hitelesítési folyamatok

    def test_01_refresh_token_sikeres_megujitas(self):
        #Érvényes refresh token beküldésekor új hozzáférési tokent kapunk
        reg = auth.register(RegisterRequest(
            email="refresh.flow@fitbase.hu",
            password="ErosJelszo2026!",
            username="refresh_flow"
        ), self.db)
        refresh_token = reg.refresh_token

        # Megújítás kérése
        req = RefreshRequest(refresh_token=refresh_token)
        uj_tokenek = auth.refresh(req, self.db)
        self.assertIsNotNone(uj_tokenek.access_token)
        self.assertIsNotNone(uj_tokenek.refresh_token)
        self.assertEqual(uj_tokenek.user.email, "refresh.flow@fitbase.hu")

    def test_02_refresh_token_hamis_vagy_nem_letezo_401(self):
        # Érvénytelen vagy hamisított refresh token elutasítása (401)
        req = RefreshRequest(refresh_token="nem-letezo-hamis-token-123")
        with self.assertRaises(AppError) as ctx:
            auth.refresh(req, self.db)
        self.assertEqual(ctx.exception.status_code, 401)

    def test_03_kijelentkezes_logout_folyamat(self):
        # Kijelentkezéskor a refresh token visszavonásra kerül
        reg = auth.register(RegisterRequest(
            email="logout.user@fitbase.hu",
            password="Jelszo2026!",
            username="logout_user"
        ), self.db)
        req = RefreshRequest(refresh_token=reg.refresh_token)

        auth.logout(req, self.db)

        # Kijelentkezés után a visszavont tokennel már nem lehet frissíteni (401)
        with self.assertRaises(AppError):
            auth.refresh(req, self.db)

    def test_04_felhasznalonev_elerhetoseg_ellenorzese(self):
        # Szabad és már foglalt felhasználónevek detektálása
        auth.register(RegisterRequest(
            email="foglalt.nev@fitbase.hu",
            password="Jelszo2026!",
            username="foglalt_nev"
        ), self.db)

        # Foglalt név
        res_foglalt = auth.username_available(self.db, "foglalt_nev")
        self.assertFalse(res_foglalt.available)

        #Szabad név
        res_szabad = auth.username_available(self.db, "teljesen_egyedi_nev_2026")
        self.assertTrue(res_szabad.available)

    #Dependecia és egészség állapot

    def test_05_health_fuggveny_statusz(self):
        res = health()
        self.assertEqual(res, {"status": "ok"})

    def test_06_get_current_user_ervenyes_token(self):
        #get_current_user sikeresen visszaadja a létező felhasználót
        reg = auth.register(RegisterRequest(
            email="deps.user@fitbase.hu",
            password="Jelszo2026!",
            username="deps_user"
        ), self.db)
        token, _ = create_access_token(reg.user.id)
        creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

        user = get_current_user(self.db, creds)
        self.assertEqual(user.email, "deps.user@fitbase.hu")

    def test_07_get_current_user_token_nelkul_401(self):
        #Hiányzó hitelesítés esetén 401 Not authenticated hiba
        with self.assertRaises(AppError) as ctx:
            get_current_user(self.db, None)
        self.assertEqual(ctx.exception.status_code, 401)

   # Ai motrok

    def test_08_groq_engine_hianyzo_api_kulcs_hiba(self):
        #GroqAIEngine API kulcs nélkül ValueError-t dob
        with patch("app.services.ai.groq_engine.get_settings") as mock_s:
            mock_s.return_value.groq_api_key = ""
            mock_s.return_value.groq_model = "test_model"
            with self.assertRaises(ValueError):
                GroqAIEngine(api_key="")

    def test_09_gemini_engine_hianyzo_api_kulcs_hiba(self):
        #GeminiAIEngine hívás konfigurálatlan kulccsal ValueError-t dob
        engine = GeminiAIEngine(api_key="")
        self.assertFalse(engine.is_configured)
        with self.assertRaises(ValueError):
            engine.generate_coach_reply({}, "Szia", [])

    @patch("app.services.ai.hybrid_engine.GeminiAIEngine")
    @patch("app.services.ai.hybrid_engine.GroqAIEngine")
    def test_10_hybrid_engine_fallback_gemini_hibakor(self, mock_groq_cls, mock_gemini_cls):
        # Ha a Gemini motor kivételt dob, a Hibrid motor automatikusan a Groq-ra vált
        mock_gemini = MagicMock()
        mock_gemini.is_configured = True
        mock_gemini.generate_coach_reply.side_effect = RuntimeError("Gemini kvótatúllépés")
        mock_gemini_cls.return_value = mock_gemini

        mock_groq = MagicMock()
        mock_groq.generate_coach_reply.return_value = CoachChatResponse(
            reply_text="Groq tartalék válasz",
            quick_replies=[]
        )
        mock_groq_cls.return_value = mock_groq

        with patch("app.services.ai.hybrid_engine.get_settings") as mock_settings:
            mock_settings.return_value.gemini_api_key = "fake_key"
            mock_settings.return_value.gemini_model = "fake_model"
            mock_settings.return_value.groq_api_key = "fake_groq_key"
            mock_settings.return_value.groq_model = "fake_groq_model"
            hybrid = HybridAIEngine()

            res = hybrid.generate_coach_reply({}, "Hogy eddzek ma?", [])
            self.assertEqual(res.reply_text, "Groq tartalék válasz")
            mock_groq.generate_coach_reply.assert_called_once()

    @patch("app.services.ai.hybrid_engine.GeminiAIEngine")
    @patch("app.services.ai.hybrid_engine.GroqAIEngine")
    def test_11_hybrid_engine_csak_gemini_kulccsal_groq_nelkul(self, mock_groq_cls, mock_gemini_cls):
        # Ha csak a Gemini kulcs van beállítva (nincs GROQ_API_KEY), a Hibrid motor hiba nélkül működik
        mock_gemini = MagicMock()
        mock_gemini.is_configured = True
        mock_gemini.generate_coach_reply.return_value = CoachChatResponse(
            reply_text="Gemini válasz Groq kulcs nélkül",
            quick_replies=["Köszi!"]
        )
        mock_gemini_cls.return_value = mock_gemini

        with patch("app.services.ai.hybrid_engine.get_settings") as mock_settings:
            mock_settings.return_value.gemini_api_key = "only_gemini_key"
            mock_settings.return_value.gemini_model = "gemini-2.0-flash"
            mock_settings.return_value.groq_api_key = ""
            mock_settings.return_value.groq_model = "qwen/qwen3.8-27b"
            hybrid = HybridAIEngine()

            self.assertIsNotNone(hybrid.gemini_engine)
            self.assertIsNone(hybrid.groq_engine)
            self.assertTrue(hybrid.is_configured)

            res = hybrid.generate_coach_reply({}, "Milyen edzés legyen ma?", [])
            self.assertEqual(res.reply_text, "Gemini válasz Groq kulcs nélkül")
            mock_groq_cls.assert_not_called()

    @patch("app.services.ai.hybrid_engine.GeminiAIEngine")
    @patch("app.services.ai.hybrid_engine.GroqAIEngine")
    def test_12_hybrid_engine_csak_groq_kulccsal_gemini_nelkul(self, mock_groq_cls, mock_gemini_cls):
        # Ha csak a Groq kulcs van beállítva (nincs GEMINI_API_KEY), a Hibrid motor közvetlenül a Groq-ot használja
        mock_groq = MagicMock()
        mock_groq.is_configured = True
        mock_groq.generate_coach_reply.return_value = CoachChatResponse(
            reply_text="Groq válasz Gemini kulcs nélkül",
            quick_replies=[]
        )
        mock_groq_cls.return_value = mock_groq

        with patch("app.services.ai.hybrid_engine.get_settings") as mock_settings:
            mock_settings.return_value.gemini_api_key = ""
            mock_settings.return_value.gemini_model = "gemini-2.0-flash"
            mock_settings.return_value.groq_api_key = "only_groq_key"
            mock_settings.return_value.groq_model = "qwen/qwen3.8-27b"
            hybrid = HybridAIEngine()

            self.assertIsNone(hybrid.gemini_engine)
            self.assertIsNotNone(hybrid.groq_engine)
            self.assertTrue(hybrid.is_configured)

            res = hybrid.generate_coach_reply({}, "Szia edző!", [])
            self.assertEqual(res.reply_text, "Groq válasz Gemini kulcs nélkül")
            mock_gemini_cls.assert_not_called()

    def test_13_hybrid_engine_egyik_kulcs_sincs_beallitva_hiba(self):
        # Ha sem Gemini, sem Groq kulcs nincs megadva, a generate_coach_reply egyértelmű ValueError-t dob
        with patch("app.services.ai.hybrid_engine.get_settings") as mock_settings:
            mock_settings.return_value.gemini_api_key = ""
            mock_settings.return_value.gemini_model = "gemini-2.0-flash"
            mock_settings.return_value.groq_api_key = ""
            mock_settings.return_value.groq_model = "qwen/qwen3.8-27b"
            hybrid = HybridAIEngine()

            self.assertFalse(hybrid.is_configured)
            with self.assertRaises(ValueError):
                hybrid.generate_coach_reply({}, "Szia!", [])


if __name__ == "__main__":
    unittest.main()
