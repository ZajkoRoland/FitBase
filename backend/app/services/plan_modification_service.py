# Heti edzésterv-módosítások üzleti logikája (PlanModificationService).
# A routerből kiszervezve minden tervművelet önálló, modellhívás nélkül is egységtesztelhető metódust kap

import re
import uuid
from typing import Any
from sqlalchemy.orm import Session
from app.models import WeeklyPlanDay
from app.schemas import PlanModification
from app.services.account_state_service import AccountStateService
from app.services.ai.exercise_catalog import (
    COMMON_SLUG_ALIASES,
    ExerciseNotFoundError,
    resolve_and_enrich_exercise,
)
from app.services.media import MediaUrls


def _clean_str_field(val: Any, fallback: str | None = None) -> str | None:
    # Biztonságos szöveggé alakítás adatbázisba mentés előtt
    if val is None:
        return fallback
    if isinstance(val, str):
        s = val.strip()
        return s if s else fallback
    if isinstance(val, dict):
        for key in ("title", "name", "hu", "en", "text"):
            if val.get(key):
                return str(val[key]).strip()
        parts = [f"{k}: {v}" for k, v in val.items() if v is not None and not isinstance(v, (dict, list))]
        return " · ".join(parts) if parts else fallback
    if isinstance(val, (list, tuple)):
        parts = [str(x).strip() for x in val if x and not isinstance(x, (dict, list))]
        return " · ".join(parts) if parts else fallback
    return str(val).strip()


def _format_updated_details(
    old_details: str,
    sets: int | None = None,
    reps: str | int | None = None,
    rest_seconds: int | None = None,
) -> str:
    # Gyakorlatok részletes frissítése sorozatokkal, ismétlésszámmal és pihenőidővel
    match = re.match(
        r"^(\d+)\s*x\s*([^·]+?)(?:\s*·\s*(\d+)s?\s*rest)?$",
        (old_details or "").strip(),
        re.IGNORECASE,
    )
    if match:
        cur_sets, cur_reps, cur_rest = match.groups()
        new_sets = str(sets) if sets is not None else cur_sets
        new_reps = str(reps).strip() if reps is not None else cur_reps.strip()
        new_rest = str(rest_seconds) if rest_seconds is not None else (cur_rest if cur_rest else "60")
        return f"{new_sets} x {new_reps} · {new_rest}s rest"

    s = sets if sets is not None else 3
    r = reps if reps is not None else "10-12"
    rst = f" · {rest_seconds}s rest" if rest_seconds is not None else " · 60s rest"
    return f"{s} x {r}{rst}"


class PlanModificationService:
    # Az AI edző által kért 8-féle tervmódosítási művelet végrehajtása

    @staticmethod
    def normalize_target_identifiers(
        raw_slug: str | None,
        raw_id: str | None,
    ) -> tuple[str, str]:
        target_slug = (raw_slug or "").lower().strip()
        target_slug = COMMON_SLUG_ALIASES.get(target_slug, target_slug)
        target_id = str(raw_id or "").strip()
        return target_slug, target_id

    @classmethod
    def matches_exercise(
        cls,
        ex: dict[str, Any],
        target_slug: str,
        target_id: str,
    ) -> bool:
        # Közös gyakorlat-azonosító összehasonlítás slug, cím vagy egyedi ID alapján
        ex_slug = str(ex.get("slug") or "").lower().strip()
        ex_slug = COMMON_SLUG_ALIASES.get(ex_slug, ex_slug)
        ex_id = str(ex.get("id") or "").strip()
        ex_title = str(ex.get("title") or "").lower().strip()
        if target_slug and (ex_slug == target_slug or ex_title == target_slug):
            return True
        if target_id and ex_id == target_id:
            return True
        return False

    @classmethod
    def find_exercise_index(
        cls,
        exercises: list[Any],
        raw_slug: str | None,
        raw_id: str | None,
    ) -> int:
        # Közös segédfüggvény: megkeresi a gyakorlat indexét az adott nap gyakorlatlistájában
        target_slug, target_id = cls.normalize_target_identifiers(raw_slug, raw_id)
        for i, ex in enumerate(exercises):
            if not isinstance(ex, dict):
                continue
            if cls.matches_exercise(ex, target_slug, target_id):
                return i
        return -1

    @staticmethod
    def _resolve_target_day_index(day_of_week: int | None, today_weekday: int) -> int:
        raw_idx = day_of_week if day_of_week is not None else today_weekday
        return int(raw_idx) % 7

    @classmethod
    def apply(
        cls,
        db: Session,
        user_id: uuid.UUID,
        mod: PlanModification,
        media: MediaUrls,
        today_weekday: int = 0,
    ) -> list[str]:
        # Végrehajtja a kért tervmódosítást, és visszaadja az esetleg kihagyott gyakorlatok listáját
        plan_days_by_idx: dict[int, WeeklyPlanDay] = {
            row.day_of_week: row
            for row in AccountStateService.ensure_weekly_plan_days(db, user_id)
        }
        skipped_exercises: list[str] = []

        if mod.action == "swap_days" and mod.source_day is not None and mod.target_day is not None:
            cls.swap_days(db, user_id, plan_days_by_idx, mod)
        elif mod.action == "set_rest_day":
            cls.set_rest_day(db, user_id, plan_days_by_idx, mod, today_weekday)
        elif mod.action == "replace_exercise":
            cls.replace_exercise(db, user_id, plan_days_by_idx, mod, media, today_weekday)
        elif mod.action == "add_exercise":
            cls.add_exercise(db, user_id, plan_days_by_idx, mod, media, today_weekday)
        elif mod.action == "remove_exercise":
            cls.remove_exercise(db, user_id, plan_days_by_idx, mod, today_weekday)
        elif mod.action == "update_exercise_parameters":
            cls.update_exercise_parameters(db, user_id, plan_days_by_idx, mod, today_weekday)
        elif mod.action == "update_workout":
            cls.update_workout(db, user_id, plan_days_by_idx, mod, media, today_weekday)
        elif mod.action == "generate_full_plan" and mod.full_plan:
            skipped_exercises = cls.generate_full_plan(db, user_id, plan_days_by_idx, mod, media)

        return skipped_exercises

    @classmethod
    def swap_days(
        cls,
        db: Session,
        user_id: uuid.UUID,
        plan_days_by_idx: dict[int, WeeklyPlanDay],
        mod: PlanModification,
    ) -> None:
        src_idx = int(mod.source_day or 0) % 7
        tgt_idx = int(mod.target_day or 0) % 7

        src_day = plan_days_by_idx[src_idx]
        tgt_day = plan_days_by_idx[tgt_idx]

        src_day.type, tgt_day.type = tgt_day.type, src_day.type
        src_day.workout_title, tgt_day.workout_title = tgt_day.workout_title, src_day.workout_title
        src_day.workout_meta, tgt_day.workout_meta = tgt_day.workout_meta, src_day.workout_meta
        src_day.exercises, tgt_day.exercises = tgt_day.exercises, src_day.exercises

        AccountStateService.sync_weekly_target_from_plan(db, user_id)
        db.commit()

    @classmethod
    def set_rest_day(
        cls,
        db: Session,
        user_id: uuid.UUID,
        plan_days_by_idx: dict[int, WeeklyPlanDay],
        mod: PlanModification,
        today_weekday: int,
    ) -> None:
        target_idx = cls._resolve_target_day_index(mod.day_of_week, today_weekday)
        pday = plan_days_by_idx[target_idx]
        pday.type = "rest"
        pday.workout_title = None
        pday.workout_meta = None
        pday.exercises = []
        AccountStateService.sync_weekly_target_from_plan(db, user_id)
        db.commit()

    @classmethod
    def replace_exercise(
        cls,
        db: Session,
        user_id: uuid.UUID,
        plan_days_by_idx: dict[int, WeeklyPlanDay],
        mod: PlanModification,
        media: MediaUrls,
        today_weekday: int,
    ) -> None:
        target_idx = cls._resolve_target_day_index(mod.day_of_week, today_weekday)
        pday = plan_days_by_idx[target_idx]
        if pday.type != "workout" or not pday.exercises:
            raise ValueError(f"Day {target_idx} does not contain an active workout with exercises.")
        if not mod.new_exercise:
            raise ValueError("replace_exercise requires 'new_exercise' payload.")

        enriched_new = resolve_and_enrich_exercise(
            db, media, mod.new_exercise, fallback_index=1, strict=True
        )
        found_idx = cls.find_exercise_index(pday.exercises, mod.target_slug, mod.target_exercise_id)
        if found_idx == -1:
            target_slug, target_id = cls.normalize_target_identifiers(mod.target_slug, mod.target_exercise_id)
            raise ValueError(f"Target exercise '{target_slug or target_id}' not found in day {target_idx} workout.")

        existing_exercises = list(pday.exercises)
        enriched_new["number"] = existing_exercises[found_idx].get("number", f"{found_idx + 1:02d}")
        existing_exercises[found_idx] = enriched_new
        pday.exercises = existing_exercises

        AccountStateService.sync_weekly_target_from_plan(db, user_id)
        db.commit()

    @classmethod
    def add_exercise(
        cls,
        db: Session,
        user_id: uuid.UUID,
        plan_days_by_idx: dict[int, WeeklyPlanDay],
        mod: PlanModification,
        media: MediaUrls,
        today_weekday: int,
    ) -> None:
        target_idx = cls._resolve_target_day_index(mod.day_of_week, today_weekday)
        pday = plan_days_by_idx[target_idx]
        pday.type = "workout"
        if not pday.workout_title:
            pday.workout_title = "Workout"
        if not mod.exercise:
            raise ValueError("add_exercise requires 'exercise' payload.")

        existing_exercises = list(pday.exercises or [])
        new_idx = len(existing_exercises) + 1
        enriched_ex = resolve_and_enrich_exercise(
            db, media, mod.exercise, fallback_index=new_idx, strict=True
        )
        existing_exercises.append(enriched_ex)
        pday.exercises = existing_exercises
        pday.workout_meta = f"{len(existing_exercises)} exercises"

        AccountStateService.sync_weekly_target_from_plan(db, user_id)
        db.commit()

    @classmethod
    def remove_exercise(
        cls,
        db: Session,
        user_id: uuid.UUID,
        plan_days_by_idx: dict[int, WeeklyPlanDay],
        mod: PlanModification,
        today_weekday: int,
    ) -> None:
        target_idx = cls._resolve_target_day_index(mod.day_of_week, today_weekday)
        pday = plan_days_by_idx[target_idx]
        if pday.type != "workout" or not pday.exercises:
            raise ValueError(f"Day {target_idx} does not contain an active workout to remove exercises from.")

        found_idx = cls.find_exercise_index(pday.exercises, mod.target_slug, mod.target_exercise_id)
        if found_idx == -1:
            target_slug, target_id = cls.normalize_target_identifiers(mod.target_slug, mod.target_exercise_id)
            raise ValueError(f"Target exercise '{target_slug or target_id}' not found in day {target_idx} workout.")

        existing_exercises = [ex for i, ex in enumerate(pday.exercises) if i != found_idx]
        for i, ex in enumerate(existing_exercises):
            if isinstance(ex, dict):
                ex["number"] = f"{i + 1:02d}"

        pday.exercises = existing_exercises
        pday.workout_meta = f"{len(existing_exercises)} exercises"

        AccountStateService.sync_weekly_target_from_plan(db, user_id)
        db.commit()

    @classmethod
    def update_exercise_parameters(
        cls,
        db: Session,
        user_id: uuid.UUID,
        plan_days_by_idx: dict[int, WeeklyPlanDay],
        mod: PlanModification,
        today_weekday: int,
    ) -> None:
        target_idx = cls._resolve_target_day_index(mod.day_of_week, today_weekday)
        pday = plan_days_by_idx[target_idx]
        if pday.type != "workout" or not pday.exercises:
            raise ValueError(f"Day {target_idx} does not contain an active workout to update.")

        target_slug, target_id = cls.normalize_target_identifiers(mod.target_slug, mod.target_exercise_id)
        apply_to_all = bool(mod.apply_to_all)

        if not target_slug and not target_id and not apply_to_all:
            raise ValueError(
                "update_exercise_parameters requires 'target_slug', 'target_exercise_id' "
                "or an explicit 'apply_to_all': true."
            )

        existing_exercises = [dict(ex) for ex in pday.exercises if isinstance(ex, dict)]
        updated_count = 0

        for ex in existing_exercises:
            should_update = (apply_to_all and not target_slug and not target_id) or cls.matches_exercise(
                ex, target_slug, target_id
            )
            if should_update:
                old_details = str(ex.get("details") or "")
                ex["details"] = _format_updated_details(
                    old_details,
                    sets=mod.sets,
                    reps=mod.reps,
                    rest_seconds=mod.rest_seconds,
                )
                updated_count += 1

        if updated_count == 0:
            raise ValueError(f"No exercises matching '{target_slug or target_id}' found to update on day {target_idx}.")

        pday.exercises = existing_exercises
        AccountStateService.sync_weekly_target_from_plan(db, user_id)
        db.commit()

    @classmethod
    def update_workout(
        cls,
        db: Session,
        user_id: uuid.UUID,
        plan_days_by_idx: dict[int, WeeklyPlanDay],
        mod: PlanModification,
        media: MediaUrls,
        today_weekday: int,
    ) -> None:
        target_idx = cls._resolve_target_day_index(mod.day_of_week, today_weekday)
        pday = plan_days_by_idx[target_idx]
        pday.type = "workout"
        if mod.workout_title:
            pday.workout_title = _clean_str_field(mod.workout_title, "Workout")
        elif not pday.workout_title:
            pday.workout_title = "Workout"
        if mod.workout_meta:
            pday.workout_meta = _clean_str_field(mod.workout_meta, f"{len(pday.exercises or [])} exercises")
        if mod.exercises is not None:
            enriched_exercises = [
                resolve_and_enrich_exercise(db, media, ex, i + 1, strict=True)
                for i, ex in enumerate(mod.exercises)
                if isinstance(ex, dict)
            ]
            pday.exercises = enriched_exercises
            mod.exercises = enriched_exercises
        AccountStateService.sync_weekly_target_from_plan(db, user_id)
        db.commit()

    @classmethod
    def generate_full_plan(
        cls,
        db: Session,
        user_id: uuid.UUID,
        plan_days_by_idx: dict[int, WeeklyPlanDay],
        mod: PlanModification,
        media: MediaUrls,
    ) -> list[str]:
        day_codes = AccountStateService.DAY_CODES
        updated_day_indices: set[int] = set()
        enriched_plan: list[dict[str, Any]] = []
        skipped_exercises: list[str] = []

        for day_data in mod.full_plan or []:
            if not isinstance(day_data, dict):
                continue
            d_idx = int(day_data.get("day_of_week", 0)) % 7
            updated_day_indices.add(d_idx)
            pday = plan_days_by_idx[d_idx]

            day_type = str(day_data.get("type") or "workout").strip().lower()
            if day_type not in ("workout", "rest"):
                day_type = "workout"

            formatted_exercises: list[dict[str, Any]] = []
            if day_type == "workout":
                for raw_ex in day_data.get("exercises") or []:
                    if not isinstance(raw_ex, dict):
                        continue
                    try:
                        formatted_exercises.append(
                            resolve_and_enrich_exercise(
                                db, media, raw_ex, len(formatted_exercises) + 1, strict=True
                            )
                        )
                    except ExerciseNotFoundError:
                        skipped_exercises.append(
                            str(raw_ex.get("title") or raw_ex.get("slug") or "?")
                        )
                if not formatted_exercises:
                    raise ValueError(
                        f"Day {d_idx} has no valid exercises from the FitBase library."
                    )

            raw_day_name = day_data.get("day_name")
            pday.day_name = _clean_str_field(raw_day_name, day_codes[d_idx]) or day_codes[d_idx]
            pday.type = day_type
            pday.exercises = formatted_exercises
            pday.workout_title = (
                _clean_str_field(day_data.get("workout_title"), "Workout")
                if day_type == "workout"
                else None
            )
            pday.workout_meta = (
                _clean_str_field(
                    day_data.get("workout_meta"),
                    f"{len(formatted_exercises)} exercises",
                )
                if day_type == "workout"
                else None
            )

            day_dict = dict(day_data)
            day_dict["type"] = day_type
            day_dict["exercises"] = formatted_exercises
            day_dict["workout_title"] = pday.workout_title
            day_dict["workout_meta"] = pday.workout_meta
            enriched_plan.append(day_dict)

        # Azok a napok, amelyeket a modell nem említett, automatikusan pihenőnapok lesznek
        for d_idx in range(7):
            if d_idx not in updated_day_indices:
                pday = plan_days_by_idx[d_idx]
                pday.type = "rest"
                pday.workout_title = None
                pday.workout_meta = None
                pday.exercises = []

        mod.full_plan = enriched_plan
        AccountStateService.sync_weekly_target_from_plan(db, user_id)
        db.commit()
        return skipped_exercises
