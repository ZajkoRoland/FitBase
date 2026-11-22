# FitBase - Kitüntetések és Gamification üzleti logika tesztek
# Jelvények kioldása, mérföldkövek és játékos rangok ellenőrzése

import os
import sys
import unittest
import uuid
from datetime import UTC, datetime

# Backend gyökér hozzáadása
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.dialects.sqlite.base import SQLiteTypeCompiler
from sqlalchemy.orm import Session, sessionmaker

# PostgreSQL ARRAY és char_length kompatibilitás SQLite-hoz
if not hasattr(SQLiteTypeCompiler, "visit_ARRAY"):
    SQLiteTypeCompiler.visit_ARRAY = lambda self, type_, **kw: "JSON"

@event.listens_for(Engine, "connect")
def _set_sqlite_custom_functions(dbapi_connection, connection_record):
    if hasattr(dbapi_connection, "create_function"):
        dbapi_connection.create_function("char_length", 1, len)

from app.db import Base
from app.models import User, UserAchievement, UserStats
from app.schemas import AchievementOut
from app.services.achievement_service import AchievementBlueprint, AchievementDomainService


class TestAchievementsService(unittest.TestCase):
    """
    Gamification modul tesztelése:
    Pozitív és negatív esetek a jelvényszabályokra és a játékos rangok számítására.
    """

    def setUp(self):
        # In-memory SQLite adatbázis beállítása a tranzakciók teszteléséhez
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)
        self.db = self.SessionLocal()
        self.user_id = uuid.uuid4()

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    # ==========================================
    # 1. RANGSZÁMÍTÁS TESZTEK (Player Rank)
    # ==========================================

    def test_01_uj_felhasznalo_kezdo_rang(self):
        # [POZITÍV] 0 feloldott jelvény esetén az alapértelmezett szint az 1-es (Apprentice Athlete)
        mock_achievements = [
            AchievementOut(
                id="a1", achievement_key="a1", title="Teszt 1", description="D",
                category="workouts", tier="bronze", icon="barbell",
                current_value=0, target_value=1, unit="db", is_unlocked=False
            )
        ]
        rank = AchievementDomainService.calculate_player_rank(mock_achievements)
        self.assertEqual(rank.level, 1)
        self.assertEqual(rank.title, "Apprentice Athlete")
        self.assertEqual(rank.unlocked_count, 0)
        self.assertEqual(rank.progress_percent, 0)

    def test_02_ket_jelveny_utan_szintlepes(self):
        # [POZITÍV] 2 feloldott kitüntetés után szintlépés történik (Rising Contender)
        mock_achievements = [
            AchievementOut(
                id=f"a{i}", achievement_key=f"a{i}", title=f"T{i}", description="D",
                category="workouts", tier="bronze", icon="icon",
                current_value=1, target_value=1, unit="db", is_unlocked=True
            )
            for i in range(2)
        ]
        rank = AchievementDomainService.calculate_player_rank(mock_achievements)
        self.assertEqual(rank.level, 2)
        self.assertEqual(rank.title, "Rising Contender")
        self.assertEqual(rank.unlocked_count, 2)

    def test_03_vas_legenda_rang_elerese(self):
        # [POZITÍV] 8 vagy több feloldott jelvénynél elérhető a maximális 'Iron Legend' rang
        mock_achievements = [
            AchievementOut(
                id=f"a{i}", achievement_key=f"a{i}", title=f"T{i}", description="D",
                category="workouts", tier="diamond", icon="icon",
                current_value=1, target_value=1, unit="db", is_unlocked=True
            )
            for i in range(8)
        ]
        rank = AchievementDomainService.calculate_player_rank(mock_achievements)
        self.assertEqual(rank.level, 5)
        self.assertEqual(rank.title, "Iron Legend")
        self.assertEqual(rank.unlocked_count, 8)

    def test_04_ures_jelvenylista_nem_dob_osztas_nullaval_hibat(self):
        # [NEGATÍV] Ha a lista teljesen üres, nem történhet ZeroDivisionError
        rank = AchievementDomainService.calculate_player_rank([])
        self.assertEqual(rank.level, 1)
        self.assertEqual(rank.progress_percent, 0)
        self.assertEqual(rank.total_count, 0)

    # ==========================================
    # 2. METRIKA KIÉRTÉKELÉS ÉS SZABÁLYOK
    # ==========================================

    def test_05_metrika_feloldas_elso_edzes(self):
        # [POZITÍV] 1 edzés teljesítésekor a first_workout metrika eléri a célját
        bp = next(b for b in AchievementDomainService.BLUEPRINTS if b.key == "first_workout")
        stats = UserStats(user_id=self.user_id, total_workouts=1, sessions_this_week=1)

        current, target = AchievementDomainService._resolve_metric(bp, stats)
        self.assertEqual(current, 1)
        self.assertEqual(target, 1)
        self.assertGreaterEqual(current, target)

    def test_06_metrika_nem_teljesul_nulla_edzessel(self):
        # [NEGATÍV] 0 edzés esetén a first_workout nem érheti el a célértéket
        bp = next(b for b in AchievementDomainService.BLUEPRINTS if b.key == "first_workout")
        stats = UserStats(user_id=self.user_id, total_workouts=0, sessions_this_week=0)

        current, target = AchievementDomainService._resolve_metric(bp, stats)
        self.assertEqual(current, 0)
        self.assertLess(current, target)

    def test_07_streak_jelveny_elégtelen_napoknal(self):
        # [NEGATÍV] 2 napos sorozat nem oldhatja fel a 3 napos streak kitüntetést
        bp = next(b for b in AchievementDomainService.BLUEPRINTS if b.key == "streak_3")
        stats = UserStats(user_id=self.user_id, streak=2, best_streak=2)

        current, target = AchievementDomainService._resolve_metric(bp, stats)
        self.assertEqual(current, 2)
        self.assertEqual(target, 3)
        self.assertFalse(current >= target)

    def test_08_none_ertekek_a_felhasznaloi_statisztikaban(self):
        # [NEGATÍV] Ha a profil statisztikáiban a mezők None-ok, védve kell lennie a hibák ellen
        bp = next(b for b in AchievementDomainService.BLUEPRINTS if b.key == "workouts_10")
        stats = UserStats(
            user_id=self.user_id,
            total_workouts=None,
            sessions_this_week=None,
            streak=None,
            best_streak=None,
            total_hours=None,
            total_minutes=None
        )
        current, target = AchievementDomainService._resolve_metric(bp, stats)
        self.assertEqual(current, 0)
        self.assertEqual(target, 10)

    # ==========================================
    # 3. ADATBÁZIS SZINKRONIZÁCIÓ ÉS DUPLIKÁCIÓ
    # ==========================================

    def test_09_adatbazis_szinkronizacio_es_duplikacio_kivedese(self):
        # [POZITÍV + NEGATÍV] Kétszer egymás után futtatott szinkronizáció nem duplázhatja meg a sorokat
        stats = UserStats(
            user_id=self.user_id,
            total_workouts=5,
            sessions_this_week=2,
            streak=3,
            best_streak=3
        )

        # Első szinkronizálás
        all_1, newly_1, rank_1 = AchievementDomainService.sync_user_achievements(
            self.db, self.user_id, stats
        )
        self.assertGreater(len(newly_1), 0)

        # Második szinkronizálás azonos adatokkal: nem lehet benne újra frissen feloldott jelvény!
        all_2, newly_2, rank_2 = AchievementDomainService.sync_user_achievements(
            self.db, self.user_id, stats
        )
        self.assertEqual(len(newly_2), 0, "Már feloldott jelvényt nem szabad újra újonnan feloldottként jelezni!")
        self.assertEqual(len(all_1), len(all_2))


if __name__ == "__main__":
    unittest.main()
