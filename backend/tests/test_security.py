# FitBase - Hitelesítési és adatbiztonsági egységtesztek
# Jelszóhashelés, JWT tokenkezelés és időzítéses támadások elleni védelem tesztelése

import os
import sys
import time
import unittest
from unittest.mock import patch
import uuid
from datetime import UTC, datetime, timedelta

#Backend gyökér hozzáadása az importokhoz
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# Teszt környezeti változók beállítása (legalább 32 karakteres titkos kulcs)
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "teszt-nagyon-hosszu-es-biztonsagos-titkos-kulcs-123456789")

import jwt
from pydantic import ValidationError
from app.config import Settings, get_settings
from app.security import (
    burn_password_check,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    generate_reset_code,
    hash_password,
    hash_refresh_token,
    hash_reset_code,
    password_needs_rehash,
    refresh_token_expiry,
    reset_code_expiry,
    verify_password,
)


class TestSecurityModule(unittest.TestCase):
   # Biztonsági modul:
   # Pozitív esetek (helyes jelszavak, érvényes tokenek)
   # Negatív tesztesetek (rossz jelszó, manipulált token, lejárt token).
    
    def setUp(self):
        self.user_id = uuid.uuid4()
        self.helyes_jelszo = "TitkosJelszo2026!"
        self.rossz_jelszo = "HibasJelszo123"

    #(Argon2 / Bcrypt)

    def test_01_jelszo_hasheles_es_ellenorzes_sikeres(self):
        #Helyes jelszó hashelése és sikeres visszaellenőrzése
        hash_eredmeny = hash_password(self.helyes_jelszo)
        self.assertTrue(hash_eredmeny.startswith("$argon2"))
        # Ellenőrizzük, hogy a helyes jelszóval átmegy az ellenőrzés
        self.assertTrue(verify_password(self.helyes_jelszo, hash_eredmeny))

    def test_02_hibas_jelszo_elutasitasa(self):
        #Rossz jelszó esetén kötelezően False-t kell kapnunk
        hash_eredmeny = hash_password(self.helyes_jelszo)
        self.assertFalse(verify_password(self.rossz_jelszo, hash_eredmeny))

    def test_03_ures_vagy_none_jelszohash_kezeles(self):
        #  Ha az adatbázisban None vagy üres string van hashként
        self.assertFalse(verify_password(self.helyes_jelszo, None))
        self.assertFalse(verify_password(self.helyes_jelszo, ""))
        self.assertFalse(verify_password("", None))

    def test_04_serult_jelszohash_formatum(self):
        #Ha a tárolt hash szintaktikailag sérült, nem dobhat kezeletlen kivételt
        rossz_hash = "$argon2id$v=19$m=65536,t=3,p=4$serult_ertek"
        self.assertFalse(verify_password(self.helyes_jelszo, rossz_hash))

    def test_05_rehash_szukseglet_ellenorzes(self):
        #Újrahashelés szükségességének felismerése
        friss_hash = hash_password(self.helyes_jelszo)
        self.assertFalse(password_needs_rehash(friss_hash))
        self.assertFalse(password_needs_rehash(None))
        # Régi bcrypt ($2a$) formátumnál automatikusan True-t kell adnia rehashre
        self.assertTrue(password_needs_rehash("$2b$12$e80e1yWnEa..."))

    #JWT token tesztek

    def test_06_access_token_generalas_es_dekodolas(self):
        #Érvényes JWT token generálása és az eredeti UUID visszanyerése
        token, lejarat_mp = create_access_token(self.user_id)
        self.assertIsInstance(token, str)
        self.assertGreater(lejarat_mp, 0)

        dekodolt_id = decode_access_token(token)
        self.assertEqual(dekodolt_id, self.user_id)

    def test_07_lejarat_access_token_elutasitasa(self):
        # Lejárt érvényességű tokent a rendszernek el kell utasítania
        settings = get_settings()
        multbeli_ido = datetime.now(UTC) - timedelta(minutes=10)
        lejart_payload = {
            "sub": str(self.user_id),
            "type": "access",
            "iat": multbeli_ido - timedelta(minutes=15),
            "exp": multbeli_ido,
        }
        lejart_token = jwt.encode(lejart_payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

        dekodolt_eredmeny = decode_access_token(lejart_token)
        self.assertIsNone(dekodolt_eredmeny, "A lejárt tokent el kellett volna utasítani!")

    def test_08_manipulalt_alairas_token_elutasitasa(self):
        #Aláírás-hamisítás: idegen titkos kulccsal aláírt token
        rossz_kulcs = "tampered-secret-key-that-does-not-match-at-all-12345"
        hamis_payload = {
            "sub": str(self.user_id),
            "type": "access",
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(hours=1),
        }
        hamis_token = jwt.encode(hamis_payload, rossz_kulcs, algorithm="HS256")

        dekodolt = decode_access_token(hamis_token)
        self.assertIsNone(dekodolt, "A hamisított kulcsú tokent el kellett volna dobni!")

    def test_09_nem_access_tipusu_token_elutasitasa(self):
        #Ha valaki refresh tokent vagy más típusú tokent próbál beküldeni access token helyett
        settings = get_settings()
        rossz_tipusu_payload = {
            "sub": str(self.user_id),
            "type": "refresh",  
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(hours=1),
        }
        rossz_tipusu_token = jwt.encode(
            rossz_tipusu_payload, settings.jwt_secret, algorithm=settings.jwt_algorithm
        )

        dekodolt = decode_access_token(rossz_tipusu_token)
        self.assertIsNone(dekodolt, "Nem 'access' típusú tokent tilos elfogadni!")

    def test_10_hibas_uuid_payloadban(self):
        #Ha a token 'sub' mezője nem érvényes UUID formátum
        settings = get_settings()
        rossz_uuid_payload = {
            "sub": "nem-egy-valos-uuid",
            "type": "access",
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(hours=1),
        }
        hibas_token = jwt.encode(
            rossz_uuid_payload, settings.jwt_secret, algorithm=settings.jwt_algorithm
        )

        dekodolt = decode_access_token(hibas_token)
        self.assertIsNone(dekodolt, "Érvénytelen UUID esetén None-nak kell visszatérnie!")

# Refresh és reset kod teszzt

    def test_11_refresh_token_generalas_es_sha256(self):
        # Véletlenszerű refresh token generálása és ellenőrző hash készítése
        token1 = generate_refresh_token()
        token2 = generate_refresh_token()
        self.assertNotEqual(token1, token2, "Két egymás után generált token nem lehet azonos!")
        self.assertGreater(len(token1), 30)

        # Hash ellenőrzése
        hash1 = hash_refresh_token(token1)
        self.assertEqual(len(hash1), 64, "SHA-256 hashnek pontosan 64 karakteres hexának kell lennie")
        self.assertEqual(hash1, hash_refresh_token(token1))

    def test_12_jelszo_visszaallito_kod_formátum(self):
        # 6 számjegyű visszaállító kód formátumának ellenőrzése
        kod = generate_reset_code()
        self.assertEqual(len(kod), 6)
        self.assertTrue(kod.isdigit(), "A kódnak csak számjegyeket szabad tartalmaznia!")

        # Hash és lejárati idő ellenőrzése
        kod_hash = hash_reset_code(kod)
        self.assertEqual(len(kod_hash), 64)
        lejarat = reset_code_expiry()
        self.assertGreater(lejarat, datetime.now(UTC))

    def test_13_timing_attack_vedelem_nem_omlik_ossze(self):
        #Dummy hash ellenőrzés futtatása (időzítéses támadások kivédése)
        try:
            burn_password_check("teszt_jelszo")
        except Exception as e:
            self.fail(f"A burn_password_check kivételt dobott: {e}")

    def test_14_hianyzo_jwt_secret_vagy_database_url_elutasitasa(self):
        # Ha hiányzik a JWT_SECRET vagy DATABASE_URL, a konfiguráció azonnal ValidationError-t dob
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValidationError):
                Settings(_env_file=None)

    def test_15_tul_rovid_jwt_secret_elutasitasa(self):
        # 32 karakternél rövidebb JWT titok elutasítása
        with self.assertRaises(ValidationError):
            Settings(
                jwt_secret="tul_rovid_kulcs",
                database_url="sqlite:///:memory:",
                _env_file=None,
            )


if __name__ == "__main__":
    unittest.main()
