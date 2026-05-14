import requests
import json
import os
from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from langchain_gigachat import GigaChat
from langchain_core.messages import SystemMessage, HumanMessage
from pydantic import BaseModel, Field
import telebot
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv('BOT_TOKEN')
API_KEY = os.getenv('API_KEY')
SCHEDULE_FILE = "schedule.json"
DAILY_TIME = "17:44"

bot = telebot.TeleBot(BOT_TOKEN)

class CalendarCommand(BaseModel):
    """Команда для календаря"""
    action: str = Field(description="add или delete или show")
    subject: str = Field(description="название предмета")
    date: str = Field(description="дата в формате ДД.ММ.ГГГГ")
    time: str = Field(description="время в формате ЧЧ:ММ")

def load_data():
    try:
        with open(SCHEDULE_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return []

def save_data(data):
    with open(SCHEDULE_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def save_event(event_data):
    data = load_data()
    event_id = f"{event_data['date']}_{event_data['time']}_{event_data['subject']}_{len(data)}"
    event_data['id'] = event_id
    data.append(event_data)
    save_data(data)
    return event_id

def delete_event(event_id):
    data = load_data()
    new_data = [x for x in data if x.get('id') != event_id]
    if len(new_data) != len(data):
        save_data(new_data)
        return True
    return False

def find_event(date, time, subject):
    """Ищет событие по дате, времени и предмету"""
    data = load_data()
    print(f"Поиск: date={date}, time={time}, subject={subject}")
    for event in data:
        print(f"Сравниваем с: {event}")
        if (event.get('date') == date and 
            event.get('time') == time and 
            event.get('subject').lower() == subject.lower()):
            return event
    return None

def get_events_by_date(date):
    return [x for x in load_data() if x.get('date') == date]


llm = GigaChat(credentials=API_KEY, verify_ssl_certs=False, model="GigaChat-2")
llm_structured = llm.with_structured_output(CalendarCommand)

CALENDAR_SYSTEM = SystemMessage(content="""
Твоя задача: определить, что хочет пользователь, и вернуть JSON.

Правила:
1. Если в тексте есть "добавь" или "запиши" → action="add"
2. Если в тексте есть "удали" или "удалить" → action="delete"  
3. Если в тексте есть "покажи" или "расписание" → action="show"

Из текста нужно выделить:
- subject: название предмета (любое слово после действия)
- date: дата в формате ДД.ММ.ГГГГ
- time: время в формате ЧЧ:ММ

Примеры:
"добавь математику 25.12.2024 в 10:30" → {"action":"add","subject":"математику","date":"25.12.2024","time":"10:30"}
"удали мат.анал 15.03.2026 в 15:30" → {"action":"delete","subject":"мат.анал","date":"15.03.2026","time":"15:30"}
"покажи расписание на 25.12.2024" → {"action":"show","subject":"","date":"25.12.2024","time":""}
""")

CHAT_SYSTEM = SystemMessage(content="Ты академический ассистент. Отвечай кратко.")

def parse_calendar_command(text):
    try:
        result = llm_structured.invoke([CALENDAR_SYSTEM, HumanMessage(content=text)])
        print(f"Нейросеть вернула: action={result.action}, subject={result.subject}, date={result.date}, time={result.time}")
        return result
    except Exception as e:
        print(f"Ошибка парсинга: {e}")
        return None

def chat_with_gigachat(text):
    try:
        response = llm.invoke([CHAT_SYSTEM, HumanMessage(content=text)])
        return response.content
    except:
        return "Ошибка связи с нейросетью"

def send_daily_schedule():
    today = datetime.now().strftime("%d.%m.%Y")
    events = get_events_by_date(today)
    
    print(f"\n=== ЕЖЕДНЕВНАЯ РАССЫЛКА ({today}) ===")
    if events:
        for e in events:
            print(f"{e['time']} - {e['subject']}")
    else:
        print("На сегодня ничего нет")
    print("=" * 40)

scheduler = BackgroundScheduler()
hour, minute = map(int, DAILY_TIME.split(':'))
scheduler.add_job(send_daily_schedule, 'cron', hour=hour, minute=minute)
scheduler.start()

user_modes = {}

@bot.message_handler(commands=['start'])
def start(message):
    bot.reply_to(message, 
        "Привет! Я бот-помощник.\n\n"
        "Команды:\n"
        "/ask - перейти в режим академического чата\n"
        "/calendar - перейти в режим календаря\n"
        "/exit - выйти из текущего режима\n\n"
        "Сейчас вы в главном меню. Выберите режим.")

@bot.message_handler(commands=['ask'])
def ask_mode(message):
    user_id = message.from_user.id
    user_modes[user_id] = "chat"
    bot.reply_to(message, "Вы в режиме академического чата. Задавайте вопросы. /exit чтобы выйти.")

@bot.message_handler(commands=['calendar'])
def calendar_mode(message):
    user_id = message.from_user.id
    user_modes[user_id] = "calendar"
    bot.reply_to(message, "Вы в режиме календаря. Я могу добавлять, показывать и удалять события. /exit чтобы выйти.")

@bot.message_handler(commands=['exit'])
def exit_mode(message):
    user_id = message.from_user.id
    if user_id in user_modes:
        del user_modes[user_id]
    bot.reply_to(message, "Вы вышли из режима. /start для возврата в меню.")

@bot.message_handler(func=lambda m: True)
def handle_message(message):
    user_id = message.from_user.id
    text = message.text
    
    if user_id not in user_modes:
        bot.reply_to(message, "Сначала выберите режим: /ask или /calendar")
        return
    
    mode = user_modes[user_id]
    
    if mode == "chat":
        response = chat_with_gigachat(text)
        bot.reply_to(message, response)
    
    elif mode == "calendar":
        cmd = parse_calendar_command(text)
        
        if not cmd:
            bot.reply_to(message, "Не понял команду. Пример: добавь математику 25.12.2024 в 10:30")
            return
        
        bot.reply_to(message, f"Распознано: {cmd.action}, предмет={cmd.subject}, дата={cmd.date}, время={cmd.time}")
        
        if cmd.action == "delete":
            if not cmd.date or not cmd.time or not cmd.subject:
                bot.reply_to(message, "Для удаления нужны: дата, время и предмет")
                return
            
            subject_clean = cmd.subject.replace("удали", "").replace("удалить", "").strip()
            if not subject_clean:
                subject_clean = cmd.subject
            
            print(f"Ищем для удаления: дата={cmd.date}, время={cmd.time}, предмет={subject_clean}")
        
            events_on_date = get_events_by_date(cmd.date)
            if events_on_date:
                events_list = "\n".join([f"  {e['time']} - {e['subject']}" for e in events_on_date])
                print(f"События на {cmd.date}:\n{events_list}")
            
            event = find_event(cmd.date, cmd.time, subject_clean)
            
            if event:
                if delete_event(event['id']):
                    bot.reply_to(message, f"Удалено: {subject_clean} {cmd.date} {cmd.time}")
                else:
                    bot.reply_to(message, "Ошибка при удалении")
            else:
                bot.reply_to(message, f"Событие '{subject_clean}' на {cmd.date} в {cmd.time} не найдено")
        
        
        elif cmd.action == "add":
            if not cmd.date or not cmd.time or not cmd.subject:
                bot.reply_to(message, "Для добавления нужны: дата, время и предмет")
                return
            
            subject_clean = cmd.subject.replace("добавь", "").replace("запиши", "").strip()
            if not subject_clean:
                subject_clean = cmd.subject
            
            try:
                datetime.strptime(cmd.date, "%d.%m.%Y")
                datetime.strptime(cmd.time, "%H:%M")
            except:
                bot.reply_to(message, "Неверный формат даты или времени")
                return
            
            existing = find_event(cmd.date, cmd.time, subject_clean)
            if existing:
                bot.reply_to(message, f"Такое событие уже существует")
                return
            
            event_id = save_event({
                'subject': subject_clean,
                'date': cmd.date,
                'time': cmd.time
            })
            bot.reply_to(message, f"Добавлено: {subject_clean} {cmd.date} {cmd.time}")
        
        elif cmd.action == "show":
            if not cmd.date:
                bot.reply_to(message, "Укажите дату")
                return
            
            events = get_events_by_date(cmd.date)
            if events:
                reply = f"Расписание на {cmd.date}:\n"
                for e in events:
                    reply += f"  {e['time']} - {e['subject']}\n"
            else:
                reply = f"На {cmd.date} ничего нет"
            bot.reply_to(message, reply)
        
        else:
            bot.reply_to(message, f"Неизвестное действие: {cmd.action}")

if __name__ == "__main__":
    print("Бот запущен")
    print("Доступные режимы: /ask (чат), /calendar (календарь)")
    bot.infinity_polling()
