"""Jamoa Telegram ID — boshqa nazorat botlari bilan bir xil ro'yxat."""

from __future__ import annotations

PULAT_TG_ID = 7987730795
CANONICAL_PULAT = "Rajabboev Pulat"
SHOXIJAXON_TG_ID = 6706402440
CANONICAL_SHOXIJAXON = "Ibodullaev Shoxijaxon"
OXUNJON_TG_ID = 8663341753

TUVALOV_FARRUX_TG_ID = PULAT_TG_ID
CANONICAL_TUVALOV = CANONICAL_PULAT
DAVLATBEK_ADMIN_ID = 1432810519
DEFAULT_GROUP_ID = -1001877019294

BUILTIN_ADMIN_IDS: frozenset[int] = frozenset({DAVLATBEK_ADMIN_ID})

TG_EMPLOYEE: dict[int, str] = {
    SHOXIJAXON_TG_ID: CANONICAL_SHOXIJAXON,
    OXUNJON_TG_ID: "Ravshanov Oxunjon",
    8547365654: "Ruziboev Sindor",
    6931958983: "Mustafoev Abdullo",
    6991673998: "Sagdullaev Yunus",
    5465963344: "Shernazarov Tolib",
    6001619806: "Samadov Tulqin",
    5732350707: "Toxirov Muslimbek",
    8440127425: "Ravshanov Ziyodullo",
    PULAT_TG_ID: CANONICAL_PULAT,
}

SHORT_NAME_TO_TG: dict[str, int] = {
    "ozod": SHOXIJAXON_TG_ID,
    "shoxi": SHOXIJAXON_TG_ID,
    "oxun": OXUNJON_TG_ID,
    "sindor": 8547365654,
    "abdullo": 6931958983,
    "tulqin": 6001619806,
    "tolib": 5465963344,
    "muslim": 5732350707,
    "ziyod": 8440127425,
    "pulat": PULAT_TG_ID,
    "farrux": PULAT_TG_ID,
}

LEGACY_SHORT_TO_FULL: dict[str, str] = {
    "ozod": CANONICAL_SHOXIJAXON,
    "shoxi": CANONICAL_SHOXIJAXON,
    "oxun": "Ravshanov Oxunjon",
    "sindor": "Ruziboev Sindor",
    "abdullo": "Mustafoev Abdullo",
    "tulqin": "Samadov Tulqin",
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
}

for _legacy, _canon in LEGACY_FULL_TO_CANONICAL.items():
    tid = FULL_NAME_TO_TG.get(_canon.lower())
    if tid:
        FULL_NAME_TO_TG.setdefault(_legacy, tid)


def builtin_team_ids() -> frozenset[int]:
    return frozenset(TG_EMPLOYEE.keys()) | BUILTIN_ADMIN_IDS


def is_team_member(telegram_id: int | None, *, extra_admin_ids: frozenset[int] | set[int] | None = None) -> bool:
    if not telegram_id:
        return False
    uid = int(telegram_id)
    if uid in builtin_team_ids():
        return True
    if extra_admin_ids and uid in extra_admin_ids:
        return True
    return False
