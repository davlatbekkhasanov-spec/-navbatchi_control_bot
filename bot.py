"""
Navbatchi — Omborxona navbatchilik Telegram boti.

Ombor tozaligi bo'yicha navbatchi xodimlarni boshqarish,
foto-hisobot yig'ish, rahbar tasdiqlashi va oylik reyting.
"""

import asyncio
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    ErrorEvent,
    InputMediaPhoto,
    Message,
)

import config
import database as db
import keyboards as kb
from access_middleware import TeamAccessMiddleware
from persist_data import bootstrap_persistence, persistence_status_line
from hub_summary import compact_hub_summary, parse_hub_summary
from yordamchi_push import (
    fetch_hub_navbatchi_summary,
    hub_status_line,
    push_session_end_background,
    push_session_start_background,
    push_to_yordamchi_hub,
    push_to_yordamchi_hub_background,
)

# ─── Logging ─────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("navbatchi")

# Toshkent vaqti (UTC+5)
TZ_TASHKENT = timezone(timedelta(hours=5))

# ─── FSM holatlari ───────────────────────────────────────────────────────────
class ReportStates(StatesGroup):
    waiting_before = State()   # OLDIN rasmlar kutilmoqda
    waiting_after = State()    # KEYIN rasmlar kutilmoqda
    collecting_after = State() # KEYIN rasmlar yig'ilmoqda (ixtiyoriy)


class ComplaintStates(StatesGroup):
    collecting_photos = State()


# ─── Router ──────────────────────────────────────────────────────────────────
router = Router()


@router.errors()
async def global_error_handler(event: ErrorEvent) -> bool:
    """Kutilmagan xatolarni ushlash — bot crash bo'lmasin."""
    logger.exception("Handler xatosi: %s", event.exception)
    update = event.update
    try:
        if update.message:
            await update.message.answer("❌ Произошла ошибка. Попробуйте ещё раз.")
        elif update.callback_query:
            await update.callback_query.answer("❌ Ошибка!", show_alert=True)
    except Exception:
        pass
    return True


def is_admin(user_id: int) -> bool:
    return user_id in config.ADMIN_IDS


async def register_group_chat(bot: Bot, chat_id: int, chat_title: str | None = None) -> None:
    """Guruh chat ID ni bazaga saqlash va adminlarga xabar."""
    db.set_setting("group_chat_id", str(chat_id))
    title = chat_title or str(chat_id)
    logger.info("Guruh ulandi: %s (%s)", title, chat_id)
    for admin_id in config.ADMIN_IDS:
        try:
            await bot.send_message(
                admin_id,
                f"✅ Группа подключена!\n📢 <b>{title}</b>\n🆔 <code>{chat_id}</code>",
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error("Admin %s ga guruh xabari xatosi: %s", admin_id, e)


def now_tashkent() -> datetime:
    return datetime.now(TZ_TASHKENT)


def today_str() -> str:
    return now_tashkent().date().isoformat()


def format_time(iso_str: str | None) -> str:
    """ISO vaqtni o'qilishi oson formatga."""
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%H:%M")
    except ValueError:
        return iso_str


def status_emoji(status: str) -> str:
    mapping = {
        "started": "🔄",
        "submitted": "📨",
        "accepted": "✅",
        "rejected": "❌",
        "need_redo": "⚠️",
        "no_report": "🚫",
    }
    return mapping.get(status, "⏳")


def status_text(status: str) -> str:
    mapping = {
        "started": "начато",
        "submitted": "отправлено",
        "accepted": "принято",
        "rejected": "отклонено",
        "need_redo": "повторная уборка",
        "no_report": "нет отчёта",
    }
    return mapping.get(status, "ожидание")


def is_employee_on_duty(employee: dict) -> bool:
    """Xodim bugun reja bo'yicha navbatchilikda bormi?"""
    group, duty_employees = db.get_today_duty_employees()
    if not group:
        return False
    return any(e["id"] == employee["id"] for e in duty_employees)


def can_employee_work(employee: dict | None, *, submitted: bool) -> bool:
    """Jamoa xodimi bugun ish boshlash/yuborish huquqiga ega (ixtiyoriy ham)."""
    if not employee:
        return False
    return not submitted


def calculate_submit_score(before_count: int, after_count: int) -> int:
    """Hisobot yuborilganda ball hisoblash."""
    score = 0
    if before_count > 0:
        score += config.SCORE_BEFORE_PHOTO
    if after_count > 0:
        score += after_count * config.SCORE_AFTER_PHOTO
    # Vaqtida yuborilgan (kechki hisobotdan oldin)
    score += config.SCORE_ON_TIME
    return score


async def try_restore_report_from_hub(employee: dict, group_id: int, day: str) -> dict | None:
    """Hub da qabul qilingan hisobot bo'lsa, bazaga tiklash."""
    tg = employee.get("telegram_user_id")
    if not tg:
        return None
    summary = await fetch_hub_navbatchi_summary(tg_id=int(tg), day_iso=day)
    if not summary:
        return None
    parsed = parse_hub_summary(summary)
    if not parsed or parsed["score"] <= 0:
        return None
    if parsed["status"] not in ("accepted", "submitted"):
        return None
    restored = db.restore_accepted_report(
        employee["id"],
        group_id,
        day,
        before_count=parsed["before"],
        after_count=parsed["after"],
        score=parsed["score"],
    )
    if restored:
        logger.info(
            "Hub dan tiklandi: %s ball=%s",
            employee.get("full_name"),
            parsed["score"],
        )
    return restored


async def reconcile_today_reports_from_hub() -> int:
    """Bugun noto'g'ri no_report yoki yo'q yozuvlarni hub dan tiklash."""
    today = today_str()
    group, employees = db.get_today_duty_employees()
    if not group:
        return 0
    fixed = 0
    for e in employees:
        report = db.get_report(e["id"], today)
        if report and report["status"] in ("accepted", "submitted"):
            continue
        restored = await try_restore_report_from_hub(e, group["id"], today)
        if restored:
            fixed += 1
    return fixed


# Admin qo'lda tiklash (hub ishlamasa)
KNOWN_REPORT_FIXES: dict[str, dict[str, dict[str, int]]] = {
    "2026-08-24": {
        "Mustafoev Abdullo": {"score": 290, "before_count": 13, "after_count": 10},
    },
}


async def restore_report_manual(
    full_name: str,
    day: str,
    *,
    score: int,
    before_count: int,
    after_count: int,
) -> dict | None:
    """Admin: hisobotni qo'lda tiklash va hub ga yuborish."""
    employee = db.find_employee_by_name(full_name)
    if not employee:
        return None
    group = db.get_group_by_id(employee["group_id"])
    if not group:
        return None
    restored = db.restore_accepted_report(
        employee["id"],
        group["id"],
        day,
        before_count=before_count,
        after_count=after_count,
        score=score,
    )
    if restored and employee.get("telegram_user_id"):
        await push_report_hub(restored, day=day)
    return restored


async def apply_known_report_fixes(day: str | None = None) -> int:
    """Ma'lum kunlar uchun qo'lda belgilangan hisobotlarni tiklash."""
    target_day = day or today_str()
    fixes = KNOWN_REPORT_FIXES.get(target_day, {})
    if not fixes:
        return 0
    applied = 0
    for full_name, params in fixes.items():
        report = db.get_report_by_employee_name(full_name, target_day)
        if report and report["status"] in ("accepted", "submitted"):
            continue
        restored = await restore_report_manual(full_name, target_day, **params)
        if restored:
            applied += 1
            logger.info("Qo'lda tiklandi: %s ball=%s", full_name, params["score"])
    return applied


async def push_report_hub(report: dict, *, day: str | None = None) -> tuple[bool, str]:
    """Kunlik hisobot ballini yordamchi hub ga yuborish."""
    employee = db.get_employee_by_id(report["employee_id"])
    if not employee or not employee.get("telegram_user_id"):
        return False, "tg_id yo'q"
    summary = compact_hub_summary(
        score=int(report.get("score") or 0),
        status=str(report.get("status") or "unknown"),
        before=int(report.get("before_count") or 0),
        after=int(report.get("after_count") or 0),
    )
    return await push_to_yordamchi_hub(
        tg_id=int(employee["telegram_user_id"]),
        bot_key="navbatchi",
        summary=summary,
        day_iso=day or report.get("date") or today_str(),
    )


async def replay_today_hub_reports() -> int:
    """Bugungi hisobotlarni hub ga qayta yuborish (restartdan keyin)."""
    today = today_str()
    pushed = 0
    for report in db.get_today_reports(today):
        if report.get("status") not in ("accepted", "no_report"):
            continue
        try:
            ok, _ = await push_report_hub(report, day=today)
            if ok:
                pushed += 1
        except Exception as e:
            logger.warning("Hub replay xato report=%s: %s", report.get("id"), e)
    return pushed


async def replay_today_work_reports_to_groups(bot: Bot) -> int:
    """Bugungi qabul qilingan ish hisobotlarini guruh(lar)ga yuborish."""
    today = today_str()
    sent = 0
    for report in db.get_today_reports(today):
        if report.get("status") not in ("accepted", "submitted"):
            continue
        employee = db.get_employee_by_id(report["employee_id"])
        if not employee:
            continue
        try:
            ok, err = await send_work_report_to_groups(bot, employee, report)
            if ok:
                sent += 1
                logger.info("Guruh replay OK: %s", employee.get("full_name"))
            else:
                logger.warning("Guruh replay FAIL %s: %s", employee.get("full_name"), err)
            await asyncio.sleep(0.4)
        except Exception as e:
            logger.warning("Guruh replay xato report=%s: %s", report.get("id"), e)
    return sent


# ─── Yordamchi funksiyalar ───────────────────────────────────────────────────

async def get_employee_context(user_id: int) -> tuple[dict | None, dict | None, list[dict], dict | None]:
    """Xodim, guruh, bugungi navbatchilar va hisobot."""
    employee = db.get_employee_by_telegram_id(user_id)
    group, duty_employees = db.get_today_duty_employees()
    report = None
    if employee:
        report = db.get_report(employee["id"], today_str())
    return employee, group, duty_employees, report


def get_employee_state(user_id: int) -> dict:
    """Xodim holati — menyu logikasi uchun."""
    employee = db.get_employee_by_telegram_id(user_id)
    if not employee:
        return {
            "employee": None,
            "on_duty": False,
            "can_work": False,
            "has_started": False,
            "submitted": False,
            "report": None,
        }
    on_duty = is_employee_on_duty(employee)
    if is_admin(user_id):
        on_duty = True
    report = db.get_report(employee["id"], today_str())
    has_started = bool(report and report["status"] == "started")
    submitted = bool(
        report and report["status"] in ("submitted", "accepted")
    )
    can_work = can_employee_work(employee, submitted=submitted)
    return {
        "employee": employee,
        "on_duty": on_duty,
        "can_work": can_work,
        "has_started": has_started,
        "submitted": submitted,
        "report": report,
    }


async def _send_menu(message: Message, text: str, markup) -> None:
    """Inline menyu yuborish."""
    await message.answer(text, parse_mode="HTML", reply_markup=markup)


async def _edit_or_send_menu(callback: CallbackQuery, text: str, markup) -> None:
    """Callback da menyu yangilash."""
    try:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=markup)
    except Exception:
        await callback.message.answer(text, parse_mode="HTML", reply_markup=markup)


async def open_admin_home(message: Message) -> None:
    await message.answer(
        kb.ADMIN_MAIN_TEXT + f"\n\n🔖 Versiya: <b>{config.BOT_VERSION}</b>",
        parse_mode="HTML",
        reply_markup=kb.admin_reply_keyboard(),
    )


async def open_admin_duty_work(message: Message) -> None:
    """Admin — navbatchi ish jarayonini sinash."""
    db.ensure_admin_demo_employee(message.from_user.id)
    state = get_employee_state(message.from_user.id)
    emp = state["employee"]
    text = (
        "🧹 <b>Работа дежурного</b> (тестовый режим)\n\n"
        f"👤 Профиль: <b>{emp['full_name']}</b>\n"
        "Кнопки ниже работают так же, как у сотрудников."
    )
    if state["submitted"]:
        text += "\n\n✅ Сегодняшний отчёт уже отправлен."
    elif state["has_started"]:
        text += "\n\n🔄 Процесс работы продолжается."
    else:
        text += "\n\n▶️ Нажмите «Начать работу»."
    await message.answer(
        text,
        parse_mode="HTML",
        reply_markup=kb.employee_duty_reply_keyboard(
            has_started=state["has_started"],
            submitted=state["submitted"],
        ),
    )


async def send_my_status(message: Message) -> None:
    """Xodim yoki admin — bugungi holat."""
    user_id = message.from_user.id
    if is_admin(user_id):
        db.ensure_admin_demo_employee(user_id)
    st = get_employee_state(user_id)
    if not st["employee"]:
        await message.answer("❌ Профиль не найден.")
        return
    emp = st["employee"]
    r = st["report"]
    if not r:
        txt = f"📋 <b>{emp['full_name']}</b>\n\n⏳ Сегодня работа ещё не начата."
    else:
        txt = (
            f"📋 <b>{emp['full_name']}</b>\n\n"
            f"Статус: {status_emoji(r['status'])} <b>{status_text(r['status'])}</b>\n"
            f"📷 ДО: {r['before_count']} | ПОСЛЕ: {r['after_count']}\n"
            f"⭐ Баллы: {r['score']}"
        )
    markup = (
        kb.admin_reply_keyboard()
        if is_admin(user_id)
        else kb.employee_duty_reply_keyboard(
            has_started=st["has_started"],
            submitted=st["submitted"],
        )
    )
    await message.answer(txt, parse_mode="HTML", reply_markup=markup)


async def open_employee_home(message: Message, state: dict) -> None:
    emp = state["employee"]
    if state["has_started"]:
        reply_markup = kb.work_reply_keyboard()
    elif state["can_work"]:
        reply_markup = kb.reply_base_keyboard([kb.BTN_WORK_START])
    else:
        reply_markup = kb.reply_base_keyboard()

    await message.answer(
        f"👋 <b>{emp['full_name']}</b>",
        parse_mode="HTML",
        reply_markup=reply_markup,
    )
    text = kb.EMP_MAIN_TEXT
    if state["on_duty"] and not state["submitted"]:
        text += "\n\n✅ Сегодня вы <b>дежурный</b>."
    elif state["can_work"] and not state["on_duty"]:
        text += (
            "\n\nℹ️ Сегодня по графику вы <b>не</b> дежурный.\n"
            "🙋 Но можете сделать <b>добровольную</b> уборку."
        )
    elif not state["can_work"]:
        text += "\n\n✅ Сегодняшний отчёт уже отправлен."
    await _send_menu(
        message,
        text,
        kb.employee_main_inline(
            can_work=state["can_work"],
            has_started=state["has_started"],
            submitted=state["submitted"],
        ),
    )


async def _do_start_work(message: Message, state: FSMContext) -> None:
    """Ishni boshlash — umumiy logika."""
    user_id = message.from_user.id
    admin_user = is_admin(user_id)
    if admin_user:
        db.ensure_admin_demo_employee(user_id)
    employee = db.get_employee_by_telegram_id(user_id)
    if not employee:
        await message.answer("❌ Сначала выберите себя (/start).")
        return

    today = today_str()
    existing = db.get_report(employee["id"], today)
    if existing:
        if existing["status"] in ("submitted", "accepted"):
            await message.answer("✅ Вы уже отправили отчёт сегодня.")
            return
        if existing["status"] == "started":
            markup = kb.employee_duty_reply_keyboard(has_started=True)
            await message.answer(
                "🔄 Работа уже начата. Отправьте фото.",
                reply_markup=markup,
            )
            if not admin_user:
                await _send_menu(message, kb.EMP_WORK_TEXT, kb.employee_work_inline())
            return

    scheduled = is_employee_on_duty(employee)
    if scheduled:
        group, _ = db.get_today_duty_employees()
    else:
        group = db.get_group_by_id(employee["group_id"])
    if not group:
        if admin_user:
            group = db.get_group_by_id(employee["group_id"])
        if not group:
            await message.answer("❌ Группа дежурства не найдена.")
            return

    report = db.create_report(employee["id"], group["id"], today)
    await state.set_state(ReportStates.waiting_before)
    await state.update_data(report_id=report["id"])

    tg_id = int(employee.get("telegram_user_id") or user_id)
    push_session_start_background(
        tg_id=tg_id,
        bot_key="navbatchi",
        user_name=employee.get("full_name") or "",
        activity_type="navbatchi",
        metadata={"report_id": int(report["id"])},
    )

    markup = kb.employee_duty_reply_keyboard(has_started=True)
    start_label = "▶️ Работа начата!" if scheduled else "▶️ Добровольная работа начата!"
    await message.answer(
        f"{start_label} ⏰ {format_time(report['start_time'])}\n\n"
        "📸 Сначала отправьте фото <b>ДО</b>.",
        parse_mode="HTML",
        reply_markup=markup,
    )
    if not admin_user:
        await _send_menu(message, kb.EMP_WORK_TEXT, kb.employee_work_inline())


async def build_complaint_message() -> tuple[str, list[dict], dict | None]:
    """Shikoyat matni va bugungi navbatchilar."""
    today = now_tashkent()
    group, employees = db.get_today_duty_employees()
    day_name = config.DAY_NAMES_UZ_CAP[today.weekday()]
    if employees:
        names_block = "\n".join(f"  • <b>{e['full_name']}</b>" for e in employees)
    else:
        names_block = "  • <i>Сегодня дежурства нет</i>"
    text = (
        "⚠️ <b>ЖАЛОБА</b>\n\n"
        f"📅 {day_name}, {today.strftime('%d.%m.%Y')}\n"
        f"👥 Группа: <b>{group['name'] if group else '—'}</b>\n\n"
        f"👤 <b>Сегодняшние дежурные:</b>\n{names_block}\n\n"
        "📸 Качество уборки неудовлетворительное — найдены проблемные места."
    )
    return text, employees, group


async def send_complaint(bot: Bot, photo_ids: list[str]) -> tuple[bool, str]:
    """Shikoyatni guruhga va navbatchilarga yuborish."""
    text, employees, _group = await build_complaint_message()
    group_ids = db.all_group_chat_ids()
    sent_any = False

    for group_chat_id in group_ids:
        try:
            await bot.send_message(group_chat_id, text, parse_mode="HTML")
            sent_any = True
            for i in range(0, len(photo_ids), 10):
                chunk = photo_ids[i : i + 10]
                media = []
                for j, fid in enumerate(chunk):
                    cap = "📷 Фото жалобы" if j == 0 and i == 0 else None
                    media.append(
                        InputMediaPhoto(media=fid, caption=cap)
                        if cap
                        else InputMediaPhoto(media=fid)
                    )
                await bot.send_media_group(group_chat_id, media=media)
        except Exception as e:
            logger.error("Guruhga shikoyat yuborishda xato (%s): %s", group_chat_id, e)

    notify_text = text + "\n\n⚠️ Пожалуйста, устраните как можно скорее!"
    for emp in employees:
        tg_id = emp.get("telegram_user_id")
        if not tg_id:
            continue
        try:
            await bot.send_message(tg_id, notify_text, parse_mode="HTML")
            sent_any = True
            if photo_ids:
                for i in range(0, len(photo_ids), 10):
                    chunk = photo_ids[i : i + 10]
                    media = [
                        InputMediaPhoto(media=fid) for fid in chunk
                    ]
                    await bot.send_media_group(tg_id, media=media)
        except Exception as e:
            logger.error("Xodim %s ga shikoyat xatosi: %s", emp["full_name"], e)

    if sent_any:
        return True, "✅ Жалоба отправлена!"
    if not group_ids and not any(e.get("telegram_user_id") for e in employees):
        return False, "❌ Группа не подключена, дежурных в боте нет."
    return False, "❌ Жалоба не отправлена. Проверьте группу или сотрудников."


def build_work_report_message(employee: dict, report: dict) -> str:
    """Navbatchi kunlik ish hisoboti — guruh matni."""
    today = now_tashkent()
    day_name = config.DAY_NAMES_UZ_CAP[today.weekday()]
    submit_t = format_time(report.get("submit_time") or report.get("start_time"))
    report_group = db.get_group_by_id(report.get("group_id") or employee["group_id"])
    gname = report_group["name"] if report_group else "—"
    voluntary = not is_employee_on_duty(employee)
    voluntary_line = "\n🙋 <i>Добровольное дежурство</i>" if voluntary else ""
    return (
        "🧹 <b>ОТЧЁТ ДЕЖУРНОГО</b>\n\n"
        f"👤 <b>{employee['full_name']}</b>{voluntary_line}\n"
        f"📅 {day_name}, {today.strftime('%d.%m.%Y')}  ⏰ {submit_t}\n"
        f"👥 Группа: <b>{gname}</b>\n\n"
        f"📷 ДО: <b>{report.get('before_count') or 0}</b>\n"
        f"📷 ПОСЛЕ: <b>{report.get('after_count') or 0}</b>\n"
        f"⭐ Баллы: <b>{report.get('score') or 0}</b>"
    )


async def send_work_report_to_groups(
    bot: Bot, employee: dict, report: dict
) -> tuple[bool, str]:
    """Xodim hisobotini barcha ulangan guruhlarga yuborish."""
    group_ids = db.all_group_chat_ids()
    if not group_ids:
        return False, "Группа не подключена (/setgroup или GROUP_CHAT_ID)"

    text = build_work_report_message(employee, report)
    photos = db.get_report_photos(report["id"])
    before_ids = [p["photo_file_id"] for p in photos if p["photo_type"] == "before"]
    after_ids = [p["photo_file_id"] for p in photos if p["photo_type"] == "after"]

    sent_any = False
    last_err = ""
    for gid in group_ids:
        try:
            await bot.send_message(gid, text, parse_mode="HTML")
            sent_any = True
            for label, ids in (("📷 ДО", before_ids), ("📷 ПОСЛЕ", after_ids)):
                if not ids:
                    continue
                for i in range(0, len(ids), 10):
                    chunk = ids[i : i + 10]
                    media = []
                    for j, fid in enumerate(chunk):
                        cap = f"{label} ({len(ids)})" if j == 0 and i == 0 else None
                        media.append(
                            InputMediaPhoto(media=fid, caption=cap)
                            if cap
                            else InputMediaPhoto(media=fid)
                        )
                    await bot.send_media_group(gid, media=media)
        except Exception as e:
            last_err = str(e)[:120]
            logger.error("Guruhga hisobot yuborish xatosi (%s): %s", gid, e)

    if sent_any:
        return True, ""
    return False, last_err or "не удалось отправить"


# ─── /start va yordam ────────────────────────────────────────────────────────

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    try:
        await state.clear()
        user_id = message.from_user.id

        if is_admin(user_id):
            await open_admin_home(message)
            return

        employee, group, duty_employees, report = await get_employee_context(user_id)

        if not employee:
            roster = db.get_all_employees()
            if roster:
                await message.answer(
                    "👋 Здравствуйте!\n\n"
                    "🧹 Добро пожаловать в бот <b>дежурного</b>.\n"
                    "Пожалуйста, выберите себя:",
                    parse_mode="HTML",
                    reply_markup=kb.employee_select_keyboard(roster),
                )
            else:
                await message.answer(
                    "👋 Здравствуйте!\n\n"
                    "🧹 Список сотрудников не найден.\n"
                    "Обратитесь к администратору.",
                    reply_markup=kb.reply_base_keyboard(),
                )
            return

        await open_employee_home(message, get_employee_state(user_id))
    except Exception as e:
        logger.exception("/start xatosi: %s", e)
        await message.answer("❌ Произошла ошибка. Отправьте /start ещё раз.")


@router.callback_query(F.data.startswith("link:"))
async def link_employee(callback: CallbackQuery) -> None:
    """Xodimni Telegram akkauntiga bog'lash."""
    employee_id = int(callback.data.split(":")[1])
    employee = db.get_employee_by_id(employee_id)
    if not employee:
        await callback.answer("Сотрудник не найден!", show_alert=True)
        return

    db.link_employee_telegram(employee_id, callback.from_user.id)
    await callback.answer(f"✅ Привязано как {employee['full_name']}!")
    await callback.message.edit_text(
        f"✅ Вы зарегистрированы как <b>{employee['full_name']}</b>.",
        parse_mode="HTML",
    )

    await callback.message.answer("📋 Пользуйтесь меню:", reply_markup=kb.reply_base_keyboard())
    await open_employee_home(callback.message, get_employee_state(callback.from_user.id))


@router.message(F.text.in_(kb.texts(kb.BTN_HOME)))
async def btn_home_menu(message: Message, state: FSMContext) -> None:
    """Bosh menyu — admin yoki xodim ichki menyusi."""
    await state.clear()
    user_id = message.from_user.id
    if is_admin(user_id):
        await open_admin_home(message)
        return
    emp_state = get_employee_state(user_id)
    if not emp_state["employee"]:
        await message.answer("❌ Сначала зарегистрируйтесь через /start.")
        return
    await open_employee_home(message, emp_state)


@router.message(F.text.in_(kb.texts(kb.BTN_ADMIN_DUTY)))
async def reply_admin_duty(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        kb.ADMIN_DUTY_TEXT,
        parse_mode="HTML",
        reply_markup=kb.admin_duty_reply_keyboard(),
    )


@router.message(F.text.in_(kb.texts(kb.BTN_ADMIN_REPORTS)))
async def reply_admin_reports(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        kb.ADMIN_REPORTS_TEXT,
        parse_mode="HTML",
        reply_markup=kb.admin_reports_reply_keyboard(),
    )


@router.message(F.text.in_(kb.texts(kb.BTN_ADMIN_INFO)))
async def reply_admin_info(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        kb.ADMIN_INFO_TEXT,
        parse_mode="HTML",
        reply_markup=kb.admin_info_reply_keyboard(),
    )


@router.message(F.text.in_(kb.texts(kb.BTN_ADMIN_HELP)))
async def reply_admin_help(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        _help_text(True),
        parse_mode="HTML",
        reply_markup=kb.admin_reply_keyboard(),
    )


@router.message(F.text.in_(kb.texts(kb.BTN_MY_DUTY)))
async def reply_admin_my_duty(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await open_admin_duty_work(message)


@router.message(F.text.in_(kb.texts(kb.BTN_MY_STATUS)))
async def reply_my_status(message: Message) -> None:
    await send_my_status(message)


@router.message(F.text.in_(kb.texts(kb.BTN_TODAY_VIEW)))
async def reply_today_view(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        build_morning_message(),
        parse_mode="HTML",
        reply_markup=kb.admin_duty_reply_keyboard(),
    )


@router.message(F.text.in_(kb.texts(kb.BTN_TODAY_SEND)))
async def reply_today_send(message: Message, bot: Bot) -> None:
    if not is_admin(message.from_user.id):
        return
    ok = await send_duty_list_to_group(bot, manual=True)
    if ok:
        await message.answer(
            "✅ Список дежурных отправлен в группу!",
            reply_markup=kb.admin_duty_reply_keyboard(),
        )
    else:
        await message.answer(
            "❌ Группа не подключена. Отправьте /setgroup в группе.",
            reply_markup=kb.admin_duty_reply_keyboard(),
        )


@router.message(F.text.in_(kb.texts(kb.BTN_REPORT_TODAY)))
async def reply_report_today(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        build_evening_message(),
        parse_mode="HTML",
        reply_markup=kb.admin_reports_reply_keyboard(),
    )


@router.message(F.text.in_(kb.texts(kb.BTN_RATING)))
async def reply_rating(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    now = now_tashkent()
    ratings = db.get_monthly_rating(now.year, now.month)
    lines = [f"🏆 <b>Месячный рейтинг — {now.strftime('%B %Y')}</b>\n"]
    for i, r in enumerate(ratings, 1):
        medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
        lines.append(f"{medal} <b>{r['full_name']}</b> ({r['group_name']}) — {r['total_score']} баллов")
    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=kb.admin_reports_reply_keyboard(),
    )


@router.message(F.text.in_(kb.texts(kb.BTN_EMPLOYEES)))
async def reply_employees(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    employees = db.get_all_employees()
    lines = ["👥 <b>Список сотрудников</b>\n"]
    for e in employees:
        rest = config.DAY_NAMES_UZ_CAP[e["rest_day"]]
        lines.append(f"• <b>{e['full_name']}</b> — {e['group_name']}, выходной: {rest}")
    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=kb.admin_info_reply_keyboard(),
    )


@router.message(F.text.in_(kb.texts(kb.BTN_GROUPS)))
async def reply_groups(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    groups = db.get_all_groups()
    lines = ["🗂️ <b>Группы дежурства</b>\n"]
    for g in groups:
        days = ", ".join(config.DAY_NAMES_UZ_CAP[d] for d in g["duty_days_list"])
        emps = db.get_employees_by_group(g["id"])
        names = ", ".join(e["full_name"] for e in emps)
        lines.append(f"\n<b>{g['name']}</b>\n📅 {days}\n👤 {names}")
    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=kb.admin_info_reply_keyboard(),
    )


def _help_text(is_admin_user: bool) -> str:
    text = (
        "ℹ️ <b>Помощь</b>\n\n"
        "🧹 <b>Дежурный</b> — бот чистоты склада.\n\n"
        "<b>Порядок дежурства:</b>\n"
        "1️⃣ Начать работу\n"
        "2️⃣ Фото ДО (обязательно)\n"
        "3️⃣ Фото ПОСЛЕ (по желанию)\n"
        "4️⃣ Отправить отчёт\n\n"
        "🙋 Даже в день, когда вы не дежурный по графику, сотрудники команды "
        "могут сделать <b>добровольную</b> уборку.\n\n"
        "<b>Система баллов:</b>\n"
        f"• Вовремя: +{config.SCORE_ON_TIME} | ДО: +{config.SCORE_BEFORE_PHOTO}\n"
        f"• ПОСЛЕ: каждое фото +{config.SCORE_AFTER_PHOTO} | Автопринятие: +{config.SCORE_ACCEPTED}\n"
        f"• Нет отчёта: {config.SCORE_NO_REPORT}"
    )
    if is_admin_user:
        text += (
            "\n\n<b>Разделы админа:</b>\n"
            "📋 Дежурство — список и отправка в группу\n"
            "📊 Отчёты — дневные и месячные\n"
            "👥 Справочник — сотрудники и группы\n"
            "🧹 Работа дежурного — тестовый режим\n"
            "⚠️ Жалоба — фото проблемных мест + сегодняшние дежурные"
        )
    return text


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    admin_user = is_admin(message.from_user.id)
    text = _help_text(admin_user)
    markup = kb.admin_reply_keyboard() if admin_user else kb.admin_result_inline(kb.MENU_EMP_MAIN)
    await message.answer(text, parse_mode="HTML", reply_markup=markup)


# ─── Ichki menyu navigatsiya ─────────────────────────────────────────────────

@router.callback_query(F.data.startswith("m:"))
async def menu_navigate(callback: CallbackQuery) -> None:
    """Ichki menyu — bo'limlar orasida harakat."""
    if not is_admin(callback.from_user.id) and callback.data.startswith("m:adm"):
        await callback.answer("Нет доступа!", show_alert=True)
        return

    data = callback.data
    if data == kb.MENU_ADMIN_MAIN:
        await callback.answer()
        await callback.message.answer(
            kb.ADMIN_MAIN_TEXT,
            parse_mode="HTML",
            reply_markup=kb.admin_reply_keyboard(),
        )
    elif data == kb.MENU_ADMIN_DUTY:
        await callback.answer()
        await callback.message.answer(
            kb.ADMIN_DUTY_TEXT,
            parse_mode="HTML",
            reply_markup=kb.admin_duty_reply_keyboard(),
        )
    elif data == kb.MENU_ADMIN_REPORTS:
        await callback.answer()
        await callback.message.answer(
            kb.ADMIN_REPORTS_TEXT,
            parse_mode="HTML",
            reply_markup=kb.admin_reports_reply_keyboard(),
        )
    elif data == kb.MENU_ADMIN_INFO:
        await callback.answer()
        await callback.message.answer(
            kb.ADMIN_INFO_TEXT,
            parse_mode="HTML",
            reply_markup=kb.admin_info_reply_keyboard(),
        )
    elif data == kb.MENU_EMP_MAIN:
        st = get_employee_state(callback.from_user.id)
        text = kb.EMP_MAIN_TEXT
        if st["on_duty"] and not st["submitted"]:
            text += "\n\n✅ Сегодня вы <b>дежурный</b>."
        elif st["can_work"] and not st["on_duty"]:
            text += (
                "\n\nℹ️ Сегодня по графику вы <b>не</b> дежурный.\n"
                "🙋 Но можете сделать <b>добровольную</b> уборку."
            )
        elif not st["can_work"]:
            text += "\n\n✅ Сегодняшний отчёт уже отправлен."
        await _edit_or_send_menu(
            callback,
            text,
            kb.employee_main_inline(
                can_work=st["can_work"],
                has_started=st["has_started"],
                submitted=st["submitted"],
            ),
        )
    elif data == kb.MENU_EMP_WORK:
        await _edit_or_send_menu(callback, kb.EMP_WORK_TEXT, kb.employee_work_inline())
    else:
        return
    await callback.answer()


@router.callback_query(F.data.startswith("a:"))
async def menu_action(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    """Menyu amallari."""
    data = callback.data
    user_id = callback.from_user.id

    # Ish jarayoni yo'riqnomasi
    if data.startswith("a:work:hint:"):
        hints = {
            "a:work:hint:before": "📸 Нажмите кнопку ниже:\n<b>📸 Отправить фото ДО</b>",
            "a:work:hint:after": "✅ Нажмите кнопку ниже:\n<b>✅ Уборка закончена / фото ПОСЛЕ</b>",
            "a:work:hint:submit": "📤 Нажмите кнопку ниже:\n<b>📤 Отправить отчёт</b>",
        }
        await callback.answer()
        await callback.message.answer(hints.get(data, ""), parse_mode="HTML")
        return

    if data == kb.ACT_WORK_START:
        await callback.answer()
        await _do_start_work(callback.message, state)
        return

    if data == kb.ACT_HELP:
        admin_user = is_admin(user_id)
        await callback.answer()
        markup = kb.admin_reply_keyboard() if admin_user else kb.admin_result_inline(kb.MENU_EMP_MAIN)
        await callback.message.answer(_help_text(admin_user), parse_mode="HTML", reply_markup=markup)
        return

    if data == kb.ACT_STATUS:
        st = get_employee_state(user_id)
        if not st["employee"]:
            await callback.answer("Не зарегистрированы!", show_alert=True)
            return
        emp = st["employee"]
        r = st["report"]
        if not r:
            txt = f"📋 <b>{emp['full_name']}</b>\n\n⏳ Сегодня работа ещё не начата."
        else:
            txt = (
                f"📋 <b>{emp['full_name']}</b>\n\n"
                f"Статус: {status_emoji(r['status'])} <b>{status_text(r['status'])}</b>\n"
                f"📷 ДО: {r['before_count']} | ПОСЛЕ: {r['after_count']}\n"
                f"⭐ Баллы: {r['score']}"
            )
        await callback.answer()
        await callback.message.answer(txt, parse_mode="HTML", reply_markup=kb.admin_result_inline(kb.MENU_EMP_MAIN))
        return

    # Admin amallari
    if not is_admin(user_id):
        await callback.answer("Нет доступа!", show_alert=True)
        return

    if data == kb.ACT_TODAY_VIEW:
        await callback.answer()
        await callback.message.answer(
            build_morning_message(),
            parse_mode="HTML",
            reply_markup=kb.admin_duty_reply_keyboard(),
        )
    elif data == kb.ACT_TODAY_SEND:
        ok = await send_duty_list_to_group(bot, manual=True)
        await callback.answer("✅ Отправлено!" if ok else "❌ Группа не подключена!", show_alert=not ok)
        if ok:
            await callback.message.answer(
                "✅ Список дежурных отправлен в группу!",
                reply_markup=kb.admin_duty_reply_keyboard(),
            )
        else:
            await callback.message.answer(
                "❌ Группа не подключена. Отправьте /setgroup в группе.",
                reply_markup=kb.admin_duty_reply_keyboard(),
            )
    elif data == kb.ACT_REPORT:
        await callback.answer()
        await callback.message.answer(
            build_evening_message(),
            parse_mode="HTML",
            reply_markup=kb.admin_reports_reply_keyboard(),
        )
    elif data == kb.ACT_RATING:
        now = now_tashkent()
        ratings = db.get_monthly_rating(now.year, now.month)
        lines = [f"🏆 <b>Месячный рейтинг — {now.strftime('%B %Y')}</b>\n"]
        for i, r in enumerate(ratings, 1):
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
            lines.append(f"{medal} <b>{r['full_name']}</b> ({r['group_name']}) — {r['total_score']} баллов")
        await callback.answer()
        await callback.message.answer(
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=kb.admin_reports_reply_keyboard(),
        )
    elif data == kb.ACT_EMPLOYEES:
        employees = db.get_all_employees()
        lines = ["👥 <b>Список сотрудников</b>\n"]
        for e in employees:
            rest = config.DAY_NAMES_UZ_CAP[e["rest_day"]]
            lines.append(f"• <b>{e['full_name']}</b> — {e['group_name']}, выходной: {rest}")
        await callback.answer()
        await callback.message.answer(
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=kb.admin_info_reply_keyboard(),
        )
    elif data == kb.ACT_GROUPS:
        groups = db.get_all_groups()
        lines = ["🗂️ <b>Группы дежурства</b>\n"]
        for g in groups:
            days = ", ".join(config.DAY_NAMES_UZ_CAP[d] for d in g["duty_days_list"])
            emps = db.get_employees_by_group(g["id"])
            names = ", ".join(e["full_name"] for e in emps)
            lines.append(f"\n<b>{g['name']}</b>\n📅 {days}\n👤 {names}")
        await callback.answer()
        await callback.message.answer(
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=kb.admin_info_reply_keyboard(),
        )


# ─── Admin buyruqlari (slash — qolgan) ───────────────────────────────────────

@router.message(Command("today"))
async def cmd_today(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        build_morning_message(),
        parse_mode="HTML",
        reply_markup=kb.admin_duty_reply_keyboard(),
    )


@router.message(Command("report_today"))
async def cmd_report_today(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        build_evening_message(),
        parse_mode="HTML",
        reply_markup=kb.admin_reports_reply_keyboard(),
    )


@router.message(Command("sync_hub"))
async def cmd_sync_hub(message: Message) -> None:
    """Admin: bugungi hisobotlarni hub dan bazaga tiklash."""
    if not is_admin(message.from_user.id):
        return
    n = await reconcile_today_reports_from_hub()
    n += await apply_known_report_fixes()
    await message.answer(
        f"✅ Синхронизация хаба: восстановлено <b>{n}</b> отчёт(ов).\n\n{build_evening_message()}",
        parse_mode="HTML",
        reply_markup=kb.admin_reports_reply_keyboard(),
    )


@router.message(Command("restore_report"))
async def cmd_restore_report(message: Message) -> None:
    """Admin: /restore_report Ism Familiya ball OLDIN KEYIN [sana YYYY-MM-DD]"""
    if not is_admin(message.from_user.id):
        return
    parts = (message.text or "").split()
    if len(parts) < 6:
        await message.answer(
            "Использование:\n"
            "<code>/restore_report Mustafoev Abdullo 290 13 10</code>\n"
            "или с датой:\n"
            "<code>/restore_report Mustafoev Abdullo 290 13 10 2026-08-24</code>",
            parse_mode="HTML",
        )
        return
    day = today_str()
    if len(parts) >= 7 and "-" in parts[6]:
        day = parts[6]
    try:
        name = f"{parts[1]} {parts[2]}"
        score = int(parts[3])
        before_count = int(parts[4])
        after_count = int(parts[5])
    except (ValueError, IndexError):
        await message.answer("❌ Неверный формат.")
        return
    restored = await restore_report_manual(
        name,
        day,
        score=score,
        before_count=before_count,
        after_count=after_count,
    )
    if not restored:
        await message.answer(f"❌ Сотрудник не найден: {name}")
        return
    await message.answer(
        f"✅ Восстановлено: <b>{name}</b> — {score} баллов ({day})\n"
        f"ДО {before_count}, ПОСЛЕ {after_count}",
        parse_mode="HTML",
        reply_markup=kb.admin_reports_reply_keyboard(),
    )


@router.message(Command("replay_guruh"))
async def cmd_replay_guruh(message: Message, bot: Bot) -> None:
    """Admin: bugungi ish hisobotlarini guruhga qayta yuborish."""
    if not is_admin(message.from_user.id):
        return
    await message.answer("📤 Сегодняшние отчёты отправляются в группу...")
    n = await replay_today_work_reports_to_groups(bot)
    await message.answer(
        f"✅ Готово: в группу отправлено <b>{n}</b> отчёт(ов).",
        parse_mode="HTML",
        reply_markup=kb.admin_duty_reply_keyboard(),
    )


@router.message(Command("rating"))
async def cmd_rating(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    now = now_tashkent()
    ratings = db.get_monthly_rating(now.year, now.month)
    lines = [f"🏆 <b>Месячный рейтинг — {now.strftime('%B %Y')}</b>\n"]
    for i, r in enumerate(ratings, 1):
        medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
        lines.append(f"{medal} <b>{r['full_name']}</b> ({r['group_name']}) — {r['total_score']} баллов")
    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=kb.admin_reports_reply_keyboard(),
    )


@router.message(Command("employees"))
async def cmd_employees(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    employees = db.get_all_employees()
    lines = ["👥 <b>Список сотрудников</b>\n"]
    for e in employees:
        rest = config.DAY_NAMES_UZ_CAP[e["rest_day"]]
        lines.append(f"• <b>{e['full_name']}</b> — {e['group_name']}, выходной: {rest}")
    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=kb.admin_info_reply_keyboard(),
    )


@router.message(Command("groups"))
async def cmd_groups(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    groups = db.get_all_groups()
    lines = ["🗂️ <b>Группы дежурства</b>\n"]
    for g in groups:
        days = ", ".join(config.DAY_NAMES_UZ_CAP[d] for d in g["duty_days_list"])
        emps = db.get_employees_by_group(g["id"])
        names = ", ".join(e["full_name"] for e in emps)
        lines.append(f"\n<b>{g['name']}</b>\n📅 {days}\n👤 {names}")
    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=kb.admin_info_reply_keyboard(),
    )


@router.message(Command("setgroup"))
async def cmd_setgroup(message: Message, bot: Bot) -> None:
    """Guruh chat ID ni qo'lda ulash (admin guruhda yuboradi)."""
    if not is_admin(message.from_user.id):
        return
    if message.chat.type not in ("group", "supergroup"):
        await message.answer(
            "❌ Эта команда работает только <b>внутри группы</b>.\n"
            "Добавьте бота в группу и отправьте там /setgroup.",
            parse_mode="HTML",
        )
        return
    await register_group_chat(bot, message.chat.id, message.chat.title)
    await message.answer(
        f"✅ Группа подключена!\n🆔 <code>{message.chat.id}</code>",
        parse_mode="HTML",
    )


@router.my_chat_member()
async def bot_added_to_group(event: ChatMemberUpdated, bot: Bot) -> None:
    """Bot guruhga qo'shilganda avtomatik ulash."""
    try:
        new_status = event.new_chat_member.status
        if new_status not in ("member", "administrator"):
            return
        if event.chat.type not in ("group", "supergroup"):
            return
        await register_group_chat(bot, event.chat.id, event.chat.title)
    except Exception as e:
        logger.error("Guruh ulanish xatosi: %s", e)


# ─── Ishni boshlash ──────────────────────────────────────────────────────────

@router.message(F.text.in_(kb.texts(kb.BTN_WORK_START)))
async def start_work(message: Message, state: FSMContext) -> None:
    if is_admin(message.from_user.id):
        db.ensure_admin_demo_employee(message.from_user.id)
    await _do_start_work(message, state)


# ─── Foto-hisobot jarayoni ───────────────────────────────────────────────────

@router.message(F.text.in_(kb.texts(kb.BTN_WORK_BEFORE)))
async def btn_before_photos(message: Message, state: FSMContext) -> None:
    if is_admin(message.from_user.id):
        db.ensure_admin_demo_employee(message.from_user.id)
    employee = db.get_employee_by_telegram_id(message.from_user.id)
    if not employee:
        return
    report = db.get_report(employee["id"], today_str())
    if not report or report["status"] != "started":
        await message.answer("❌ Сначала нажмите ▶️ Начать работу.")
        return
    await state.set_state(ReportStates.waiting_before)
    await state.update_data(report_id=report["id"])
    await message.answer(
        "📸 Отправьте фото <b>ДО</b>.\n"
        "Можно отправить одно или несколько фото.\n"
        "Когда закончите, нажмите ✅ Уборка закончена.",
        parse_mode="HTML",
    )


@router.message(ReportStates.waiting_before, F.photo)
async def receive_before_photo(message: Message, state: FSMContext) -> None:
    if is_admin(message.from_user.id):
        db.ensure_admin_demo_employee(message.from_user.id)
    data = await state.get_data()
    report_id = data.get("report_id")
    if not report_id:
        employee = db.get_employee_by_telegram_id(message.from_user.id)
        if employee:
            report = db.get_report(employee["id"], today_str())
            if report and report["status"] == "started":
                report_id = report["id"]
                await state.update_data(report_id=report_id)
    if not report_id:
        await message.answer("❌ Сначала нажмите ▶️ Начать работу.")
        return
    file_id = message.photo[-1].file_id
    db.add_photo(report_id, file_id, "before")
    employee = db.get_employee_by_telegram_id(message.from_user.id)
    if not employee:
        return
    report = db.get_report(employee["id"], today_str())
    if not report:
        return
    await message.answer(
        f"✅ Фото ДО принято! (всего: {report['before_count']})\n"
        "Можно отправить ещё фото или нажать ✅ Уборка закончена."
    )


@router.message(F.text.in_(kb.texts(kb.BTN_WORK_AFTER)))
async def btn_after_photos(message: Message, state: FSMContext) -> None:
    if is_admin(message.from_user.id):
        db.ensure_admin_demo_employee(message.from_user.id)
    employee = db.get_employee_by_telegram_id(message.from_user.id)
    if not employee:
        return
    report = db.get_report(employee["id"], today_str())
    if not report or report["status"] != "started":
        await message.answer("❌ Сначала начните работу.")
        return
    if report["before_count"] == 0:
        await message.answer(
            "❌ Нужно отправить хотя бы одно фото <b>ДО</b>!",
            parse_mode="HTML",
        )
        return
    await state.set_state(ReportStates.collecting_after)
    await state.update_data(report_id=report["id"])
    await message.answer(
        "📸 Теперь отправьте фото <b>ПОСЛЕ</b> (по желанию).\n"
        "Когда закончите, нажмите 📤 Отправить отчёт.",
        parse_mode="HTML",
    )


@router.message(ReportStates.collecting_after, F.photo)
@router.message(ReportStates.waiting_after, F.photo)
async def receive_after_photo(message: Message, state: FSMContext) -> None:
    if is_admin(message.from_user.id):
        db.ensure_admin_demo_employee(message.from_user.id)
    data = await state.get_data()
    report_id = data.get("report_id")
    if not report_id:
        return
    file_id = message.photo[-1].file_id
    db.add_photo(report_id, file_id, "after")
    employee = db.get_employee_by_telegram_id(message.from_user.id)
    if not employee:
        return
    report = db.get_report(employee["id"], today_str())
    if not report:
        return
    await message.answer(
        f"✅ Фото ПОСЛЕ принято! (всего: {report['after_count']})\n"
        "Можно отправить ещё фото или нажать 📤 Отправить отчёт."
    )


# ─── Admin shikoyat ──────────────────────────────────────────────────────────

@router.message(F.text.in_(kb.texts(kb.BTN_COMPLAINT)))
async def start_complaint(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return
    text, employees, _ = await build_complaint_message()
    await state.set_state(ComplaintStates.collecting_photos)
    await state.update_data(complaint_photos=[])
    names = ", ".join(e["full_name"] for e in employees) if employees else "—"
    await message.answer(
        text
        + "\n\n📸 <b>Отправьте фото проблемных мест.</b>\n"
        f"Когда будете готовы — нажмите <b>{kb.BTN_COMPLAINT_SEND}</b>.\n\n"
        f"👤 Дежурные: {names}",
        parse_mode="HTML",
        reply_markup=kb.admin_complaint_keyboard(),
    )


@router.message(ComplaintStates.collecting_photos, F.photo)
async def complaint_add_photo(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    photos: list[str] = list(data.get("complaint_photos", []))
    photos.append(message.photo[-1].file_id)
    await state.update_data(complaint_photos=photos)
    await message.answer(
        f"✅ Фото принято! (всего: {len(photos)})\n"
        f"Когда будете готовы — нажмите <b>{kb.BTN_COMPLAINT_SEND}</b>.",
        parse_mode="HTML",
    )


@router.message(ComplaintStates.collecting_photos, F.text.in_(kb.texts(kb.BTN_COMPLAINT_SEND)))
async def complaint_submit(message: Message, state: FSMContext, bot: Bot) -> None:
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    photos: list[str] = list(data.get("complaint_photos", []))
    if not photos:
        await message.answer("❌ Отправьте хотя бы одно фото!")
        return
    ok, result = await send_complaint(bot, photos)
    await state.clear()
    await message.answer(result, reply_markup=kb.admin_reply_keyboard())


@router.message(ComplaintStates.collecting_photos, F.text.in_(kb.texts(kb.BTN_COMPLAINT_CANCEL)))
async def complaint_cancel(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return
    await state.clear()
    await message.answer(
        "❌ Жалоба отменена.",
        reply_markup=kb.admin_reply_keyboard(),
    )


@router.message(F.photo)
async def receive_photo_without_state(message: Message, state: FSMContext) -> None:
    """FSM holati yo'qolsa ham ish jarayonidagi rasmni qabul qilish."""
    if is_admin(message.from_user.id):
        db.ensure_admin_demo_employee(message.from_user.id)
    employee = db.get_employee_by_telegram_id(message.from_user.id)
    if not employee:
        return
    report = db.get_report(employee["id"], today_str())
    if not report or report["status"] != "started":
        return
    current = await state.get_state()
    if current in (
        ReportStates.waiting_before.state,
        ReportStates.collecting_after.state,
        ReportStates.waiting_after.state,
        ComplaintStates.collecting_photos.state,
    ):
        return
    if report["before_count"] == 0:
        await state.set_state(ReportStates.waiting_before)
        await state.update_data(report_id=report["id"])
        await receive_before_photo(message, state)
    else:
        await state.set_state(ReportStates.collecting_after)
        await state.update_data(report_id=report["id"])
        await receive_after_photo(message, state)


@router.message(F.text.in_(kb.texts(kb.BTN_WORK_SUBMIT)))
async def submit_report(message: Message, state: FSMContext, bot: Bot) -> None:
    if is_admin(message.from_user.id):
        db.ensure_admin_demo_employee(message.from_user.id)
    employee = db.get_employee_by_telegram_id(message.from_user.id)
    if not employee:
        return
    report = db.get_report(employee["id"], today_str())
    if not report or report["status"] != "started":
        await message.answer("❌ Сначала начните работу и отправьте фото.")
        return
    if report["before_count"] == 0:
        await message.answer("❌ Нужно хотя бы одно фото ДО!")
        return

    score = calculate_submit_score(report["before_count"], report["after_count"])
    now = datetime.now().isoformat()
    updated = db.try_submit_report(report["id"], score=score, submit_time=now)
    if not updated:
        await message.answer("ℹ️ Этот отчёт уже отправлен.")
        return
    tg_id = int((db.get_employee_by_id(updated["employee_id"]) or {}).get("telegram_user_id") or 0)
    push_session_end_background(tg_id=tg_id, bot_key="navbatchi", activity_type="navbatchi")
    push_to_yordamchi_hub_background(
        tg_id=int((db.get_employee_by_id(updated["employee_id"]) or {}).get("telegram_user_id") or 0),
        bot_key="navbatchi",
        summary=compact_hub_summary(
            score=int(updated["score"]),
            status=updated["status"],
            before=int(updated["before_count"] or 0),
            after=int(updated["after_count"] or 0),
        ),
        day_iso=updated.get("date") or today_str(),
    )
    group_ok, group_err = await send_work_report_to_groups(bot, employee, updated)
    await state.clear()
    admin_user = is_admin(message.from_user.id)
    home_markup = (
        kb.admin_reply_keyboard()
        if admin_user
        else kb.reply_base_keyboard()
    )
    await message.answer(
        f"✅ <b>Отчёт принят!</b>\n\n"
        f"📷 ДО: {updated['before_count']}\n"
        f"📷 ПОСЛЕ: {updated['after_count']}\n"
        f"⭐ Баллы: {updated['score']}"
        + (f"\n\n📢 Отправлено в группу." if group_ok else f"\n\n⚠️ Не отправлено в группу: {group_err}"),
        reply_markup=home_markup,
    )


# ─── Guruh xabarlari ─────────────────────────────────────────────────────────

def build_morning_message() -> str:
    """Ertalabki navbatchilik xabari."""
    group, employees = db.get_today_duty_employees()
    today = now_tashkent()
    day_name = config.DAY_NAMES_UZ_CAP[today.weekday()]

    if not group:
        return f"📅 <b>{day_name}</b>\n\nℹ️ Сегодня дежурства нет."

    lines = [
        f"🌅 <b>Сегодняшнее дежурство</b>",
        f"📅 {day_name}, {today.strftime('%d.%m.%Y')}",
        f"👥 Группа: <b>{group['name']}</b>",
        "",
        "👤 Дежурные:",
    ]
    for e in employees:
        rest_note = ""
        if e["rest_day"] == today.weekday():
            rest_note = " (выходной)"
        lines.append(f"  • <b>{e['full_name']}</b>{rest_note}")

    lines += [
        "",
        "📌 Напоминание: зайдите в бота и нажмите ▶️ Начать работу!",
    ]
    return "\n".join(lines)


def build_evening_message() -> str:
    """Kechki yakuniy hisobot."""
    group, employees = db.get_today_duty_employees()
    today = today_str()
    reports = {r["employee_id"]: r for r in db.get_today_reports(today)}

    if not group:
        return "🧹 Сегодня дежурства не было."

    lines = [
        "🧹 <b>Итог сегодняшнего дежурства</b>",
        f"👥 Группа: <b>{group['name']}</b>",
        "",
        "👤 Сотрудники:",
    ]

    for e in employees:
        r = reports.get(e["id"])
        if r:
            emoji = status_emoji(r["status"])
            label = status_text(r["status"])
            score = r["score"]
            lines.append(f"  • <b>{e['full_name']}</b> — {emoji} {label} — {score} баллов")
        else:
            lines.append(f"  • <b>{e['full_name']}</b> — ⏳ ещё не отправил")

    return "\n".join(lines)


async def send_duty_list_to_group(bot: Bot, *, manual: bool = False) -> bool:
    """Navbatchilar ro'yxatini guruhga yuborish."""
    group_ids = db.all_group_chat_ids()
    if not group_ids:
        return False
    today = today_str()
    if not manual and db.was_task_run("morning", today):
        return False
    text = build_morning_message()
    sent = False
    for group_chat_id in group_ids:
        try:
            await bot.send_message(group_chat_id, text, parse_mode="HTML")
            sent = True
        except Exception as e:
            logger.error("Navbatchilar yuborish xatosi (%s): %s", group_chat_id, e)
    if sent:
        if not manual:
            db.mark_task_run("morning", today)
        logger.info("Navbatchilar ro'yxati yuborildi (manual=%s)", manual)
    return sent


async def send_morning_report(bot: Bot) -> None:
    """Ertalab 07:30 da avtomatik yuborish."""
    await send_duty_list_to_group(bot, manual=False)


async def send_evening_report(bot: Bot) -> None:
    """Kechqurun guruhga yakuniy hisobot."""
    group_ids = db.all_group_chat_ids()
    if not group_ids:
        return
    today = today_str()
    if db.was_task_run("evening", today):
        return

    # Hisobot yubormagan xodimlarga jarima (hub da qabul qilingan bo'lsa jarima yo'q)
    group, employees = db.get_today_duty_employees()
    if group:
        reports = {r["employee_id"]: r for r in db.get_today_reports(today)}
        for e in employees:
            report = reports.get(e["id"])
            if report and report["status"] in ("accepted", "submitted", "started"):
                continue
            restored = await try_restore_report_from_hub(e, group["id"], today)
            if restored:
                reports[e["id"]] = restored
                continue
            if e["id"] not in reports:
                db.create_no_report_penalty(e["id"], group["id"], today)
                penalty = db.get_report(e["id"], today)
                if penalty and e.get("telegram_user_id"):
                    push_to_yordamchi_hub_background(
                        tg_id=int(e["telegram_user_id"]),
                        bot_key="navbatchi",
                        summary=compact_hub_summary(
                            score=int(penalty["score"]),
                            status=penalty["status"],
                        ),
                        day_iso=today,
                    )

    text = build_evening_message()
    sent = False
    for group_chat_id in group_ids:
        try:
            await bot.send_message(group_chat_id, text, parse_mode="HTML")
            sent = True
        except Exception as e:
            logger.error("Kechki xabar xatosi (%s): %s", group_chat_id, e)
    if sent:
        db.mark_task_run("evening", today)
        logger.info("Kechki xabar yuborildi")


# ─── Scheduler ───────────────────────────────────────────────────────────────

async def scheduler_loop(bot: Bot) -> None:
    """Har daqiqa vaqtni tekshirib, jadval bo'yicha xabar yuborish."""
    while True:
        try:
            now = now_tashkent()
            today = now.date().isoformat()

            if now.hour == config.MORNING_HOUR and now.minute == config.MORNING_MINUTE:
                if not db.was_task_run("morning", today):
                    await send_morning_report(bot)

            if now.hour == config.EVENING_HOUR and now.minute == config.EVENING_MINUTE:
                if not db.was_task_run("evening", today):
                    await send_evening_report(bot)

        except Exception as e:
            logger.error("Scheduler xatosi: %s", e)

        await asyncio.sleep(30)


# ─── Ishga tushirish ─────────────────────────────────────────────────────────

async def main() -> None:
    if not config.BOT_TOKEN:
        logger.error("❌ BOT_TOKEN topilmadi! Railway Variables ga BOT_TOKEN qo'shing.")
        sys.exit(1)

    boot = bootstrap_persistence(config.DB_PATH)
    if boot.get("migrated_from"):
        logger.info("DB migratsiya: %s", boot["migrated_from"])
    if boot.get("startup_backup"):
        logger.info("Startup zaxira: %s", boot["startup_backup"])

    try:
        migrated = db.init_db()
        active = db.count_active_employees()
        logger.info("Navbatchi xodimlar: %s ta faol", active)
        if migrated:
            logger.info("Eski xodimlar migratsiya qilindi: %s ta", migrated)
    except Exception as e:
        logger.exception("❌ Ma'lumotlar bazasi xatosi: %s", e)
        sys.exit(1)

    logger.info("Ma'lumotlar bazasi tayyor: %s", persistence_status_line(config.DB_PATH))
    logger.info("Admin IDs: %s", config.ADMIN_IDS or "yo'q")
    logger.info("Guruhlar: %s", db.all_group_chat_ids() or "—")
    logger.info("Yordamchi hub: %s", hub_status_line())

    bot = Bot(token=config.BOT_TOKEN)
    from telegram_polling_guard import ensure_polling_mode

    await ensure_polling_mode(bot)

    dp = Dispatcher(storage=MemoryStorage())
    dp.message.middleware(TeamAccessMiddleware())
    dp.callback_query.middleware(TeamAccessMiddleware())
    dp.include_router(router)

    replayed = await replay_today_hub_reports()
    if replayed:
        logger.info("Hub replay: %s ta hisobot yuborildi", replayed)

    try:
        today = today_str()
        synced = 0
        for report in db.get_today_reports(today):
            if report.get("status") != "started":
                continue
            emp = db.get_employee_by_id(report["employee_id"])
            tg_id = int((emp or {}).get("telegram_user_id") or 0)
            if not tg_id:
                continue
            push_session_start_background(
                tg_id=tg_id,
                bot_key="navbatchi",
                user_name=(emp or {}).get("full_name") or "",
                activity_type="navbatchi",
                metadata={"report_id": int(report["id"])},
            )
            synced += 1
        if synced:
            logger.info("Live hub sync: %s faol navbatchi", synced)
    except Exception:
        logger.exception("navbatchi live hub sync xato")

    fixed = await reconcile_today_reports_from_hub()
    fixed += await apply_known_report_fixes()
    if fixed:
        logger.info("Bugungi hisobotlar tiklandi: %s ta", fixed)

    if os.getenv("REPLAY_GROUP_TODAY", "").strip() == "1":
        n = await replay_today_work_reports_to_groups(bot)
        logger.info("REPLAY_GROUP_TODAY: %s ta hisobot guruhga yuborildi", n)

    asyncio.create_task(scheduler_loop(bot))

    logger.info("Navbatchi bot ishga tushmoqda...")
    try:
        await dp.start_polling(
            bot,
            drop_pending_updates=True,
            allowed_updates=[
                "message",
                "callback_query",
                "my_chat_member",
                "chat_member",
            ],
        )
    except Exception as e:
        logger.exception("❌ Polling xatosi: %s", e)
        sys.exit(1)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot to'xtatildi.")
    except Exception as e:
        logger.exception("❌ Kritik xato: %s", e)
        sys.exit(1)
