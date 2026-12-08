"""Jamoa Telegram ID — boshqa nazorat botlari bilan bir xil ro'yxat."""

from __future__ import annotations

DAVRBEK_TG_ID = 6510829704
CANONICAL_DAVRBEK = "Davronov Davrbek"
ABDULLO_TG_ID = DAVRBEK_TG_ID
CANONICAL_ABDULLO = "Mustafoev Abdullo"
ABDULLO_LEGACY_TG_ID = ABDULLO_TG_ID
DIYORBEK_TG_ID = DIYORBEK_LEGACY_TG_ID = 5603088321
CANONICAL_DIYORBEK = "Zaynitdinov Diyorbek"

ASADBEK_TG_ID = 2051507685
CANONICAL_ASADBEK = "Rajabov Asadbek"
PULAT_TG_ID = ASADBEK_TG_ID
CANONICAL_PULAT = "Rajabboev Pulat"

SHUXRAT_TG_ID = 2053863653
CANONICAL_SHUXRAT = "Shodiboev Shuxrat"

SHOXIJAXON_TG_ID = 8922128075
CANONICAL_SHOXIJAXON = "Ibodullaev Shoxijaxon"
OXUNJON_TG_ID = 8663341753

TUVALOV_FARRUX_TG_ID = PULAT_TG_ID
CANONICAL_TUVALOV = CANONICAL_PULAT
DAVLATBEK_ADMIN_ID = 1432810519

YUNUS_TG_ID = 6991673998
CANONICAL_YUNUS = "Sagdullaev Yunus"
DAURBEK_TG_ID = 1800401851
CANONICAL_DAURBEK = "Anvarov Daurbek"
DILNOZA_TG_ID = 1174833646

LEGACY_TG_ID_MAP: dict[int, int] = {
    6706402440: SHOXIJAXON_TG_ID,
    924612402: SHOXIJAXON_TG_ID,
    7844168817: SHOXIJAXON_TG_ID,
    7703650930: ASADBEK_TG_ID,
    7987730795: ASADBEK_TG_ID,
    5412958249: OXUNJON_TG_ID,
    8547365654: DILNOZA_TG_ID,
    5603088321: DAVRBEK_TG_ID,
    6931958983: DAVRBEK_TG_ID,
    6001619806: DAURBEK_TG_ID,
}


def canonical_tg_id(telegram_id: int | None) -> int | None:
    if telegram_id is None:
        return None
    u = int(telegram_id)
    return LEGACY_TG_ID_MAP.get(u, u)
DEFAULT_GROUP_ID = -1001877019294

BUILTIN_ADMIN_IDS: frozenset[int] = frozenset({DAVLATBEK_ADMIN_ID})

TG_EMPLOYEE: dict[int, str] = {
    SHOXIJAXON_TG_ID: CANONICAL_SHOXIJAXON,
    OXUNJON_TG_ID: "Ravshanov Oxunjon",
    1174833646: "Azatova Dilnoza",
    DAVRBEK_TG_ID: CANONICAL_DAVRBEK,
    6991673998: "Sagdullaev Yunus",
    SHUXRAT_TG_ID: CANONICAL_SHUXRAT,
    5465963344: "Shernazarov Tolib",
    DAURBEK_TG_ID: CANONICAL_DAURBEK,
    5732350707: "Toxirov Muslimbek",
    8440127425: "Ravshanov Ziyodullo",
    ASADBEK_TG_ID: CANONICAL_ASADBEK,
}

SHORT_NAME_TO_TG: dict[str, int] = {
    "ozod": SHOXIJAXON_TG_ID,
    "shoxi": SHOXIJAXON_TG_ID,
    "oxun": OXUNJON_TG_ID,
    "sindor": 1174833646,
    "dilnoza": 1174833646,
    "abdullo": DAVRBEK_TG_ID,
    "diyorbek": DIYORBEK_TG_ID,
    "davrbek": DAVRBEK_TG_ID,
    "asadbek": ASADBEK_TG_ID,
    "tulqin": DAURBEK_TG_ID,
    "daurbek": DAURBEK_TG_ID,
    "tolib": 5465963344,
    "muslim": 5732350707,
    "ziyod": 8440127425,
    "pulat": ASADBEK_TG_ID,
    "farrux": ASADBEK_TG_ID,
    "shuxrat": SHUXRAT_TG_ID,
    "yunus": 6991673998,
}

LEGACY_SHORT_TO_FULL: dict[str, str] = {
    "ozod": CANONICAL_SHOXIJAXON,
    "shoxi": CANONICAL_SHOXIJAXON,
    "oxun": "Ravshanov Oxunjon",
    "sindor": "Azatova Dilnoza",
    "dilnoza": "Azatova Dilnoza",
    "abdullo": CANONICAL_DAVRBEK,
    "davrbek": CANONICAL_DAVRBEK,
    "asadbek": CANONICAL_ASADBEK,
    "diyorbek": CANONICAL_DIYORBEK,
    "tulqin": CANONICAL_DAURBEK,
    "daurbek": CANONICAL_DAURBEK,
    "tolib": "Shernazarov Tolib",
    "muslim": "Toxirov Muslimbek",
    "ziyod": "Ravshanov Ziyodullo",
    "pulat": CANONICAL_PULAT,
    "farrux": CANONICAL_PULAT,
}

FULL_NAME_TO_TG: dict[str, int] = {name.lower(): tg for tg, name in TG_EMPLOYEE.items()}

# Ishdan ketgan / almashtirilgan to'liq ismlar → joriy xodim
LEGACY_FULL_TO_CANONICAL: dict[str, str] = {
    "ergashev ozodbek": CANONICAL_SHOXIJAXON,
    "ozodbek": CANONICAL_SHOXIJAXON,
    "yadullaev umid": CANONICAL_SHOXIJAXON,
    "yadullaev umidjon": CANONICAL_SHOXIJAXON,
    "ядуллаев умид": CANONICAL_SHOXIJAXON,
    "ядуллаев умиджон": CANONICAL_SHOXIJAXON,
    "tuvalov farrux": CANONICAL_PULAT,
    "тувалов фаррух": CANONICAL_PULAT,
    "тувалов farrux": CANONICAL_PULAT,
    "ruziboev sindor": "Azatova Dilnoza",
    "ruziboev sindorbek": "Azatova Dilnoza",
    "sindorbek": "Azatova Dilnoza",
    "azatova dilnoza": "Azatova Dilnoza",
    "mustafoev abdullo": CANONICAL_DAVRBEK,
    "abdullo mustafoyev": CANONICAL_DAVRBEK,
    "mustafoyev abdullo": CANONICAL_DAVRBEK,
    "davronov davrbek": CANONICAL_DAVRBEK,
    "rajabov asadbek": CANONICAL_ASADBEK,
    "rajabboev pulat": CANONICAL_PULAT,
    "zaynitdinov diyorbek": CANONICAL_DIYORBEK,
    "samadov tulqin": CANONICAL_DAURBEK,
    "anvarov daurbek": CANONICAL_DAURBEK,
}

for _legacy, _canon in LEGACY_FULL_TO_CANONICAL.items():
    tid = FULL_NAME_TO_TG.get(_canon.lower())
    if tid:
        FULL_NAME_TO_TG.setdefault(_legacy, tid)


def builtin_team_ids() -> frozenset[int]:
    return frozenset(TG_EMPLOYEE.keys()) | frozenset(LEGACY_TG_ID_MAP.keys()) | BUILTIN_ADMIN_IDS


def is_team_member(telegram_id: int | None, *, extra_admin_ids: frozenset[int] | set[int] | None = None) -> bool:
    if not telegram_id:
        return False
    uid = int(telegram_id)
    canon = canonical_tg_id(uid)
    if uid in builtin_team_ids() or (canon is not None and canon in TG_EMPLOYEE):
        return True
    if extra_admin_ids and uid in extra_admin_ids:
        return True
    return False


def operator_display_name(tg_id: int, full_name: str | None = None) -> str:
    u = int(tg_id)
    if u in TG_EMPLOYEE:
        return TG_EMPLOYEE[u]
    canon = canonical_tg_id(u)
    if canon and canon in TG_EMPLOYEE:
        return TG_EMPLOYEE[canon]
    legacy = LEGACY_FULL_TO_CANONICAL.get((full_name or "").strip().lower())
    if legacy:
        tid = FULL_NAME_TO_TG.get(legacy.lower())
        if tid and tid in TG_EMPLOYEE:
            return TG_EMPLOYEE[tid]
    if full_name and full_name.strip():
        return full_name.strip()
    return f"ID {tg_id}"
