# FitBase - Analitika, AI Edző segédfüggvények és Gyakorlat router tesztek
# 1RM számítás, gyorsválasz tisztítás, e-mail sablonok és sémaellenőrzés

import os
import sys
import unittest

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
from app.routers.analytics import _calculate_epley_1rm
from app.routers.coach import (
    _clean_str_field,
    _format_updated_details,
    _sanitize_quick_replies,
)
from app.routers.exercises import _parse_multi
from app.services.email_service import EmailService


class TestAnalyticsCoachAndExercises(unittest.TestCase):
   
    #Kiegészítő analitikai, AI edzői és email modulok egységtesztjei.
    #Pozitív és negatív esetek a számítási és formázási logikákra.
    

   #1RM Formula

    def test_01_epley_1rm_szamitas_helyes_ertekek(self):
        #100 kg 5 ismétlés esetén a becsült 1RM ~116.7 kg
        eredmeny = _calculate_epley_1rm(100.0, 5)
        self.assertAlmostEqual(eredmeny, 116.7, places=1)

    def test_02_epley_1rm_egy_ismetlenel(self):
        # 1 ismétlésnél a súly pontosan megegyezik a feltett súllyal
        eredmeny = _calculate_epley_1rm(120.0, 1)
        self.assertEqual(eredmeny, 120.0)

    def test_03_epley_1rm_nulla_es_negativ_suly(self):
        #  0 vagy negatív súly/ismétlés esetén kötelezően 0.0-t kell kapnunk
        self.assertEqual(_calculate_epley_1rm(0.0, 10), 0.0)
        self.assertEqual(_calculate_epley_1rm(-50.0, 5), 0.0)
        self.assertEqual(_calculate_epley_1rm(100.0, 0), 0.0)
        self.assertEqual(_calculate_epley_1rm(100.0, -2), 0.0)

    #AI ezdő es tisztító seged

    def test_04_coach_clean_str_field_szoveg_es_dict(self):
        #  Szöveg, szótár és lista biztonságos kinyerése
        self.assertEqual(_clean_str_field("  Fekvenyomás  "), "Fekvenyomás")
        self.assertEqual(_clean_str_field({"title": "Guggolás"}), "Guggolás")
        self.assertEqual(_clean_str_field({"hu": "Húzódzkodás"}), "Húzódzkodás")
        self.assertEqual(_clean_str_field(["4x8", "90s rest"]), "4x8 · 90s rest")

    def test_05_coach_clean_str_field_none_es_fallback(self):
        # None vagy üres mező esetén a megadott fallback értéket kapjuk vissza
        self.assertIsNone(_clean_str_field(None))
        self.assertEqual(_clean_str_field(None, fallback="Alapértelmezett"), "Alapértelmezett")
        self.assertEqual(_clean_str_field("", fallback="Pótlás"), "Pótlás")

    def test_06_coach_format_updated_details(self):
        # Sorozatok, ismétlések és pihenőidő formázása
        formatum = _format_updated_details(
            old_details="3 x 10 · 60s rest",
            sets=4,
            reps=8,
            rest_seconds=90
        )
        self.assertEqual(formatum, "4 x 8 · 90s rest")

    def test_07_coach_sanitize_quick_replies(self):
        #E/1 személyű edzői válaszok átalakítása felhasználói felszólító módra
        nyers_gombok = [
            "módosítsam a tervet?",
            "megmutatom a gyakorlatot",
            "készen állsz a mai edzésre?"
        ]
        tisztitott = _sanitize_quick_replies(nyers_gombok)
        self.assertIn("Módosítsd a tervet!", tisztitott)
        self.assertIn("Mutasd meg a gyakorlatot", tisztitott)
        self.assertIn("Készen állok a mai edzésre!", tisztitott)

    def test_08_coach_sanitize_quick_replies_ures_lista(self):
        # None vagy üres lista esetén nem dob hibát, üres listát ad
        self.assertEqual(_sanitize_quick_replies(None), [])
        self.assertEqual(_sanitize_quick_replies([]), [])

    #Gyakoralt róter és email szolgáltatás

    def test_09_exercises_parse_multi(self):
        # Vesszővel elválasztott és listás paraméterek egységes feldolgozása
        self.assertEqual(_parse_multi("chest,back, legs"), ["chest", "back", "legs"])
        self.assertEqual(_parse_multi(["chest", "back"]), ["chest", "back"])
        self.assertEqual(_parse_multi(None), [])
        self.assertEqual(_parse_multi(""), [])

    def test_10_email_service_reset_content_generalas(self):
        # 6 számjegyű jelszóvisszaállító email tárgy, szöveges és HTML törzs generálása
        subject, text_body, html_body = EmailService._build_reset_content("482910")
        self.assertIn("FitBase", subject)
        self.assertIn("482910", text_body)
        self.assertIn("482910", html_body)
        self.assertIn("15 percig", text_body)

    def test_11_alembic_es_orm_sema_konzisztencia(self):
        # Az ORM modellek metaadatai hiánytalanul tartalmazzák az összes szükséges táblát és oszlopot
        tables = Base.metadata.tables
        self.assertIn("users", tables)
        self.assertIn("profiles", tables)
        self.assertIn("user_stats", tables)
        self.assertIn("workout_sessions", tables)
        self.assertIn("password_reset_codes", tables)
        self.assertIn("failed_attempts", tables["password_reset_codes"].c)
        self.assertTrue(tables["workout_sessions"].c["duration_minutes"].nullable)
        self.assertTrue(tables["workout_sessions"].c["calories_burned"].nullable)


if __name__ == "__main__":
    unittest.main()
