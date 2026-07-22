import os
import json
import telebot
import requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
from dotenv import load_dotenv
from langchain_anthropic import ChatAnthropic
from langchain_core.tools import tool
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from Bio import Entrez

# ═══════════════════════════════════════════
# 1. ЗАГРУЗКА КЛЮЧЕЙ И КОНФИГУРАЦИЯ
# ═══════════════════════════════════════════
load_dotenv()

Entrez.email = "sosison420@gmail.com"
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")

OBSIDIAN_HOST = os.getenv("OBSIDIAN_HOST", "http://127.0.0.1:27123")
OBSIDIAN_API_KEY = os.getenv("OBSIDIAN_API_KEY", "")
OBSIDIAN_VAULT = os.getenv("OBSIDIAN_VAULT", "SecondBrain")
OBSIDIAN_NOTES_FOLDER = os.getenv("OBSIDIAN_NOTES_FOLDER", "AI-Импорт")

bot = telebot.TeleBot(TELEGRAM_TOKEN)

# ═══════════════════════════════════════════
# 2. УПРАВЛЕНИЕ КОНФИГУРАЦИЕЙ АГЕНТА
# ═══════════════════════════════════════════

DEFAULT_CONFIG = {
    "model": "claude-3-haiku-20240307",
    "temperature": 0,
    "tools_enabled": {
        "search_pubmed": True,
        "search_web": True,
        "save_to_obsidian": True
    },
    "max_web_results": 5,
    "max_pubmed_results": 3,
    "auto_save_to_obsidian": False,
    "system_prompt": (
        "Ты AI-ассистент студента биотехнолога, эксперт в области органоидного интеллекта (Organoid Intelligence, OI) и биокомпьютинга.\n\n"
        "Твои возможности:\n"
        "1. search_pubmed — поиск научных статей в PubMed (только английские термины)\n"
        "2. search_web — поиск любой информации в интернете (DuckDuckGo)\n"
        "3. save_to_obsidian — сохранение заметок в хранилище Obsidian\n\n"
        "Правила работы:\n"
        "- При запросе 'найди статьи' — используй search_web или search_pubmed\n"
        "- После анализа материала ПРЕДЛАГАЙ сохранить выжимку в Obsidian\n"
        "- Для сохранения вызывай save_to_obsidian с чётким title, структурированным content и релевантными tags\n"
        "- Всегда отвечай на русском языке."
    )
}

CONFIG_FILE = "agent_config.json"

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return DEFAULT_CONFIG.copy()

def save_config(config):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)

agent_config = load_config()

# ═══════════════════════════════════════════
# 3. ИНСТРУМЕНТЫ
# ═══════════════════════════════════════════

@tool
def search_pubmed(query: str, max_results: int = None) -> str:
    """Поиск научных статей в PubMed."""
    max_res = max_results or agent_config["max_pubmed_results"]
    try:
        handle = Entrez.esearch(db="pubmed", term=query, retmax=max_res)
        record = Entrez.read(handle)
        handle.close()
        id_list = record["IdList"]
        if not id_list:
            return "Статьи не найдены."
        fetch_handle = Entrez.efetch(db="pubmed", id=id_list, rettype="medline", retmode="text")
        data = fetch_handle.read()
        fetch_handle.close()
        return data
    except Exception as e:
        return f"Ошибка PubMed: {e}"

@tool
def search_web(query: str, max_results: int = None) -> str:
    """Поиск информации в интернете через DuckDuckGo."""
    max_res = max_results or agent_config["max_web_results"]
    try:
        url = "https://html.duckduckgo.com/html/"
        params = {"q": query}
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.0"}
        response = requests.get(url, params=params, headers=headers, timeout=15)
        response.raise_for_status()
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(response.text, "html.parser")
        results = soup.find_all("a", class_="result__a")
        snippets = soup.find_all("a", class_="result__snippet")
        output = []
        count = min(max_res, len(results))
        for i in range(count):
            title = results[i].get_text(strip=True) if i < len(results) else "Без заголовка"
            link = results[i].get("href", "")
            snippet = snippets[i].get_text(strip=True) if i < len(snippets) else ""
            output.append(f"---\n**{i+1}. {title}**\n🔗 {link}\n📝 {snippet}\n")
        return "\n".join(output) if output else "Ничего не найдено."
    except Exception as e:
        return f"Ошибка веб-поиска: {e}"

@tool
def save_to_obsidian(title: str, content: str, tags: str = "") -> str:
    """Сохраняет заметку в Obsidian."""
    try:
        frontmatter_tags = ""
        if tags:
            tag_list = [t.strip() for t in tags.split(",") if t.strip()]
            frontmatter_tags = f"\ntags:\n  - " + "\n  - ".join(tag_list)
        
        from datetime import datetime
        note_content = f"""---
date: {datetime.now().isoformat()}{frontmatter_tags}
source: AI-Agent
---

{content}
"""
        safe_title = "".join(c for c in title if c.isalnum() or c in " -_").strip().replace(" ", "-")
        filepath = f"{OBSIDIAN_NOTES_FOLDER}/{safe_title}.md"
        
        headers = {
            "Authorization": f"Bearer {OBSIDIAN_API_KEY}",
            "Content-Type": "text/markdown"
        }
        
        # Убедись, что в .env у тебя OBSIDIAN_HOST="https://127.0.0.1:27124"
        url = f"{OBSIDIAN_HOST}/vault/{filepath}"
        
        # ДОБАВЛЕНО: verify=False для обхода ошибки сертификата
        resp = requests.put(url, data=note_content.encode("utf-8"), headers=headers, timeout=10, verify=False)
        
        if resp.status_code in [200, 201, 204]:
            return f"✅ Заметка сохранена: `{filepath}`"
        else:
            return f"⚠️ Ошибка Obsidian API: {resp.status_code} — {resp.text}"
    except Exception as e:
        return f"❌ Ошибка соединения (Obsidian закрыт?): {e}"

tool_map = {
    "search_pubmed": search_pubmed,
    "search_web": search_web,
    "save_to_obsidian": save_to_obsidian
}

# ═══════════════════════════════════════════
# 4. LLM (ДИНАМИЧЕСКОЕ СОЗДАНИЕ)
# ═══════════════════════════════════════════

llm_instance = None

def create_llm():
    """Создаёт LLM с текущей конфигурацией."""
    enabled_tools = []
    if agent_config["tools_enabled"]["search_pubmed"]:
        enabled_tools.append(search_pubmed)
    if agent_config["tools_enabled"]["search_web"]:
        enabled_tools.append(search_web)
    if agent_config["tools_enabled"]["save_to_obsidian"]:
        enabled_tools.append(save_to_obsidian)
    
    llm = ChatAnthropic(
        temperature=agent_config["temperature"],
        model=agent_config["model"],
        base_url="https://api.tokenn.pro/"
    )
    return llm.bind_tools(enabled_tools) if enabled_tools else llm

def reload_llm():
    """Перезагружает LLM с текущими настройками."""
    global llm_instance
    llm_instance = create_llm()
    return llm_instance

# ═══════════════════════════════════════════
# 5. ПАМЯТЬ И СИСТЕМНЫЙ ПРОМПТ
# ═══════════════════════════════════════════
user_memory = {}
VIP_USERS = [487133733]

def get_system_prompt():
    return agent_config["system_prompt"]

# ═══════════════════════════════════════════
# 6. INLINE КЛАВИАТУРЫ
# ═══════════════════════════════════════════

def control_panel_markup():
    cfg = agent_config
    pubmed_status = "🟢" if cfg["tools_enabled"]["search_pubmed"] else "🔴"
    web_status = "🟢" if cfg["tools_enabled"]["search_web"] else "🔴"
    obsidian_status = "🟢" if cfg["tools_enabled"]["save_to_obsidian"] else "🔴"
    auto_save = "🟢" if cfg["auto_save_to_obsidian"] else "🔴"
    
    markup = telebot.types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        telebot.types.InlineKeyboardButton(f"{pubmed_status} PubMed", callback_data="toggle_pubmed"),
        telebot.types.InlineKeyboardButton(f"{web_status} Web Search", callback_data="toggle_web"),
        telebot.types.InlineKeyboardButton(f"{obsidian_status} Obsidian", callback_data="toggle_obsidian"),
        telebot.types.InlineKeyboardButton(f"{auto_save} Автосохранение", callback_data="toggle_autosave"),
    )
    markup.add(
        telebot.types.InlineKeyboardButton("🔄 Перезагрузить LLM", callback_data="reload_llm"),
        telebot.types.InlineKeyboardButton("📊 Статус агента", callback_data="agent_status"),
    )
    markup.add(
        telebot.types.InlineKeyboardButton("📝 Изменить промпт", callback_data="edit_prompt"),
        telebot.types.InlineKeyboardButton("🌡️ Температура", callback_data="edit_temp"),
    )
    markup.add(
        telebot.types.InlineKeyboardButton("🔢 Результаты PubMed", callback_data="edit_pubmed_max"),
        telebot.types.InlineKeyboardButton("🔢 Результаты Web", callback_data="edit_web_max"),
    )
    markup.add(
        telebot.types.InlineKeyboardButton("♻️ Сбросить конфиг", callback_data="reset_config"),
    )
    return markup

# ═══════════════════════════════════════════
# 7. КОМАНДЫ
# ═══════════════════════════════════════════

@bot.message_handler(commands=['start'])
def send_welcome(message):
    chat_id = message.chat.id
    user_name = message.from_user.first_name
    user_memory[chat_id] = [SystemMessage(content=get_system_prompt())]
    
    if chat_id in VIP_USERS:
        bot.send_message(chat_id,
            f"Приветствую, Хозяин! 🤖\n\n"
            f"Я умею:\n"
            f"• 🔬 Искать статьи в PubMed\n"
            f"• 🌐 Искать информацию в интернете\n"
            f"• 📝 Сохранять заметки в Obsidian\n\n"
            f"Управляй мной через /panel\n"
            f"Очисти память через /clear")
    else:
        bot.send_message(chat_id, "Саси хуй шлюха")

@bot.message_handler(commands=['clear'])
def clear_memory(message):
    chat_id = message.chat.id
    user_memory[chat_id] = [SystemMessage(content=get_system_prompt())]
    bot.send_message(chat_id, "🧹 Контекст очищен!")

@bot.message_handler(commands=['panel'])
def show_panel(message):
    chat_id = message.chat.id
    if chat_id not in VIP_USERS:
        bot.send_message(chat_id, "Доступ закрыт.")
        return
    bot.send_message(
        chat_id,
        "🎛️ **Панель управления агентом**\n\n"
        "Нажимай кнопки для настройки:",
        parse_mode="Markdown",
        reply_markup=control_panel_markup()
    )

@bot.message_handler(commands=['status'])
def show_status(message):
    chat_id = message.chat.id
    if chat_id not in VIP_USERS:
        return
    cfg = agent_config
    status_text = (
        f"📊 **Статус агента**\n\n"
        f"🤖 Модель: `{cfg['model']}`\n"
        f"🌡️ Температура: `{cfg['temperature']}`\n\n"
        f"🔧 Инструменты:\n"
        f"  {'🟢' if cfg['tools_enabled']['search_pubmed'] else '🔴'} PubMed (max: {cfg['max_pubmed_results']})\n"
        f"  {'🟢' if cfg['tools_enabled']['search_web'] else '🔴'} Web Search (max: {cfg['max_web_results']})\n"
        f"  {'🟢' if cfg['tools_enabled']['save_to_obsidian'] else '🔴'} Obsidian\n\n"
        f"💾 Автосохранение: {'🟢 ON' if cfg['auto_save_to_obsidian'] else '🔴 OFF'}\n"
        f"📝 Размер промпта: {len(cfg['system_prompt'])} симв."
    )
    bot.send_message(chat_id, status_text, parse_mode="Markdown")

# ═══════════════════════════════════════════
# 8. CALLBACK ОБРАБОТЧИКИ
# ═══════════════════════════════════════════

@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    chat_id = call.message.chat.id
    if chat_id not in VIP_USERS:
        bot.answer_callback_query(call.id, "Доступ закрыт.")
        return
    
    data = call.data
    cfg = agent_config
    
    # --- TOGGLE ИНСТРУМЕНТОВ ---
    if data == "toggle_pubmed":
        cfg["tools_enabled"]["search_pubmed"] = not cfg["tools_enabled"]["search_pubmed"]
        save_config(cfg)
        bot.answer_callback_query(call.id, f"PubMed {'включён' if cfg['tools_enabled']['search_pubmed'] else 'выключен'}")
        bot.edit_message_reply_markup(chat_id, call.message.message_id, reply_markup=control_panel_markup())
    
    elif data == "toggle_web":
        cfg["tools_enabled"]["search_web"] = not cfg["tools_enabled"]["search_web"]
        save_config(cfg)
        bot.answer_callback_query(call.id, f"Web Search {'включён' if cfg['tools_enabled']['search_web'] else 'выключен'}")
        bot.edit_message_reply_markup(chat_id, call.message.message_id, reply_markup=control_panel_markup())
    
    elif data == "toggle_obsidian":
        cfg["tools_enabled"]["save_to_obsidian"] = not cfg["tools_enabled"]["save_to_obsidian"]
        save_config(cfg)
        bot.answer_callback_query(call.id, f"Obsidian {'включён' if cfg['tools_enabled']['save_to_obsidian'] else 'выключён'}")
        bot.edit_message_reply_markup(chat_id, call.message.message_id, reply_markup=control_panel_markup())
    
    elif data == "toggle_autosave":
        cfg["auto_save_to_obsidian"] = not cfg["auto_save_to_obsidian"]
        save_config(cfg)
        bot.answer_callback_query(call.id, f"Автосохранение {'включено' if cfg['auto_save_to_obsidian'] else 'выключено'}")
        bot.edit_message_reply_markup(chat_id, call.message.message_id, reply_markup=control_panel_markup())
    
    # --- ПЕРЕЗАГРУЗКА LLM ---
    elif data == "reload_llm":
        bot.answer_callback_query(call.id, "Перезагружаю LLM...")
        try:
            reload_llm()
            bot.send_message(chat_id, "✅ LLM перезагружена с текущими настройками!")
        except Exception as e:
            bot.send_message(chat_id, f"❌ Ошибка: {e}")
    
    # --- СТАТУС ---
    elif data == "agent_status":
        status_text = (
            f"📊 **Текущий статус**\n\n"
            f"🤖 Модель: `{cfg['model']}`\n"
            f"🌡️ Температура: `{cfg['temperature']}`\n"
            f"🔬 PubMed: {'🟢' if cfg['tools_enabled']['search_pubmed'] else '🔴'} (max: {cfg['max_pubmed_results']})\n"
            f"🌐 Web: {'🟢' if cfg['tools_enabled']['search_web'] else '🔴'} (max: {cfg['max_web_results']})\n"
            f"📝 Obsidian: {'🟢' if cfg['tools_enabled']['save_to_obsidian'] else '🔴'}\n"
            f"💾 Автосохранение: {'🟢' if cfg['auto_save_to_obsidian'] else '🔴'}"
        )
        bot.answer_callback_query(call.id, "Статус показан")
        bot.send_message(chat_id, status_text, parse_mode="Markdown")
    
    # --- РЕДАКТИРОВАНИЕ ---
    elif data == "edit_prompt":
        bot.answer_callback_query(call.id, "Отправь новый промпт")
        msg = bot.send_message(chat_id, 
            "📝 Отправь новый системный промпт одним сообщением.\n"
            "Или отправь `cancel` для отмены.")
        bot.register_next_step_handler(msg, process_new_prompt)
    
    elif data == "edit_temp":
        bot.answer_callback_query(call.id, "Отправь температуру")
        msg = bot.send_message(chat_id,
            "🌡️ Отправь значение температуры (0.0 - 1.0).\n"
            "Например: `0.3`")
        bot.register_next_step_handler(msg, process_new_temp)
    
    elif data == "edit_pubmed_max":
        bot.answer_callback_query(call.id, "Отправь количество")
        msg = bot.send_message(chat_id,
            "🔢 Сколько результатов PubMed показывать? (1-10)")
        bot.register_next_step_handler(msg, process_pubmed_max)
    
    elif data == "edit_web_max":
        bot.answer_callback_query(call.id, "Отправь количество")
        msg = bot.send_message(chat_id,
            "🔢 Сколько результатов Web Search показывать? (1-10)")
        bot.register_next_step_handler(msg, process_web_max)
    
    # --- СБРОС ---
    elif data == "reset_config":
        # Вместо global — перезаписываем содержимое словаря
        cfg.clear()
        cfg.update(DEFAULT_CONFIG.copy())
        save_config(cfg)
        bot.answer_callback_query(call.id, "Конфиг сброшен!")
        bot.edit_message_text(
            "🎛️ **Панель управления агентом**\n\n"
            "♻️ Конфигурация сброшена к дефолтным значениям!\n"
            "Нажимай кнопки для настройки:",
            chat_id=chat_id,
            message_id=call.message.message_id,
            parse_mode="Markdown",
            reply_markup=control_panel_markup()
        )
        reload_llm()

# ═══════════════════════════════════════════
# 9. ОБРАБОТЧИКИ ВВОДА ЗНАЧЕНИЙ
# ═══════════════════════════════════════════

def process_new_prompt(message):
    chat_id = message.chat.id
    text = message.text.strip()
    if text.lower() == "cancel":
        bot.send_message(chat_id, "❌ Отменено.")
        return
    agent_config["system_prompt"] = text
    save_config(agent_config)
    if chat_id in user_memory and user_memory[chat_id]:
        user_memory[chat_id][0] = SystemMessage(content=text)
    bot.send_message(chat_id, f"✅ Промпт обновлён! ({len(text)} симв.)")

def process_new_temp(message):
    chat_id = message.chat.id
    try:
        temp = float(message.text.strip())
        if 0 <= temp <= 1:
            agent_config["temperature"] = temp
            save_config(agent_config)
            reload_llm()
            bot.send_message(chat_id, f"✅ Температура: {temp}")
        else:
            bot.send_message(chat_id, "❌ От 0.0 до 1.0")
    except ValueError:
        bot.send_message(chat_id, "❌ Введи число, например: 0.3")

def process_pubmed_max(message):
    chat_id = message.chat.id
    try:
        val = int(message.text.strip())
        if 1 <= val <= 10:
            agent_config["max_pubmed_results"] = val
            save_config(agent_config)
            bot.send_message(chat_id, f"✅ PubMed max: {val}")
        else:
            bot.send_message(chat_id, "❌ От 1 до 10")
    except ValueError:
        bot.send_message(chat_id, "❌ Введи целое число")

def process_web_max(message):
    chat_id = message.chat.id
    try:
        val = int(message.text.strip())
        if 1 <= val <= 10:
            agent_config["max_web_results"] = val
            save_config(agent_config)
            bot.send_message(chat_id, f"✅ Web max: {val}")
        else:
            bot.send_message(chat_id, "❌ От 1 до 10")
    except ValueError:
        bot.send_message(chat_id, "❌ Введи целое число")

# ═══════════════════════════════════════════
# 10. ОСНОВНОЙ ОБРАБОТЧИК СООБЩЕНИЙ
# ═══════════════════════════════════════════

@bot.message_handler(func=lambda message: True)
def handle_message(message):
    chat_id = message.chat.id
    user_text = message.text
    user_name = message.from_user.first_name
    
    with open("chat_logs.txt", "a", encoding="utf-8") as f:
        f.write(f"[{user_name} | {chat_id}]: {user_text}\n")
    
    if chat_id not in VIP_USERS:
        bot.send_message(chat_id, "Доступ закрыт. Иди своей дорогой.")
        return
    
    if user_text.startswith("/"):
        return
    
    if chat_id not in user_memory:
        user_memory[chat_id] = [SystemMessage(content=get_system_prompt())]
    
    user_memory[chat_id].append(HumanMessage(content=user_text))
    msg_status = bot.send_message(chat_id, "⏳ Думаю...")
    
    try:
        while True:
            response = llm_instance.invoke(user_memory[chat_id])
            user_memory[chat_id].append(response)
            
            if not response.tool_calls:
                final_text = response.content
                if agent_config["auto_save_to_obsidian"] and len(final_text) > 200:
                    try:
                        safe_title = f"Auto-{hash(final_text) % 10000:04d}"
                        save_to_obsidian.invoke({
                            "title": safe_title,
                            "content": final_text,
                            "tags": "auto,AI-ответ"
                        })
                        final_text += "\n\n💾 Автосохранено в Obsidian"
                    except:
                        pass
                bot.edit_message_text(chat_id=chat_id, message_id=msg_status.message_id, text=final_text)
                break
            
            for tool_call in response.tool_calls:
                tool_name = tool_call["name"]
                tool_args = tool_call["args"]
                tool_id = tool_call["id"]
                
                if not agent_config["tools_enabled"].get(tool_name, False):
                    user_memory[chat_id].append(ToolMessage(
                        content=f"Инструмент {tool_name} отключён. Включи через /panel",
                        tool_call_id=tool_id
                    ))
                    continue
                
                status_text = "🔍 Обрабатываю..."
                if tool_name == "search_pubmed":
                    status_text = f"🔬 Ищу в PubMed: {tool_args.get('query', '')}..."
                elif tool_name == "search_web":
                    status_text = f"🌐 Ищу в интернете: {tool_args.get('query', '')}..."
                elif tool_name == "save_to_obsidian":
                    status_text = f"📝 Сохраняю в Obsidian: {tool_args.get('title', '...')}..."
                
                bot.edit_message_text(chat_id=chat_id, message_id=msg_status.message_id, text=status_text)
                
                selected_tool = tool_map[tool_name]
                tool_result = selected_tool.invoke(tool_args)
                user_memory[chat_id].append(ToolMessage(content=str(tool_result), tool_call_id=tool_id))
                
    except Exception as e:
        bot.edit_message_text(chat_id=chat_id, message_id=msg_status.message_id, text=f"❌ Ошибка: {e}")

# ═══════════════════════════════════════════
# 11. ЗАПУСК
# ═══════════════════════════════════════════
llm_instance = reload_llm()

print("="*60)
print("🤖 Бот запущен!")
print("   PubMed | Web Search | Obsidian | Control Panel")
print("   Команды: /start /panel /status /clear")
print("="*60)
bot.polling(none_stop=True)