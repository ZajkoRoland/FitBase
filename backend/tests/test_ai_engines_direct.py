# FitBase - Közvetlen AI Motor és E-mail Küldési Tesztek
# Gemini, Groq és külső szolgáltatások (Brevo, Resend, SMTP) integrációs és negatív esetei

import json
import os
import sys
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

# Backend gyökér hozzáadása
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.errors import AppError
from app.schemas import CoachChatMessage, CoachChatResponse
from app.services.ai.gemini_engine import GeminiAIEngine
from app.services.ai.groq_engine import GroqAIEngine
from app.services.email_service import EmailService


class TestAIEnginesDirect(unittest.TestCase):
    
    #Az AI következtető motorok (Gemini, Groq) és a tranzakciós e-mail küldő modul közvetlen
    

    def setUp(self):
        self.mock_user_context = {
            "name": "Roland",
            "fitness_goal": "hypertrophy",
            "fitness_level": "intermediate",
            "gender": "male",
            "age": 25,
            "weight": 80.0,
            "height": 182.0,
            "streak": 5,
            "weekly_target": 4,
            "today_weekday": 0,
            "today_day_name": "Hétfő",
            "weekly_schedule": [],
        }

    #Gemini tesztek

    def test_01_gemini_nincs_api_kulcs_hiba(self):
        #Gemini hívás elutasítása érvényes API kulcs hiányában
        with patch("app.services.ai.gemini_engine.get_settings") as mock_set:
            mock_set.return_value.gemini_api_key = ""
            mock_set.return_value.gemini_model = "gemini-2.0-flash"
            engine = GeminiAIEngine(api_key="")
            with self.assertRaises(ValueError):
                engine.generate_coach_reply(self.mock_user_context, "Szia", [])

    @patch("httpx.Client.post")
    def test_02_gemini_sikeres_valasz_generalas(self, mock_post):
        #Sikeres Gemini válasz feldolgozása JSON payloadból
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {

                                "text": json.dumps({
                                    "reply_text": "Szia Roland, ma mell- és tricepsznap van!",
                                    "quick_replies": ["Indulhat az edzés!", "Később csinálom"]
                                })
                            }
                        ]
                    }
                }
            ]
        }
        mock_post.return_value = mock_resp

        engine = GeminiAIEngine(api_key="valid-gemini-test-key")
        reply = engine.generate_coach_reply(
            user_context=self.mock_user_context,
            message="Mit edzünk ma?",
            history=[
                CoachChatMessage(role="user", content="Szia!"),
                CoachChatMessage(role="assistant", content="Szia Roland!"),
            ],
            language="hu"
        )
        self.assertIsInstance(reply, CoachChatResponse)
        self.assertIn("Roland", reply.reply_text)
        self.assertEqual(len(reply.quick_replies), 2)

    @patch("httpx.Client.post")
    def test_03_gemini_http_hiba_es_ujraprobalas_sikertelen(self, mock_post):
        #Minden Gemini modell 429 vagy 500 hibát ad, kivételt dob
        mock_resp = MagicMock()
        mock_resp.status_code = 429
        mock_resp.text = "Too Many Requests"
        mock_post.return_value = mock_resp

        engine = GeminiAIEngine(api_key="valid-gemini-test-key")
        with self.assertRaises(RuntimeError):
            engine.generate_coach_reply(self.mock_user_context, "Adj egy tippet!", [])

   #Groq Ai tesztek

    def test_04_groq_nincs_api_kulcs_hiba(self):
        # Groq motor inicializálás meghiúsulása kulcs hiányában
        with patch("app.services.ai.groq_engine.get_settings") as mock_set:
            mock_set.return_value.groq_api_key = ""
            with self.assertRaises(ValueError):
                GroqAIEngine(api_key="")

    @patch("groq.Groq")
    def test_05_groq_sikeres_valasz_generalas(self, mock_groq_cls):
        #Groq kliens sikeres válaszának értelmezése
        mock_client = MagicMock()
        mock_choice = MagicMock()
        mock_choice.message.content = json.dumps({
            "reply_text": "A bemelegítés kulcsfontosságú a sérülések elkerüléséhez!",
            "quick_replies": ["Értettem!"]
        })
        mock_completion = MagicMock()
        mock_completion.choices = [mock_choice]
        mock_client.chat.completions.create.return_value = mock_completion
        mock_groq_cls.return_value = mock_client

        engine = GroqAIEngine(api_key="gsk_testkey_123")
        engine.client = mock_client

        reply = engine.generate_coach_reply(
            user_context=self.mock_user_context,
            message="Fontos a bemelegítés?",
            history=[],
            language="hu"
        )
        self.assertIsInstance(reply, CoachChatResponse)
        self.assertIn("bemelegítés", reply.reply_text.lower())

    #Tranzakcios email tesztek

    @patch("urllib.request.urlopen")
    def test_06_email_service_send_via_brevo_sikeres(self, mock_urlopen):
        #Jelszóvisszaállító kód küldése Brevo HTTPS API-n keresztül
        mock_response = MagicMock()
        mock_response.status = 201
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response

        with patch("app.services.email_service.get_settings") as mock_set:
            mock_set.return_value.brevo_api_key = "xkeysib-test"
            mock_set.return_value.email_from = "noreply@fitbase.hu"
            mock_set.return_value.email_from_name = "FitBase App"
            mock_set.return_value.resend_api_key = ""

            EmailService.send_password_reset_code("teszt.elek@fitbase.hu", "948210")
            mock_urlopen.assert_called_once()

    @patch("urllib.request.urlopen")
    def test_07_email_service_send_via_resend_sikeres(self, mock_urlopen):
        #Jelszóvisszaállító kód küldése Resend HTTPS API-n keresztül
        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response

        with patch("app.services.email_service.get_settings") as mock_set:
            mock_set.return_value.brevo_api_key = ""
            mock_set.return_value.resend_api_key = "re_testkey_456"
            mock_set.return_value.email_from = "noreply@fitbase.hu"
            mock_set.return_value.email_from_name = "FitBase"

            EmailService.send_password_reset_code("teszt.resend@fitbase.hu", "123456")
            mock_urlopen.assert_called_once()

    @patch("urllib.request.urlopen")
    def test_08_email_service_brevo_http_hiba_kezeles(self, mock_urlopen):
        #Külső Brevo HTTP 401/500 hiba esetén AppError(502, email_delivery_failed) dobása
        mock_error = urllib.error.HTTPError(
            url="https://api.brevo.com",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=MagicMock(read=lambda: b'{"message": "Invalid API key"}')
        )
        mock_urlopen.side_effect = mock_error

        with patch("app.services.email_service.get_settings") as mock_set:
            mock_set.return_value.brevo_api_key = "hibas_brevo_kulcs"
            mock_set.return_value.email_from = "noreply@fitbase.hu"
            mock_set.return_value.email_from_name = "FitBase"
            mock_set.return_value.resend_api_key = ""

            with self.assertRaises(AppError) as ctx:
                EmailService.send_password_reset_code("hibas.kulcs@fitbase.hu", "654321")
            self.assertEqual(ctx.exception.status_code, 502)
            self.assertEqual(ctx.exception.code, "email_delivery_failed")


if __name__ == "__main__":
    unittest.main()
