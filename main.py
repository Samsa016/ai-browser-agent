import os
import asyncio
import json
import base64
import re
from dotenv import load_dotenv
from playwright.async_api import async_playwright
from openai import AsyncOpenAI

# === НАСТРОЙКИ ===
load_dotenv()

client = AsyncOpenAI(
    api_key=os.getenv("OPENAI_API_KEY"),
    base_url=os.getenv("OPENAI_BASE_URL")
)
MODEL = os.getenv("MODEL_NAME", "gpt-4o")

# Загружаем JS скрипт
try:
    with open("mark_page.js", "r", encoding="utf-8") as f:
        MARK_PAGE_SCRIPT = f.read()
except FileNotFoundError:
    print("❌ ОШИБКА: Файл mark_page.js не найден! Создай его.")
    exit(1)

class SetOfMarksAgent:
    def __init__(self):
        self.browser = None
        self.context = None
        self.page = None
        self.history = []

    async def start(self):
        print("🚀 Запуск SoM Agent...")
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=False,
            # Аргументы чтобы скрыть факт автоматизации
            args=['--start-maximized', '--disable-blink-features=AutomationControlled']
        )
        self.context = await self.browser.new_context(no_viewport=True)
        self.page = await self.context.new_page()
        self.page.set_default_timeout(20000) # 20 сек таймаут

    async def stop(self):
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

    async def mark_page(self):
        """Рисует цифры на странице"""
        try:
            # Чистим старые метки
            await self.page.evaluate("document.querySelectorAll('.ai-label').forEach(el => el.remove())")
            # Рисуем новые
            await self.page.evaluate(MARK_PAGE_SCRIPT)
            # ВАЖНО: Даем браузеру секунду на отрисовку, чтобы они попали на скриншот
            await asyncio.sleep(1.5)
        except Exception as e:
            print(f"⚠️ Маркировка не удалась (возможно страница пуста): {e}")

    async def get_element_by_id(self, ai_id):
        """Находит элемент по ID метки"""
        try:
            handle = await self.page.evaluate_handle(f"window.aiElements[{ai_id}]")
            return handle
        except:
            return None

    def _get_system_prompt(self, task):
        history_text = "\n".join([f"- {entry}" for entry in self.history[-5:]])
        
        return f"""
        ROLE: You are an AI Agent utilizing "Set-of-Marks" to navigate.
        GOAL: {task}
        
        HISTORY:
        {history_text}
        
        INSTRUCTIONS:
        1. Look at the screenshot. You will see RED LABELS with NUMBERS.
        2. Identify the number (ID) of the element you need.
        3. Output JSON.
        
        VALID ACTIONS:
        - {{ "action": "click", "element_id": 12 }} 
        - {{ "action": "type", "element_id": 34, "text": "value" }}
        - {{ "action": "press", "key": "Enter" }}
        - {{ "action": "done", "summary": "Task completed" }}
        
        CRITICAL RULES:
        - OUTPUT JSON ONLY.
        - If you see a popup (Region/Login/Cookie), CLICK the 'X' or 'Close' button ID.
        - If the page is blank, respond with {{ "action": "goto", "url": "..." }}.
        """

    async def capture_screen(self):
        try:
            # JPEG 50% качество - баланс скорости и четкости цифр
            screenshot_bytes = await self.page.screenshot(type='jpeg', quality=50)
            return base64.b64encode(screenshot_bytes).decode('utf-8')
        except:
            return None

    async def get_next_action(self, task, step_n):
        # 1. Маркируем страницу перед снимком
        await self.mark_page()
        
        print(f"\n🧠 [Шаг {step_n}] Смотрю на метки...")
        b64_image = await self.capture_screen()
        
        if not b64_image:
            return {"action": "wait"}

        try:
            response = await client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": self._get_system_prompt(task)},
                    {
                        "role": "user", 
                        "content": [
                            {"type": "text", "text": f"Task: {task}. Select element ID."},
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_image}"}}
                        ]
                    }
                ],
                max_tokens=300
            )
            content = response.choices[0].message.content
            if "```" in content:
                content = content.split("```json")[-1].split("```")[0].strip()
            elif "```" in content: # Если просто ``` без json
                content = content.split("```")[1].strip()
            
            print(f"🤖 План: {content}")
            return json.loads(content)
        except Exception as e:
            print(f"⚠️ Ошибка ответа AI: {e}")
            return {"action": "wait"}

    async def execute_action(self, action_plan):
        action = action_plan.get("action")
        summary_str = f"{action}"

        try:
            if action == "goto":
                print(f"🌐 Переход: {action_plan['url']}")
                await self.page.goto(action_plan['url'], wait_until='domcontentloaded')

            elif action == "click":
                eid = action_plan.get("element_id")
                print(f"🖱️ Клик по метке #{eid}")
                element_handle = await self.get_element_by_id(eid)
                if element_handle:
                    await element_handle.click()
                else:
                    raise Exception(f"ID {eid} не найден")
                summary_str += f" #{eid}"

            elif action == "type":
                eid = action_plan.get("element_id")
                text = action_plan.get("text")
                print(f"⌨️ Ввод '{text}' в метку #{eid}")
                element_handle = await self.get_element_by_id(eid)
                if element_handle:
                    await element_handle.fill("") 
                    await element_handle.fill(text)
                else:
                    raise Exception(f"ID {eid} не найден")
                summary_str += f" '{text}' in #{eid}"

            elif action == "press":
                key = action_plan.get('key')
                print(f"🎹 Клавиша: {key}")
                await self.page.keyboard.press(key)

            elif action == "done":
                print(f"✅ УСПЕХ: {action_plan.get('summary')}")
                return True

            self.history.append(f"SUCCESS: {summary_str}")

        except Exception as e:
            print(f"❌ Ошибка: {e}")
            self.history.append(f"FAILED: {summary_str}")
        
        await asyncio.sleep(2)
        return False

    async def run_interactive(self):
        await self.start()
        
        print("\n" + "="*50)
        print("🎯 SET-OF-MARKS AGENT (FINAL VERSION)")
        print("="*50 + "\n")
        
        user_task = input("📝 Задача: ")
        
        # --- АВТО-СТАРТ (Экономим токены) ---
        url_match = re.search(r'(https?://[^\s]+|hh\.ru|yandex\.ru|google\.com)', user_task)
        if url_match and self.page.url == "about:blank":
            target_url = url_match.group(0)
            if "http" not in target_url: target_url = "https://" + target_url
            print(f"🚀 Авто-старт: перехожу на {target_url}...")
            await self.page.goto(target_url, wait_until='domcontentloaded')
            print("⏳ Жду 5 секунд (закрой рекламу!)...")
            await asyncio.sleep(5)
        # ------------------------------------

        print(f"\n🚀 Передаю управление AI...")

        for i in range(30):
            # --- ГЛАВНЫЙ ФИКС БЕСКОНЕЧНОСТИ ---
            # Если открылась новая вкладка - мы победили и выходим
            if len(self.context.pages) > 1:
                print("\n🎉 ОБНАРУЖЕНА НОВАЯ ВКЛАДКА! ЗАДАЧА СЧИТАЕТСЯ ВЫПОЛНЕННОЙ.")
                print("🛑 Останавливаю агента, чтобы он не кликал дальше.")
                break
            # ----------------------------------

            action = await self.get_next_action(user_task, i+1)
            is_done = await self.execute_action(action)
            if is_done:
                break
        
        print("🏁 Конец.")
        await asyncio.sleep(5)
        await self.stop()

if __name__ == "__main__":
    if os.name == 'nt':
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    try:
        asyncio.run(SetOfMarksAgent().run_interactive())
    except KeyboardInterrupt:
        print("\n⛔ Остановлено пользователем")