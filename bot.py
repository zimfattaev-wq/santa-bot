"""🎅 Тайный Санта — Telegram-бот.

Организатор создаёт игру и присылает список участников (текстом — по одному в строке, можно с номерами,
или файлом Excel/CSV). Бот сразу делает случайное распределение по кругу: каждый дарит ровно одному
и получает ровно от одного, себе выпасть нельзя. Участник открывает ссылку игры, находит себя в списке,
нажимает «🎲 Узнать, кому дарю» — и видит своего получателя. Дальше — пожелания и анонимная переписка
«Санта ↔ получатель» через бота.

Переменные окружения: BOT_TOKEN (обязательно), STATE_FILE (по умолчанию /data/santa.json или ./santa.json).
"""
import os
import io
import re
import csv
import json
import time
import html
import random
import asyncio
import logging
import difflib
import secrets
import string
from urllib.parse import quote

from telegram import Update, InlineKeyboardButton as B, InlineKeyboardMarkup as KB, BotCommand, WebAppInfo, MenuButtonWebApp
from telegram.constants import ParseMode
from telegram.error import Forbidden, BadRequest
from telegram.ext import (Application, CommandHandler, CallbackQueryHandler, MessageHandler,
                          ContextTypes, filters)

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("santa")

TOKEN = os.environ.get("BOT_TOKEN", "")
STATE_FILE = os.environ.get("STATE_FILE") or ("/data/santa.json" if os.path.isdir("/data") else "santa.json")
RND = random.SystemRandom()
# адрес мини-приложения: WEBAPP_URL или домен Railway (Settings → Networking → Generate Domain)
WEBAPP = (os.environ.get("WEBAPP_URL") or (("https://" + os.environ["RAILWAY_PUBLIC_DOMAIN"]) if os.environ.get("RAILWAY_PUBLIC_DOMAIN") else "")).rstrip("/")
e = lambda s: html.escape(str(s or ""))
PAGE = 24          # имён на странице выбора
MIN_PEOPLE = 3

# ================== ОПИСАНИЕ БОТА (профиль) ==================
DESC_RU = '🎅 Santify — твой помощник в организации Тайного Санты!\n\nСоздавай группы, добавляй участников через Excel или обычный список и запускай автоматическую жеребьёвку.\n\n🎁 Каждый участник узнаёт в личных сообщениях, кому он должен подарить подарок.\n🎲 Случайное распределение без повторений.\n👥 Несколько независимых групп.\n🤫 Полная конфиденциальность результатов.\n\nSantify — дари подарки, сохраняй интригу! 🎄\n\n👤 Создатель: @fedex_azim'
DESC_UZ = '🎅 Santify — Maxfiy Santa oʻyinini tashkil qilishda yordamchingiz!\n\nGuruhlar yarating, ishtirokchilarni Excel yoki oddiy roʻyxat orqali qoʻshing va avtomatik qurʼa tashlang.\n\n🎁 Har bir ishtirokchi kimga sovgʻa berishini shaxsiy xabarda bilib oladi.\n🎲 Takrorlarsiz tasodifiy taqsimot.\n👥 Bir nechta mustaqil guruhlar.\n🤫 Natijalar toʻliq maxfiy.\n\nSantify — sovgʻa qiling, sirni saqlang! 🎄\n\n👤 Yaratuvchi: @fedex_azim'
DESC_BOTH = '🎅 Santify — Тайный Санта без хлопот: создавай группы, добавляй участников из Excel или списка и запускай честную жеребьёвку. Каждый узнаёт в личке, кому дарить подарок. 🤫 Всё конфиденциально.\n\n🇺🇿 Santify — Maxfiy Santa oson: guruh yarating, ishtirokchilarni Excel yoki roʻyxatdan qoʻshing va adolatli qurʼa tashlang. Har kim kimga sovgʻa berishini shaxsiy xabarda biladi. 🤫 Hammasi maxfiy.\n\n🎄 Дари подарки, сохраняй интригу!\n👤 Создатель / Yaratuvchi: @fedex_azim'
SHORT_RU = '🎅 Santify — бот для Тайного Санты: группы, участники и случайная жеребьёвка. Создатель @fedex_azim'
SHORT_UZ = '🎅 Santify — Maxfiy Santa uchun bot: guruhlar, ishtirokchilar, tasodifiy qurʼa. Yaratuvchi @fedex_azim'

# ================== ТЕКСТЫ (ru / uz) ==================
T = {
 "ru": {
  "hello": "🎅 <b>Santify</b> — Тайный Санта\n\nСоздайте игру, пришлите список участников — и бот сам честно распределит, кто кому дарит. "
           "Каждый участник по ссылке находит себя в списке и нажимает «🎲 Узнать, кому дарю».",
  "new": "🎄 Создать игру", "games": "📋 Мои игры", "help": "❓ Как это работает",
  "help_t": "❓ <b>Как это работает</b>\n\n1️⃣ Нажмите «🎄 Создать игру», напишите название (например, группа ММТ-403).\n"
            "2️⃣ Пришлите список участников: текстом — по одному в строке (можно «1. Иванов», «2) Петров»), "
            "или файлом Excel / CSV — бот возьмёт столбец с именами.\n"
            "3️⃣ Бот перемешает участников по кругу: каждый дарит одному, себе выпасть нельзя.\n"
            "4️⃣ Отправьте ссылку игры в чат группы. Каждый нажимает «Старт», выбирает себя и узнаёт, кому дарит.\n\n"
            "🎁 Можно написать пожелания — их увидит только ваш Санта.\n💌 Можно анонимно написать своему получателю, а он — ответить Санте.\n"
            "🗂 Групп может быть сколько угодно — для каждой отдельная игра и ссылка.\n\n👤 Создатель: @fedex_azim",
  "ask_title": "✏️ Как назовём игру? Например: <i>Тайный Санта ММТ-403/26</i>",
  "ask_list": "👥 Пришлите список участников.\n\n• <b>Текстом</b> — по одному в строке, можно с номерами:\n<code>1. Иванов Иван\n2. Петрова Анна\n3. Ким Алина</code>\n"
              "• <b>Файлом</b> Excel (.xlsx) или CSV — бот найдёт столбец с именами.\n\nМинимум — 3 человека.",
  "few": "⚠️ Нашёл только {n} — нужно минимум 3 участника. Пришлите список ещё раз.",
  "dups": "\n⚠️ Повторы убраны: {d}",
  "created": "✅ Игра <b>{t}</b> создана! Участников: <b>{n}</b>.\nРаспределение уже сделано случайно и честно — его никто не видит.\n\n"
             "Отправьте эту ссылку участникам 👇\n{link}",
  "card": "🎄 <b>{t}</b>\n👥 Участников: <b>{n}</b>\n🙋 Нашли себя: <b>{j}</b> из {n}\n🎲 Узнали, кому дарят: <b>{d}</b> из {n}\n{extra}\n🔗 {link}",
  "budget_l": "💰 Бюджет: <b>{v}</b>\n", "date_l": "📅 Обмен подарками: <b>{v}</b>\n",
  "b_share": "📤 Поделиться ссылкой", "b_people": "👥 Участники", "b_shuffle": "🔀 Перемешать заново",
  "b_edit": "✏️ Изменить список", "b_budget": "💰 Бюджет", "b_date": "📅 Дата", "b_excel": "📥 Excel",
  "b_reveal": "🔓 Показать все пары", "b_del": "🗑 Удалить игру", "b_back": "← Назад", "b_join": "🙋 Я тоже участвую",
  "share_text": "🎅 Тайный Санта: {t}! Нажми, найди себя в списке и узнай, кому даришь 🎁",
  "no_games": "У вас пока нет игр. Нажмите «🎄 Создать игру».",
  "my_games": "📋 <b>Ваши игры</b>",
  "people": "👥 <b>Участники</b> — {t}\n✅ — нашёл себя, 🎲 — узнал, кому дарит\n\n{rows}",
  "unbind_hint": "\nНажмите на имя, чтобы отвязать аккаунт (если человек ошибся).",
  "unbound": "🔓 {n} отвязан — теперь его имя снова свободно.",
  "shuffle_q": "🔀 Перемешать заново? {warn}Новое распределение будет случайным.",
  "shuffle_warn": "⚠️ <b>{d} человек уже узнали, кому дарят</b> — их результат сбросится, и им придётся узнать заново.\n",
  "yes": "✅ Да", "no": "Отмена",
  "shuffled": "🔀 Готово — участники перемешаны заново.",
  "shuffled_note": "🔀 Организатор перемешал Тайного Санту «{t}» заново. Нажмите «🎲 Узнать, кому дарю» ещё раз.",
  "edit_locked": "✏️ Список нельзя менять: {d} человек уже узнали, кому дарят. Сначала «🔀 Перемешать заново» — или создайте новую игру.",
  "ask_budget": "💰 Напишите бюджет подарка, например: <i>до 100 000 сум</i>",
  "ask_date": "📅 Когда обмен подарками? Например: <i>27 декабря, после 3-й пары</i>",
  "saved": "✅ Сохранено.",
  "reveal_q": "🔓 Показать все пары? Тогда вы узнаете, кто кому дарит — в том числе, кто дарит вам, если вы участник. Точно?",
  "pairs": "🔓 <b>Все пары</b> — {t}\n\n{rows}",
  "del_q": "🗑 Удалить игру «{t}»? Это нельзя отменить.",
  "deleted": "🗑 Игра удалена.",
  "excel_cap": "📥 {t}: участники и статусы",
  "excel_pairs_cap": "📥 {t}: участники и пары (секретно!)",
  # участник
  "join": "🎅 <b>{t}</b>\n{extra}\nНайдите себя в списке 👇 Можно просто написать фамилию.",
  "join_none": "😕 Все имена в этой игре уже заняты. Если вашего имени нет — напишите организатору.",
  "no_game": "😕 Игра не найдена — возможно, её удалили. Попросите у организатора новую ссылку.",
  "confirm_me": "Вы — <b>{n}</b>? После подтверждения поменять нельзя (только через организатора).",
  "taken": "😕 Это имя уже выбрал другой человек. Если это вы — напишите организатору.",
  "already": "Вы уже в игре как <b>{n}</b>.",
  "you_are": "👋 Вы в игре как <b>{n}</b>.\n{extra}\nНажмите кнопку — и узнаете, кому дарите подарок 🎁",
  "b_draw": "🎲 Узнать, кому дарю", "b_my": "🎁 Кому я дарю", "b_wish": "✍️ Мои пожелания",
  "b_msg": "💌 Написать получателю", "b_reply": "✉️ Ответить Санте", "b_more": "Ещё ▸", "b_prev": "◂ Назад",
  "rolling": "🎲 Перемешиваю…", "rolling2": "🎲 {n}…",
  "result": "🎉 <b>Вы — Тайный Санта для:</b>\n\n🎁 <b>{n}</b>\n\n{wish}{extra}🤫 Никому не говорите!",
  "wish_of": "📝 Пожелания: <i>{w}</i>\n\n", "no_wish": "📝 Пожеланий пока нет — бот сообщит, когда они появятся.\n\n",
  "ask_wish": "✍️ Напишите, что бы вам хотелось получить (или чего точно не надо). Это увидит только ваш Тайный Санта.",
  "wish_saved": "✅ Пожелания сохранены — ваш Санта их увидит.",
  "wish_new": "📝 Ваш получатель <b>{n}</b> написал пожелания:\n<i>{w}</i>",
  "ask_msg": "💌 Напишите сообщение получателю. Он не узнает, что это вы.",
  "msg_in": "💌 <b>Сообщение от вашего Тайного Санты:</b>\n\n{m}",
  "msg_sent": "✅ Отправлено анонимно.",
  "msg_wait": "⏳ Ваш получатель ещё не зашёл в бота — сообщение не дойдёт. Попробуйте позже.",
  "ask_reply": "✉️ Напишите ответ своему Тайному Санте.",
  "reply_in": "✉️ <b>Ответ от вашего получателя ({n}):</b>\n\n{m}",
  "reply_wait": "⏳ Ваш Санта ещё не узнал, кому дарит, — ответ не дойдёт. Попробуйте позже.",
  "all_drawn": "🎉 В игре «{t}» все {n} участников узнали, кому дарят!",
  "found": "🔎 Нашёл похожие имена:", "not_found": "🔎 Не нашёл «{q}». Выберите из списка или напишите иначе.",
  "lang_set": "✅ Язык: русский",
  "cancel": "Отменено.", "b_cancel": "✖️ Отмена",
  "b_app": "🎄 Открыть мини-приложение", "b_app_game": "🎄 Открыть в мини-приложении",
 },
 "uz": {
  "hello": "🎅 <b>Santify</b> — Maxfiy Santa\n\nOʻyin yarating, ishtirokchilar roʻyxatini yuboring — bot kim kimga sovgʻa berishini adolatli taqsimlaydi. "
           "Har bir ishtirokchi havola orqali oʻzini roʻyxatdan topadi va «🎲 Kimga sovgʻa beraman?» tugmasini bosadi.",
  "new": "🎄 Oʻyin yaratish", "games": "📋 Oʻyinlarim", "help": "❓ Qanday ishlaydi",
  "help_t": "❓ <b>Qanday ishlaydi</b>\n\n1️⃣ «🎄 Oʻyin yaratish»ni bosing, nom yozing (masalan, MMT-403 guruhi).\n"
            "2️⃣ Ishtirokchilar roʻyxatini yuboring: matn — har biri yangi qatorda («1. Ivanov» boʻlishi mumkin) yoki Excel / CSV fayl.\n"
            "3️⃣ Bot hammani aralashtiradi: har kim bittaga sovgʻa beradi, oʻzi oʻziga tushmaydi.\n"
            "4️⃣ Havolani guruh chatiga yuboring. Har kim «Start»ni bosib, oʻzini tanlaydi va kimga sovgʻa berishini biladi.\n\n"
            "🎁 Istaklaringizni yozing — ularni faqat Santangiz koʻradi.\n💌 Oluvchingizga anonim yozishingiz mumkin, u esa Santaga javob beradi.\n\n👤 Yaratuvchi: @fedex_azim",
  "ask_title": "✏️ Oʻyin nomi? Masalan: <i>Yashirin Santa MMT-403/26</i>",
  "ask_list": "👥 Ishtirokchilar roʻyxatini yuboring.\n\n• <b>Matn</b> — har biri yangi qatorda:\n<code>1. Ivanov Ivan\n2. Petrova Anna\n3. Kim Alina</code>\n"
              "• <b>Fayl</b> Excel (.xlsx) yoki CSV.\n\nKamida 3 kishi.",
  "few": "⚠️ Faqat {n} kishi topildi — kamida 3 ta kerak. Roʻyxatni qayta yuboring.",
  "dups": "\n⚠️ Takrorlar olib tashlandi: {d}",
  "created": "✅ <b>{t}</b> oʻyini yaratildi! Ishtirokchilar: <b>{n}</b>.\nTaqsimot tasodifiy va adolatli qilindi — uni hech kim koʻrmaydi.\n\n"
             "Bu havolani ishtirokchilarga yuboring 👇\n{link}",
  "card": "🎄 <b>{t}</b>\n👥 Ishtirokchilar: <b>{n}</b>\n🙋 Oʻzini topdi: <b>{j}</b> / {n}\n🎲 Kimga berishini bildi: <b>{d}</b> / {n}\n{extra}\n🔗 {link}",
  "budget_l": "💰 Byudjet: <b>{v}</b>\n", "date_l": "📅 Sovgʻa almashish: <b>{v}</b>\n",
  "b_share": "📤 Havolani ulashish", "b_people": "👥 Ishtirokchilar", "b_shuffle": "🔀 Qayta aralashtirish",
  "b_edit": "✏️ Roʻyxatni oʻzgartirish", "b_budget": "💰 Byudjet", "b_date": "📅 Sana", "b_excel": "📥 Excel",
  "b_reveal": "🔓 Barcha juftlar", "b_del": "🗑 Oʻyinni oʻchirish", "b_back": "← Orqaga", "b_join": "🙋 Men ham qatnashaman",
  "share_text": "🎅 Yashirin Santa: {t}! Bos, oʻzingni roʻyxatdan top va kimga sovgʻa berishingni bil 🎁",
  "no_games": "Hali oʻyinlaringiz yoʻq. «🎄 Oʻyin yaratish»ni bosing.",
  "my_games": "📋 <b>Oʻyinlaringiz</b>",
  "people": "👥 <b>Ishtirokchilar</b> — {t}\n✅ — oʻzini topdi, 🎲 — kimga berishini bildi\n\n{rows}",
  "unbind_hint": "\nAkkauntni ajratish uchun ismni bosing (agar xato tanlagan boʻlsa).",
  "unbound": "🔓 {n} ajratildi — ism yana boʻsh.",
  "shuffle_q": "🔀 Qayta aralashtiraylikmi? {warn}Yangi taqsimot tasodifiy boʻladi.",
  "shuffle_warn": "⚠️ <b>{d} kishi allaqachon kimga berishini bilgan</b> — natijasi bekor boʻladi.\n",
  "yes": "✅ Ha", "no": "Bekor",
  "shuffled": "🔀 Tayyor — qayta aralashtirildi.",
  "shuffled_note": "🔀 Tashkilotchi «{t}» oʻyinini qayta aralashtirdi. «🎲 Kimga sovgʻa beraman?»ni yana bosing.",
  "edit_locked": "✏️ Roʻyxatni oʻzgartirib boʻlmaydi: {d} kishi allaqachon bilgan. Avval «🔀 Qayta aralashtirish» yoki yangi oʻyin yarating.",
  "ask_budget": "💰 Sovgʻa byudjetini yozing, masalan: <i>100 000 soʻmgacha</i>",
  "ask_date": "📅 Sovgʻa almashish qachon? Masalan: <i>27-dekabr, 3-paradan keyin</i>",
  "saved": "✅ Saqlandi.",
  "reveal_q": "🔓 Barcha juftlarni koʻrsataymi? Shunda kim kimga berishini, jumladan sizga kim berishini bilasiz. Aniqmi?",
  "pairs": "🔓 <b>Barcha juftlar</b> — {t}\n\n{rows}",
  "del_q": "🗑 «{t}» oʻyinini oʻchiraymi? Qaytarib boʻlmaydi.",
  "deleted": "🗑 Oʻyin oʻchirildi.",
  "excel_cap": "📥 {t}: ishtirokchilar va holat",
  "excel_pairs_cap": "📥 {t}: ishtirokchilar va juftlar (maxfiy!)",
  "join": "🎅 <b>{t}</b>\n{extra}\nOʻzingizni roʻyxatdan toping 👇 Familiyani yozsangiz ham boʻladi.",
  "join_none": "😕 Bu oʻyindagi barcha ismlar band. Ismingiz boʻlmasa — tashkilotchiga yozing.",
  "no_game": "😕 Oʻyin topilmadi — oʻchirilgan boʻlishi mumkin. Tashkilotchidan yangi havola soʻrang.",
  "confirm_me": "Siz — <b>{n}</b>misiz? Tasdiqlagandan keyin oʻzgartirib boʻlmaydi (faqat tashkilotchi orqali).",
  "taken": "😕 Bu ismni boshqa odam tanlagan. Agar bu siz boʻlsangiz — tashkilotchiga yozing.",
  "already": "Siz oʻyindasiz: <b>{n}</b>.",
  "you_are": "👋 Siz oʻyindasiz: <b>{n}</b>.\n{extra}\nTugmani bosing — kimga sovgʻa berishingizni bilasiz 🎁",
  "b_draw": "🎲 Kimga sovgʻa beraman?", "b_my": "🎁 Kimga beraman", "b_wish": "✍️ Istaklarim",
  "b_msg": "💌 Oluvchiga yozish", "b_reply": "✉️ Santaga javob", "b_more": "Yana ▸", "b_prev": "◂ Orqaga",
  "rolling": "🎲 Aralashtiryapman…", "rolling2": "🎲 {n}…",
  "result": "🎉 <b>Siz shu kishining Yashirin Santasisiz:</b>\n\n🎁 <b>{n}</b>\n\n{wish}{extra}🤫 Hech kimga aytmang!",
  "wish_of": "📝 Istaklari: <i>{w}</i>\n\n", "no_wish": "📝 Hali istak yoʻq — paydo boʻlsa, bot xabar beradi.\n\n",
  "ask_wish": "✍️ Nima olishni xohlaysiz (yoki nima kerak emas)? Buni faqat Santangiz koʻradi.",
  "wish_saved": "✅ Istaklar saqlandi — Santangiz koʻradi.",
  "wish_new": "📝 Oluvchingiz <b>{n}</b> istak yozdi:\n<i>{w}</i>",
  "ask_msg": "💌 Oluvchiga xabar yozing. U sizligingizni bilmaydi.",
  "msg_in": "💌 <b>Yashirin Santangizdan xabar:</b>\n\n{m}",
  "msg_sent": "✅ Anonim yuborildi.",
  "msg_wait": "⏳ Oluvchingiz hali botga kirmagan — xabar yetmaydi. Keyinroq urinib koʻring.",
  "ask_reply": "✉️ Yashirin Santangizga javob yozing.",
  "reply_in": "✉️ <b>Oluvchingizdan javob ({n}):</b>\n\n{m}",
  "reply_wait": "⏳ Santangiz hali kimga berishini bilmagan — javob yetmaydi. Keyinroq urinib koʻring.",
  "all_drawn": "🎉 «{t}» oʻyinida barcha {n} ishtirokchi kimga berishini bildi!",
  "found": "🔎 Oʻxshash ismlar:", "not_found": "🔎 «{q}» topilmadi. Roʻyxatdan tanlang yoki boshqacha yozing.",
  "lang_set": "✅ Til: oʻzbekcha",
  "cancel": "Bekor qilindi.", "b_cancel": "✖️ Bekor",
  "b_app": "🎄 Mini-ilovani ochish", "b_app_game": "🎄 Mini-ilovada ochish",
 },
}

# ================== ХРАНИЛИЩЕ ==================
def load():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"games": {}, "users": {}}
    except Exception:
        log.exception("state not read")
        return {"games": {}, "users": {}}


S = load()
S.setdefault("games", {})
S.setdefault("users", {})


def save():
    tmp = STATE_FILE + ".tmp"
    d = os.path.dirname(STATE_FILE)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(S, f, ensure_ascii=False)
    os.replace(tmp, STATE_FILE)


def user(u):
    rec = S["users"].setdefault(str(u.id), {})
    rec["name"] = " ".join(x for x in [u.first_name, u.last_name] if x)
    rec["un"] = u.username or ""
    if "lang" not in rec:
        rec["lang"] = "uz" if (u.language_code or "").startswith("uz") else "ru"
    return rec


def L(uid):
    return S["users"].get(str(uid), {}).get("lang", "ru")


def tr(uid, k, **kw):
    s = T[L(uid)].get(k) or T["ru"][k]
    return s.format(**kw) if kw else s


# ================== СПИСОК УЧАСТНИКОВ ==================
NUM = re.compile(r"^\s*(?:[-–—•*·▪●]+|\(?\d{1,4}\s*[.)\-–:]?)\s*")
HEAD = {"фио", "ф.и.о", "ф.и.о.", "имя", "name", "names", "ism", "ismi", "familiya", "fio", "участник", "участники",
        "№", "n", "no", "#", "студент", "student", "talaba", "ism familiya", "фамилия имя"}


def clean_name(s):
    s = str(s or "").replace(" ", " ").strip()
    s = NUM.sub("", s, count=1).strip(" \t.,;")
    s = re.sub(r"\s+", " ", s)
    return s


def parse_text(txt):
    out = []
    for line in re.split(r"[\n\r]+", txt):
        parts = [line]
        if "," in line and line.count(",") >= 2 and len(line) < 400 and "\n" not in txt.strip():
            parts = line.split(",")                                    # «Иванов, Петров, Ким» одной строкой
        for p in parts:
            n = clean_name(p)
            if n and n.lower() not in HEAD and not re.fullmatch(r"[\d\s.,]+", n):
                out.append(n[:60])
    return out


def parse_rows(rows):
    """Строки таблицы → имена: берём столбец, где больше всего текстовых (не числовых) значений."""
    rows = [[("" if c is None else str(c)).strip() for c in r] for r in rows if any(c not in (None, "") for c in r)]
    if not rows:
        return []
    w = max(len(r) for r in rows)
    best, score = 0, -1
    for j in range(w):
        col = [r[j] for r in rows if j < len(r)]
        txt = [v for v in col if v and re.search(r"[A-Za-zА-Яа-яЁёЎўҚқҒғҲҳʻʼ']", v) and v.lower() not in HEAD]
        sc = len(set(x.lower() for x in txt)) + 0.5 * sum(1 for x in txt if " " in x.strip())   # имена разные и часто из 2 слов
        if sc > score:
            best, score = j, sc
    names = []
    head0 = [c.lower() for c in rows[0]]
    # отдельный столбец «Имя» рядом с «Фамилией» — склеиваем
    join = best + 1 < len(head0) and head0[best + 1] in ("имя", "ism", "name", "first name", "ismi")
    for r in rows:
        if best < len(r):
            v = r[best]
            if v.lower() in HEAD:
                continue                                               # строка заголовков
            if join and best + 1 < len(r) and r[best + 1]:
                v = v + " " + r[best + 1]
            n = clean_name(v)
            if n and n.lower() not in HEAD and not re.fullmatch(r"[\d\s.,]+", n):
                names.append(n[:60])
    return names


def parse_file(name, data):
    name = (name or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        rows = []
        for ws in wb.worksheets:
            rows += list(ws.iter_rows(values_only=True))
            if rows:
                break                                                  # первый непустой лист
        return parse_rows(rows)
    if name.endswith((".csv", ".txt")):
        txt = data.decode("utf-8-sig", errors="ignore")
        if name.endswith(".txt"):
            return parse_text(txt)
        dialect = csv.Sniffer().sniff(txt[:2000], delimiters=",;\t") if txt.strip() else csv.excel
        return parse_rows(list(csv.reader(io.StringIO(txt), dialect)))
    return None


def dedup(names):
    seen, out, d = set(), [], []
    for n in names:
        k = n.lower()
        if k in seen:
            d.append(n)
            continue
        seen.add(k)
        out.append(n)
    return out, d


def make_cycle(n):
    """Один большой круг: i дарит p[i]. Себе не выпадает, каждый получает ровно один подарок."""
    order = list(range(n))
    RND.shuffle(order)
    gives = [0] * n
    for k in range(n):
        gives[order[k]] = order[(k + 1) % n]
    return gives


def new_code():
    while True:
        c = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))
        if c not in S["games"]:
            return c


# ================== ИГРА ==================
def link(ctx, code):
    return f"https://t.me/{ctx.bot.username}?start=g_{code}"


def extra(uid, g):
    s = ""
    if g.get("budget"):
        s += tr(uid, "budget_l", v=e(g["budget"]))
    if g.get("date"):
        s += tr(uid, "date_l", v=e(g["date"]))
    return s


def counts(g):
    ps = g["people"]
    return len(ps), sum(1 for p in ps if p.get("uid")), sum(1 for p in ps if p.get("drawn"))


def idx_of(g, uid):
    for i, p in enumerate(g["people"]):
        if p.get("uid") == str(uid):
            return i
    return None


def santa_of(g, i):
    return g["gives"].index(i)


async def send(ctx, uid, text, kb=None):
    try:
        await ctx.bot.send_message(int(uid), text, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True)
        return True
    except (Forbidden, BadRequest) as ex:
        log.info("send %s: %s", uid, ex)
        return False


async def reply(update, text, kb=None):
    q = update.callback_query
    if q:
        try:
            await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True)
            return
        except BadRequest as ex:
            if "not modified" in str(ex):
                return
    await update.effective_chat.send_message(text, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True)


def app_btn(uid, code=None):
    if not WEBAPP:
        return []
    url = WEBAPP + (f"/?g={code}" if code else "/")
    return [[B(tr(uid, "b_app_game" if code else "b_app"), web_app=WebAppInfo(url=url))]]


def main_kb(uid):
    return KB(app_btn(uid) + [[B(tr(uid, "new"), callback_data="new")], [B(tr(uid, "games"), callback_data="my")],
                              [B(tr(uid, "help"), callback_data="help"), B("🇷🇺 / 🇺🇿", callback_data="lang")]])


def cancel_kb(uid):
    return KB([[B(tr(uid, "b_cancel"), callback_data="cancel")]])


# ---------- организатор ----------
def card_text(ctx, uid, g):
    n, j, d = counts(g)
    return tr(uid, "card", t=e(g["title"]), n=n, j=j, d=d, extra=extra(uid, g), link=link(ctx, g["code"]))


def card_kb(ctx, uid, g):
    c = g["code"]
    share = f"https://t.me/share/url?url={quote(link(ctx, c))}&text={quote(tr(uid, 'share_text', t=g['title']))}"
    rows = [[B(tr(uid, "b_share"), url=share)]] + app_btn(uid, c) + [
            [B(tr(uid, "b_people"), callback_data=f"pl:{c}"), B(tr(uid, "b_excel"), callback_data=f"xl:{c}")],
            [B(tr(uid, "b_budget"), callback_data=f"bd:{c}"), B(tr(uid, "b_date"), callback_data=f"dt:{c}")],
            [B(tr(uid, "b_edit"), callback_data=f"ed:{c}"), B(tr(uid, "b_shuffle"), callback_data=f"sh:{c}")],
            [B(tr(uid, "b_reveal"), callback_data=f"rv:{c}")]]
    if idx_of(g, uid) is None:
        rows.append([B(tr(uid, "b_join"), url=link(ctx, c))])
    rows.append([B(tr(uid, "b_del"), callback_data=f"del:{c}"), B(tr(uid, "b_back"), callback_data="my")])
    return KB(rows)


async def show_card(update, ctx, g):
    uid = update.effective_user.id
    await reply(update, card_text(ctx, uid, g), card_kb(ctx, uid, g))


async def create_game(update, ctx, names):
    uid = update.effective_user.id
    names, d = dedup(names)
    if len(names) < MIN_PEOPLE:
        await update.effective_chat.send_message(tr(uid, "few", n=len(names)), parse_mode=ParseMode.HTML, reply_markup=cancel_kb(uid))
        return
    w = ctx.user_data.get("wait") or {}
    code = w.get("code")
    if code and code in S["games"]:                                    # правка списка существующей игры
        g = S["games"][code]
        old = {p["name"].lower(): p for p in g["people"]}
        g["people"] = [{"name": n, "uid": (old.get(n.lower()) or {}).get("uid"), "wish": (old.get(n.lower()) or {}).get("wish", ""),
                        "drawn": False} for n in names]
        g["gives"] = make_cycle(len(names))
    else:
        code = new_code()
        g = S["games"][code] = {"code": code, "owner": str(uid), "title": w.get("title") or "Тайный Санта",
                                "created": int(time.time()), "people": [{"name": n, "uid": None, "wish": "", "drawn": False} for n in names],
                                "gives": make_cycle(len(names))}
    save()
    ctx.user_data.pop("wait", None)
    txt = tr(uid, "created", t=e(g["title"]), n=len(names), link=link(ctx, code))
    if d:
        txt += tr(uid, "dups", d=e(", ".join(d[:10])))
    await update.effective_chat.send_message(txt, parse_mode=ParseMode.HTML, reply_markup=card_kb(ctx, uid, g), disable_web_page_preview=True)


def own(update, code):
    g = S["games"].get(code)
    return g if g and g["owner"] == str(update.effective_user.id) else None


def people_view(uid, g, code):
    rows, btns = [], []
    for i, p in enumerate(g["people"]):
        mark = "🎲" if p.get("drawn") else ("✅" if p.get("uid") else "▫️")
        un = S["users"].get(p.get("uid") or "", {}).get("un")
        rows.append(f"{mark} {i + 1}. {e(p['name'])}" + (f" · @{e(un)}" if un else ""))
        if p.get("uid"):
            btns.append(B(f"🔓 {p['name'][:22]}", callback_data=f"un:{code}:{i}"))
    txt = tr(uid, "people", t=e(g["title"]), rows="\n".join(rows))
    if btns:
        txt += tr(uid, "unbind_hint")
    kb = [btns[k:k + 2] for k in range(0, len(btns), 2)][:40]
    kb.append([B(tr(uid, "b_back"), callback_data=f"g:{code}")])
    return txt[:4000], KB(kb)


def excel(g, pairs):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Тайный Санта"
    head = ["№", "Участник", "Telegram", "Нашёл себя", "Узнал, кому дарит", "Пожелания"] + (["Дарит → кому"] if pairs else [])
    ws.append(head)
    for i, p in enumerate(g["people"]):
        u = S["users"].get(p.get("uid") or "", {})
        row = [i + 1, p["name"], ("@" + u["un"]) if u.get("un") else (u.get("name") or ""),
               "да" if p.get("uid") else "нет", "да" if p.get("drawn") else "нет", p.get("wish", "")]
        if pairs:
            row.append(g["people"][g["gives"][i]]["name"])
        ws.append(row)
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="C0392B")
    for col, wd in zip("ABCDEFG", [5, 30, 20, 12, 18, 40, 30]):
        ws.column_dimensions[col].width = wd
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


# ---------- участник ----------
def pick_kb(uid, g, code, page=0, only=None):
    free = [(i, p["name"]) for i, p in enumerate(g["people"]) if not p.get("uid")]
    if only is not None:
        free = [x for x in free if x[0] in only]
    chunk = free[page * PAGE:(page + 1) * PAGE]
    rows = [[B(n[:30], callback_data=f"me:{code}:{i}") for i, n in chunk[k:k + 2]] for k in range(0, len(chunk), 2)]
    nav = []
    if page > 0:
        nav.append(B(tr(uid, "b_prev"), callback_data=f"pk:{code}:{page - 1}"))
    if (page + 1) * PAGE < len(free):
        nav.append(B(tr(uid, "b_more"), callback_data=f"pk:{code}:{page + 1}"))
    if nav:
        rows.append(nav)
    return KB(rows), len(free)


def player_kb(uid, g, code, i):
    p = g["people"][i]
    rows = []
    if not p.get("drawn"):
        rows.append([B(tr(uid, "b_draw"), callback_data=f"dr:{code}")])
    else:
        rows.append([B(tr(uid, "b_my"), callback_data=f"mine:{code}")])
        rows.append([B(tr(uid, "b_msg"), callback_data=f"ms:{code}")])
    rows.append([B(tr(uid, "b_wish"), callback_data=f"ws:{code}")])
    s = santa_of(g, i)
    if g["people"][s].get("drawn"):
        rows.append([B(tr(uid, "b_reply"), callback_data=f"rp:{code}")])
    return KB(app_btn(uid, code) + rows)


async def open_game(update, ctx, code):
    uid = update.effective_user.id
    g = S["games"].get(code)
    if not g:
        await reply(update, tr(uid, "no_game"))
        return
    ctx.user_data["game"] = code
    i = idx_of(g, uid)
    if i is not None:
        await reply(update, tr(uid, "you_are", n=e(g["people"][i]["name"]), extra=extra(uid, g)), player_kb(uid, g, code, i))
        return
    kb, nfree = pick_kb(uid, g, code)
    if not nfree:
        await reply(update, tr(uid, "join_none"))
        return
    ctx.user_data["wait"] = {"k": "find", "code": code}
    if WEBAPP:
        kb = KB(app_btn(uid, code) + list(kb.inline_keyboard))
    await reply(update, tr(uid, "join", t=e(g["title"]), extra=extra(uid, g)), kb)


def result_text(uid, g, i):
    r = g["gives"][i]
    w = g["people"][r].get("wish")
    return tr(uid, "result", n=e(g["people"][r]["name"]), wish=tr(uid, "wish_of", w=e(w)) if w else tr(uid, "no_wish"), extra=extra(uid, g))


# ================== ОБРАБОТЧИКИ ==================
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user(update.effective_user)
    save()
    uid = update.effective_user.id
    arg = ctx.args[0] if ctx.args else ""
    if arg.startswith("g_"):
        await open_game(update, ctx, arg[2:].upper())
        return
    ctx.user_data.pop("wait", None)
    await update.message.reply_text(tr(uid, "hello"), parse_mode=ParseMode.HTML, reply_markup=main_kb(uid))


async def cmd_new(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user(update.effective_user)
    uid = update.effective_user.id
    ctx.user_data["wait"] = {"k": "title"}
    await reply(update, tr(uid, "ask_title"), cancel_kb(uid))


async def cmd_games(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user(update.effective_user)
    uid = update.effective_user.id
    mine = sorted([g for g in S["games"].values() if g["owner"] == str(uid)], key=lambda g: -g["created"])
    joined = [g for g in S["games"].values() if g["owner"] != str(uid) and idx_of(g, uid) is not None]
    if not mine and not joined:
        await reply(update, tr(uid, "no_games"), main_kb(uid))
        return
    rows = []
    for g in mine[:30]:
        n, j, d = counts(g)
        rows.append([B(f"🎄 {g['title'][:28]} · {d}/{n}", callback_data=f"g:{g['code']}")])
    for g in joined[:20]:
        rows.append([B(f"🎁 {g['title'][:30]}", callback_data=f"op:{g['code']}")])
    rows.append([B(tr(uid, "new"), callback_data="new")])
    await reply(update, tr(uid, "my_games"), KB(rows))


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    user(update.effective_user)
    await reply(update, tr(uid, "help_t"), KB([[B(tr(uid, "new"), callback_data="new")]]))


async def cmd_lang(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rec = user(update.effective_user)
    rec["lang"] = "uz" if rec.get("lang") == "ru" else "ru"
    save()
    uid = update.effective_user.id
    await reply(update, tr(uid, "lang_set") + "\n\n" + tr(uid, "hello"), main_kb(uid))


async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    user(update.effective_user)
    uid = update.effective_user.id
    data = q.data or ""
    parts = data.split(":")
    act, code = parts[0], (parts[1] if len(parts) > 1 else "")
    await q.answer()

    if act == "new":
        return await cmd_new(update, ctx)
    if act == "my":
        return await cmd_games(update, ctx)
    if act == "help":
        return await cmd_help(update, ctx)
    if act == "lang":
        return await cmd_lang(update, ctx)
    if act == "cancel":
        ctx.user_data.pop("wait", None)
        return await reply(update, tr(uid, "cancel"), main_kb(uid))
    if act == "op":
        return await open_game(update, ctx, code)

    # ----- участник -----
    g = S["games"].get(code)
    if act in ("pk", "me", "mey", "dr", "mine", "ws", "ms", "rp"):
        if not g:
            return await reply(update, tr(uid, "no_game"))
        if act == "pk":
            kb, _ = pick_kb(uid, g, code, int(parts[2]))
            return await reply(update, tr(uid, "join", t=e(g["title"]), extra=extra(uid, g)), kb)
        if act == "me":
            i = int(parts[2])
            if idx_of(g, uid) is not None:
                return await open_game(update, ctx, code)
            if g["people"][i].get("uid"):
                return await reply(update, tr(uid, "taken"), pick_kb(uid, g, code)[0])
            return await reply(update, tr(uid, "confirm_me", n=e(g["people"][i]["name"])),
                               KB([[B(tr(uid, "yes"), callback_data=f"mey:{code}:{i}"), B(tr(uid, "no"), callback_data=f"pk:{code}:0")]]))
        if act == "mey":
            i = int(parts[2])
            if idx_of(g, uid) is None:
                if g["people"][i].get("uid"):
                    return await reply(update, tr(uid, "taken"), pick_kb(uid, g, code)[0])
                g["people"][i]["uid"] = str(uid)
                save()
            ctx.user_data.pop("wait", None)
            return await open_game(update, ctx, code)
        i = idx_of(g, uid)
        if i is None:
            return await open_game(update, ctx, code)
        if act == "dr":
            if not g["people"][i].get("drawn"):
                names = [p["name"] for k, p in enumerate(g["people"]) if k != i]
                await reply(update, tr(uid, "rolling"))
                for _ in range(4):                                      # «рандомайзер» на экране
                    await asyncio.sleep(0.45)
                    try:
                        await q.edit_message_text(tr(uid, "rolling2", n=e(RND.choice(names))), parse_mode=ParseMode.HTML)
                    except BadRequest:
                        pass
                g["people"][i]["drawn"] = True
                g["people"][i]["drawn_at"] = int(time.time())
                save()
                n, _, d = counts(g)
                if d == n:
                    await send(ctx, g["owner"], tr(g["owner"], "all_drawn", t=e(g["title"]), n=n))
            return await reply(update, result_text(uid, g, i), player_kb(uid, g, code, i))
        if act == "mine":
            return await reply(update, result_text(uid, g, i), player_kb(uid, g, code, i))
        if act == "ws":
            ctx.user_data["wait"] = {"k": "wish", "code": code}
            return await reply(update, tr(uid, "ask_wish") + (f"\n\n📝 <i>{e(g['people'][i]['wish'])}</i>" if g["people"][i].get("wish") else ""), cancel_kb(uid))
        if act == "ms":
            ctx.user_data["wait"] = {"k": "msg", "code": code}
            return await reply(update, tr(uid, "ask_msg"), cancel_kb(uid))
        if act == "rp":
            ctx.user_data["wait"] = {"k": "reply", "code": code}
            return await reply(update, tr(uid, "ask_reply"), cancel_kb(uid))

    # ----- организатор -----
    g = own(update, code)
    if not g:
        return await reply(update, tr(uid, "no_game"), main_kb(uid))
    n, j, d = counts(g)
    if act == "g":
        return await show_card(update, ctx, g)
    if act == "pl":
        txt, kb = people_view(uid, g, code)
        return await reply(update, txt, kb)
    if act == "un":
        i = int(parts[2])
        g["people"][i]["uid"] = None
        g["people"][i]["drawn"] = False
        save()
        txt, kb = people_view(uid, g, code)
        return await reply(update, tr(uid, "unbound", n=e(g["people"][i]["name"])) + "\n\n" + txt, kb)
    if act == "sh":
        warn = tr(uid, "shuffle_warn", d=d) if d else ""
        return await reply(update, tr(uid, "shuffle_q", warn=warn),
                           KB([[B(tr(uid, "yes"), callback_data=f"shy:{code}"), B(tr(uid, "no"), callback_data=f"g:{code}")]]))
    if act == "shy":
        drawn_uids = [p["uid"] for p in g["people"] if p.get("drawn") and p.get("uid")]
        g["gives"] = make_cycle(len(g["people"]))
        for p in g["people"]:
            p["drawn"] = False
        save()
        for pu in drawn_uids:
            await send(ctx, pu, tr(pu, "shuffled_note", t=e(g["title"])), KB([[B(tr(pu, "b_draw"), callback_data=f"dr:{code}")]]))
        return await reply(update, tr(uid, "shuffled") + "\n\n" + card_text(ctx, uid, g), card_kb(ctx, uid, g))
    if act == "ed":
        if d:
            return await reply(update, tr(uid, "edit_locked", d=d), KB([[B(tr(uid, "b_back"), callback_data=f"g:{code}")]]))
        ctx.user_data["wait"] = {"k": "list", "code": code}
        cur = "\n".join(f"{k + 1}. {p['name']}" for k, p in enumerate(g["people"]))
        return await reply(update, tr(uid, "ask_list") + f"\n\n<code>{e(cur)[:3000]}</code>", cancel_kb(uid))
    if act in ("bd", "dt"):
        ctx.user_data["wait"] = {"k": "budget" if act == "bd" else "date", "code": code}
        return await reply(update, tr(uid, "ask_budget" if act == "bd" else "ask_date"), cancel_kb(uid))
    if act == "xl":
        await ctx.bot.send_document(update.effective_chat.id, excel(g, False), filename=f"santa_{code}.xlsx",
                                    caption=tr(uid, "excel_cap", t=g["title"]))
        return
    if act == "rv":
        return await reply(update, tr(uid, "reveal_q"),
                           KB([[B(tr(uid, "yes"), callback_data=f"rvy:{code}"), B(tr(uid, "no"), callback_data=f"g:{code}")]]))
    if act == "rvy":
        rows = "\n".join(f"🎅 {e(p['name'])} → 🎁 {e(g['people'][g['gives'][k]]['name'])}" for k, p in enumerate(g["people"]))
        await reply(update, tr(uid, "pairs", t=e(g["title"]), rows=rows)[:4000], KB([[B(tr(uid, "b_back"), callback_data=f"g:{code}")]]))
        await ctx.bot.send_document(update.effective_chat.id, excel(g, True), filename=f"santa_{code}_pairs.xlsx",
                                    caption=tr(uid, "excel_pairs_cap", t=g["title"]))
        return
    if act == "del":
        return await reply(update, tr(uid, "del_q", t=e(g["title"])),
                           KB([[B(tr(uid, "yes"), callback_data=f"dely:{code}"), B(tr(uid, "no"), callback_data=f"g:{code}")]]))
    if act == "dely":
        S["games"].pop(code, None)
        save()
        return await reply(update, tr(uid, "deleted"), main_kb(uid))


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user(update.effective_user)
    uid = update.effective_user.id
    txt = (update.message.text or "").strip()
    w = ctx.user_data.get("wait") or {}
    k, code = w.get("k"), w.get("code")
    g = S["games"].get(code) if code else None

    if k == "title":
        ctx.user_data["wait"] = {"k": "list", "title": txt[:80]}
        return await update.message.reply_text(tr(uid, "ask_list"), parse_mode=ParseMode.HTML, reply_markup=cancel_kb(uid))
    if k == "list":
        return await create_game(update, ctx, parse_text(txt))
    if k in ("budget", "date") and g and g["owner"] == str(uid):
        g[k] = txt[:120]
        save()
        ctx.user_data.pop("wait", None)
        await update.message.reply_text(tr(uid, "saved"))
        return await update.effective_chat.send_message(card_text(ctx, uid, g), parse_mode=ParseMode.HTML,
                                                        reply_markup=card_kb(ctx, uid, g), disable_web_page_preview=True)
    if k == "find" and g:
        if idx_of(g, uid) is not None:
            return await open_game(update, ctx, code)
        ql = txt.lower()
        free = {i: p["name"] for i, p in enumerate(g["people"]) if not p.get("uid")}
        hit = [i for i, n in free.items() if ql in n.lower()]
        if not hit:
            words = {i: n.lower().split() for i, n in free.items()}
            hit = [i for i, ws in words.items() if any(difflib.SequenceMatcher(None, ql, x).ratio() > 0.72 for x in ws)
                   or difflib.SequenceMatcher(None, ql, free[i].lower()).ratio() > 0.6]
        if not hit:
            kb, _ = pick_kb(uid, g, code)
            return await update.message.reply_text(tr(uid, "not_found", q=e(txt[:40])), parse_mode=ParseMode.HTML, reply_markup=kb)
        kb, _ = pick_kb(uid, g, code, only=set(hit[:24]))
        return await update.message.reply_text(tr(uid, "found"), reply_markup=kb)
    if k in ("wish", "msg", "reply") and g:
        i = idx_of(g, uid)
        if i is None:
            return await open_game(update, ctx, code)
        ctx.user_data.pop("wait", None)
        if k == "wish":
            g["people"][i]["wish"] = txt[:500]
            save()
            s = santa_of(g, i)
            sp = g["people"][s]
            if sp.get("drawn") and sp.get("uid"):
                await send(ctx, sp["uid"], tr(sp["uid"], "wish_new", n=e(g["people"][i]["name"]), w=e(txt[:500])))
            return await update.message.reply_text(tr(uid, "wish_saved"), reply_markup=player_kb(uid, g, code, i))
        if k == "msg":
            r = g["people"][g["gives"][i]]
            if not r.get("uid") or not g["people"][i].get("drawn"):
                return await update.message.reply_text(tr(uid, "msg_wait"), reply_markup=player_kb(uid, g, code, i))
            ok = await send(ctx, r["uid"], tr(r["uid"], "msg_in", m=e(txt[:1500])),
                            KB([[B(tr(r["uid"], "b_reply"), callback_data=f"rp:{code}")]]))
            return await update.message.reply_text(tr(uid, "msg_sent" if ok else "msg_wait"), reply_markup=player_kb(uid, g, code, i))
        if k == "reply":
            sp = g["people"][santa_of(g, i)]
            if not sp.get("uid") or not sp.get("drawn"):
                return await update.message.reply_text(tr(uid, "reply_wait"), reply_markup=player_kb(uid, g, code, i))
            ok = await send(ctx, sp["uid"], tr(sp["uid"], "reply_in", n=e(g["people"][i]["name"]), m=e(txt[:1500])),
                            KB([[B(tr(sp["uid"], "b_msg"), callback_data=f"ms:{code}")]]))
            return await update.message.reply_text(tr(uid, "msg_sent" if ok else "reply_wait"), reply_markup=player_kb(uid, g, code, i))
    # без ожидания — главное меню
    await update.message.reply_text(tr(uid, "hello"), parse_mode=ParseMode.HTML, reply_markup=main_kb(uid))


async def on_file(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user(update.effective_user)
    uid = update.effective_user.id
    w = ctx.user_data.get("wait") or {}
    if w.get("k") != "list":                                            # файл без «Создать игру» — создаём новую
        ctx.user_data["wait"] = {"k": "list", "title": "Тайный Санта"}
    doc = update.message.document
    f = await ctx.bot.get_file(doc.file_id)
    data = bytes(await f.download_as_bytearray())
    try:
        names = parse_file(doc.file_name, data)
    except Exception:
        log.exception("parse file")
        names = None
    if names is None:
        return await update.message.reply_text(tr(uid, "ask_list"), parse_mode=ParseMode.HTML, reply_markup=cancel_kb(uid))
    await create_game(update, ctx, names)


async def post_init(app: Application):
    import web
    from types import SimpleNamespace
    app.bot_data["web"] = await web.start(app, SimpleNamespace(**globals()))
    if WEBAPP:
        try:
            await app.bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="🎅 Santify", web_app=WebAppInfo(url=WEBAPP + "/")))
        except Exception:
            log.exception("menu button")
    else:
        log.warning("WEBAPP_URL / RAILWAY_PUBLIC_DOMAIN не задан — мини-приложение работает, но кнопки на него в боте не показываются")
    for lang, cmds in (("ru", [("start", "Главное меню"), ("new", "Создать игру"), ("games", "Мои игры"), ("help", "Как это работает"), ("lang", "Язык / Til")]),
                       ("uz", [("start", "Bosh menyu"), ("new", "Oʻyin yaratish"), ("games", "Oʻyinlarim"), ("help", "Qanday ishlaydi"), ("lang", "Til / Язык")])):
        try:
            await app.bot.set_my_commands([BotCommand(c, d) for c, d in cmds], language_code=lang)
        except Exception:
            pass
    try:
        await app.bot.set_my_commands([BotCommand(c, d) for c, d in [("start", "Главное меню"), ("new", "Создать игру"), ("games", "Мои игры"), ("help", "Как это работает")]])
        # одно описание сразу на двух языках — его видят все, на каком бы языке ни был Telegram
        for lc, d, sd in ((None, DESC_BOTH, SHORT_RU), ("ru", DESC_BOTH, SHORT_RU), ("uz", DESC_BOTH, SHORT_UZ)):
            await app.bot.set_my_description(d, language_code=lc)
            await app.bot.set_my_short_description(sd, language_code=lc)
    except Exception:
        log.info("profile not set")


def main():
    if not TOKEN:
        raise SystemExit("BOT_TOKEN не задан")
    app = Application.builder().token(TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("new", cmd_new))
    app.add_handler(CommandHandler("games", cmd_games))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("lang", cmd_lang))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.Document.ALL & filters.ChatType.PRIVATE, on_file))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, on_text))
    log.info("Santa bot started, state: %s", STATE_FILE)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=False)


if __name__ == "__main__":
    main()
