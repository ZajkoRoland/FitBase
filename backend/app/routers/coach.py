import logging
import re
from fastapi import APIRouter, Request

from app.deps import CurrentUser, DbSession
from app.routers.profile import _extract_client_date
from app.schemas import AIUserContextOut, CoachChatRequest, CoachChatResponse, PlanModification
from app.security import auth_rate_limiter
from app.services.account_state_service import AccountStateService
from app.services.ai import BaseAIEngine, HybridAIEngine
from app.services.ai.base import (
    extract_coach_json_data,
    extract_quick_replies_from_text,
    is_json_leak,
    resolve_contextual_quick_replies,
    strip_orphan_bullets,
)
from app.services.media import MediaUrls
from app.services.pending_plan_store import pending_plan_store
from app.services.plan_modification_service import (
    PlanModificationService,
    _clean_str_field,
    _format_updated_details,
)


logger = logging.getLogger(__name__)


def _sanitize_quick_replies(quick_replies: list[str] | None) -> list[str]:
    # Gyorsválasz gombok ellenőrzése
    if not quick_replies:
        return []

    sanitized: list[str] = []
    replacements = [
        # A gyors buborék szövegek fixálása
        # Egyes szám első személyű megfogalmazások cseréje felszólító módra
        (re.compile(r"^módosítsam\s+", re.IGNORECASE), "Módosítsd "),
        (re.compile(r"^módosítanám\s+", re.IGNORECASE), "Módosítsd "),
        (re.compile(r"^módosítom\s+", re.IGNORECASE), "Módosítsd "),
        (re.compile(r"^részletezem\s+", re.IGNORECASE), "Részletezd "),
        (re.compile(r"^részletezném\s+", re.IGNORECASE), "Részletezd "),
        (re.compile(r"^megmutatom\s+", re.IGNORECASE), "Mutasd meg "),
        (re.compile(r"^mutatom\s+", re.IGNORECASE), "Mutasd meg "),
        (re.compile(r"^kiszámolom\s+", re.IGNORECASE), "Számold ki "),
        (re.compile(r"^elmondom\s+", re.IGNORECASE), "Mondd el "),
        (re.compile(r"^összeállítom\s+", re.IGNORECASE), "Állítsd össze "),
        (re.compile(r"^készítek\s+", re.IGNORECASE), "Készíts "),
        (re.compile(r"^elemezem\s+", re.IGNORECASE), "Elemezd "),
        (re.compile(r"^átnézem\s+", re.IGNORECASE), "Nézd át "),
        # Edzői utasítások átalakítása felhasználói kérésekké
        (re.compile(r"^kérj\s+(egy\s+)?új\s+gyakorlatot.*", re.IGNORECASE), "Adj egy új gyakorlatot mára!"),
        (re.compile(r"^kérj\s+gyakorlatot.*", re.IGNORECASE), "Adj egy új gyakorlatot mára!"),
        (re.compile(r"^kérj\s+", re.IGNORECASE), "Adj "),
        (re.compile(r"^kérdezz\s+a\s+technikáról.*", re.IGNORECASE), "Mutasd a helyes technikát!"),
        (re.compile(r"^kérdezz\s+(a\s+)?", re.IGNORECASE), "Mutasd a "),
        # Edzői kérdések átalakítása felhasználói válaszokká
        (re.compile(r"^még\s+valami\s+módosítandó\??", re.IGNORECASE), "Cseréljünk még egy gyakorlatot!"),
        (re.compile(r"^segíthetek.*\??", re.IGNORECASE), "Van még kérdésem!"),
        (re.compile(r"^van\s+még\s+kérdésed\??", re.IGNORECASE), "Mutass még tippeket!"),
        (re.compile(r"^készen\s+állsz.*\??", re.IGNORECASE), "Készen állok a mai edzésre!"),
        # Angol nyelvű magyarról
        (re.compile(r"^shall\s+i\s+modify\s+", re.IGNORECASE), "Modify "),
        (re.compile(r"^i\s+modify\s+", re.IGNORECASE), "Modify "),
        (re.compile(r"^ask\s+for\s+a\s+new\s+exercise.*", re.IGNORECASE), "Add a new exercise for today!"),
        (re.compile(r"^ask\s+about\s+technique.*", re.IGNORECASE), "Show correct exercise technique!"),
        (re.compile(r"^anything\s+else\s+to\s+modify\??", re.IGNORECASE), "Let's modify another exercise!"),
        (re.compile(r"^can\s+i\s+help.*\??", re.IGNORECASE), "I have another question!"),
        (re.compile(r"^i\s+detail\s+", re.IGNORECASE), "Detail "),
        (re.compile(r"^i\s+will\s+detail\s+", re.IGNORECASE), "Detail "),
        (re.compile(r"^i\s+show\s+", re.IGNORECASE), "Show "),
        (re.compile(r"^i\s+calculate\s+", re.IGNORECASE), "Calculate "),
    ]

    imperative_starts = (
        "módosítsd", "részletezd", "mutasd", "számold", "mondd",
        "állítsd", "készíts", "adj", "elemezd", "nézd át",
        "modify", "detail", "show", "calculate"
    )

    for item in quick_replies:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        for pattern, repl in replacements:
            if pattern.search(cleaned):
                cleaned = pattern.sub(repl, cleaned)
                break
        if any(cleaned.lower().startswith(start) for start in imperative_starts) and cleaned.endswith("?"):
            cleaned = cleaned[:-1] + "!"
        if cleaned:
            sanitized.append(cleaned)

    return sanitized


def _clean_reply_text(text: str | None) -> str:
    # Formázási hibák és felesleges jelölők eltávolítása a válaszból
    if not text:
        return ""
    # Kiszivárgott gyorsválasz szövegblokk eltávolítása
    cleaned, _ = extract_quick_replies_from_text(text)
    # A szöveg végén maradt szivárgó JSON blokk levágása
    if "{" in cleaned:
        brace_idx = cleaned.find("{")
        if is_json_leak(cleaned[brace_idx:]):
            cleaned = cleaned[:brace_idx].strip()
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"__(.+?)__", r"\1", cleaned)
    cleaned = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*[\*•]\s+", "• ", cleaned)
    cleaned = re.sub(r"(?m)^\s*-\s+", "• ", cleaned)
    cleaned = strip_orphan_bullets(cleaned)
    return cleaned.strip()

router = APIRouter(prefix="/coach", tags=["coach"])

_engine: BaseAIEngine | None = None


def get_ai_engine() -> BaseAIEngine:
    global _engine
    if _engine is None:
        _engine = HybridAIEngine()
    return _engine


@router.get("/context", response_model=AIUserContextOut)
def get_ai_user_context(
    current_user: CurrentUser,
    db: DbSession,
    request: Request = None,  # type: ignore[assignment]
) -> AIUserContextOut:
    """Felhasználói állapot összefoglalása az AI számára."""
    client_date = _extract_client_date(request)
    context_out = AccountStateService.build_ai_user_context(
        db, current_user, current_date=client_date
    )
    db.commit()
    return context_out


@router.post("/chat", response_model=CoachChatResponse)
def coach_chat(
    req: CoachChatRequest,
    current_user: CurrentUser,
    db: DbSession,
    request: Request,
) -> CoachChatResponse:
    # Felhasználónkénti üzenet- és költségkorlát ellenőrzése (percenként max. 10, naponta max. 200 üzenet)
    auth_rate_limiter.check_coach_chat_quota(current_user.id, req.language)

    # Strukturált profil és fiókkontextus felépítése a felhasználókhoz (kliens helyi dátuma alapján)
    day_names_hu = AccountStateService.DAY_NAMES_HU
    day_codes = AccountStateService.DAY_CODES
    client_date = _extract_client_date(request)
    today_weekday = client_date.weekday()  # 0 = hétfő, 6 = vasárnap

    db.expire_on_commit = False
    user_id = current_user.id
    ai_ctx = AccountStateService.build_ai_user_context(
        db, current_user, current_date=client_date
    )
    db.commit()
    # A külső AI-modellhívás idejére felszabadítjuk az adatbázis-kapcsolatot,
    # hogy a kapcsolatkészlet ne maradjon lefoglalva a több másodperces válaszidő alatt.
    db.close()

    weekly_schedule = ai_ctx.weekly_schedule
    today_item = (
        weekly_schedule[today_weekday]
        if len(weekly_schedule) > today_weekday
        else {"workout_title": "Workout"}
    )
    today_workout_desc = today_item.get("workout_title", "Workout")

    bio = ai_ctx.biometrics_and_bmi
    cons = ai_ctx.consistency_and_streaks

    user_context = {
        "name": ai_ctx.identity.get("name", "Athlete"),
        "fitness_goal": bio.get("fitness_goal"),
        "fitness_level": bio.get("fitness_level"),
        "gender": bio.get("gender"),
        "age": bio.get("age"),
        "weight": bio.get("weight_kg"),
        "height": bio.get("height_cm"),
        "target_weight": bio.get("target_weight_kg"),
        "bmi": bio.get("bmi"),
        "bmi_category": bio.get("bmi_category"),
        "weight_trajectory": bio.get("weight_trajectory"),
        "streak": cons.get("streak_days", 0),
        "best_streak": cons.get("best_streak_days", 0),
        "sessions_this_week": cons.get("sessions_this_week", 0),
        "weekly_target": cons.get("weekly_target", 4),
        "total_workouts": cons.get("total_workouts", 0),
        "total_minutes": cons.get("total_minutes", 0),
        "total_calories_burned": cons.get("total_calories_burned", 0),
        "today_weekday": today_weekday,
        "today_day_name": day_names_hu[today_weekday],
        "today_workout": today_workout_desc,
        "weekly_schedule": weekly_schedule,
        "recent_workout_sessions": ai_ctx.recent_workout_sessions,
        "achievements_summary": ai_ctx.achievements_summary,
        "preferences_and_notifications": ai_ctx.preferences_and_notifications,
        "recognized_patterns": ai_ctx.recognized_patterns,
    }

    engine = get_ai_engine()
    reply = engine.generate_coach_reply(
        user_context=user_context,
        message=req.message,
        history=req.history,
        language=req.language,
    )

    # Ha a modell nem küldött strukturált plan_modification mezőt, de a SAJÁT válaszszövegében
    # tervet javasolt, azt a szerver eltárolja függő javaslatként (nem a kliens előzményeiből dolgozunk).
    if not reply.plan_modification:
        own_text = reply.reply_text or ""
        if '"full_plan"' in own_text or "generate_full_plan" in own_text or '"action"' in own_text:
            own_parsed = extract_coach_json_data(own_text, req.language)
            own_mod = own_parsed.get("plan_modification")
            if isinstance(own_mod, dict):
                try:
                    pending_plan_store.save(user_id, PlanModification(**own_mod))
                except Exception as val_err:
                    logger.warning("Invalid pending plan_modification in AI reply: %s", val_err)

    # Ha a felhasználó rögzítést/mentést kért (vagy a modell azt állította, hogy elmentette),
    # kizárólag a szerver által korábban eltárolt, hitelesített javaslatot alkalmazzuk.
    if not reply.plan_modification:
        is_save_request = bool(
            re.search(
                r"\b(r[oöő]gz[ií]t|ments?d|ment[eé]s|alkalmaz|v[aá]gjunk\s+bele|legyen\s+ez|k[eé]sz[ií]ts?d)\b",
                req.message,
                re.IGNORECASE,
            )
            or re.search(
                r"\b(r[oöő]gz[ií]tettem|elmentettem|mentettem)\b",
                reply.reply_text,
                re.IGNORECASE,
            )
        )
        if is_save_request:
            pending_mod = pending_plan_store.pop(user_id)
            if pending_mod is not None:
                reply.plan_modification = pending_mod

    # Ha az AI edzésterv-módosítást generált, új munkamenetben a PlanModificationService hajtja végre
    if reply.plan_modification:
        try:
            media = MediaUrls.from_request(request)
            skipped_exercises = PlanModificationService.apply(
                db=db,
                user_id=user_id,
                mod=reply.plan_modification,
                media=media,
                today_weekday=today_weekday,
            )
            if skipped_exercises:
                is_hu_note = req.language == "hu" or (
                    req.language is None and any(ord(c) > 127 for c in req.message)
                )
                skipped_str = ", ".join(sorted(set(skipped_exercises)))
                reply.reply_text = reply.reply_text.rstrip() + (
                    f"\n\n(Megjegyzés: ezek a gyakorlatok nincsenek a FitBase adatbázisban, ezért kimaradtak a tervből: {skipped_str}.)"
                    if is_hu_note
                    else f"\n\n(Note: these exercises are not in the FitBase library, so they were left out: {skipped_str}.)"
                )

            pending_plan_store.clear(user_id)

        except Exception as exc:
            db.rollback()
            logger.exception("Failed to apply plan modification: %s", exc)
            reply.plan_modification = None
            is_hu = req.language == "hu" or (req.language is None and any(ord(c) > 127 for c in req.message))
            if is_hu:
                reply.reply_text = (
                    "A kért edzésterv-módosítást nem sikerült elmenteni technikai ok miatt. "
                    "Az edzésterved változatlan maradt. Kérlek, próbáld újra, vagy pontosítsd a kérést!"
                )
            else:
                reply.reply_text = (
                    "Unable to apply the requested plan modification due to a technical issue. "
                    "Your workout plan remains unchanged. Please try again!"
                )
        finally:
            db.close()

    cleaned_reply, extracted_qr = extract_quick_replies_from_text(reply.reply_text)
    reply.reply_text = _clean_reply_text(cleaned_reply)
    if extracted_qr:
        reply.quick_replies = extracted_qr

    generic_old_replies = {
        "mutasd a részleteket!",
        "módosítsd a mai edzésem!",
        "mikor lesz a következő edzésem?",
        "show details",
        "modify today's workout",
        "when is my next workout?",
        "tetszik, vágjunk bele!",
        "cseréljünk le egy gyakorlatot!",
        "hogyan étkezzek ehhez?",
        "sounds good!",
        "modify an exercise",
        "nutrition tips?",
    }
    is_generic = (
        not reply.quick_replies
        or all(r.lower().strip() in generic_old_replies for r in reply.quick_replies)
    )
    is_specific_topic = bool(
        re.search(
            r"hol edzel|milyen eszköz|hány napot|kérdésekre válaszolj|mielőtt összeállítanám|fittségi szint|konditerem|kézisúlyzó|technika|lapocká|nyújtás|regeneráció|fehérje|táplálkoz|étrend|személyes fitbase edződ|kizárólag a sportban",
            reply.reply_text,
            re.IGNORECASE,
        )
        or re.search(
            r"új edzésterv|készíts.*terv|csinálj.*terv|új terv|technika|hogyan végezzem|fáradt|étkez",
            req.message,
            re.IGNORECASE,
        )
    )
    if is_generic and is_specific_topic:
        reply.quick_replies = resolve_contextual_quick_replies(
            reply.reply_text,
            req.message,
            req.language,
            user_context.get("preferences_and_notifications", {}).get("plan_structure"),
        )

    reply.quick_replies = _sanitize_quick_replies(reply.quick_replies)
    return reply
