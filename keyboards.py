"""Клавиатуры бота — вложенное меню."""

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

# ─── Постоянные reply-кнопки ─────────────────────────────────────────────────
BTN_HOME = "🏠 Главное меню"

BTN_ADMIN_DUTY = "📋 Дежурство"
BTN_ADMIN_REPORTS = "📊 Отчёты"
BTN_ADMIN_INFO = "👥 Справочник"
BTN_ADMIN_HELP = "ℹ️ Помощь"
BTN_MY_DUTY = "🧹 Работа дежурного"
BTN_MY_STATUS = "📋 Мой статус"
BTN_TODAY_VIEW = "📋 Сегодняшние дежурные"
BTN_TODAY_SEND = "📤 Отправить в группу"
BTN_REPORT_TODAY = "📊 Отчёт за сегодня"
BTN_RATING = "🏆 Месячный рейтинг"
BTN_EMPLOYEES = "👥 Список сотрудников"
BTN_GROUPS = "🗂️ Группы дежурных"
BTN_COMPLAINT = "⚠️ Жалоба"
BTN_COMPLAINT_SEND = "📤 Отправить жалобу"
BTN_COMPLAINT_CANCEL = "❌ Отмена"

BTN_WORK_START = "▶️ Начать работу"
BTN_WORK_BEFORE = "📸 Отправить фото ДО"
BTN_WORK_AFTER = "✅ Уборка закончена / фото ПОСЛЕ"
BTN_WORK_SUBMIT = "📤 Отправить отчёт"

# Старые тексты кнопок (алиасы, чтобы старая клавиатура продолжала работать)
_BTN_OLD: dict[str, tuple[str, ...]] = {
    BTN_HOME: ("🏠 Bosh menyu",),
    BTN_ADMIN_DUTY: ("📋 Navbatchilik",),
    BTN_ADMIN_REPORTS: ("📊 Hisobotlar",),
    BTN_ADMIN_INFO: ("👥 Ma'lumotnoma",),
    BTN_ADMIN_HELP: ("ℹ️ Yordam",),
    BTN_MY_DUTY: ("🧹 Navbatchi ishi",),
    BTN_MY_STATUS: ("📋 Mening holatim",),
    BTN_TODAY_VIEW: ("📋 Bugungi navbatchilar",),
    BTN_TODAY_SEND: ("📤 Guruhga yuborish",),
    BTN_REPORT_TODAY: ("📊 Bugungi hisobot",),
    BTN_RATING: ("🏆 Oylik reyting",),
    BTN_EMPLOYEES: ("👥 Xodimlar ro'yxati",),
    BTN_GROUPS: ("🗂️ Navbatchi guruhlari",),
    BTN_COMPLAINT: ("⚠️ Shikoyat",),
    BTN_COMPLAINT_SEND: ("📤 Shikoyatni yuborish",),
    BTN_COMPLAINT_CANCEL: ("❌ Bekor qilish",),
    BTN_WORK_START: ("▶️ Ishni boshlash",),
    BTN_WORK_BEFORE: ("📸 OLDIN rasm yuborish",),
    BTN_WORK_AFTER: ("✅ Tozalash tugadi / KEYIN rasmlar",),
    BTN_WORK_SUBMIT: ("📤 Hisobotni yuborish",),
}


def texts(*current: str) -> set[str]:
    out = set(current)
    for t in current:
        out.update(_BTN_OLD.get(t, ()))
    return out


# ─── Inline callback keys ────────────────────────────────────────────────────
MENU_ADMIN_MAIN = "m:adm:main"
MENU_ADMIN_DUTY = "m:adm:duty"
MENU_ADMIN_REPORTS = "m:adm:reports"
MENU_ADMIN_INFO = "m:adm:info"

MENU_EMP_MAIN = "m:emp:main"
MENU_EMP_WORK = "m:emp:work"

ACT_TODAY_VIEW = "a:today:view"
ACT_TODAY_SEND = "a:today:send"
ACT_REPORT = "a:report"
ACT_RATING = "a:rating"
ACT_EMPLOYEES = "a:employees"
ACT_GROUPS = "a:groups"
ACT_HELP = "a:help"
ACT_STATUS = "a:status"
ACT_WORK_START = "a:work:start"


def admin_reply_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text=BTN_ADMIN_DUTY),
        KeyboardButton(text=BTN_ADMIN_REPORTS),
    )
    builder.row(
        KeyboardButton(text=BTN_ADMIN_INFO),
        KeyboardButton(text=BTN_ADMIN_HELP),
    )
    builder.row(
        KeyboardButton(text=BTN_MY_DUTY),
        KeyboardButton(text=BTN_MY_STATUS),
    )
    builder.row(KeyboardButton(text=BTN_COMPLAINT))
    builder.row(KeyboardButton(text=BTN_HOME))
    return builder.as_markup(resize_keyboard=True, is_persistent=True)


def admin_complaint_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(KeyboardButton(text=BTN_COMPLAINT_SEND))
    builder.row(KeyboardButton(text=BTN_COMPLAINT_CANCEL))
    builder.row(KeyboardButton(text=BTN_HOME))
    return builder.as_markup(resize_keyboard=True, is_persistent=True)


def employee_duty_reply_keyboard(
    *,
    has_started: bool = False,
    submitted: bool = False,
) -> ReplyKeyboardMarkup:
    if has_started:
        return work_reply_keyboard()
    if submitted:
        return reply_base_keyboard([BTN_MY_STATUS])
    return reply_base_keyboard([BTN_WORK_START], [BTN_MY_STATUS])


def admin_duty_reply_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text=BTN_TODAY_VIEW),
        KeyboardButton(text=BTN_TODAY_SEND),
    )
    builder.row(KeyboardButton(text=BTN_HOME))
    return builder.as_markup(resize_keyboard=True, is_persistent=True)


def admin_reports_reply_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text=BTN_REPORT_TODAY),
        KeyboardButton(text=BTN_RATING),
    )
    builder.row(KeyboardButton(text=BTN_HOME))
    return builder.as_markup(resize_keyboard=True, is_persistent=True)


def admin_info_reply_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text=BTN_EMPLOYEES),
        KeyboardButton(text=BTN_GROUPS),
    )
    builder.row(KeyboardButton(text=BTN_HOME))
    return builder.as_markup(resize_keyboard=True, is_persistent=True)


def reply_base_keyboard(*extra_rows: list[str]) -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    for row in extra_rows:
        builder.row(*[KeyboardButton(text=t) for t in row])
    builder.row(KeyboardButton(text=BTN_HOME))
    return builder.as_markup(resize_keyboard=True, input_field_placeholder="🏠 Главное меню...")


def work_reply_keyboard() -> ReplyKeyboardMarkup:
    return reply_base_keyboard(
        [BTN_WORK_BEFORE],
        [BTN_WORK_AFTER],
        [BTN_WORK_SUBMIT],
    )


def employee_select_keyboard(employees: list[dict]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for emp in employees:
        builder.row(
            InlineKeyboardButton(
                text=f"👤 {emp['full_name']}",
                callback_data=f"link:{emp['id']}",
            )
        )
    return builder.as_markup()


def _back_row(target: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text="◀️ Назад", callback_data=target)


def admin_main_inline() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📋 Дежурство", callback_data=MENU_ADMIN_DUTY),
        InlineKeyboardButton(text="📊 Отчёты", callback_data=MENU_ADMIN_REPORTS),
    )
    builder.row(
        InlineKeyboardButton(text="👥 Справочник", callback_data=MENU_ADMIN_INFO),
        InlineKeyboardButton(text="ℹ️ Помощь", callback_data=ACT_HELP),
    )
    return builder.as_markup()


def admin_duty_inline() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📋 Сегодняшние дежурные", callback_data=ACT_TODAY_VIEW)
    )
    builder.row(
        InlineKeyboardButton(text="📤 Отправить в группу", callback_data=ACT_TODAY_SEND)
    )
    builder.row(_back_row(MENU_ADMIN_MAIN))
    return builder.as_markup()


def admin_reports_inline() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📊 Отчёт за сегодня", callback_data=ACT_REPORT)
    )
    builder.row(
        InlineKeyboardButton(text="🏆 Месячный рейтинг", callback_data=ACT_RATING)
    )
    builder.row(_back_row(MENU_ADMIN_MAIN))
    return builder.as_markup()


def admin_info_inline() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="👥 Список сотрудников", callback_data=ACT_EMPLOYEES)
    )
    builder.row(
        InlineKeyboardButton(text="🗂️ Группы дежурных", callback_data=ACT_GROUPS)
    )
    builder.row(_back_row(MENU_ADMIN_MAIN))
    return builder.as_markup()


def admin_result_inline(back_to: str = MENU_ADMIN_MAIN) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_back_row(back_to))
    return builder.as_markup()


def employee_main_inline(
    *,
    can_work: bool,
    has_started: bool,
    submitted: bool,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if can_work:
        if not has_started:
            builder.row(
                InlineKeyboardButton(text="▶️ Начать работу", callback_data=ACT_WORK_START)
            )
        else:
            builder.row(
                InlineKeyboardButton(text="🧹 Процесс работы", callback_data=MENU_EMP_WORK)
            )
    builder.row(
        InlineKeyboardButton(text="📋 Мой статус", callback_data=ACT_STATUS)
    )
    builder.row(
        InlineKeyboardButton(text="ℹ️ Помощь", callback_data=ACT_HELP)
    )
    return builder.as_markup()


def employee_work_inline() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📸 Фото ДО", callback_data="a:work:hint:before"),
        InlineKeyboardButton(text="📤 Фото ПОСЛЕ", callback_data="a:work:hint:after"),
    )
    builder.row(
        InlineKeyboardButton(text="✅ Отправить отчёт", callback_data="a:work:hint:submit"),
    )
    builder.row(_back_row(MENU_EMP_MAIN))
    return builder.as_markup()


ADMIN_MAIN_TEXT = (
    "🧹 <b>Дежурный — админ-панель</b>\n\n"
    "⏰ Каждый день в <b>07:30</b> список дежурных автоматически уходит в группу.\n\n"
    "👇 Выберите раздел кнопками ниже:"
)

ADMIN_DUTY_TEXT = "📋 <b>Раздел дежурства</b>\n\nВыберите действие:"
ADMIN_REPORTS_TEXT = "📊 <b>Раздел отчётов</b>\n\nВыберите действие:"
ADMIN_INFO_TEXT = "👥 <b>Справочник</b>\n\nВыберите список:"

EMP_MAIN_TEXT = (
    "🧹 <b>Дежурный</b>\n\n"
    "👇 Выберите раздел:"
)

EMP_WORK_TEXT = (
    "🧹 <b>Процесс работы</b>\n\n"
    "Используйте кнопки ниже:\n"
    "• 📸 Отправить фото ДО\n"
    "• ✅ Уборка закончена / фото ПОСЛЕ\n"
    "• 📤 Отправить отчёт"
)
