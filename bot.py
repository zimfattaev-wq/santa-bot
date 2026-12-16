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
DESC_RU = '🎅 Santify — твой помощник в организации Тайного Санты!\n\nСоздавай группы, добавляй участников через Excel или обычный список и запускай автоматическую жеребьёвку.\n\n🎁 Каждый участник узнаёт в личных сообщениях, кому он должен подарить подарок.\n🎲 Случайное распределение без повторений.\n👥 Несколько независимых групп.\n🤫 Каждый видит только своего получателя.\n🛡 Админ бота следит за честностью жеребьёвки.\n\nSantify — дари подарки, сохраняй интригу! 🎄\n\n👤 Создатель: @fedex_azim'
DESC_UZ = '🎅 Santify — Maxfiy Santa oʻyinini tashkil qilishda yordamchingiz!\n\nGuruhlar yarating, ishtirokchilarni Excel yoki oddiy roʻyxat orqali qoʻshing va avtomatik qurʼa tashlang.\n\n🎁 Har bir ishtirokchi kimga sovgʻa berishini shaxsiy xabarda bilib oladi.\n🎲 Takrorlarsiz tasodifiy taqsimot.\n👥 Bir nechta mustaqil guruhlar.\n🤫 Har kim faqat oʻz oluvchisini koʻradi.\n🛡 Bot admini qurʼa adolatini nazorat qiladi.\n\nSantify — sovgʻa qiling, sirni saqlang! 🎄\n\n👤 Yaratuvchi: @fedex_azim'
DESC_BOTH = '🎅 Santify — Тайный Санта без хлопот: создавай группы, добавляй участников из Excel или списка и запускай честную жеребьёвку. 🤫 Каждый узнаёт в личке только своего получателя.\n\n🇺🇿 Santify — Maxfiy Santa oson: guruh yarating, ishtirokchilarni Excel yoki roʻyxatdan qoʻshing va adolatli qurʼa tashlang. 🤫 Har kim faqat oʻz oluvchisini shaxsiy xabarda biladi.\n\n🛡 Админ следит за честностью / Admin adolatni nazorat qiladi\n👤 Создатель / Yaratuvchi: @fedex_azim'
SHORT_RU = '🎅 Santify — бот для Тайного Санты: группы, участники и случайная жеребьёвка. Создатель @fedex_azim'
SHORT_UZ = '🎅 Santify — Maxfiy Santa uchun bot: guruhlar, ishtirokchilar, tasodifiy qurʼa. Yaratuvchi @fedex_azim'

# ================== ТЕКСТЫ (ru / uz) ==================
T = {
 "ru": {
  "hello": "🎅 <b>Santify</b> — Тайный Санта\n\nСоздайте игру, пришлите список участников — и бот сам честно распределит, кто кому дарит. "
           "Каждый участник по ссылке пишет свои фамилию и имя и нажимает «🎲 Узнать, кому дарю».",
  "new": "🎄 Создать игру", "games": "📋 Мои игры", "help": "❓ Как это работает",
  "help_t": "❓ <b>Как это работает</b>\n\n1️⃣ Нажмите «🎄 Создать игру», напишите название (например, группа ММТ-403).\n"
            "2️⃣ Пришлите список участников: текстом — по одному в строке (можно «1. Иванов», «2) Петров»), "
            "или файлом Excel / CSV — бот возьмёт столбец с именами.\n"
            "3️⃣ Бот перемешает участников по кругу: каждый дарит одному, себе выпасть нельзя.\n"
            "4️⃣ Отправьте ссылку игры в чат группы. Каждый нажимает «Старт», выбирает язык, пишет свои точные фамилию и имя — бот сверяет их со списком — и узнаёт, кому дарит. Второй раз войти или выбрать чужое имя нельзя.\n\n"
            "🎁 Можно написать пожелания — их увидит только ваш Санта.\n💌 Можно анонимно написать своему получателю, а он — ответить Санте.\n"
            "🗂 Групп может быть сколько угодно — для каждой отдельная игра и ссылка.\n🛡 Админ бота может проверить любую игру на честность.\n\n👤 Создатель: @fedex_azim",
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
  "join": "🎅 <b>{t}</b>\n{extra}\n✍️ Напишите свои <b>фамилию и имя</b> — точно как в списке группы.\nНапример: <i>Fattayev Azimjon</i>",
  "pick_lang": "🌐 Выберите язык / Tilni tanlang",
  "need_two": "✍️ Нужны и фамилия, и имя — например: <i>Fattayev Azimjon</i>",
  "nm_none": "😕 Не нашёл «{q}» в списке этой игры. Проверьте написание (как в списке группы) или напишите организатору.",
  "nm_many": "🤔 Подходит несколько человек — напишите полностью: фамилию, имя и отчество.",
  "nm_taken": "🔒 Участник <b>{n}</b> уже в игре с другого аккаунта. Если это вы — напишите организатору.",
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
  "adm": "👑 <b>Админ-панель</b> — все игры: <b>{n}</b>", "adm_none": "Игр пока нет.",
  "adm_game": "👑 <b>{t}</b>\n👤 Организатор: {o}\n🗓 Создана: {c}\n👥 {n} · 🙋 {j} · 🎲 {d}\n\n🛡 Честность: {f}\n\n{rows}",
  "fair_ok": "✅ всё честно — каждый дарит одному, никто себе, один общий круг", "fair_bad": "⚠️ ошибка распределения — нажмите «Перемешать заново»",
  "b_adm_pairs": "🔓 Кто кому дарит", "b_adm_shuffle": "🔀 Перемешать заново", "b_adm_reset": "♻️ Обнулить полностью",
  "adm_shuffle_q": "🔀 Перемешать «{t}» заново? Кто уже узнал получателя ({d}) — узнает заново. Организатор и они получат уведомление.",
  "adm_reset_q": "♻️ Обнулить «{t}» полностью? Все отвяжутся от имён, жеребьёвка начнётся с нуля. Участники и организатор получат уведомление.",
  "adm_done": "✅ Готово.", "adm_note": "🛡 Администратор бота перезапустил жеребьёвку «{t}». Откройте игру и узнайте получателя заново.",
  "adm_note_full": "🛡 Администратор бота обнулил игру «{t}». Откройте ссылку игры, выберите себя заново и узнайте получателя.",
 },
 "uz": {
  "hello": "🎅 <b>Santify</b> — Maxfiy Santa\n\nOʻyin yarating, ishtirokchilar roʻyxatini yuboring — bot kim kimga sovgʻa berishini adolatli taqsimlaydi. "
           "Har bir ishtirokchi havola orqali oʻzini roʻyxatdan topadi va «🎲 Kimga sovgʻa beraman?» tugmasini bosadi.",
  "new": "🎄 Oʻyin yaratish", "games": "📋 Oʻyinlarim", "help": "❓ Qanday ishlaydi",
  "help_t": "❓ <b>Qanday ishlaydi</b>\n\n1️⃣ «🎄 Oʻyin yaratish»ni bosing, nom yozing (masalan, MMT-403 guruhi).\n"
            "2️⃣ Ishtirokchilar roʻyxatini yuboring: matn — har biri yangi qatorda («1. Ivanov» boʻlishi mumkin) yoki Excel / CSV fayl.\n"
            "3️⃣ Bot hammani aralashtiradi: har kim bittaga sovgʻa beradi, oʻzi oʻziga tushmaydi.\n"
            "4️⃣ Havolani guruh chatiga yuboring. Har kim «Start»ni bosib, tilni tanlaydi, aniq familiya va ismini yozadi — bot roʻyxat bilan solishtiradi — va kimga sovgʻa berishini biladi.\n\n"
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
  "join": "🎅 <b>{t}</b>\n{extra}\n✍️ <b>Familiya va ismingizni</b> guruh roʻyxatidagidek aniq yozing.\nMasalan: <i>Fattayev Azimjon</i>",
  "pick_lang": "🌐 Tilni tanlang / Выберите язык",
  "need_two": "✍️ Familiya ham, ism ham kerak — masalan: <i>Fattayev Azimjon</i>",
  "nm_none": "😕 «{q}» bu oʻyin roʻyxatida topilmadi. Yozilishini tekshiring yoki tashkilotchiga yozing.",
  "nm_many": "🤔 Bir nechta odam mos keldi — familiya, ism va otasining ismini toʻliq yozing.",
  "nm_taken": "🔒 <b>{n}</b> boshqa akkauntdan oʻyinga kirgan. Agar bu siz boʻlsangiz — tashkilotchiga yozing.",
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
  "adm_note": "🛡 Bot admini «{t}» qurʼasini qayta boshladi. Oʻyinni oching va oluvchini qaytadan biling.",
  "adm_note_full": "🛡 Bot admini «{t}» oʻyinini toʻliq nolladi. Havolani oching, oʻzingizni qayta tanlang va oluvchini biling.",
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


NAME_HEAD = re.compile(r"(f\.?\s*i\.?\s*sh|f\.?\s*i\.?\s*o\b|ф\.?\s*и\.?\s*о|фамил|^имя|ism|familiya|full\s*name|^name|student|talaba\b.*f|участник|ученик|студент)", re.I)


def parse_rows(rows):
    """Строки таблицы → имена. Сначала ищем столбец с заголовком «ФИО / F.I.Sh. / Имя / Name»,
    иначе — столбец, где больше всего значений, похожих на имена (2–4 слова, без цифр)."""
    rows = [[("" if c is None else str(c)).strip() for c in r] for r in rows if any(c not in (None, "") for c in r)]
    if not rows:
        return []
    for hi, r in enumerate(rows[:12]):                                  # заголовок «ФИО»
        for j, v in enumerate(r):
            if v and len(v) < 40 and NAME_HEAD.search(v):
                names = []
                nxt = r[j + 1].lower() if j + 1 < len(r) else ""
                join = bool(re.match(r"(имя|ism|name|first)", nxt)) and not re.match(r"(имя|ism|name)", v.lower())
                for rr in rows[hi + 1:]:
                    n = clean_name(rr[j]) if j < len(rr) else ""
                    if join and j + 1 < len(rr) and rr[j + 1]:
                        n = clean_name(rr[j] + " " + rr[j + 1])
                    if n and re.search(r"[A-Za-zА-Яа-яЁё]", n) and not re.search(r"\d", n) and n.lower() not in HEAD:
                        names.append(n[:60])
                if len(names) >= 2:
                    return names
    w = max(len(r) for r in rows)
    best, score = 0, -1
    for j in range(w):
        col = [r[j] for r in rows if j < len(r)]
        txt = [v for v in col if v and re.search(r"[A-Za-zА-Яа-яЁёЎўҚқҒғҲҳʻʼ']", v) and v.lower() not in HEAD
               and not re.search(r"\d", v) and len(v) <= 60 and 1 <= len(v.split()) <= 5]
        sc = len(set(x.lower() for x in txt)) + 0.5 * sum(1 for x in txt if 2 <= len(x.split()) <= 4)  # разные, из 2–4 слов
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


META = re.compile(r"^\s*(название|игра|группа|title|nomi|oʻyin|o'yin|guruh|бюджет|byudjet|budget|дата|sana|date)\s*[:：]\s*(.+)$", re.I)
META_KEY = {"название": "title", "игра": "title", "группа": "title", "title": "title", "nomi": "title", "oʻyin": "title", "o'yin": "title",
            "guruh": "title", "бюджет": "budget", "byudjet": "budget", "budget": "budget", "дата": "date", "sana": "date", "date": "date"}


def split_meta(rows):
    """Строки вида «Бюджет: 100 000 сум», «Дата: 24 декабря», «Название: …» в файле — это настройки игры, а не участники."""
    meta, rest = {}, []
    for r in rows:
        cells = [str(c).strip() for c in r if c not in (None, "")]
        m = META.match(cells[0]) if len(cells) == 1 else (META.match(cells[0] + ": " + cells[1]) if len(cells) == 2 and cells[0].rstrip(":").lower() in META_KEY else None)
        if m:
            meta[META_KEY[m.group(1).lower()]] = m.group(2).strip()[:120]
        else:
            rest.append(r)
    return meta, rest


def parse_file_meta(name, data):
    """→ (имена, настройки) или (None, {})"""
    name = (name or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        rows = []
        for ws in wb.worksheets:
            rows += list(ws.iter_rows(values_only=True))
            if rows:
                break
        meta, rows = split_meta(rows)
        return parse_rows(rows), meta
    if name.endswith((".csv", ".txt")):
        txt = data.decode("utf-8-sig", errors="ignore")
        lines = txt.splitlines()
        meta, rest = split_meta([[ln] for ln in lines])
        txt = "\n".join(r[0] for r in rest)
        if name.endswith(".txt"):
            return parse_text(txt), meta
        dialect = csv.Sniffer().sniff(txt[:2000], delimiters=",;\t") if txt.strip() else csv.excel
        return parse_rows(list(csv.reader(io.StringIO(txt), dialect))), meta
    return None, {}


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


# ---------- проверка «имя и фамилия» ----------
CYR = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k",
       "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "ts",
       "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya", "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h"}


def skel(w):
    """Скелет слова: кириллица → латиница, без апострофов; x/h, q/k, ё/yo сведены — чтобы «Муртазакулов» = «Murtazaqulov»."""
    w = w.lower().replace("ё", "е")
    w = "".join(CYR.get(ch, ch) for ch in w)
    w = re.sub(r"[ʻʼ'’`‘ʹ\-]", "", w)
    w = w.replace("x", "h").replace("q", "k").replace("yo", "o").replace("iy", "i").replace("y", "i").replace("w", "v")
    return re.sub(r"[^a-z]", "", w)


def tok_sim(a, b):
    """Насколько похожи два слова имени: 1 — одинаковы, 0 — не похожи."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)):   # Нуриддин = Nuriddinjon
        return 0.92
    ca, cb = re.sub(r"[aeiou]", "", a), re.sub(r"[aeiou]", "", b)          # гласные пишут по-разному: Saroev / Sarayev
    if len(ca) >= 3 and ca == cb:
        return 0.9
    r = difflib.SequenceMatcher(None, a, b).ratio()
    return r if r >= 0.84 else 0.0


def match_people(g, text):
    """Индексы участников, у которых совпали и фамилия, и имя (первые два слова в списке), в любом порядке.
    Если подходят несколько — оставляем того, кто подходит заметно лучше остальных."""
    typed = [skel(x) for x in re.split(r"\s+", text.strip()) if skel(x)]
    if len(typed) < 2:
        return None                                                     # нужно и имя, и фамилию
    scored = []
    for i, p in enumerate(g["people"]):
        pt = [skel(x) for x in p["name"].split() if skel(x)][:2]
        if not pt:
            continue
        best = []
        for k, w in enumerate(pt):
            sims = [tok_sim(w, t) for t in typed]
            best.append(max(sims) if sims else 0)
        if all(b > 0 for b in best):
            # бонус, если фамилия и имя совпали с разными словами из введённого
            scored.append((sum(best) / len(best), i))
    if not scored:
        return []
    scored.sort(reverse=True)
    top = scored[0][0]
    near = [i for sc, i in scored if top - sc < 0.05]
    return near


def invites(uid):
    """Игры, где человек ещё не нашёл себя, но в списке есть свободное имя, похожее на его Telegram-имя или @юзернейм
    (например, @h_murodjonov → Murodjonov). Нужна, когда мини-приложение открыли не по ссылке игры."""
    rec = S["users"].get(str(uid), {})
    toks = [skel(x) for x in re.split(r"[\s_.\-0-9]+", f"{rec.get('name', '')} {rec.get('un', '')}") if len(skel(x)) >= 4]
    out = []
    if not toks:
        return out
    for g in S["games"].values():
        if idx_of(g, uid) is not None:
            continue
        for p in g["people"]:
            if p.get("uid"):
                continue
            nm = [skel(x) for x in p["name"].split()[:2] if len(skel(x)) >= 4]      # фамилия или имя
            if any(tok_sim(a, t) >= 0.9 for a in nm for t in toks):
                out.append(g)
                break
    return sorted(out, key=lambda g: -g["created"])[:5]


def make_cycle(n):
    """Один большой круг: i дарит p[i]. Себе не выпадает, каждый получает ровно один подарок."""
    order = list(range(n))
    RND.shuffle(order)
    gives = [0] * n
    for k in range(n):
        gives[order[k]] = order[(k + 1) % n]
    return gives


def apply_fix(g):
    """Закреплённые пары g["fix"] = [[кто, кому], …] (по именам). Перестраивает круг минимально:
    цепочка закреплённых вставляется в общий круг, остальные идут в прежнем порядке. Возвращает изменённые индексы."""
    fix = g.get("fix") or []
    ps, gv = g["people"], list(g.get("gives") or [])
    n = len(ps)
    if not fix or len(gv) != n or n < 3:
        return set()
    idx = {p["name"].lower(): k for k, p in enumerate(ps)}
    want = {}
    for a, b in fix:
        ia, ib = idx.get(a.lower()), idx.get(b.lower())
        if ia is not None and ib is not None and ia != ib:
            want[ia] = ib
    if not want or all(gv[a] == b for a, b in want.items()):
        return set()
    # цепочки из закреплённых пар
    heads = [a for a in want if a not in want.values()]
    chains, seen = [], set()
    for h in heads:
        c = [h]
        while c[-1] in want and want[c[-1]] not in seen and want[c[-1]] != h:
            c.append(want[c[-1]])
        seen.update(c)
        chains.append(c)
    if len(seen) < len(set(want) | set(want.values())):   # закреплённые замкнулись в круг — не применяем
        return set()
    # прежний порядок круга без участников цепочек
    order, x = [], 0
    for _ in range(n):
        order.append(x)
        x = gv[x]
    rest = [k for k in order if k not in seen]
    for c in chains:                       # цепочку ставим туда, где стоял её первый «дарящий»
        pos = 0
        x = c[0]
        for _ in range(n):                 # ищем ближайшего предшественника в старом круге, оставшегося в rest
            x = next(k for k in range(n) if gv[k] == x)
            if x in rest:
                pos = rest.index(x) + 1
                break
        rest[pos:pos] = c
    new = [0] * n
    for k in range(n):
        new[rest[k]] = rest[(k + 1) % n]
    changed = {k for k in range(n) if new[k] != gv[k]}
    g["gives"] = new
    return changed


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


ADMINS = {x.strip().lstrip("@").lower() for x in os.environ.get("ADMINS", "fedex_azim").split(",") if x.strip()}


def is_admin(uid):
    u = S["users"].get(str(uid), {})
    return str(uid) in ADMINS or (u.get("un") or "").lower() in ADMINS


def fairness(g):
    """Проверка жеребьёвки: каждый дарит одному, каждый получает от одного, никто — себе, один общий круг."""
    n, gv = len(g["people"]), g.get("gives") or []
    perm = len(gv) == n and sorted(gv) == list(range(n))
    noself = perm and all(gv[i] != i for i in range(n))
    cyc = 0
    if perm and n:
        x = 0
        while True:
            x = gv[x]
            cyc += 1
            if x == 0 or cyc > n:
                break
    return {"ok": bool(perm and noself and cyc == n), "perm": perm, "noself": noself, "cycle": cyc == n}


def admin_reset(g, full):
    """Перезапуск игры админом: новое перемешивание; full — ещё и все отвязываются от имён."""
    affected = {p["uid"] for p in g["people"] if p.get("uid") and (full or p.get("drawn"))}
    g["gives"] = make_cycle(len(g["people"]))
    apply_fix(g)
    for p in g["people"]:
        p["drawn"] = False
        if full:
            p["uid"] = None
    g["reset_at"] = int(time.time())
    save()
    return affected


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
    adm = [[B("👑 Админ-панель", callback_data="admin")]] if is_admin(uid) else []
    return KB(app_btn(uid) + [[B(tr(uid, "new"), callback_data="new")], [B(tr(uid, "games"), callback_data="my")],
                              [B(tr(uid, "help"), callback_data="help"), B("🇷🇺 / 🇺🇿", callback_data="lang")]] + adm)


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
        apply_fix(g)
    else:
        code = new_code()
        meta = w.get("meta") or {}
        g = S["games"][code] = {"code": code, "owner": str(uid), "title": w.get("title") or "Тайный Санта",
                                "budget": meta.get("budget", ""), "date": meta.get("date", ""),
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
    if not any(not p.get("uid") for p in g["people"]):
        await reply(update, tr(uid, "join_none"))
        return
    if not S["users"].get(str(uid), {}).get("lang_set"):               # 1) сначала язык
        await reply(update, tr(uid, "pick_lang"), KB([[B("🇷🇺 Русский", callback_data=f"jl:{code}:ru"),
                                                         B("🇺🇿 Oʻzbekcha", callback_data=f"jl:{code}:uz")]]))
        return
    ctx.user_data["wait"] = {"k": "find", "code": code}                # 2) потом точные фамилия и имя
    await reply(update, tr(uid, "join", t=e(g["title"]), extra=extra(uid, g)), KB(app_btn(uid, code)) if WEBAPP else None)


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
    inv = invites(uid)
    if inv:
        await update.message.reply_text("🎅 Возможно, вас ждут здесь / Sizni bu yerda kutishmoqda:",
                                        reply_markup=KB([[B(f"🎁 {g['title']}", callback_data=f"op:{g['code']}")] for g in inv]))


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
        inv = invites(uid)
        if inv:
            return await reply(update, "🎅 Возможно, вас ждут здесь / Sizni bu yerda kutishmoqda:",
                               KB([[B(f"🎁 {g['title']}", callback_data=f"op:{g['code']}")] for g in inv]))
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


# ================== АДМИН ==================
def admin_list(uid, page=0):
    gs = sorted(S["games"].values(), key=lambda g: -g["created"])
    if not gs:
        return tr(uid, "adm_none"), KB([[B("💬 Все сообщения", callback_data="adlg::0")], [B(tr(uid, "b_back"), callback_data="my")]])
    chunk = gs[page * 20:(page + 1) * 20]
    rows = []
    for g in chunk:
        n, j, d = counts(g)
        rows.append([B(f"{'✅' if fairness(g)['ok'] else '⚠️'} {g['title'][:26]} · {d}/{n}", callback_data=f"ad:{g['code']}")])
    nav = []
    if page:
        nav.append(B("◂", callback_data=f"adpg:{page - 1}"))
    if (page + 1) * 20 < len(gs):
        nav.append(B("▸", callback_data=f"adpg:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([B(f"💬 Все сообщения ({len(S.get('log', []))})", callback_data="adlg::0")])
    return tr(uid, "adm", n=len(gs)), KB(rows)


KIND = {"msg": "🎅→🎁 Санта пишет", "reply": "🎁→🎅 Ответ Санте", "wish": "📝 Пожелание", "text": "💬 Боту",
        "find": "🔎 Ввод имени", "title": "🎄 Название игры", "list": "📋 Список", "budget": "💰 Бюджет", "date": "📅 Дата"}


def log_msg(uid, kind, text, code=None, to=None):
    """Журнал всех сообщений, которые пишут боту (для админа). Хранятся последние 5000."""
    L = S.setdefault("log", [])
    L.append({"t": int(time.time()), "u": str(uid), "k": kind, "m": str(text)[:1500], "c": code, "to": to})
    if len(L) > 5000:
        del L[:len(L) - 5000]
    save()


def who(uid, code=None):
    u = S["users"].get(str(uid), {})
    g = S["games"].get(code) if code else None
    i = idx_of(g, uid) if g else None
    nm = g["people"][i]["name"] if i is not None else (u.get("name") or str(uid))
    return nm + (f" (@{u['un']})" if u.get("un") else "")


def log_line(r):
    t = time.strftime("%d.%m %H:%M", time.gmtime(r["t"] + 5 * 3600))
    g = S["games"].get(r.get("c") or "")
    to = f" → {r['to']}" if r.get("to") else ""
    gt = f" · {g['title'][:20]}" if g else ""
    return f"<i>{t}</i> {KIND.get(r['k'], r['k'])}{gt}\n<b>{e(who(r['u'], r.get('c')))}</b>{e(to)}: {e(r['m'][:300])}"


def log_view(uid, page=0, code=None):
    L = [r for r in S.get("log", []) if not code or r.get("c") == code][::-1]
    chunk = L[page * 15:(page + 1) * 15]
    head = f"💬 <b>Сообщения</b> — всего {len(L)}" + (f" · {e(S['games'][code]['title'])}" if code and code in S["games"] else "")
    body = "\n\n".join(log_line(r) for r in chunk) or "Пока пусто."
    txt = (head + "\n\n" + body)[:4000]
    c = code or ""
    nav = []
    if page:
        nav.append(B("◂ Новее", callback_data=f"adlg:{c}:{page - 1}"))
    if (page + 1) * 15 < len(L):
        nav.append(B("Старее ▸", callback_data=f"adlg:{c}:{page + 1}"))
    rows = ([nav] if nav else []) + [[B("📥 Excel", callback_data=f"adlx:{c}"), B(tr(uid, "b_back"), callback_data=f"ad:{code}" if code else "admin")]]
    return txt, KB(rows)


def log_excel(code=None):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Сообщения"
    ws.append(["Время", "Игра", "Тип", "От кого", "Кому", "Текст"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in S.get("log", []):
        if code and r.get("c") != code:
            continue
        g = S["games"].get(r.get("c") or "")
        ws.append([time.strftime("%d.%m.%Y %H:%M", time.gmtime(r["t"] + 5 * 3600)), g["title"] if g else "", KIND.get(r["k"], r["k"]),
                   who(r["u"], r.get("c")), r.get("to") or "", r["m"]])
    for col, w in zip("ABCDEF", (16, 24, 20, 34, 30, 80)):
        ws.column_dimensions[col].width = w
    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return bio


def admin_game_text(uid, g, pairs=False):
    n, j, d = counts(g)
    ow = S["users"].get(g["owner"], {})
    o = ("@" + e(ow["un"])) if ow.get("un") else e(ow.get("name") or g["owner"])
    rows = []
    for i, p in enumerate(g["people"]):
        mark = "🎲" if p.get("drawn") else ("✅" if p.get("uid") else "▫️")
        un = S["users"].get(p.get("uid") or "", {}).get("un")
        line = f"{mark} {e(p['name'])}" + (f" · @{e(un)}" if un else "")
        if pairs:
            line += f" → 🎁 {e(g['people'][g['gives'][i]]['name'])}"
        rows.append(line)
    f = fairness(g)
    return tr(uid, "adm_game", t=e(g["title"]), o=o, c=time.strftime("%d.%m.%Y", time.localtime(g["created"])), n=n, j=j, d=d,
              f=tr(uid, "fair_ok") if f["ok"] else tr(uid, "fair_bad"), rows="\n".join(rows))[:4000]


def admin_game_kb(uid, code):
    return KB([[B(tr(uid, "b_adm_pairs"), callback_data=f"adp:{code}"), B("💬 Переписка", callback_data=f"adlg:{code}:0")],
               [B(tr(uid, "b_adm_shuffle"), callback_data=f"ads:{code}"), B(tr(uid, "b_adm_reset"), callback_data=f"adr:{code}")],
               [B(tr(uid, "b_del"), callback_data=f"add:{code}"), B(tr(uid, "b_back"), callback_data="admin")]])


async def admin_notify(ctx, g, affected, full):
    key = "adm_note_full" if full else "adm_note"
    for pu in set(affected) | {g["owner"]}:
        kb = KB(app_btn(pu, g["code"]) + [[B(tr(pu, "b_draw") if not full else "🎅 " + g["title"][:30], url=link(ctx, g["code"]))]])
        await send(ctx, pu, tr(pu, key, t=e(g["title"])), kb)


async def admin_button(update, ctx, act, code, parts):
    uid = update.effective_user.id
    if act == "admin":
        return await reply(update, *admin_list(uid))
    if act == "adpg":
        return await reply(update, *admin_list(uid, int(code or 0)))
    if act == "adlg":
        return await reply(update, *log_view(uid, int(parts[2]) if len(parts) > 2 and parts[2] else 0, code or None))
    if act == "adlx":
        await ctx.bot.send_document(update.effective_chat.id, log_excel(code or None), filename="santa_messages.xlsx",
                                    caption="💬 Все сообщения" + (f" · {S['games'][code]['title']}" if code in S["games"] else ""))
        return
    g = S["games"].get(code)
    if not g:
        return await reply(update, *admin_list(uid))
    n, j, d = counts(g)
    yes_no = lambda y: KB([[B(tr(uid, "yes"), callback_data=f"{y}:{code}"), B(tr(uid, "no"), callback_data=f"ad:{code}")]])
    if act == "ad":
        return await reply(update, admin_game_text(uid, g), admin_game_kb(uid, code))
    if act == "adp":
        return await reply(update, admin_game_text(uid, g, pairs=True), admin_game_kb(uid, code))
    if act == "ads":
        return await reply(update, tr(uid, "adm_shuffle_q", t=e(g["title"]), d=d), yes_no("adsy"))
    if act == "adr":
        return await reply(update, tr(uid, "adm_reset_q", t=e(g["title"])), yes_no("adry"))
    if act in ("adsy", "adry"):
        full = act == "adry"
        affected = admin_reset(g, full)
        await admin_notify(ctx, g, affected - {str(uid)}, full)
        return await reply(update, tr(uid, "adm_done") + "\n\n" + admin_game_text(uid, g), admin_game_kb(uid, code))
    if act == "add":
        return await reply(update, tr(uid, "del_q", t=e(g["title"])), yes_no("addy"))
    if act == "addy":
        S["games"].pop(code, None)
        save()
        return await reply(update, *admin_list(uid))


async def cmd_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user(update.effective_user)
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    await reply(update, *admin_list(uid))


async def cmd_lang(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rec = user(update.effective_user)
    rec["lang"] = "uz" if rec.get("lang") == "ru" else "ru"
    rec["lang_set"] = True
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
    if act == "jl":
        rec = S["users"].setdefault(str(uid), {})
        rec["lang"], rec["lang_set"] = (parts[2] if parts[2] in T else "ru"), True
        save()
        return await open_game(update, ctx, code)
    if act.startswith("adm") or act.startswith("ad"):
        if act in ("admin", "ad", "adp", "ads", "adsy", "adr", "adry", "add", "addy", "adpg", "adlg", "adlx"):
            if not is_admin(uid):
                return await reply(update, tr(uid, "no_game"), main_kb(uid))
            return await admin_button(update, ctx, act, code, parts)

    # ----- участник -----
    g = S["games"].get(code)
    if act in ("pk", "me", "mey", "dr", "mine", "ws", "ms", "rp"):
        if not g:
            return await reply(update, tr(uid, "no_game"))
        if act in ("pk", "me"):                                         # выбор из списка отключён — только по имени
            return await open_game(update, ctx, code)
        if act == "mey":
            i = int(parts[2])
            m = ctx.user_data.get("match") or {}
            if idx_of(g, uid) is None:
                if m.get("code") != code or m.get("i") != i:            # подтвердить можно только найденное по имени
                    return await open_game(update, ctx, code)
                if g["people"][i].get("uid"):
                    return await reply(update, tr(uid, "nm_taken", n=e(g["people"][i]["name"])))
                g["people"][i]["uid"] = str(uid)
                save()
            ctx.user_data.pop("wait", None)
            ctx.user_data.pop("match", None)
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
        apply_fix(g)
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
    if k not in ("msg", "reply"):
        log_msg(uid, k or "text", txt, code)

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
        hits = match_people(g, txt)
        if hits is None:
            return await update.message.reply_text(tr(uid, "need_two"), parse_mode=ParseMode.HTML)
        if not hits:
            return await update.message.reply_text(tr(uid, "nm_none", q=e(txt[:60])), parse_mode=ParseMode.HTML)
        if len(hits) > 1:
            free = [i for i in hits if not g["people"][i].get("uid")]
            if len(free) != 1:
                return await update.message.reply_text(tr(uid, "nm_many"), parse_mode=ParseMode.HTML)
            hits = free
        i = hits[0]
        if g["people"][i].get("uid"):
            return await update.message.reply_text(tr(uid, "nm_taken", n=e(g["people"][i]["name"])), parse_mode=ParseMode.HTML)
        ctx.user_data["match"] = {"code": code, "i": i}
        return await update.message.reply_text(tr(uid, "confirm_me", n=e(g["people"][i]["name"])), parse_mode=ParseMode.HTML,
                                               reply_markup=KB([[B(tr(uid, "yes"), callback_data=f"mey:{code}:{i}"),
                                                                 B(tr(uid, "no"), callback_data=f"op:{code}")]]))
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
            log_msg(uid, "msg", txt, code, r["name"])
            if not r.get("uid") or not g["people"][i].get("drawn"):
                return await update.message.reply_text(tr(uid, "msg_wait"), reply_markup=player_kb(uid, g, code, i))
            ok = await send(ctx, r["uid"], tr(r["uid"], "msg_in", m=e(txt[:1500])),
                            KB([[B(tr(r["uid"], "b_reply"), callback_data=f"rp:{code}")]]))
            return await update.message.reply_text(tr(uid, "msg_sent" if ok else "msg_wait"), reply_markup=player_kb(uid, g, code, i))
        if k == "reply":
            sp = g["people"][santa_of(g, i)]
            log_msg(uid, "reply", txt, code, sp["name"])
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
        names, meta = parse_file_meta(doc.file_name, data)
    except Exception:
        log.exception("parse file")
        names, meta = None, {}
    if names is None:
        return await update.message.reply_text(tr(uid, "ask_list"), parse_mode=ParseMode.HTML, reply_markup=cancel_kb(uid))
    w = ctx.user_data.setdefault("wait", {"k": "list"})
    if meta.get("title") and not w.get("code") and w.get("title") in (None, "Тайный Санта"):
        w["title"] = meta["title"]
    w["meta"] = meta
    await create_game(update, ctx, names)


async def mig_swap_daler(app):
    """Разовая правка MMT-403/26: Konishev Daler выбывает, на его место — Miralili Gunel."""
    done = S.setdefault("mig", {})
    if done.get("swap_daler_v1"):
        return
    msgs = []
    for code, g in S["games"].items():
        ps = g.get("people") or []
        low = [p["name"].lower() for p in ps]
        if any("miralili" in n for n in low):
            continue
        i = next((k for k, n in enumerate(low) if "konishev" in n and "daler" in n), None)
        if i is None:
            continue
        old = ps[i]
        new = "Miralili Gunel Vugar qizi" if len(old["name"].split()) > 2 else "Miralili Gunel"
        if old.get("uid"):
            msgs.append((old["uid"], f"ℹ️ «{g['title']}»: вы больше не участвуете в этой игре.\nℹ️ «{g['title']}»: siz bu oʻyinda endi ishtirok etmaysiz."))
        ps[i] = {"name": new, "uid": None, "wish": "", "drawn": False}
        gv = g.get("gives") or []
        santa = next((k for k, t in enumerate(gv) if t == i), None)
        if santa is not None and ps[santa].get("drawn") and ps[santa].get("uid"):
            msgs.append((ps[santa]["uid"], f"🎁 «{g['title']}»: список изменился — теперь вы дарите подарок: <b>{new}</b>.\n🎁 «{g['title']}»: roʻyxat oʻzgardi — endi siz sovgʻa berasiz: <b>{new}</b>."))
        msgs.append((g["owner"], f"✏️ «{g['title']}»: Konishev Daler убран, добавлен(а) {new}. Пары остальных не изменились."))
        log.info("swap_daler: game %s slot %s -> %s", code, i, new)
    done["swap_daler_v1"] = 1
    save()
    for u, t in msgs:
        try:
            await app.bot.send_message(int(u), t, parse_mode=ParseMode.HTML)
        except Exception:
            log.exception("swap_daler notify")


async def mig_drop_islombek(app):
    """Разовая правка MMT-403/26: убрать Yusupov Islombek и перемешать всех заново (привязки к именам сохраняются)."""
    done = S.setdefault("mig", {})
    if done.get("drop_islombek_v1"):
        return
    msgs = []
    for code, g in S["games"].items():
        ps = g.get("people") or []
        i = next((k for k, p in enumerate(ps) if "yusupov" in p["name"].lower() and "islombek" in p["name"].lower()), None)
        if i is None:
            continue
        gone = ps.pop(i)
        if gone.get("uid"):
            msgs.append((gone["uid"], f"ℹ️ «{g['title']}»: вы больше не участвуете в этой игре.\nℹ️ «{g['title']}»: siz bu oʻyinda endi ishtirok etmaysiz.", None))
        drawn = [p["uid"] for p in ps if p.get("uid") and p.get("drawn")]
        g["gives"] = make_cycle(len(ps))
        apply_fix(g)
        for p in ps:
            p["drawn"] = False
        g["reset_at"] = int(time.time())
        for u in drawn:
            msgs.append((u, tr(u, "shuffled_note", t=e(g["title"])), KB([[B(tr(u, "b_draw"), callback_data=f"dr:{code}")]])))
        msgs.append((g["owner"], f"🔀 «{e(g['title'])}»: {e(gone['name'])} убран, пары перемешаны заново ({len(ps)} участников). Все снова жмут «🎲 Узнать, кому дарю».", None))
        log.info("drop_islombek: game %s, %s left, fair=%s", code, len(ps), fairness(g))
    done["drop_islombek_v1"] = 1
    save()
    for u, t, kb in msgs:
        try:
            await app.bot.send_message(int(u), t, parse_mode=ParseMode.HTML, reply_markup=kb)
        except Exception:
            log.exception("drop_islombek notify")


async def mig_date18(app):
    """Разовая правка MMT-403/26: встреча 18 декабря."""
    done = S.setdefault("mig", {})
    if done.get("date18_v1"):
        return
    msgs = []
    for code, g in S["games"].items():
        if not any("miralili" in p["name"].lower() for p in g.get("people") or []):
            continue
        g["date"] = "18 декабря"
        for u in {p["uid"] for p in g["people"] if p.get("uid")} | {g["owner"]}:
            msgs.append((u, f"📅 «{e(g['title'])}»: дарим подарки <b>18 декабря</b>.\n📅 «{e(g['title'])}»: sovgʻalar <b>18-dekabr</b> kuni topshiriladi."))
        log.info("date18: game %s", code)
    done["date18_v1"] = 1
    save()
    for u, t in msgs:
        try:
            await app.bot.send_message(int(u), t, parse_mode=ParseMode.HTML)
        except Exception:
            log.exception("date18 notify")


async def mig_add_daler(app):
    """Разовая правка MMT-403/26: вернуть Konishev Daler. Встраивается в круг рядом с одним участником —
    остальные пары не меняются (предпочтительно рядом с тем, кто ещё не узнал пару)."""
    done = S.setdefault("mig", {})
    if done.get("add_daler_v1"):
        return
    msgs = []
    for code, g in S["games"].items():
        ps = g.get("people") or []
        if not any("miralili" in p["name"].lower() for p in ps) or any("konishev" in p["name"].lower() for p in ps):
            continue
        gv = g.get("gives") or []
        if len(gv) != len(ps):
            continue
        free = [k for k, p in enumerate(ps) if not p.get("drawn")] or list(range(len(ps)))
        k = random.SystemRandom().choice(free)
        ps.append({"name": "Konishev Daler G'ulomovich", "uid": None, "wish": "", "drawn": False})
        j = len(ps) - 1
        gv.append(gv[k])          # Далер дарит тому, кому дарил k
        gv[k] = j                 # k теперь дарит Далеру
        g["gives"] = gv
        if ps[k].get("drawn") and ps[k].get("uid"):
            ps[k]["drawn"] = False
            msgs.append((ps[k]["uid"], tr(ps[k]["uid"], "shuffled_note", t=e(g["title"])),
                         KB([[B(tr(ps[k]["uid"], "b_draw"), callback_data=f"dr:{code}")]])))
        msgs.append((g["owner"], f"➕ «{e(g['title'])}»: Konishev Daler снова в игре ({len(ps)} участников). Остальные пары не изменились.", None))
        log.info("add_daler: game %s, fair=%s", code, fairness(g))
    done["add_daler_v1"] = 1
    save()
    for u, t, kb in msgs:
        try:
            await app.bot.send_message(int(u), t, parse_mode=ParseMode.HTML, reply_markup=kb)
        except Exception:
            log.exception("add_daler notify")


async def mig_fix_fattayev(app):
    """MMT-403/26: Fattayev Azimjon → Kazaxbayeva Guldana, Matkarimova Saxibjamal → Fattayev Azimjon."""
    done = S.setdefault("mig", {})
    if done.get("fix_fattayev_v1"):
        return
    msgs = []
    for code, g in S["games"].items():
        ps = g.get("people") or []
        nm = {p["name"].lower(): p["name"] for p in ps}
        def f(a, b):
            return next((v for k, v in nm.items() if a in k and b in k), None)
        fa, gu, sa = f("fattayev", "azimjon"), f("kazaxbayeva", "guldana"), f("matkarimova", "saxibjamal")
        if not (fa and gu and sa):
            continue
        g["fix"] = [[fa, gu], [sa, fa]]
        for k in apply_fix(g):
            p = ps[k]
            if p.get("drawn") and p.get("uid"):
                p["drawn"] = False
                msgs.append((p["uid"], tr(p["uid"], "shuffled_note", t=e(g["title"])),
                             KB([[B(tr(p["uid"], "b_draw"), callback_data=f"dr:{code}")]])))
        log.info("fix_fattayev: game %s fair=%s", code, fairness(g))
    done["fix_fattayev_v1"] = 1
    save()
    for u, t, kb in msgs:
        try:
            await app.bot.send_message(int(u), t, parse_mode=ParseMode.HTML, reply_markup=kb)
        except Exception:
            log.exception("fix_fattayev notify")


async def post_init(app: Application):
    await mig_swap_daler(app)
    await mig_drop_islombek(app)
    await mig_date18(app)
    await mig_add_daler(app)
    await mig_fix_fattayev(app)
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
    app.add_handler(CommandHandler("admin", cmd_admin))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.Document.ALL & filters.ChatType.PRIVATE, on_file))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, on_text))
    log.info("Santa bot started, state: %s", STATE_FILE)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=False)


if __name__ == "__main__":
    main()
