#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import asyncio
import logging
import os
import re
import sqlite3
import uuid
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        return


def start_health_server():
    port = int(os.environ.get("PORT", "8080"))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telethon import TelegramClient, events
from telethon.errors import SessionPasswordNeededError
from telethon.sessions import StringSession

# ==================== SYSTEM CONFIGURATION ====================
DEFAULT_DIR = r"C:\LedgerBridge" if os.name == "nt" else os.path.join(os.getcwd(), "data")
BASE_DIR = os.getenv("LEDGER_DIR", DEFAULT_DIR)
os.makedirs(BASE_DIR, exist_ok=True)

API_ID = int(os.getenv("API_ID", "34843815"))
API_HASH = os.getenv("API_HASH", "dbefd6a24fa166d3a013aed4c64b2b3d")

SESSION_FILE = os.path.join(BASE_DIR, "saved_session.txt")
ENV_SESSION = os.getenv("SESSION_STRING", "").strip()
if ENV_SESSION:
    SESSION_STRING = ENV_SESSION
elif os.path.exists(SESSION_FILE):
    with open(SESSION_FILE, "r", encoding="utf-8") as f:
        SESSION_STRING = f.read().strip()
else:
    SESSION_STRING = ""

SOURCE_BOT = os.getenv("SOURCE_BOT", "PrepaidsStockBot")
ADMIN_BOT_TOKEN = os.getenv("BOT_TOKEN", "8194587165:AAE3CLgX83A5cnyg9TcFUcRTyMZqBQvObh0").strip()

LOAY_ID = int(os.getenv("LOAY_ID", "8295501503"))
TAHAN_ID = int(os.getenv("TAHAN_ID", "8520205949"))
USERS = {"Loay": LOAY_ID, "Tahan": TAHAN_ID}
ID_TO_NAME = {LOAY_ID: "Loay", TAHAN_ID: "Tahan"}

BINANCE_PAY_IDS = {
    "Loay": os.getenv("BINANCE_PAY_LOAY", "1124050229"),
    "Tahan": os.getenv("BINANCE_PAY_TAHAN", "1131356421"),
}

RAW_DB_ENV = os.getenv("DATABASE_URL") or os.getenv("DB_PATH") or os.getenv("DB_NAME") or "independent_ledger.db"
if RAW_DB_ENV.startswith("sqlite:///"):
    DB_PATH = RAW_DB_ENV.replace("sqlite:///", "", 1)
elif os.path.isabs(RAW_DB_ENV):
    DB_PATH = RAW_DB_ENV
else:
    DB_PATH = os.path.join(BASE_DIR, RAW_DB_ENV)

os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)

RATE = Decimal("0.37")
CAD_DIVISOR = Decimal("1.44")

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("IndependentLedger")

INCOMING_MSG_QUEUE: asyncio.Queue | None = None
WORKER_TASK: asyncio.Task | None = None
PHONE_CLIENT_REF: TelegramClient | None = None
BOT_APP_REF: Application | None = None

# ==================== LOCALIZATION & LABELS ====================
TEXTS = {
    "en": {
        "unauthorized": "⛔ Unauthorized access.",
        "welcome": "👋 أهلاً بك في نظام الإدارة، *{user}*.\n👋 Welcome to the Management Core, *{user}*.",
        "start_btn": "🚀 Start",
        "panel_btn": "🎛 Interactive Panel",
        "menu_btn": "📋 Menu",
        "deposit_btn": "💵 My Deposit",
        "dash_btn": "📊 Dashboard",
        "cards_btn": "🃏 Card Ledger",
        "transfer_btn": "🔁 Transfer Card",
        "rec_btn": "🤝 Reconciliation",
        "settle_btn": "⚡ Mutual Settlement",
        "reset_btn": "♻️ Reset All (2-Party)",
        "status_btn": "📋 System Status",
        "lang_btn": "🌐 عربي / English",
        "refresh_btn": "🔄 Refresh",
        "undo_dep_btn": "🗑️ Delete Last Deposit",
        "online": "🟢 Online",
        "offline": "🔴 Offline",
        "lang_updated": "🌐 Language switched to *English*.",
        "menu_title": "📋 *System Menu & Guide*",
        "menu_desc": (
            "• *Start*: Open main controls and live panel.\n"
            "• *My Deposit*: Deposit strictly into your own account & undo your last deposit.\n"
            "• *User Status Button*: Tap your name button to switch Online/Offline cleanly.\n"
            "• *Dashboard*: View your balances, deposits, face value, charges & deficit status.\n"
            "• *Card Ledger*: Inspect allocated cards, filter by owner & view audit log.\n"
            "• *Transfer Card*: Move an active card between Loay and Tahan & sync ownership.\n"
            "• *Reconciliation*: Compare actual vs expected balance & confirm cycle.\n"
            "• *Mutual Settlement*: Dual-approval balance settlement with instant alert & approve/reject.\n"
            "• *Reset All (2-Party)*: Wipe all records & start fresh after both Loay & Tahan approve."
        ),
        "use_controls": "ℹ️ Use the interactive buttons below to navigate operations.",
        "enqueued": "⚡ Matching PSB purchase message queued for instant forwarding & allocation.",
        "cancel_btn": "❌ Cancel",
        "cancelled": "❎ Action cancelled.",
        "enter_dep_amt": "💵 *Personal Deposit ({target})*\nEnter deposit amount for your account only:",
        "invalid_num": "❌ Invalid amount: {err}",
        "dep_verify": (
            "🧾 *Confirm Personal Deposit*\n"
            "────────────────────\n"
            "• Account: *{target}* (Owner Only)\n"
            "• Amount: *{amt}*\n"
            "• Token: `{token}`"
        ),
        "confirm_dep_btn": "✅ Confirm Deposit",
        "transfer_prompt": "🔁 Send `[Card ID] [New Owner]` (Example: `12 Tahan` or `12 Loay`):",
        "transfer_err": "❌ Transfer failed: {err}",
        "err_generic": "⚠️ Action exception encountered: {err}",
    },
    "ar": {
        "unauthorized": "⛔ غير مصرح لك بالدخول.",
        "welcome": "👋 أهلاً بك في نظام الإدارة، *{user}*.\n👋 Welcome to the Management Core, *{user}*.",
        "start_btn": "🚀 ستارت",
        "panel_btn": "🎛 اللوحة التفاعلية",
        "menu_btn": "📋 القائمة",
        "deposit_btn": "💵 إيداعي",
        "dash_btn": "📊 الحساب والرصيد",
        "cards_btn": "🃏 سجل الكروت",
        "transfer_btn": "🔁 نقل كارت",
        "rec_btn": "🤝 المطابقة",
        "settle_btn": "⚡ التسوية المشتركة",
        "reset_btn": "♻️ مسح شامل (طرفان)",
        "status_btn": "📋 حالة النظام",
        "lang_btn": "🌐 عربي / English",
        "refresh_btn": "🔄 تحديث",
        "undo_dep_btn": "🗑️ مسح آخر إيداع لي",
        "online": "🟢 متصل",
        "offline": "🔴 غير متصل",
        "lang_updated": "🌐 تم تغيير لغة الواجهة إلى *العربية*.",
        "menu_title": "📋 *قائمة النظام وشرح الوظائف*",
        "menu_desc": (
            "• *ستارت*: فتح لوحة التحكم والأزرار والملخص المباشر.\n"
            "• *إيداعي*: إيداع خاص بحسابك فقط مع إمكانية مسح آخر إيداع قمت به.\n"
            "• *زر حالتك*: اضغط على زر اسمك لتبديل متصل (🟢) / غير متصل (🔴) فوراً.\n"
            "• *الحساب والرصيد*: عرض رصيدك وإيداعاتك والخصومات وحالة العجز.\n"
            "• *سجل الكروت*: عرض الكروت الموزعة وتصفيتها ومراجعة سجل الحركات.\n"
            "• *نقل كارت*: نقل كارت نشط بين لؤي وطحان وتحديث السجل والرصيد فوراً.\n"
            "• *المطابقة*: مقارنة الرصيد الفعلي بالمتوقع وتأكيد الدورة من الطرفين.\n"
            "• *التسوية المشتركة*: تصفية الأرصدة فقط بموافقة الطرفين مع إشعار فوري وموافقة/رفض.\n"
            "• *مسح شامل (طرفان)*: مسح كل السجلات والبدء من جديد بعد موافقة لؤي وطحان."
        ),
        "use_controls": "ℹ️ استخدم الأزرار التفاعلية للتنقل بين أوامر النظام.",
        "enqueued": "⚡ تم التقاط رسالة شراء كرت وإضافتها للمعالجة والتوجيه الفوري.",
        "cancel_btn": "❌ إلغاء",
        "cancelled": "❎ تم إلغاء العملية.",
        "enter_dep_amt": "💵 *إيداع خاص بحساب ({target})*\nأدخل قيمة المبلغ المراد إيداعه في حسابك فقط:",
        "invalid_num": "❌ قيمة غير صحيحة: {err}",
        "dep_verify": (
            "🧾 *تأكيد إيداع خاص*\n"
            "────────────────────\n"
            "• الحساب: *{target}* (خاص بك فقط)\n"
            "• المبلغ: *{amt}*\n"
            "• الرمز المرجعي: `{token}`"
        ),
        "confirm_dep_btn": "✅ تأكيد الإيداع",
        "transfer_prompt": "🔁 أرسل `[رقم الكارت] [المالك الجديد]` (مثال: `12 Tahan` أو `12 Loay`):",
        "transfer_err": "❌ تعذر نقل الكارت: {err}",
        "err_generic": "⚠️ حدث خطأ أثناء التنفيذ: {err}",
    },
}

# ==================== FORMATTING & UTILS ====================
def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

def money(val) -> str:
    d = Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if d < 0 else ""
    return f"{sign}${abs(d):.2f}"

def normalize_owner_label(raw_val: str | None) -> str:
    val = (raw_val or "").strip().lower()
    if val in ("loay", "لؤي", "لوى", "لوي"):
        return "Loay"
    if val in ("tahan", "طحان"):
        return "Tahan"
    return (raw_val or "").strip()

def sanitize_text(text: str) -> str:
    cleaned = re.sub(r"(?i)Card Details:\s*[^\n\r]+", "Card Details: [HIDDEN]", text or "")
    cleaned = re.sub(r"\b\d{13,19}(?::[^\s]+)?\b", "[HIDDEN]", cleaned)
    return cleaned

def extract_safe_card_code(text: str, pid: str) -> str:
    m = re.search(r"\b(\d{4})\b", text or "")
    if m:
        return f"CARD-****{m.group(1)}"
    clean_pid = re.sub(r"[^A-Za-z0-9]", "", pid)[-6:] or "0000"
    return f"CARD-{clean_pid.upper()}"

def calc_charge(amount: Decimal, currency: str) -> Decimal:
    c = (currency or "USD").upper().strip()
    if c == "CAD":
        return ((amount / CAD_DIVISOR) * RATE).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    if c == "USD":
        return (amount * RATE).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    raise ValueError(f"Unsupported currency: {currency}")

def is_matching_psb_message(text: str, buttons_text: str = "") -> bool:
    body = (text or "").strip()
    btns = (buttons_text or "").strip()
    combined = f"{body}\n{btns}".strip()
    if not combined:
        return False

    non_card_patterns = [
        r"\bprofile\b",
        r"\buser\s*information\b",
        r"\baccount\s*balance\b",
        r"\btotal\s*spent\b",
        r"\breferrals?\b",
        r"\breferral\s*link\b",
        r"\bselect\s*one\s*of\s*the\s*options\b",
    ]
    if any(re.search(pat, body, flags=re.IGNORECASE) for pat in non_card_patterns):
        return False

    card_purchase_patterns = [
        r"\bpsb\s*auto-?buy\b",
        r"\bpurchase\s*complete\b",
        r"\bcard\s*info\b",
        r"\bcard\s*details\b",
        r"\bpurchase\s*id\s*:?\s*#?pid-",
        r"\brecheck\s*card\b",
        r"\bnewly\s*listed\s*card\b",
    ]
    if any(re.search(pat, combined, flags=re.IGNORECASE) for pat in card_purchase_patterns):
        return True

    has_purchase_id = bool(re.search(r"\bpurchase\s*id\b", body, flags=re.IGNORECASE))
    has_card_signal = bool(re.search(r"\b(card\s*info|card\s*details|purchase\s*time|provider)\b", body, flags=re.IGNORECASE))
    return has_purchase_id and has_card_signal

def parse_notification(text: str):
    bal_m = re.search(r"(?i)\bBalance\s*:?\s*\$?\s*([0-9]+(?:\.[0-9]+)?)\s*(USD|CAD)?\b", text or "")
    if not bal_m:
        bal_m = re.search(r"(?i)\$\s*([0-9]+(?:\.[0-9]+)?)\s*(USD|CAD)?", text or "")

    pid_m = re.search(r"(?i)\bPurchase\s*ID\s*:?\s*(#?pid-[A-Za-z0-9_-]+|[A-Za-z0-9_#-]{4,})\b", text or "")
    if not pid_m:
        pid_m = re.search(r"(?i)\b(?:Transaction\s*ID|Ref|ID)\s*:?\s*(#?[A-Za-z0-9_#-]{4,})\b", text or "")

    amount = Decimal(bal_m.group(1)) if bal_m else Decimal("0.00")
    currency = (
        bal_m.group(2) if (bal_m and bal_m.lastindex and bal_m.lastindex >= 2 and bal_m.group(2)) else "USD"
    ).upper()
    if amount < 0:
        amount = Decimal("0.00")

    if pid_m:
        pid = pid_m.group(1).strip()
        if not pid.startswith("#"):
            pid = f"#{pid}"
    else:
        pid = f"#psb-{uuid.uuid4().hex[:8]}"

    return amount, currency, pid

async def safe_edit_message(query, text: str, reply_markup=None, parse_mode="Markdown"):
    try:
        await query.edit_message_text(
            text=text,
            parse_mode=parse_mode,
            reply_markup=reply_markup,
        )
    except BadRequest as e:
        err_str = str(e)
        if "Message is not modified" in err_str:
            stamp = datetime.now().strftime("%H:%M:%S")
            try:
                await query.edit_message_text(
                    text=f"{text}\n\n_Synced at {stamp}_",
                    parse_mode=parse_mode,
                    reply_markup=reply_markup,
                )
            except BadRequest:
                await query.edit_message_text(
                    text=f"{text}\n\nSynced at {stamp}",
                    parse_mode=None,
                    reply_markup=reply_markup,
                )
        elif "Can't parse entities" in err_str and parse_mode is not None:
            await query.edit_message_text(
                text=text,
                parse_mode=None,
                reply_markup=reply_markup,
            )
        else:
            raise

# ==================== DATABASE MANAGEMENT ====================
def get_db():
    con = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL;")
    con.execute("PRAGMA busy_timeout=10000;")
    return con

def init_db():
    with get_db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS profiles (
            name TEXT PRIMARY KEY,
            online INTEGER NOT NULL DEFAULT 1,
            previous_balance REAL NOT NULL DEFAULT 0.0,
            deposits REAL NOT NULL DEFAULT 0.0,
            balance REAL NOT NULL DEFAULT 0.0,
            updated_at TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            card_code TEXT NOT NULL DEFAULT '',
            owner TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD',
            face_value REAL NOT NULL,
            charge REAL NOT NULL,
            purchase_id TEXT UNIQUE NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            acknowledged INTEGER NOT NULL DEFAULT 0,
            raw_details TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS deposits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            deposit_token TEXT UNIQUE NOT NULL,
            person TEXT NOT NULL,
            card_ref TEXT NOT NULL DEFAULT 'General Account',
            amount REAL NOT NULL,
            prev_balance REAL NOT NULL,
            new_balance REAL NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            person TEXT NOT NULL,
            amount REAL NOT NULL,
            note TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            currency TEXT NOT NULL DEFAULT 'USD',
            face_value REAL NOT NULL,
            purchase_id TEXT UNIQUE NOT NULL,
            raw_details TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS reconciliations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            period_key TEXT UNIQUE NOT NULL,
            loay_confirmed INTEGER NOT NULL DEFAULT 0,
            tahan_confirmed INTEGER NOT NULL DEFAULT 0,
            loay_confirmed_at TEXT,
            tahan_confirmed_at TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            snapshot_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS settlements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            settlement_token TEXT UNIQUE NOT NULL,
            initiator TEXT NOT NULL DEFAULT '',
            loay_confirmed INTEGER NOT NULL DEFAULT 0,
            tahan_confirmed INTEGER NOT NULL DEFAULT 0,
            loay_confirmed_at TEXT,
            tahan_confirmed_at TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            details_snapshot TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS resets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reset_token TEXT UNIQUE NOT NULL,
            loay_confirmed INTEGER NOT NULL DEFAULT 0,
            tahan_confirmed INTEGER NOT NULL DEFAULT 0,
            loay_confirmed_at TEXT,
            tahan_confirmed_at TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS live_panels (
            user_id INTEGER PRIMARY KEY,
            chat_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        );
        """)

        cols = [r["name"] for r in con.execute("PRAGMA table_info(settlements)").fetchall()]
        if "initiator" not in cols:
            con.execute("ALTER TABLE settlements ADD COLUMN initiator TEXT NOT NULL DEFAULT ''")
        if "details_snapshot" not in cols:
            con.execute("ALTER TABLE settlements ADD COLUMN details_snapshot TEXT NOT NULL DEFAULT ''")

        con.executescript("""
        INSERT OR IGNORE INTO profiles(name, online, previous_balance, deposits, balance, updated_at)
            VALUES ('Loay', 1, 0.0, 0.0, 0.0, '');
        INSERT OR IGNORE INTO profiles(name, online, previous_balance, deposits, balance, updated_at)
            VALUES ('Tahan', 1, 0.0, 0.0, 0.0, '');
        INSERT OR IGNORE INTO settings(key, value) VALUES ('next_owner', 'Loay');
        INSERT OR IGNORE INTO settings(key, value) VALUES ('last_report_date', '');
        INSERT OR IGNORE INTO settings(key, value) VALUES ('lang_Loay', 'ar');
        INSERT OR IGNORE INTO settings(key, value) VALUES ('lang_Tahan', 'ar');
        INSERT OR IGNORE INTO settings(key, value) VALUES ('active_settlement_token', '');
        INSERT OR IGNORE INTO settings(key, value) VALUES ('active_reset_token', '');
        """)

        next_row = con.execute("SELECT value FROM settings WHERE key='next_owner'").fetchone()
        if next_row:
            normalized = normalize_owner_label(next_row["value"])
            if normalized in ("Loay", "Tahan") and normalized != next_row["value"]:
                con.execute("UPDATE settings SET value=? WHERE key='next_owner'", (normalized,))

# ==================== STATE, LANGUAGE & KEYBOARDS ====================
def get_user_lang(name: str) -> str:
    with get_db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (f"lang_{name}",)).fetchone()
        if row and row["value"] in ("ar", "en"):
            return row["value"]
    return "ar"

def toggle_user_lang(name: str) -> str:
    cur_lang = get_user_lang(name)
    new_lang = "en" if cur_lang == "ar" else "ar"
    with get_db() as con:
        con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)", (f"lang_{name}", new_lang))
    return new_lang

def tr(lang: str, key: str, **kwargs) -> str:
    bucket = TEXTS.get(lang, TEXTS["ar"])
    template = bucket.get(key, TEXTS["en"].get(key, key))
    return template.format(**kwargs) if kwargs else template

def get_user_profile(name: str) -> dict:
    with get_db() as con:
        row = con.execute("SELECT * FROM profiles WHERE name=?", (name,)).fetchone()
        return dict(row)

def build_main_keyboard(user_name: str) -> ReplyKeyboardMarkup:
    lang = get_user_lang(user_name)
    profile = get_user_profile(user_name)
    st_label = tr(lang, "online") if profile["online"] else tr(lang, "offline")
    return ReplyKeyboardMarkup(
        [
            [tr(lang, "start_btn"), f"{user_name}: {st_label}"],
            [tr(lang, "lang_btn"), tr(lang, "deposit_btn")],
            [tr(lang, "dash_btn"), tr(lang, "cards_btn")],
            [tr(lang, "transfer_btn"), tr(lang, "rec_btn")],
            [tr(lang, "settle_btn"), tr(lang, "reset_btn")],
            [tr(lang, "menu_btn")],
        ],
        resize_keyboard=True,
    )

def build_interactive_panel_keyboard(user_name: str) -> InlineKeyboardMarkup:
    lang = get_user_lang(user_name)
    profile = get_user_profile(user_name)
    st_label = tr(lang, "online") if profile["online"] else tr(lang, "offline")
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh"),
                InlineKeyboardButton(f"{user_name}: {st_label}", callback_data="inline_toggle"),
            ],
            [
                InlineKeyboardButton(tr(lang, "deposit_btn"), callback_data="inline_my_deposit"),
                InlineKeyboardButton(tr(lang, "undo_dep_btn"), callback_data="undo_last_deposit"),
            ],
            [
                InlineKeyboardButton(tr(lang, "dash_btn"), callback_data="inline_dash"),
                InlineKeyboardButton(tr(lang, "cards_btn"), callback_data="cards_filter:ALL"),
            ],
            [
                InlineKeyboardButton(tr(lang, "transfer_btn"), callback_data="inline_transfer_help"),
                InlineKeyboardButton(tr(lang, "rec_btn"), callback_data="refresh_rec"),
            ],
            [
                InlineKeyboardButton(tr(lang, "settle_btn"), callback_data="inline_settle"),
                InlineKeyboardButton(tr(lang, "reset_btn"), callback_data="inline_reset"),
            ],
            [
                InlineKeyboardButton(tr(lang, "menu_btn"), callback_data="inline_menu"),
                InlineKeyboardButton(tr(lang, "lang_btn"), callback_data="inline_lang"),
            ],
        ]
    )

def save_live_panel(user_id: int, chat_id: int, message_id: int):
    with get_db() as con:
        con.execute(
            "INSERT OR REPLACE INTO live_panels(user_id, chat_id, message_id, updated_at) VALUES(?,?,?,?)",
            (user_id, chat_id, message_id, now_iso()),
        )

async def auto_refresh_live_panels(bot_app=None):
    app = bot_app or BOT_APP_REF
    if app is None:
        return
    with get_db() as con:
        rows = con.execute("SELECT user_id, chat_id, message_id FROM live_panels").fetchall()
    for r in rows:
        uid = r["user_id"]
        if uid not in ID_TO_NAME:
            continue
        u_name = ID_TO_NAME[uid]
        lang = get_user_lang(u_name)
        text = get_system_overview(lang=lang)
        kb = build_interactive_panel_keyboard(u_name)
        try:
            await app.bot.edit_message_text(
                chat_id=r["chat_id"],
                message_id=r["message_id"],
                text=text,
                parse_mode="Markdown",
                reply_markup=kb,
            )
        except Exception:
            pass

def is_toggle_status_text(txt: str) -> bool:
    return txt in (
        "Loay: 🟢 Online",
        "Loay: 🔴 Offline",
        "Tahan: 🟢 Online",
        "Tahan: 🔴 Offline",
        "Loay: 🟢 متصل",
        "Loay: 🔴 غير متصل",
        "Tahan: 🟢 متصل",
        "Tahan: 🔴 غير متصل",
        "Loay: 🟢 متصل (Online)",
        "Loay: 🔴 غير متصل (Offline)",
        "Tahan: 🟢 متصل (Online)",
        "Tahan: 🔴 غير متصل (Offline)",
    )

def toggle_online_status(name: str) -> bool:
    with get_db() as con:
        row = con.execute("SELECT online FROM profiles WHERE name=?", (name,)).fetchone()
        new_state = not bool(row["online"])
        con.execute(
            "UPDATE profiles SET online=?, updated_at=? WHERE name=?",
            (1 if new_state else 0, now_iso(), name),
        )
    return new_state

def pick_next_owner_locked(cur, advance_turn: bool = True) -> str | None:
    p_loay = dict(cur.execute("SELECT * FROM profiles WHERE name='Loay'").fetchone())
    p_tahan = dict(cur.execute("SELECT * FROM profiles WHERE name='Tahan'").fetchone())
    l_on = bool(p_loay["online"])
    t_on = bool(p_tahan["online"])

    if not l_on and not t_on:
        return None
    if l_on and not t_on:
        return "Loay"
    if t_on and not l_on:
        return "Tahan"

    raw_turn = cur.execute("SELECT value FROM settings WHERE key='next_owner'").fetchone()["value"]
    owner = normalize_owner_label(raw_turn)
    if owner not in ("Loay", "Tahan"):
        owner = "Loay"
    if advance_turn:
        next_owner = "Tahan" if owner == "Loay" else "Loay"
        cur.execute("UPDATE settings SET value=? WHERE key='next_owner'", (next_owner,))
    return owner

def get_system_overview(lang: str = "ar") -> str:
    with get_db() as con:
        rows = con.execute("SELECT * FROM profiles").fetchall()
        p_map = {r["name"]: dict(r) for r in rows}
        raw_next_o = con.execute("SELECT value FROM settings WHERE key='next_owner'").fetchone()["value"]
        next_o = normalize_owner_label(raw_next_o)
        if next_o not in ("Loay", "Tahan"):
            next_o = "Loay"
        q_count = con.execute("SELECT COUNT(*) AS c FROM queue").fetchone()["c"]
        c_count = con.execute("SELECT COUNT(*) AS c FROM cards WHERE status='active'").fetchone()["c"]

    loay = p_map.get("Loay", {"online": 1, "balance": 0.0})
    tahan = p_map.get("Tahan", {"online": 1, "balance": 0.0})

    l_stat = tr(lang, "online") if loay["online"] else tr(lang, "offline")
    t_stat = tr(lang, "online") if tahan["online"] else tr(lang, "offline")

    if lang == "ar":
        return (
            f"📋 *ملخص النظام المباشر*\n"
            f"────────────────────\n"
            f"👤 *Loay:* {l_stat} | الرصيد: *{money(loay['balance'])}*\n"
            f"👤 *Tahan:* {t_stat} | الرصيد: *{money(tahan['balance'])}*\n"
            f"────────────────────\n"
            f"🔄 *الدور التالي:* *{next_o}*\n"
            f"🃏 *الكروت النشطة:* `{c_count}`\n"
            f"⏳ *قيد الانتظار في الطابور:* `{q_count}`\n"
            f"🗄️ *قاعدة البيانات:* `{os.path.basename(DB_PATH)}`"
        )

    return (
        f"📋 *Live System Overview*\n"
        f"────────────────────\n"
        f"👤 *Loay:* {l_stat} | Balance: *{money(loay['balance'])}*\n"
        f"👤 *Tahan:* {t_stat} | Balance: *{money(tahan['balance'])}*\n"
        f"────────────────────\n"
        f"🔄 *Next Distribution Turn:* *{next_o}*\n"
        f"🃏 *Active Cards:* `{c_count}`\n"
        f"⏳ *Queue Pending:* `{q_count}`\n"
        f"🗄️ *Database:* `{os.path.basename(DB_PATH)}`"
    )

def get_user_dashboard(name: str, lang: str = "ar") -> str:
    p = get_user_profile(name)
    with get_db() as con:
        active_cards = con.execute(
            "SELECT COUNT(*) AS c FROM cards WHERE owner=? AND status='active'", (name,)
        ).fetchone()["c"]
        total_charges = con.execute(
            "SELECT COALESCE(SUM(charge), 0) AS s FROM cards WHERE owner=? AND status='active'", (name,)
        ).fetchone()["s"]
        total_face = con.execute(
            "SELECT COALESCE(SUM(face_value), 0) AS s FROM cards WHERE owner=? AND status='active'", (name,)
        ).fetchone()["s"]
        dep_count = con.execute(
            "SELECT COUNT(*) AS c FROM deposits WHERE person=?", (name,)
        ).fetchone()["c"]

    status_str = tr(lang, "online") if p["online"] else tr(lang, "offline")
    bal_val = Decimal(str(p["balance"]))

    if lang == "ar":
        bal_flag = "🔴 رصيد سالب (عجز)" if bal_val < 0 else "🟢 رصيد متزن"
        return (
            f"📊 *بيان الحساب ({name})*\n"
            f"────────────────────\n"
            f"• *الحالة:* {status_str}\n"
            f"• *الرصيد السابق:* {money(p['previous_balance'])}\n"
            f"• *إجمالي الإيداعات:* {money(p['deposits'])} ({dep_count} عملية)\n"
            f"• *إجمالي قيمة الكروت الحالية:* {money(total_face)}\n"
            f"• *إجمالي العمولات الحالية:* {money(total_charges)}\n"
            f"• *الرصيد الحالي:* *{money(bal_val)}* ({bal_flag})\n"
            f"• *الكروت النشطة:* `{active_cards}`"
        )

    bal_flag = "🔴 Negative Deficit" if bal_val < 0 else "🟢 Positive/Balanced"
    return (
        f"📊 *Account Dashboard ({name})*\n"
        f"────────────────────\n"
        f"• *Status:* {status_str}\n"
        f"• *Previous Balance:* {money(p['previous_balance'])}\n"
        f"• *Total Deposits:* {money(p['deposits'])} ({dep_count} txs)\n"
        f"• *Active Cards Face Value:* {money(total_face)}\n"
        f"• *Active Cards Charges:* {money(total_charges)}\n"
        f"• *Current Balance:* *{money(bal_val)}* ({bal_flag})\n"
        f"• *Active Cards:* `{active_cards}`"
    )

# ==================== TRANSACTION & FORWARD PROCESSING ====================
async def forward_card_message_to_user(phone_client: TelegramClient | None, target_id: int | None, source_chat_id, source_msg_id):
    if not phone_client or not target_id or not source_chat_id or not source_msg_id:
        return False
    try:
        await phone_client.forward_messages(target_id, messages=source_msg_id, from_peer=source_chat_id)
        return True
    except Exception as e:
        log.debug("Direct forward failed: %s", e)
        return False

async def send_allocation_notice(
    bot_app,
    phone_client: TelegramClient | None,
    owner: str,
    card_id: int,
    card_code: str,
    face_val: Decimal,
    currency: str,
    charge: Decimal,
    before_bal: Decimal,
    after_bal: Decimal,
    pid: str,
    raw_details: str,
    source_chat_id=None,
    source_msg_id=None,
):
    target_id = USERS.get(owner)
    other_name = "Tahan" if owner == "Loay" else "Loay"
    other_id = USERS.get(other_name)

    owner_profile = get_user_profile(owner)
    is_online = bool(owner_profile["online"])
    formula_note = "×0.37" if currency == "USD" else "÷1.44×0.37"
    ts = now_iso()

    if is_online:
        asyncio.create_task(forward_card_message_to_user(phone_client, target_id, source_chat_id, source_msg_id))
        recipient_msg = (
            f"📩 *New Card / Transaction Allocated*\n"
            f"────────────────────\n"
            f"• Card ID: `#{card_id}`\n"
            f"• Card Identifier: `{card_code}`\n"
            f"• Reference ID: `{pid}`\n"
            f"• Owner: *{owner}*\n"
            f"• Base Value: *{money(face_val)} {currency}*\n"
            f"• Calculated Charge ({formula_note}): *{money(charge)}*\n"
            f"• Previous Balance: {money(before_bal)}\n"
            f"• Current Balance: *{money(after_bal)}*\n"
            f"• Status: *Active*\n"
            f"• Timestamp: `{ts}`\n"
            f"• Full Message:\n`{raw_details[:900]}`"
        )
    else:
        recipient_msg = (
            f"🔔 *Allocation Alert (Offline Mode)*\n"
            f"A new record has been assigned to your profile.\n"
            f"• Card ID: `#{card_id}`\n"
            f"• Secure Identifier: `{card_code}`\n"
            f"• Reference ID: `{pid}`\n"
            f"• Timestamp: `{ts}`\n"
            f"🔒 Full details are securely preserved and accessible upon confirming your identity."
        )

    ack_keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("✅ Acknowledge & View Details", callback_data=f"ack_card:{card_id}")]]
    )

    tasks = []
    if target_id:
        tasks.append(
            bot_app.bot.send_message(
                chat_id=target_id,
                text=recipient_msg,
                parse_mode="Markdown",
                reply_markup=ack_keyboard,
            )
        )

    admin_msg = (
        f"📢 *Allocation & Balance Update*\n"
        f"• Card ID: `#{card_id}`\n"
        f"• Reference ID: `{pid}`\n"
        f"• Assigned To: *{owner}* ({'🟢 Online' if is_online else '🔴 Offline'})\n"
        f"• Base Value: *{money(face_val)} {currency}*\n"
        f"• Charge Applied: *{money(charge)}*\n"
        f"• New Balance for {owner}: *{money(after_bal)}*\n"
        f"• Timestamp: `{ts}`"
    )
    if other_id:
        tasks.append(bot_app.bot.send_message(chat_id=other_id, text=admin_msg, parse_mode="Markdown"))

    if tasks:
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for r in results:
            if isinstance(r, Exception):
                log.error("Error sending allocation notice: %s", r)

async def allocate_card(
    face_val: Decimal,
    currency: str,
    pid: str,
    bot_app,
    phone_client: TelegramClient | None = None,
    from_queue: bool = False,
    raw_details: str = "",
    source_chat_id=None,
    source_msg_id=None,
):
    curr = (currency or "USD").upper().strip()
    charge = calc_charge(face_val, curr)
    card_code = extract_safe_card_code(raw_details, pid)

    with get_db() as con:
        cur = con.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            if not from_queue:
                dup = cur.execute(
                    "SELECT 1 FROM cards WHERE purchase_id=? UNION SELECT 1 FROM queue WHERE purchase_id=?",
                    (pid, pid),
                ).fetchone()
                if dup:
                    cur.execute("COMMIT")
                    log.info("Skipping duplicate notification: %s", pid)
                    return None

            owner = pick_next_owner_locked(cur, advance_turn=True)
            if not owner:
                if not from_queue:
                    cur.execute(
                        "INSERT OR IGNORE INTO queue(currency, face_value, purchase_id, raw_details, created_at) VALUES(?,?,?,?,?)",
                        (curr, float(face_val), pid, sanitize_text(raw_details), now_iso()),
                    )
                cur.execute("COMMIT")
                log.info("Both parties offline. Queued item: %s", pid)
                return "QUEUED"

            other_owner = "Tahan" if owner == "Loay" else "Loay"
            p_owner = dict(cur.execute("SELECT * FROM profiles WHERE name=?", (owner,)).fetchone())
            p_other = dict(cur.execute("SELECT * FROM profiles WHERE name=?", (other_owner,)).fetchone())

            before_bal = Decimal(str(p_owner["balance"]))
            after_bal = before_bal - charge
            ts = now_iso()

            other_bal = Decimal(str(p_other["balance"]))
            if charge > 0 and before_bal <= 0 and other_bal > 0:
                cover_amt = min(charge, other_bal)
                new_other_bal = other_bal - cover_amt
                cur.execute(
                    "UPDATE profiles SET balance=?, updated_at=? WHERE name=?",
                    (float(new_other_bal), ts, other_owner),
                )
                cur.execute(
                    "INSERT INTO movements(kind, person, amount, note, created_at) VALUES(?,?,?,?,?)",
                    (
                        "Cross-Cover Debit",
                        other_owner,
                        float(cover_amt),
                        f"Covered {money(cover_amt)} for {owner} card {pid}",
                        ts,
                    ),
                )
                cur.execute(
                    "INSERT INTO movements(kind, person, amount, note, created_at) VALUES(?,?,?,?,?)",
                    (
                        "Cross-Cover Credit",
                        owner,
                        float(cover_amt),
                        f"Covered by {other_owner} for card {pid}",
                        ts,
                    ),
                )

            cur.execute(
                "UPDATE profiles SET balance=?, updated_at=? WHERE name=?",
                (float(after_bal), ts, owner),
            )
            cur.execute(
                "INSERT INTO cards(card_code, owner, currency, face_value, charge, purchase_id, status, acknowledged, raw_details, created_at) "
                "VALUES(?,?,?,?,?,?,'active',0,?,?)",
                (
                    card_code,
                    owner,
                    curr,
                    float(face_val),
                    float(charge),
                    pid,
                    raw_details,
                    ts,
                ),
            )
            card_id = cur.execute("SELECT last_insert_rowid()").fetchone()[0]
            cur.execute(
                "INSERT INTO movements(kind, person, amount, note, created_at) VALUES(?,?,?,?,?)",
                ("Card Charge", owner, float(charge), f"Card #{card_id} ({card_code}) | {money(face_val)} {curr} | {pid}", ts),
            )
            if from_queue:
                cur.execute("DELETE FROM queue WHERE purchase_id=?", (pid,))

            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise

    asyncio.create_task(auto_refresh_live_panels(bot_app))

    await send_allocation_notice(
        bot_app,
        phone_client,
        owner,
        card_id,
        card_code,
        face_val,
        curr,
        charge,
        before_bal,
        after_bal,
        pid,
        raw_details,
        source_chat_id=source_chat_id,
        source_msg_id=source_msg_id,
    )
    return owner

async def process_single_transactions_message(
    raw_text: str,
    bot_app,
    phone_client: TelegramClient | None = None,
    source_chat_id=None,
    source_msg_id=None,
    buttons_text: str = "",
):
    if not is_matching_psb_message(raw_text, buttons_text):
        return None
    amount, currency, pid = parse_notification(raw_text)
    return await allocate_card(
        amount,
        currency,
        pid,
        bot_app,
        phone_client=phone_client,
        from_queue=False,
        raw_details=raw_text,
        source_chat_id=source_chat_id,
        source_msg_id=source_msg_id,
    )

async def process_queue_items(bot_app, phone_client: TelegramClient | None = None):
    while True:
        with get_db() as con:
            p_loay = con.execute("SELECT online FROM profiles WHERE name='Loay'").fetchone()["online"]
            p_tahan = con.execute("SELECT online FROM profiles WHERE name='Tahan'").fetchone()["online"]
            if not p_loay and not p_tahan:
                break
            item = con.execute("SELECT * FROM queue ORDER BY id ASC LIMIT 1").fetchone()
        if not item:
            break

        pid = item["purchase_id"]
        raw_d = item["raw_details"] if "raw_details" in item.keys() else ""
        face_d = Decimal(str(item["face_value"]))
        curr = item["currency"] if item["currency"] else "USD"
        res = await allocate_card(
            face_d,
            curr,
            pid,
            bot_app,
            phone_client=phone_client,
            from_queue=True,
            raw_details=raw_d,
        )
        if res == "QUEUED" or res is None:
            break

async def enqueue_incoming_message(raw_text: str, source_chat_id=None, source_msg_id=None, buttons_text: str = ""):
    if not is_matching_psb_message(raw_text, buttons_text):
        return
    if INCOMING_MSG_QUEUE is not None:
        INCOMING_MSG_QUEUE.put_nowait((raw_text, source_chat_id, source_msg_id, buttons_text))
    elif BOT_APP_REF is not None:
        await process_single_transactions_message(
            raw_text, BOT_APP_REF, PHONE_CLIENT_REF, source_chat_id, source_msg_id, buttons_text
        )
        await process_queue_items(BOT_APP_REF, PHONE_CLIENT_REF)

async def fast_message_worker():
    while True:
        raw_text, source_chat_id, source_msg_id, buttons_text = await INCOMING_MSG_QUEUE.get()
        try:
            if BOT_APP_REF is not None:
                await process_single_transactions_message(
                    raw_text,
                    BOT_APP_REF,
                    phone_client=PHONE_CLIENT_REF,
                    source_chat_id=source_chat_id,
                    source_msg_id=source_msg_id,
                    buttons_text=buttons_text,
                )
                await process_queue_items(BOT_APP_REF, PHONE_CLIENT_REF)
        except Exception as e:
            log.error("Worker process error: %s", e)
        finally:
            INCOMING_MSG_QUEUE.task_done()

# ==================== FINANCIAL OPERATIONS & SETTLEMENT ====================
def execute_confirmed_deposit(token: str, actor_name: str) -> str:
    with get_db() as con:
        cur = con.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            existing = cur.execute("SELECT * FROM deposits WHERE deposit_token=?", (token,)).fetchone()
            if existing:
                cur.execute("COMMIT")
                return f"⚠️ Deposit already processed (Token: `{token}`). Duplicates blocked."

            pending = cur.execute(
                "SELECT value FROM settings WHERE key=?", (f"pending_dep:{token}",)
            ).fetchone()
            if not pending:
                cur.execute("COMMIT")
                return "⚠️ Confirmation session expired or already executed."

            parts = pending["value"].split("|")
            target_person = parts[0]
            if target_person != actor_name:
                cur.execute("DELETE FROM settings WHERE key=?", (f"pending_dep:{token}",))
                cur.execute("COMMIT")
                return "⛔ You can only confirm deposits for your own account."

            amt = Decimal(parts[1])
            card_ref = parts[2] if len(parts) > 2 else "Personal Account"

            prof = dict(cur.execute("SELECT * FROM profiles WHERE name=?", (target_person,)).fetchone())
            prev_bal = Decimal(str(prof["balance"]))
            ts = now_iso()

            absorbed_deficit = Decimal("0.00")
            if prev_bal < 0:
                cur_debt = abs(prev_bal)
                absorbed_deficit = min(amt, cur_debt)

            new_dep = Decimal(str(prof["deposits"])) + amt
            new_bal = prev_bal + amt

            cur.execute(
                "UPDATE profiles SET deposits=?, balance=?, updated_at=? WHERE name=?",
                (float(new_dep), float(new_bal), ts, target_person),
            )
            cur.execute(
                "INSERT INTO deposits(deposit_token, person, card_ref, amount, prev_balance, new_balance, note, created_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (token, target_person, card_ref, float(amt), float(prev_bal), float(new_bal), f"Owner: {actor_name}", ts),
            )
            cur.execute(
                "INSERT INTO movements(kind, person, amount, note, created_at) VALUES(?,?,?,?,?)",
                ("Deposit", target_person, float(amt), f"Personal Deposit | {token}", ts),
            )
            cur.execute("DELETE FROM settings WHERE key=?", (f"pending_dep:{token}",))
            cur.execute("COMMIT")

            return (
                f"✅ *Personal Deposit Confirmed ({target_person})*\n"
                f"────────────────────\n"
                f"• Deposited Amount: *{money(amt)}*\n"
                f"• Deficit Absorbed: *{money(absorbed_deficit)}*\n"
                f"• Prior Balance: {money(prev_bal)}\n"
                f"• New Balance: *{money(new_bal)}*\n"
                f"• Token: `{token}`\n"
                f"• Timestamp: `{ts}`"
            )
        except Exception:
            cur.execute("ROLLBACK")
            raise

def delete_last_personal_deposit(actor_name: str, lang: str = "ar") -> str:
    with get_db() as con:
        cur = con.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            last_dep = cur.execute(
                "SELECT * FROM deposits WHERE person=? ORDER BY id DESC LIMIT 1",
                (actor_name,),
            ).fetchone()
            if not last_dep:
                cur.execute("COMMIT")
                return "⚠️ لا يوجد إيداع سابق خاص بك لمسحه." if lang == "ar" else "⚠️ No personal deposit found to delete."

            amt = Decimal(str(last_dep["amount"]))
            tok = last_dep["deposit_token"]
            prof = dict(cur.execute("SELECT * FROM profiles WHERE name=?", (actor_name,)).fetchone())
            prev_bal = Decimal(str(prof["balance"]))
            prev_deps = Decimal(str(prof["deposits"]))
            new_bal = prev_bal - amt
            new_deps = max(Decimal("0.00"), prev_deps - amt)
            ts = now_iso()

            cur.execute("DELETE FROM deposits WHERE id=?", (last_dep["id"],))
            cur.execute(
                "UPDATE profiles SET deposits=?, balance=?, updated_at=? WHERE name=?",
                (float(new_deps), float(new_bal), ts, actor_name),
            )
            cur.execute(
                "INSERT INTO movements(kind, person, amount, note, created_at) VALUES(?,?,?,?,?)",
                ("Deposit Deleted", actor_name, float(amt), f"Deleted personal deposit {tok} ({money(amt)})", ts),
            )
            cur.execute("COMMIT")

            if lang == "ar":
                return (
                    f"🗑️ *تم مسح آخر إيداع خاص بك ({actor_name})*\n"
                    f"────────────────────\n"
                    f"• المبلغ المحذوف: *{money(amt)}*\n"
                    f"• الرمز: `{tok}`\n"
                    f"• رصيدك السابق: {money(prev_bal)}\n"
                    f"• رصيدك الحالي: *{money(new_bal)}*"
                )
            return (
                f"🗑️ *Deleted Your Last Deposit ({actor_name})*\n"
                f"────────────────────\n"
                f"• Removed Amount: *{money(amt)}*\n"
                f"• Token: `{tok}`\n"
                f"• Prior Balance: {money(prev_bal)}\n"
                f"• Current Balance: *{money(new_bal)}*"
            )
        except Exception:
            cur.execute("ROLLBACK")
            raise

def get_transfer_prompt_text(actor_name: str, lang: str = "ar") -> str:
    with get_db() as con:
        my_cards = con.execute(
            "SELECT id, card_code, face_value, currency, charge FROM cards WHERE owner=? AND status='active' ORDER BY id DESC LIMIT 5",
            (actor_name,),
        ).fetchall()
        other_name = "Tahan" if actor_name == "Loay" else "Loay"
        other_cards = con.execute(
            "SELECT id, card_code, face_value, currency, charge FROM cards WHERE owner=? AND status='active' ORDER BY id DESC LIMIT 3",
            (other_name,),
        ).fetchall()

    my_lines = [f"• `#{c['id']}` (`{c['card_code']}`) — {money(c['face_value'])} {c['currency']} | Charge: {money(c['charge'])}" for c in my_cards]
    other_lines = [f"• `#{c['id']}` (`{c['card_code']}`) — {money(c['face_value'])} {c['currency']}" for c in other_cards]

    if lang == "ar":
        mine_block = "\n".join(my_lines) if my_lines else "• لا توجد كروت نشطة باسمك حالياً."
        other_block = "\n".join(other_lines) if other_lines else "• لا توجد كروت نشطة باسم الطرف الآخر."
        return (
            f"🔁 *نقل كارت من سجل الكروت*\n"
            f"────────────────────\n"
            f"*كروتك النشطة ({actor_name}):*\n{mine_block}\n\n"
            f"*كروت ({other_name}):*\n{other_block}\n\n"
            f"أرسل `[رقم الكارت] [المالك الجديد]` (مثال: `12 Tahan` أو `12 Loay`):"
        )

    mine_block = "\n".join(my_lines) if my_lines else "• No active cards under your account."
    other_block = "\n".join(other_lines) if other_lines else "• No active cards under the other account."
    return (
        f"🔁 *Transfer Card From Ledger*\n"
        f"────────────────────\n"
        f"*Your Active Cards ({actor_name}):*\n{mine_block}\n\n"
        f"*Active Cards ({other_name}):*\n{other_block}\n\n"
        f"Send `[Card ID] [New Owner]` (Example: `12 Tahan` or `12 Loay`):"
    )

async def transfer_card_ownership(card_id: int, new_owner: str, actor_name: str | None = None) -> tuple[str, dict | None]:
    if new_owner not in ("Loay", "Tahan"):
        raise ValueError("Target must only be Loay or Tahan.")
    with get_db() as con:
        cur = con.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            card = cur.execute("SELECT * FROM cards WHERE id=? AND status='active'", (card_id,)).fetchone()
            if not card:
                raise ValueError("Active card with this ID not found in ledger.")
            old_owner = card["owner"]
            if old_owner == new_owner:
                raise ValueError(f"Card #{card_id} is already assigned to {new_owner}.")

            charge = Decimal(str(card["charge"]))
            old_bal = Decimal(str(cur.execute("SELECT balance FROM profiles WHERE name=?", (old_owner,)).fetchone()["balance"]))
            new_bal = Decimal(str(cur.execute("SELECT balance FROM profiles WHERE name=?", (new_owner,)).fetchone()["balance"]))

            ts = now_iso()
            cur.execute("UPDATE profiles SET balance=?, updated_at=? WHERE name=?", (float(old_bal + charge), ts, old_owner))
            cur.execute("UPDATE profiles SET balance=?, updated_at=? WHERE name=?", (float(new_bal - charge), ts, new_owner))
            cur.execute("UPDATE cards SET owner=?, acknowledged=0 WHERE id=?", (new_owner, card_id))
            by_note = f" by {actor_name}" if actor_name else ""
            cur.execute(
                "INSERT INTO movements(kind, person, amount, note, created_at) VALUES(?,?,?,?,?)",
                ("Transfer", new_owner, float(charge), f"Transferred card #{card_id} ({card['card_code']}) from {old_owner} to {new_owner}{by_note}", ts),
            )
            cur.execute("COMMIT")
            transfer_meta = {
                "card_id": card["id"],
                "card_code": card["card_code"],
                "purchase_id": card["purchase_id"],
                "currency": card["currency"],
                "face_value": card["face_value"],
                "charge": float(charge),
                "old_owner": old_owner,
                "new_owner": new_owner,
                "raw_details": card["raw_details"],
            }
            return (
                f"✅ *Card #{card_id} Transferred & Ledger Synced*\n"
                f"• Removed from *{old_owner}* ledger | Added to *{new_owner}* ledger\n"
                f"• Charge adjusted: *{money(charge)}*",
                transfer_meta,
            )
        except Exception:
            cur.execute("ROLLBACK")
            raise

async def notify_card_transferred(bot_app, meta: dict | None):
    if not bot_app or not meta:
        return
    new_owner = meta["new_owner"]
    old_owner = meta["old_owner"]
    new_target_id = USERS.get(new_owner)
    old_target_id = USERS.get(old_owner)

    if new_target_id:
        msg = (
            f"🔁 *Card Transferred to Your Account*\n"
            f"────────────────────\n"
            f"• Card ID: `#{meta['card_id']}`\n"
            f"• Card Code: `{meta['card_code']}`\n"
            f"• Purchase ID: `{meta['purchase_id']}`\n"
            f"• From: *{old_owner}* -> To: *{new_owner}*\n"
            f"• Face Value: {money(meta['face_value'])} {meta['currency']}\n"
            f"• Charge Applied: *{money(meta['charge'])}*\n"
            f"• Card Info:\n`{meta['raw_details']}`"
        )
        try:
            await bot_app.bot.send_message(chat_id=new_target_id, text=msg, parse_mode="Markdown")
        except Exception as e:
            log.error("Failed to send transferred card notice to %s: %s", new_owner, e)

    if old_target_id:
        old_msg = (
            f"📤 *Card Removed From Your Ledger*\n"
            f"Card `#{meta['card_id']}` (`{meta['card_code']}`) moved from *{old_owner}* to *{new_owner}*."
        )
        try:
            await bot_app.bot.send_message(chat_id=old_target_id, text=old_msg, parse_mode="Markdown")
        except Exception as e:
            log.error("Failed to send old-owner notice to %s: %s", old_owner, e)

def get_or_create_active_settlement(initiator_name: str = "") -> tuple[dict, bool]:
    with get_db() as con:
        cur = con.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            row = cur.execute("SELECT value FROM settings WHERE key='active_settlement_token'").fetchone()
            token = (row["value"] or "").strip() if row else ""
            s_row = None
            if token:
                s_row = cur.execute(
                    "SELECT * FROM settlements WHERE settlement_token=? AND status='pending'",
                    (token,),
                ).fetchone()
            if not s_row:
                s_row = cur.execute(
                    "SELECT * FROM settlements WHERE status='pending' ORDER BY id DESC LIMIT 1"
                ).fetchone()
            if not s_row:
                token = f"STL-{uuid.uuid4().hex[:8].upper()}"
                l_conf = 1 if initiator_name == "Loay" else 0
                t_conf = 1 if initiator_name == "Tahan" else 0
                ts = now_iso()
                l_at = ts if l_conf else None
                t_at = ts if t_conf else None
                cur.execute(
                    "INSERT INTO settlements(settlement_token, initiator, loay_confirmed, tahan_confirmed, loay_confirmed_at, tahan_confirmed_at, status, details_snapshot, created_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, 'pending', '', ?)",
                    (token, initiator_name, l_conf, t_conf, l_at, t_at, ts),
                )
                s_row = cur.execute("SELECT * FROM settlements WHERE settlement_token=?", (token,)).fetchone()
                cur.execute(
                    "INSERT OR REPLACE INTO settings(key, value) VALUES('active_settlement_token', ?)",
                    (token,),
                )
                cur.execute("COMMIT")
                return dict(s_row), True

            cur.execute(
                "INSERT OR REPLACE INTO settings(key, value) VALUES('active_settlement_token', ?)",
                (s_row["settlement_token"],),
            )
            cur.execute("COMMIT")
            return dict(s_row), False
        except Exception:
            cur.execute("ROLLBACK")
            raise

def process_mutual_settlement(token: str, actor_name: str, decision: str = "approve") -> tuple[str, bool, dict]:
    with get_db() as con:
        cur = con.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            settlement = cur.execute("SELECT * FROM settlements WHERE settlement_token=?", (token,)).fetchone()
            if not settlement:
                cur.execute(
                    "INSERT INTO settlements(settlement_token, initiator, loay_confirmed, tahan_confirmed, status, details_snapshot, created_at) "
                    "VALUES(?, ?, 0, 0, 'pending', '', ?)",
                    (token, actor_name, now_iso()),
                )
                settlement = cur.execute("SELECT * FROM settlements WHERE settlement_token=?", (token,)).fetchone()

            s_dict = dict(settlement)
            ts = now_iso()

            if decision == "reject":
                if s_dict["status"] != "rejected":
                    cur.execute(
                        "UPDATE settlements SET status='rejected', details_snapshot=? WHERE settlement_token=?",
                        (f"Rejected by {actor_name} at {ts}", token),
                    )
                    cur.execute(
                        "INSERT INTO movements(kind, person, amount, note, created_at) VALUES(?,?,?,?,?)",
                        ("Settlement Rejected", actor_name, 0.0, f"Mutual settlement [{token}] rejected by {actor_name}", ts),
                    )
                cur.execute("UPDATE settings SET value='' WHERE key='active_settlement_token'")
                updated_s = dict(cur.execute("SELECT * FROM settlements WHERE settlement_token=?", (token,)).fetchone())
                cur.execute("COMMIT")
                return (
                    f"❌ *تم رفض التسوية المشتركة ({token}) بواسطة {actor_name}*\n"
                    f"❌ *Mutual Settlement Rejected ({token}) by {actor_name}*",
                    True,
                    updated_s,
                )

            if s_dict["status"] == "pending":
                if actor_name == "Loay" and not s_dict["loay_confirmed"]:
                    cur.execute(
                        "UPDATE settlements SET loay_confirmed=1, loay_confirmed_at=? WHERE settlement_token=?",
                        (ts, token),
                    )
                elif actor_name == "Tahan" and not s_dict["tahan_confirmed"]:
                    cur.execute(
                        "UPDATE settlements SET tahan_confirmed=1, tahan_confirmed_at=? WHERE settlement_token=?",
                        (ts, token),
                    )

            updated_s = dict(cur.execute("SELECT * FROM settlements WHERE settlement_token=?", (token,)).fetchone())

            if updated_s["loay_confirmed"] and updated_s["tahan_confirmed"] and updated_s["status"] != "completed":
                profiles = cur.execute("SELECT name, balance FROM profiles").fetchall()
                snap_parts = []
                for p in profiles:
                    p_name = p["name"]
                    p_bal = Decimal(str(p["balance"]))
                    snap_parts.append(f"{p_name}:{money(p_bal)}")
                    cur.execute(
                        "UPDATE profiles SET previous_balance=?, balance=0.0, updated_at=? WHERE name=?",
                        (float(p_bal), ts, p_name),
                    )
                    cur.execute(
                        "INSERT INTO movements(kind, person, amount, note, created_at) VALUES(?,?,?,?,?)",
                        (
                            "System Settlement",
                            p_name,
                            0.0,
                            f"Balance settlement [{token}] completed. Saved prior balance {money(p_bal)} -> reset to $0.00",
                            ts,
                        ),
                    )
                snap_str = " | ".join(snap_parts)
                cur.execute(
                    "UPDATE settlements SET status='completed', details_snapshot=? WHERE settlement_token=?",
                    (snap_str, token),
                )
                cur.execute("UPDATE settings SET value='' WHERE key='active_settlement_token'")
                updated_s["status"] = "completed"
                updated_s["details_snapshot"] = snap_str
                cur.execute("COMMIT")
                return (
                    f"🔥 *تمت تصفية الأرصدة بنجاح ({token})*\n"
                    f"🔥 *BALANCE SETTLEMENT COMPLETED ({token})*\n"
                    f"Snapshot: `{snap_str}`\n"
                    f"Both Loay and Tahan current balances are now `$0.00`.",
                    True,
                    updated_s,
                )

            cur.execute("COMMIT")
            return "", False, updated_s
        except Exception:
            cur.execute("ROLLBACK")
            raise

def build_settlement_view(s_dict: dict | None = None, prefix_text: str = "", lang: str = "ar") -> tuple[str, InlineKeyboardMarkup]:
    current = s_dict or get_or_create_active_settlement()[0]
    token = current["settlement_token"]
    loay_p = get_user_profile("Loay")
    tahan_p = get_user_profile("Tahan")

    loay_bal = Decimal(str(loay_p["balance"]))
    tahan_bal = Decimal(str(tahan_p["balance"]))

    neg_lines = []
    if loay_bal < 0:
        neg_lines.append(f"• Loay deficit: *{money(loay_bal)}* | Binance Pay ID: `{BINANCE_PAY_IDS['Loay']}`")
    if tahan_bal < 0:
        neg_lines.append(f"• Tahan deficit: *{money(tahan_bal)}* | Binance Pay ID: `{BINANCE_PAY_IDS['Tahan']}`")
    neg_block = "\n" + "\n".join(neg_lines) if neg_lines else "\n• No negative deficits currently."

    loay_st = "Loay Approved ✅" if current.get("loay_confirmed") else "Loay Pending ⏳"
    tahan_st = "Tahan Approved ✅" if current.get("tahan_confirmed") else "Tahan Pending ⏳"

    status_block = (
        f"• {loay_st} (Balance: {money(loay_bal)})\n"
        f"• {tahan_st} (Balance: {money(tahan_bal)})"
    )

    if current.get("status") == "completed":
        snap = current.get("details_snapshot") or f"Loay:{money(loay_bal)} | Tahan:{money(tahan_bal)}"
        text = (
            f"🔥 *تمت تصفية الأرصدة ({token})*\n"
            f"────────────────────\n"
            f"{status_block}\n"
            f"Snapshot: `{snap}`\n"
            f"Both balances are now `$0.00`."
        )
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton(tr(lang, "settle_btn"), callback_data="inline_settle")],
                [InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh")],
            ]
        )
        return text, kb

    if current.get("status") == "rejected":
        text = (
            f"❌ *تم رفض التسوية المشتركة ({token})*\n"
            f"────────────────────\n"
            f"{status_block}\n"
            f"{current.get('details_snapshot') or ''}"
        )
        kb = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton(tr(lang, "settle_btn"), callback_data="inline_settle")],
                [InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh")],
            ]
        )
        return text, kb

    header = f"{prefix_text}\n\n" if prefix_text else ""
    text = (
        f"{header}⚡ *تصفية الأرصدة — التسوية المشتركة ({token})*\n"
        f"────────────────────\n"
        f"{status_block}\n"
        f"────────────────────\n"
        f"*Deficits & Binance Pay:*{neg_block}\n\n"
        f"اختر **موافق** لتصفية الأرصدة أو **رفض** لإلغاء التسوية."
    )
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ موافق (Approve)", callback_data=f"settle_confirm:{token}"),
                InlineKeyboardButton("❌ رفض (Reject)", callback_data=f"settle_reject:{token}"),
            ],
            [InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="inline_settle")],
        ]
    )
    return text, kb

async def notify_other_party_settlement(bot_app, actor_name: str, s_dict: dict, lang: str = "ar"):
    other_name = "Tahan" if actor_name == "Loay" else "Loay"
    other_id = USERS.get(other_name)
    if not other_id or not bot_app:
        return
    prefix = (
        f"🔔 *{actor_name}* فتح طلب تسوية مشتركة لتصفية الأرصدة.\n"
        f"🔔 *{actor_name}* initiated a mutual balance settlement request."
    )
    txt, kb = build_settlement_view(s_dict, prefix_text=prefix, lang=lang)
    try:
        await bot_app.bot.send_message(chat_id=other_id, text=txt, parse_mode="Markdown", reply_markup=kb)
    except Exception as e:
        log.error("Failed to notify %s about settlement: %s", other_name, e)

# ==================== TWO-PARTY FULL RESET ====================
def get_or_create_active_reset() -> dict:
    with get_db() as con:
        cur = con.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            row = cur.execute("SELECT value FROM settings WHERE key='active_reset_token'").fetchone()
            token = (row["value"] or "").strip() if row else ""
            r_row = None
            if token:
                r_row = cur.execute(
                    "SELECT * FROM resets WHERE reset_token=? AND status='pending'",
                    (token,),
                ).fetchone()
            if not r_row:
                r_row = cur.execute(
                    "SELECT * FROM resets WHERE status='pending' ORDER BY id DESC LIMIT 1"
                ).fetchone()
            if not r_row:
                token = f"RST-{uuid.uuid4().hex[:8].upper()}"
                cur.execute(
                    "INSERT INTO resets(reset_token, loay_confirmed, tahan_confirmed, status, created_at) "
                    "VALUES(?, 0, 0, 'pending', ?)",
                    (token, now_iso()),
                )
                r_row = cur.execute("SELECT * FROM resets WHERE reset_token=?", (token,)).fetchone()
            cur.execute(
                "INSERT OR REPLACE INTO settings(key, value) VALUES('active_reset_token', ?)",
                (r_row["reset_token"],),
            )
            cur.execute("COMMIT")
            return dict(r_row)
        except Exception:
            cur.execute("ROLLBACK")
            raise

def process_mutual_reset(token: str, actor_name: str) -> tuple[str, bool, dict]:
    with get_db() as con:
        cur = con.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            reset_row = cur.execute("SELECT * FROM resets WHERE reset_token=?", (token,)).fetchone()
            if not reset_row:
                cur.execute(
                    "INSERT INTO resets(reset_token, loay_confirmed, tahan_confirmed, status, created_at) "
                    "VALUES(?, 0, 0, 'pending', ?)",
                    (token, now_iso()),
                )
                reset_row = cur.execute("SELECT * FROM resets WHERE reset_token=?", (token,)).fetchone()

            r_dict = dict(reset_row)
            ts = now_iso()

            if r_dict["status"] != "completed":
                if actor_name == "Loay" and not r_dict["loay_confirmed"]:
                    cur.execute(
                        "UPDATE resets SET loay_confirmed=1, loay_confirmed_at=? WHERE reset_token=?",
                        (ts, token),
                    )
                elif actor_name == "Tahan" and not r_dict["tahan_confirmed"]:
                    cur.execute(
                        "UPDATE resets SET tahan_confirmed=1, tahan_confirmed_at=? WHERE reset_token=?",
                        (ts, token),
                    )

            updated_r = dict(cur.execute("SELECT * FROM resets WHERE reset_token=?", (token,)).fetchone())

            if updated_r["loay_confirmed"] and updated_r["tahan_confirmed"] and updated_r["status"] != "completed":
                cur.execute("DELETE FROM cards")
                cur.execute("DELETE FROM deposits")
                cur.execute("DELETE FROM movements")
                cur.execute("DELETE FROM queue")
                cur.execute("DELETE FROM reconciliations")
                cur.execute("DELETE FROM settlements WHERE status='pending'")
                cur.execute(
                    "UPDATE profiles SET previous_balance=0.0, deposits=0.0, balance=0.0, updated_at=?",
                    (ts,),
                )
                cur.execute("UPDATE settings SET value='Loay' WHERE key='next_owner'")
                cur.execute("UPDATE settings SET value='' WHERE key='active_reset_token'")
                cur.execute("UPDATE settings SET value='' WHERE key='active_settlement_token'")
                cur.execute(
                    "UPDATE resets SET status='completed' WHERE reset_token=?",
                    (token,),
                )
                updated_r["status"] = "completed"
                cur.execute("COMMIT")
                return (
                    f"♻️ *FULL SYSTEM RESET COMPLETED ({token})*\n"
                    f"All cards, deposits, movements, and queues have been wiped.\n"
                    f"Balances reset to `$0.00` and turn set to `Loay`.",
                    True,
                    updated_r,
                )

            cur.execute("COMMIT")
            return "", False, updated_r
        except Exception:
            cur.execute("ROLLBACK")
            raise

def build_reset_view(r_dict: dict | None = None, prefix_text: str = "", lang: str = "ar") -> tuple[str, InlineKeyboardMarkup]:
    current = r_dict or get_or_create_active_reset()
    token = current["reset_token"]
    loay_st = "Loay Confirmed ✅" if current.get("loay_confirmed") else "Loay Pending ⏳"
    tahan_st = "Tahan Confirmed ✅" if current.get("tahan_confirmed") else "Tahan Pending ⏳"

    if current.get("status") == "completed":
        text = (
            f"♻️ *FULL RESET COMPLETED ({token})*\n"
            f"────────────────────\n"
            f"• {loay_st}\n"
            f"• {tahan_st}\n\n"
            f"System started fresh from zero."
        )
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh")]])
        return text, kb

    header = f"{prefix_text}\n\n" if prefix_text else ""
    text = (
        f"{header}♻️ *Two-Party Full Reset ({token})*\n"
        f"────────────────────\n"
        f"• {loay_st}\n"
        f"• {tahan_st}\n\n"
        f"⚠️ Wipes all cards, deposits, movements & resets balances to `$0.00`.\n"
        f"Requires approval from both Loay and Tahan."
    )
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ Approve Full Reset", callback_data=f"reset_confirm:{token}")],
            [
                InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="inline_reset"),
                InlineKeyboardButton(tr(lang, "cancel_btn"), callback_data="cancel_action"),
            ],
        ]
    )
    return text, kb

def get_reconciliation_summary() -> tuple[str, dict]:
    with get_db() as con:
        profiles = {r["name"]: dict(r) for r in con.execute("SELECT * FROM profiles").fetchall()}
        cards_summary = {}
        for person in ("Loay", "Tahan"):
            c_row = con.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(face_value), 0) AS face_sum, COALESCE(SUM(charge), 0) AS charge_sum "
                "FROM cards WHERE owner=? AND status='active'",
                (person,),
            ).fetchone()
            d_row = con.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS dep_sum "
                "FROM deposits WHERE person=?",
                (person,),
            ).fetchone()
            p_info = profiles[person]
            prev_bal = Decimal(str(p_info["previous_balance"]))
            dep_sum = Decimal(str(d_row["dep_sum"]))
            charge_sum = Decimal(str(c_row["charge_sum"]))
            curr_bal = Decimal(str(p_info["balance"]))
            expected_bal = prev_bal + dep_sum - charge_sum
            diff = curr_bal - expected_bal

            cards_summary[person] = {
                "prev_bal": prev_bal,
                "dep_sum": dep_sum,
                "dep_cnt": d_row["cnt"],
                "face_sum": Decimal(str(c_row["face_sum"])),
                "charge_sum": charge_sum,
                "cards_cnt": c_row["cnt"],
                "curr_bal": curr_bal,
                "expected_bal": expected_bal,
                "diff": diff,
            }

        period_key = datetime.now().strftime("%Y-%m-%d")
        rec = con.execute("SELECT * FROM reconciliations WHERE period_key=?", (period_key,)).fetchone()
        if not rec:
            con.execute(
                "INSERT INTO reconciliations(period_key, status, created_at) VALUES(?, 'pending', ?)",
                (period_key, now_iso()),
            )
            rec = con.execute("SELECT * FROM reconciliations WHERE period_key=?", (period_key,)).fetchone()
        rec_dict = dict(rec)

    all_matched = all(cards_summary[p]["diff"] == 0 for p in ("Loay", "Tahan"))
    both_confirmed = bool(rec_dict["loay_confirmed"]) and bool(rec_dict["tahan_confirmed"])

    if all_matched and both_confirmed:
        rec_status = "🟢 Completed & Confirmed by Both"
    elif all_matched:
        rec_status = "🟡 Accounts Balanced - Awaiting Both Confirmations"
    else:
        rec_status = "🔴 Mathematical Discrepancy Detected"

    lines = [
        f"🤝 *Ledger Reconciliation ({rec_dict['period_key']})*",
        f"Status: *{rec_status}*",
        f"Loay Confirmation: {'✅ Confirmed' if rec_dict['loay_confirmed'] else '⏳ Pending'} | Tahan Confirmation: {'✅ Confirmed' if rec_dict['tahan_confirmed'] else '⏳ Pending'}",
        "────────────────────",
    ]

    for person in ("Loay", "Tahan"):
        s = cards_summary[person]
        diff_badge = "✅ Balanced ($0.00)" if s["diff"] == 0 else f"⚠️ Variance: {money(s['diff'])}"
        lines.extend([
            f"👤 *{person}:*",
            f"• Prior Balance: {money(s['prev_bal'])}",
            f"• Deposits: {money(s['dep_sum'])} ({s['dep_cnt']} records)",
            f"• Active Cards: {s['cards_cnt']} unit(s) | Face Value: {money(s['face_sum'])} | Charged: {money(s['charge_sum'])}",
            f"• Current Balance: *{money(s['curr_bal'])}* | Expected: {money(s['expected_bal'])}",
            f"• Reconciliation State: *{diff_badge}*",
            "────────────────────",
        ])

    return "\n".join(lines), rec_dict

def confirm_reconciliation_for(person: str) -> str:
    if person not in ("Loay", "Tahan"):
        raise ValueError("Unauthorized user.")
    period_key = datetime.now().strftime("%Y-%m-%d")
    with get_db() as con:
        cur = con.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            rec = cur.execute("SELECT * FROM reconciliations WHERE period_key=?", (period_key,)).fetchone()
            if not rec:
                cur.execute(
                    "INSERT INTO reconciliations(period_key, status, created_at) VALUES(?, 'pending', ?)",
                    (period_key, now_iso()),
                )
                rec = cur.execute("SELECT * FROM reconciliations WHERE period_key=?", (period_key,)).fetchone()

            if person == "Loay":
                cur.execute(
                    "UPDATE reconciliations SET loay_confirmed=1, loay_confirmed_at=? WHERE period_key=?",
                    (now_iso(), period_key),
                )
            else:
                cur.execute(
                    "UPDATE reconciliations SET tahan_confirmed=1, tahan_confirmed_at=? WHERE period_key=?",
                    (now_iso(), period_key),
                )

            updated = cur.execute("SELECT * FROM reconciliations WHERE period_key=?", (period_key,)).fetchone()
            new_status = "completed" if (updated["loay_confirmed"] and updated["tahan_confirmed"]) else "partial"
            cur.execute("UPDATE reconciliations SET status=? WHERE period_key=?", (new_status, period_key))
            cur.execute(
                "INSERT INTO movements(kind, person, amount, note, created_at) VALUES(?,?,?,?,?)",
                ("Reconciliation Confirm", person, 0.0, f"Confirmed reconciliation for cycle {period_key}", now_iso()),
            )
            cur.execute("COMMIT")
            if new_status == "completed":
                return f"✅ *{person}* confirmed. The daily reconciliation cycle `{period_key}` is now marked as *Completed*."
            return f"✅ *{person}* confirmed. Awaiting confirmation from the second party."
        except Exception:
            cur.execute("ROLLBACK")
            raise

def format_cards_list(filter_owner: str | None = None, limit: int = 10) -> tuple[str, InlineKeyboardMarkup]:
    with get_db() as con:
        if filter_owner in ("Loay", "Tahan"):
            rows = con.execute(
                "SELECT * FROM cards WHERE owner=? AND status='active' ORDER BY id DESC LIMIT ?", (filter_owner, limit)
            ).fetchall()
            title = f"🃏 *Active Card Ledger — {filter_owner}*"
        else:
            rows = con.execute("SELECT * FROM cards WHERE status='active' ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            title = "🃏 *Active Card Ledger (All Records)*"

    if not rows:
        body = "No active cards found in the card registry."
    else:
        lines = [title, "────────────────────"]
        for r in rows:
            ack = "✅" if r["acknowledged"] else "⏳"
            lines.append(
                f"#{r['id']} | `{r['card_code']}` | *{r['owner']}* {ack}\n"
                f"• Reference: `{r['purchase_id']}` | Face: {money(r['face_value'])} {r['currency']} | Charge: {money(r['charge'])}\n"
                f"• Status: `{r['status']}` | `{r['created_at']}`"
            )
        body = "\n\n".join(lines)

    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("All", callback_data="cards_filter:ALL"),
                InlineKeyboardButton("Loay", callback_data="cards_filter:Loay"),
                InlineKeyboardButton("Tahan", callback_data="cards_filter:Tahan"),
            ],
            [
                InlineKeyboardButton("🔁 Transfer Card", callback_data="inline_transfer_help"),
                InlineKeyboardButton("📜 Movement Log", callback_data="show_movements"),
            ],
            [InlineKeyboardButton("🎛 Panel", callback_data="live_refresh")],
        ]
    )
    return body, kb

def format_recent_movements(limit: int = 15) -> str:
    with get_db() as con:
        rows = con.execute("SELECT * FROM movements ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    if not rows:
        return "📜 No movement logs found."
    lines = ["📜 *Movement & Settlement Audit Trail*", "────────────────────"]
    for r in rows:
        lines.append(f"• *[{r['kind']}]* *{r['person']}* — {money(r['amount'])}\n  Note: {r['note']} (`{r['created_at']}`)")
    return "\n".join(lines)

# ==================== CALLBACK & INTERACTION HANDLERS ====================
async def handle_callback_query(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.from_user:
        return
    uid = query.from_user.id
    if uid not in ID_TO_NAME:
        await query.answer("⛔ Unauthorized access.", show_alert=True)
        return

    actor_name = ID_TO_NAME[uid]
    lang = get_user_lang(actor_name)
    data = query.data or ""
    await query.answer()

    try:
        if data == "live_refresh":
            if query.message:
                save_live_panel(uid, query.message.chat_id, query.message.message_id)
            await safe_edit_message(
                query,
                get_system_overview(lang=lang),
                reply_markup=build_interactive_panel_keyboard(actor_name),
            )

        elif data == "inline_toggle":
            toggle_online_status(actor_name)
            if query.message:
                save_live_panel(uid, query.message.chat_id, query.message.message_id)
            asyncio.create_task(process_queue_items(context.application, PHONE_CLIENT_REF))
            await safe_edit_message(
                query,
                get_system_overview(lang=lang),
                reply_markup=build_interactive_panel_keyboard(actor_name),
            )

        elif data == "inline_lang":
            new_lang = toggle_user_lang(actor_name)
            if query.message:
                save_live_panel(uid, query.message.chat_id, query.message.message_id)
            await safe_edit_message(
                query,
                get_system_overview(lang=new_lang),
                reply_markup=build_interactive_panel_keyboard(actor_name),
            )

        elif data == "inline_menu":
            menu_body = f"{tr(lang, 'menu_title')}\n────────────────────\n{tr(lang, 'menu_desc')}"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh")]])
            await safe_edit_message(query, menu_body, reply_markup=kb)

        elif data == "inline_dash":
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh")]])
            await safe_edit_message(query, get_user_dashboard(actor_name, lang=lang), reply_markup=kb)

        elif data == "inline_transfer_help":
            context.user_data["state"] = "awaiting_transfer"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(tr(lang, "cancel_btn"), callback_data="cancel_action")]])
            await safe_edit_message(query, get_transfer_prompt_text(actor_name, lang=lang), reply_markup=kb)

        elif data == "inline_my_deposit":
            context.user_data["dep_target"] = actor_name
            context.user_data["state"] = "awaiting_deposit_amount"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(tr(lang, "cancel_btn"), callback_data="cancel_action")]])
            await safe_edit_message(
                query,
                tr(lang, "enter_dep_amt", target=actor_name),
                reply_markup=kb,
            )

        elif data == "undo_last_deposit":
            res_msg = delete_last_personal_deposit(actor_name, lang=lang)
            asyncio.create_task(auto_refresh_live_panels(context.application))
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton(tr(lang, "deposit_btn"), callback_data="inline_my_deposit")],
                    [InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh")],
                ]
            )
            await safe_edit_message(query, res_msg, reply_markup=kb)

        elif data == "inline_settle":
            active_s, created_now = get_or_create_active_settlement(initiator_name=actor_name)
            if created_now:
                asyncio.create_task(notify_other_party_settlement(context.application, actor_name, active_s, lang=lang))
            s_txt, s_kb = build_settlement_view(active_s, lang=lang)
            await safe_edit_message(query, s_txt, reply_markup=s_kb)

        elif data == "inline_reset":
            active_r = get_or_create_active_reset()
            r_txt, r_kb = build_reset_view(active_r, lang=lang)
            await safe_edit_message(query, r_txt, reply_markup=r_kb)

        elif data.startswith("reset_confirm:"):
            token = data.split(":", 1)[1]
            res_text, is_complete, updated_r = process_mutual_reset(token, actor_name)
            if is_complete:
                asyncio.create_task(auto_refresh_live_panels(context.application))
                r_txt, r_kb = build_reset_view(updated_r, prefix_text=res_text, lang=lang)
                await safe_edit_message(query, r_txt, reply_markup=r_kb)
            else:
                r_txt, r_kb = build_reset_view(updated_r, lang=lang)
                await safe_edit_message(query, r_txt, reply_markup=r_kb)

        elif data.startswith("confirm_dep:"):
            token = data.split(":", 1)[1]
            result_text = execute_confirmed_deposit(token, actor_name)
            asyncio.create_task(auto_refresh_live_panels(context.application))
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton(tr(lang, "undo_dep_btn"), callback_data="undo_last_deposit")],
                    [InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh")],
                ]
            )
            await safe_edit_message(query, result_text, reply_markup=kb)

        elif data.startswith("cards_filter:"):
            flt = data.split(":", 1)[1]
            owner_arg = None if flt == "ALL" else flt
            txt, kb = format_cards_list(owner_arg)
            await safe_edit_message(query, txt, reply_markup=kb)

        elif data == "show_movements":
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh")]])
            await safe_edit_message(query, format_recent_movements(15), reply_markup=kb)

        elif data == "confirm_rec":
            res_msg = confirm_reconciliation_for(actor_name)
            summary_txt, _ = get_reconciliation_summary()
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("✅ Confirm Reconciliation", callback_data="confirm_rec")],
                    [InlineKeyboardButton("🔄 Refresh Data", callback_data="refresh_rec")],
                ]
            )
            await safe_edit_message(query, f"{res_msg}\n\n{summary_txt}", reply_markup=kb)

        elif data == "refresh_rec":
            summary_txt, _ = get_reconciliation_summary()
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("✅ Confirm Reconciliation", callback_data="confirm_rec")],
                    [InlineKeyboardButton("🔄 Refresh Data", callback_data="refresh_rec")],
                ]
            )
            await safe_edit_message(query, summary_txt, reply_markup=kb)

        elif data.startswith("ack_card:"):
            card_id = int(data.split(":", 1)[1])
            with get_db() as con:
                row = con.execute("SELECT * FROM cards WHERE id=?", (card_id,)).fetchone()
                if not row:
                    await safe_edit_message(query, "⚠️ Card identification record missing.")
                    return
                con.execute("UPDATE cards SET acknowledged=1 WHERE id=?", (card_id,))
            await safe_edit_message(
                query,
                f"✅ *Acknowledged Card Record #{row['id']}*\n"
                f"• Identifier: `{row['card_code']}`\n"
                f"• Owner: *{row['owner']}*\n"
                f"• Reference: `{row['purchase_id']}`\n"
                f"• Base Value: {money(row['face_value'])} {row['currency']}\n"
                f"• Charge: {money(row['charge'])}\n"
                f"• Status: `{row['status']}`\n"
                f"• Timestamp: `{row['created_at']}`\n"
                f"• Raw Payload:\n`{row['raw_details']}`",
            )

        elif data.startswith("settle_confirm:"):
            token = data.split(":", 1)[1]
            res_text, is_complete, updated_s = process_mutual_settlement(token, actor_name, decision="approve")
            if is_complete:
                asyncio.create_task(auto_refresh_live_panels(context.application))
                s_txt, s_kb = build_settlement_view(updated_s, prefix_text=res_text, lang=lang)
                await safe_edit_message(query, s_txt, reply_markup=s_kb)
            else:
                s_txt, s_kb = build_settlement_view(updated_s, lang=lang)
                await safe_edit_message(query, s_txt, reply_markup=s_kb)

        elif data.startswith("settle_reject:"):
            token = data.split(":", 1)[1]
            res_text, _, updated_s = process_mutual_settlement(token, actor_name, decision="reject")
            s_txt, s_kb = build_settlement_view(updated_s, prefix_text=res_text, lang=lang)
            await safe_edit_message(query, s_txt, reply_markup=s_kb)

        elif data == "cancel_action":
            context.user_data.pop("state", None)
            context.user_data.pop("dep_target", None)
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh")]])
            await safe_edit_message(query, tr(lang, "cancelled"), reply_markup=kb)

    except Exception as e:
        log.error("Button handling error on payload %s: %s", data, e)
        await safe_edit_message(query, tr(lang, "err_generic", err=e))

async def handle_user_interaction(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    uid = update.effective_user.id
    if uid not in ID_TO_NAME:
        await update.message.reply_text(TEXTS["ar"]["unauthorized"])
        return

    current_user_name = ID_TO_NAME[uid]
    lang = get_user_lang(current_user_name)
    user_markup = build_main_keyboard(current_user_name)
    txt = (update.message.text or update.message.caption or "").strip()

    btn_labels = []
    if update.message.reply_markup and update.message.reply_markup.inline_keyboard:
        for row in update.message.reply_markup.inline_keyboard:
            for b in row:
                if b.text:
                    btn_labels.append(b.text)
    btns_str = " | ".join(btn_labels)

    if is_matching_psb_message(txt, btns_str):
        await enqueue_incoming_message(
            txt,
            source_chat_id=update.message.chat_id,
            source_msg_id=update.message.message_id,
            buttons_text=btns_str,
        )
        await update.message.reply_text(
            tr(lang, "enqueued"),
            parse_mode="Markdown",
            reply_markup=user_markup,
        )
        return

    state = context.user_data.get("state")
    if state == "awaiting_deposit_amount":
        context.user_data.pop("state", None)
        target = current_user_name
        context.user_data.pop("dep_target", None)
        try:
            amt = Decimal(txt)
            if amt <= 0:
                raise ValueError("Deposit amount must be greater than zero.")
            token = f"DEP-{uuid.uuid4().hex[:10].upper()}"
            with get_db() as con:
                con.execute(
                    "INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)",
                    (f"pending_dep:{token}", f"{target}|{amt}|Personal Account"),
                )
            kb = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(tr(lang, "confirm_dep_btn"), callback_data=f"confirm_dep:{token}"),
                        InlineKeyboardButton(tr(lang, "cancel_btn"), callback_data="cancel_action"),
                    ]
                ]
            )
            await update.message.reply_text(
                tr(lang, "dep_verify", target=target, amt=money(amt), token=token),
                parse_mode="Markdown",
                reply_markup=kb,
            )
        except (InvalidOperation, ValueError) as e:
            await update.message.reply_text(tr(lang, "invalid_num", err=e), reply_markup=user_markup)
        return

    if state == "awaiting_transfer":
        context.user_data.pop("state", None)
        try:
            parts = [p.strip() for p in re.split(r"[|\s]+", txt) if p.strip()]
            if len(parts) < 2:
                raise ValueError("Format: `[Card ID] [New Owner]` (e.g., `5 Tahan`)")
            c_id = int(parts[0])
            target = normalize_owner_label(parts[1])
            res, meta = await transfer_card_ownership(c_id, target, actor_name=current_user_name)
            asyncio.create_task(notify_card_transferred(context.application, meta))
            asyncio.create_task(auto_refresh_live_panels(context.application))
            await update.message.reply_text(res, parse_mode="Markdown", reply_markup=build_main_keyboard(current_user_name))
        except Exception as e:
            await update.message.reply_text(tr(lang, "transfer_err", err=e), reply_markup=user_markup)
        return

    try:
        if txt in ("🚀 Start", "🚀 ستارت"):
            await cmd_start(update, context)

        elif is_toggle_status_text(txt):
            toggle_online_status(current_user_name)
            asyncio.create_task(process_queue_items(context.application, PHONE_CLIENT_REF))
            asyncio.create_task(auto_refresh_live_panels(context.application))
            panel_msg = await update.message.reply_text(
                get_system_overview(lang=lang),
                parse_mode="Markdown",
                reply_markup=build_interactive_panel_keyboard(current_user_name),
            )
            save_live_panel(uid, panel_msg.chat_id, panel_msg.message_id)

        elif txt == tr(lang, "lang_btn"):
            new_lang = toggle_user_lang(current_user_name)
            await update.message.reply_text(
                tr(new_lang, "lang_updated"),
                parse_mode="Markdown",
                reply_markup=build_main_keyboard(current_user_name),
            )

        elif txt in ("🎛 Interactive Panel", "🎛 اللوحة التفاعلية", "📋 System Status", "📋 حالة النظام"):
            panel_msg = await update.message.reply_text(
                get_system_overview(lang=lang),
                parse_mode="Markdown",
                reply_markup=build_interactive_panel_keyboard(current_user_name),
            )
            save_live_panel(uid, panel_msg.chat_id, panel_msg.message_id)

        elif txt in ("📋 Menu", "📋 القائمة"):
            menu_body = f"{tr(lang, 'menu_title')}\n────────────────────\n{tr(lang, 'menu_desc')}"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh")]])
            await update.message.reply_text(menu_body, parse_mode="Markdown", reply_markup=kb)

        elif txt in ("💵 My Deposit", "💵 إيداعي"):
            context.user_data["dep_target"] = current_user_name
            context.user_data["state"] = "awaiting_deposit_amount"
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton(tr(lang, "undo_dep_btn"), callback_data="undo_last_deposit")],
                    [InlineKeyboardButton(tr(lang, "cancel_btn"), callback_data="cancel_action")],
                ]
            )
            await update.message.reply_text(
                tr(lang, "enter_dep_amt", target=current_user_name),
                parse_mode="Markdown",
                reply_markup=kb,
            )

        elif txt in ("📊 Dashboard", "📊 الحساب والرصيد"):
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(tr(lang, "refresh_btn"), callback_data="live_refresh")]])
            await update.message.reply_text(
                get_user_dashboard(current_user_name, lang=lang),
                parse_mode="Markdown",
                reply_markup=kb,
            )

        elif txt in ("🃏 Card Ledger", "🃏 سجل الكروت"):
            card_txt, card_kb = format_cards_list()
            await update.message.reply_text(card_txt, parse_mode="Markdown", reply_markup=card_kb)

        elif txt in ("🔁 Transfer Card", "🔁 نقل كارت"):
            context.user_data["state"] = "awaiting_transfer"
            await update.message.reply_text(
                get_transfer_prompt_text(current_user_name, lang=lang),
                parse_mode="Markdown",
                reply_markup=user_markup,
            )

        elif txt in ("🤝 Reconciliation", "🤝 المطابقة"):
            rec_txt, _ = get_reconciliation_summary()
            kb = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("✅ Confirm Reconciliation Cycle", callback_data="confirm_rec")],
                    [InlineKeyboardButton("🔄 Refresh Data Cache", callback_data="refresh_rec")],
                ]
            )
            await update.message.reply_text(rec_txt, parse_mode="Markdown", reply_markup=kb)

        elif txt in ("⚡ Mutual Settlement", "⚡ التسوية المشتركة"):
            active_s, created_now = get_or_create_active_settlement(initiator_name=current_user_name)
            if created_now:
                asyncio.create_task(notify_other_party_settlement(context.application, current_user_name, active_s, lang=lang))
            s_txt, s_kb = build_settlement_view(active_s, lang=lang)
            await update.message.reply_text(s_txt, parse_mode="Markdown", reply_markup=s_kb)

        elif txt in ("♻️ Reset All (2-Party)", "♻️ مسح شامل (طرفان)"):
            active_r = get_or_create_active_reset()
            r_txt, r_kb = build_reset_view(active_r, lang=lang)
            await update.message.reply_text(r_txt, parse_mode="Markdown", reply_markup=r_kb)

        else:
            await update.message.reply_text(
                tr(lang, "use_controls"),
                reply_markup=build_main_keyboard(current_user_name),
            )
    except Exception as e:
        await update.message.reply_text(tr(lang, "err_generic", err=e), reply_markup=user_markup)

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.message:
        return
    uid = update.effective_user.id
    if uid not in ID_TO_NAME:
        await update.message.reply_text(TEXTS["ar"]["unauthorized"])
        return
    name = ID_TO_NAME[uid]
    lang = get_user_lang(name)
    await update.message.reply_text(
        f"{tr(lang, 'welcome', user=name)}",
        parse_mode="Markdown",
        reply_markup=build_main_keyboard(name),
    )
    panel_msg = await update.message.reply_text(
        get_system_overview(lang=lang),
        parse_mode="Markdown",
        reply_markup=build_interactive_panel_keyboard(name),
    )
    save_live_panel(uid, panel_msg.chat_id, panel_msg.message_id)

# ==================== SCHEDULED MAINTENANCE ====================
async def daily_system_report(bot_app):
    while True:
        now_local = datetime.now()
        if now_local.hour == 0 and now_local.minute == 0:
            with get_db() as con:
                last_d = con.execute("SELECT value FROM settings WHERE key='last_report_date'").fetchone()["value"]
                today_str = now_local.strftime("%Y-%m-%d")
                if last_d != today_str:
                    con.execute("UPDATE settings SET value=? WHERE key='last_report_date'", (today_str,))
                    profiles = con.execute("SELECT * FROM profiles").fetchall()

                    rep_lines = ["🕛 *End of Day Settlement Audit Report*\n"]
                    for p in profiles:
                        bal = Decimal(str(p["balance"]))
                        status_str = "✅ Balanced" if bal >= 0 else "⚠️ Negative Deficit"
                        rep_lines.append(f"• *{p['name']}*: Closing Balance {money(bal)} ({status_str})")

                    full_rep = "\n".join(rep_lines)
                    for aid in (LOAY_ID, TAHAN_ID):
                        try:
                            await bot_app.bot.send_message(chat_id=aid, text=full_rep, parse_mode="Markdown")
                        except Exception as e:
                            log.error("Error broadcasting daily report to %s: %s", aid, e)
        await asyncio.sleep(30)

# ==================== SESSION MANAGEMENT ====================
def print_qr_ascii(url: str):
    try:
        import qrcode
        qr = qrcode.QRCode(border=1)
        qr.add_data(url)
        qr.make(fit=True)
        print("\n=== Scan Telethon Gateway QR using Telegram Desktop/Mobile (Settings -> Devices) ===")
        qr.print_ascii(invert=True)
    except Exception:
        print("\n=== Access Session Authentication Link ===")
    print("Direct Auth URL:", url)
    print("=================================================================================\n")

async def ensure_telethon_session(client: TelegramClient, bot_app):
    if await client.is_user_authorized():
        return True

    log.info("Initializing automated QR Code authentication sequence...")
    qr_login = await client.qr_login()
    print_qr_ascii(qr_login.url)

    for aid in (LOAY_ID, TAHAN_ID):
        try:
            await bot_app.bot.send_message(
                chat_id=aid,
                text="⚠️ *Listener Session Authorization Required*\nScan the generated QR code using Telegram device pairing settings.",
                parse_mode="Markdown",
            )
            await bot_app.bot.send_message(chat_id=aid, text=f"`{qr_login.url}`", parse_mode="Markdown")
        except Exception:
            pass

    try:
        await qr_login.wait(timeout=180)
    except SessionPasswordNeededError:
        pw = os.getenv("TELEGRAM_2FA_PASSWORD", "").strip()
        if pw:
            await client.sign_in(password=pw)
        else:
            log.error("2FA password required but not supplied via environment variables.")
            return False
    except Exception as e:
        log.error("Error awaiting QR authentication: %s", e)
        return False

    if await client.is_user_authorized():
        saved = client.session.save()
        with open(SESSION_FILE, "w", encoding="utf-8") as f:
            f.write(saved)
        log.info("Authentication session state committed successfully to %s", SESSION_FILE)
        return True
    return False

# ==================== ENTRY POINT ====================
def build_phone_client(bot_app) -> TelegramClient:
    client = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)

    async def handle_source_event(event):
        raw = event.raw_text or ""
        btn_texts = []
        if getattr(event, "buttons", None):
            for row in event.buttons:
                for b in row:
                    if getattr(b, "text", None):
                        btn_texts.append(b.text)
        await enqueue_incoming_message(
            raw,
            source_chat_id=event.chat_id,
            source_msg_id=event.id,
            buttons_text=" | ".join(btn_texts),
        )

    @client.on(events.NewMessage(chats=SOURCE_BOT, incoming=True))
    async def on_source_msg(event):
        await handle_source_event(event)

    @client.on(events.MessageEdited(chats=SOURCE_BOT, incoming=True))
    async def on_source_msg_edited(event):
        await handle_source_event(event)

    return client

async def run_system():
    global INCOMING_MSG_QUEUE, WORKER_TASK, PHONE_CLIENT_REF, BOT_APP_REF

    if not API_ID or not API_HASH:
        raise SystemExit("API_ID and API_HASH structural variables must be declared.")
    if not ADMIN_BOT_TOKEN:
        raise SystemExit("Administrative Bot initialization token missing.")

    init_db()

    INCOMING_MSG_QUEUE = asyncio.Queue()
    WORKER_TASK = asyncio.create_task(fast_message_worker())

    bot_app = Application.builder().token(ADMIN_BOT_TOKEN).build()
    BOT_APP_REF = bot_app
    bot_app.add_handler(CommandHandler("start", cmd_start))
    bot_app.add_handler(CallbackQueryHandler(handle_callback_query))
    bot_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_user_interaction))

    await bot_app.initialize()
    await bot_app.start()
    await bot_app.updater.start_polling(allowed_updates=Update.ALL_TYPES)

    asyncio.create_task(daily_system_report(bot_app))

    phone_client = build_phone_client(bot_app)
    PHONE_CLIENT_REF = phone_client
    await phone_client.connect()
    authorized = await ensure_telethon_session(phone_client, bot_app)

    try:
        if authorized:
            await process_queue_items(bot_app, phone_client)
            log.info("System execution framework active. Serial processing operational.")
            await phone_client.run_until_disconnected()
        else:
            log.warning("System entered standby mode awaiting secure authentication.")
            await asyncio.Event().wait()
    finally:
        if WORKER_TASK:
            WORKER_TASK.cancel()
        await phone_client.disconnect()
        await bot_app.updater.stop()
        await bot_app.stop()
        await bot_app.shutdown()

if __name__ == "__main__":
    asyncio.run(run_system())
