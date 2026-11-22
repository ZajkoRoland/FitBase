# FitBase - Gyakorlatkereső és szűrő logika egységtesztek
# SQL LIKE tisztítás, szűrőfeltételek és relevancia szerinti rendezés

import os
import sys
import unittest

# Backend gyökér hozzáadása
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from sqlalchemy.dialects.sqlite.base import SQLiteTypeCompiler
if not hasattr(SQLiteTypeCompiler, "visit_ARRAY"):
    SQLiteTypeCompiler.visit_ARRAY = lambda self, type_, **kw: "JSON"

from app.models_catalog import BodyPart, Category, Difficulty
from app.services.exercise_search import (
    ExerciseFilters,
    ExerciseSearch,
    _escape_like,
    NO_EQUIPMENT,
)


class TestExerciseSearchService(unittest.TestCase):
    
    #Gyakorlatkereső és katalógusszűrő modul tesztjei:
    #Pozitív és negatív esetek a keresési kifejezések tisztítására és a szűrőfeltételekre.
    

#SQL Like tisztítás (_escape_like)
 

    def test_01_escape_like_normal_szoveg(self):
        # Normál szöveges keresőszavak módosítás nélkül mennek át
        kereses = "fekvenyomás súlyzóval"
        tisztitott = _escape_like(kereses)
        self.assertEqual(tisztitott, kereses)

    def test_02_escape_like_wildcard_karakterek_tisztitasa(self):
        # Kiszűri vagy felülírja a speciális SQL LIKE helyettesítőket (%, _) és a visszaperjelet
        # Ez megakadályozza az SQL injection-szerű logikai bypass-t
        self.assertEqual(_escape_like("100%"), "100\\%")
        self.assertEqual(_escape_like("teszt_gyakorlat"), "teszt\\_gyakorlat")
        self.assertEqual(_escape_like("path\\file"), "path\\\\file")
        self.assertEqual(_escape_like("%_%\\"), "\\%\\_\\%\\\\")

    # Szürőfeltételek generálása

    def test_03_exercise_filters_alapertelmezesek(self):
        #Alapértelmezett szűrő állapot épsége
        f = ExerciseFilters()
        self.assertIsNone(f.query)
        self.assertEqual(f.lang, "en")
        self.assertEqual(f.body_parts, ())
        self.assertEqual(f.difficulties, ())

    def test_04_exercise_conditions_ures_kereses_nem_ad_feltetelt(self):
        #Üres vagy csak szóközöket tartalmazó keresőszó esetén nem képződik keresési feltétel
        f_ures = ExerciseFilters(query="")
        f_szokoz = ExerciseFilters(query="   ")
        cond_ures = ExerciseSearch._conditions(f_ures)
        cond_szokoz = ExerciseSearch._conditions(f_szokoz)

        self.assertEqual(len(cond_ures), 0)
        self.assertEqual(len(cond_szokoz), 0)

    def test_05_exercise_conditions_egyedi_es_halmaz_testreszek(self):
        #Testrészek szerinti szűrés: egyedi vagy többes kiválasztás
        f_egy = ExerciseFilters(body_part=BodyPart.CHEST)
        cond_egy = ExerciseSearch._conditions(f_egy)
        self.assertEqual(len(cond_egy), 1)

        f_tobb = ExerciseFilters(body_parts=(BodyPart.CHEST, BodyPart.BACK))
        cond_tobb = ExerciseSearch._conditions(f_tobb)
        self.assertEqual(len(cond_tobb), 1)

    def test_06_exercise_conditions_nehezseg_es_kategoria(self):
        #Nehézségi szint és kategória szűrőinek generálása
        f = ExerciseFilters(
            difficulty=Difficulty.INTERMEDIATE,
            category=Category.STRENGTH
        )
        cond = ExerciseSearch._conditions(f)
        self.assertEqual(len(cond), 2)

    def test_07_ikonikus_alapgyakorlatok_listaja(self):
        #A legfontosabb alapgyakorlatok szerepelnek a rangsorolási prioritási listában
        iconic = ExerciseSearch.ICONIC_SLUGS
        self.assertIn("bench-press", iconic)
        self.assertIn("squat", iconic)
        self.assertIn("deadlift", iconic)
        self.assertIn("pull-up", iconic)
        self.assertIn("push-up", iconic)
        self.assertEqual(NO_EQUIPMENT, "none")


if __name__ == "__main__":
    unittest.main()
