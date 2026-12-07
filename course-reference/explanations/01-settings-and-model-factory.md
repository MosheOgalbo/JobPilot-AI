# 01 · הגדרות (Settings) ומפעל המודלים (`create_model`)

> קבצי קורס: [`app/settings.py`](../project/support_app_solution/app/settings.py), [`app/agent.py`](../project/support_app_solution/app/agent.py) (`create_model`), [`cmdguide/e07_settings_contracts_api.py`](../cmdguide/e07_settings_contracts_api.py), [`guide/d1b_settings.py`](../guide/d1b_settings.py), [`project/.env.example`](../project/.env.example)
> דוגמה: [`examples/ex01_model_factory_fallback.py`](../../examples/ex01_model_factory_fallback.py) (הקטע `LLMSettings` ו-`create_model`)
> מסמכים רשמיים: <https://docs.pydantic.dev/latest/concepts/pydantic_settings/> · <https://docs.langchain.com/oss/python/langchain/models>

## הרעיון

**תצורה (configuration)** היא כל דבר שמשתנה בין סביבות בלי לשנות קוד: שם מודל, timeout, כתובת DB. **סוד (secret)** הוא תצורה שחייבת להישאר חסויה (מפתח API). שתיהן נקראות ממשתני סביבה / קובץ `.env` ומנותחות **פעם אחת, בעלייה**, אל אובייקט מוקלד. אם משהו חסר או שגוי, האפליקציה נופלת מיד עם הודעה ברורה, ולא באמצע בקשה של משתמש.

למה `pydantic-settings`: הוא נותן טיפוסים (`int`, `float`, `list[str]`), ולידציה (`gt=0`, `ge=0`), ברירות מחדל, ו-`SecretStr` שמסתיר ערך בהדפסה וב-log. סדר עדיפויות: **משתנה סביבה גובר על `.env`**, ו-`.env` גובר על ברירת המחדל בקוד.

## דוגמה 1: הגדרות מוקלדות עם ולידציה וסוד

```python run
# הגדרות מוקלדות: כך נראה Settings טוב
import os
from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # קוראים מקובץ .env אם קיים; משתנה סביבה גובר עליו; שדות לא מוכרים מתעלמים
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    # שם המודל בפורמט provider:model, כמו בקורס
    model_name: str = "offline:demo"
    # timeout חייב להיות מספר חיובי וסופי (טיפוס תקין לא מספיק)
    model_timeout_seconds: float = Field(default=60.0, gt=0, allow_inf_nan=False)
    # סוד: SecretStr מסתיר את הערך בהדפסות
    openai_api_key: SecretStr | None = None


# משתנה סביבה גובר על ברירת המחדל
os.environ["MODEL_TIMEOUT_SECONDS"] = "30"
s = Settings(openai_api_key="sk-demo-not-real", _env_file=None)
# הדפסה לא חושפת את המפתח; רק get_secret_value() חושף
print(s)
print("timeout:", s.model_timeout_seconds)

# ערך לא חוקי נתפס מיד בעלייה (לא באמצע בקשה)
try:
    Settings(model_timeout_seconds=0, _env_file=None)
except ValidationError as e:
    print("invalid:", e.errors()[0]["type"])
```

## דוגמה 2: `create_model(settings, role)`: המקום היחיד שמכיר ספקים

הכלל: **רק קובץ אחד** מייבא SDK של ספק או קורא ל-`init_chat_model`. כל השאר מבקשים `create_model(settings, "main" | "light")`. כך החלפת ספק היא שינוי במקום אחד, ובבדיקות מקבלים `offline:demo` (מודל דטרמיניסטי, **לא AI**) בלי מפתח ובלי רשת.

```python run
# create_model מהדוגמה: מצב לא מקוון + שגיאת תצורה ברורה כשחסר מפתח
from examples.ex01_model_factory_fallback import LLMSettings, create_model

# offline:demo לא צריך מפתח ולא רשת
offline = LLMSettings(model_name="offline:demo", _env_file=None)
print(create_model(offline, "main").invoke("hi").content)

# מודל אמיתי בלי מפתח => ValueError מפורש, לפני שפונים לרשת
real = LLMSettings(model_name="openai:gpt-5-mini", openai_api_key=None, _env_file=None)
try:
    create_model(real, "main")
except ValueError as e:
    print("config error:", e)
```

מבנה הפונקציה (שלד; הגרסה הבדוקה נמצאת ב-ex01):

```python
def create_model(settings, role="main"):
    # תפקיד light נופל לראשי אם לא הוגדר מודל קל
    name = settings.light_model_name if role == "light" and settings.light_model_name else settings.model_name
    if name == "offline:demo":
        return scripted("[offline:demo - not AI]")      # בלי מפתח ובלי רשת
    from langchain.chat_models import init_chat_model   # הייבוא היחיד של ספקים
    # max_retries=0: הניסיונות החוזרים שלנו (middleware) גלויים, נספרים ונרשמים
    return init_chat_model(name, timeout=settings.model_timeout_seconds, max_retries=0)
```

## מה שונה בין קוד הקורס ל-API העדכני

| נושא | הקורס | בפרויקט (נבדק 6.12.2026) | למה |
|---|---|---|---|
| `max_retries` ב-`init_chat_model` | `max_retries=2` (ה-SDK מנסה שוב) | `max_retries=0` + `ModelRetryMiddleware` | כדי שכל ניסיון יהיה גלוי, נספר ומתועד, ושה-fallback ירוץ אחרי מספר ניסיונות ידוע |
| תפקידים | מודל אחד | `role="main" \| "light"` | מודל קל לניתוב ול-Critic, יקר לכתיבה (מסמך התכנון) |
| מפתח | `api_key=key.get_secret_value()` מפורש | אותו רעיון; בדוגמה נבדק מראש שהמפתח קיים | כשל מוקדם וברור |

## מתי להשתמש / מתי לא

- **כן:** כל פרויקט עם מפתחות או פרמטרים שמשתנים בין מחשב מפתח ל-CI לפרודקשן.
- **לא:** אל תקראו `os.environ[...]` מפוזר בקוד. כל קריאה מפוזרת היא באג עתידי (ואי אפשר לבדוק אותה).
- בקורס `get_settings()` עטוף ב-`@lru_cache`: קוראים פעם אחת לתהליך. בבדיקות מנקים עם `get_settings.cache_clear()` ([`tests/conftest.py`](../project/support_app_solution/tests/conftest.py)).

## מלכודות נפוצות

1. **`.env` לא נמצא כי מריצים מתיקייה אחרת.** בקורס `find_env_file()` מחפש לפי מיקום הקובץ ולא לפי תיקיית הטרמינל.
2. **סוד שנדפס ב-log.** תמיד `SecretStr`; לעולם לא `print(settings.openai_api_key.get_secret_value())`.
3. **ברירת מחדל מסוכנת.** ברירת מחדל של `MODEL_NAME` צריכה להיות `offline:demo` או שגיאה, לא מודל יקר.
4. **רשימות ב-`.env`.** `FALLBACK_MODEL_NAMES` מוגדר כ-JSON (`["openai:gpt-5-nano"]`) כי pydantic-settings מפענח `list[str]` כ-JSON.
5. **טסט שמסכים ש-`.env.example` תואם ל-`Settings`.** כל משתנה ב-`.env.example` חייב להיות שדה, ולהפך (דרישה ב-Phase 0 בפרומפט).

## בדיקה עצמית

- מה יקרה אם `MODEL_TIMEOUT_SECONDS=abc`? (ולידציה נופלת בעלייה.)
- איפה נבדק ש-`offline:demo` לא קורא לרשת? ראו [`test_settings_and_provider.py`](../project/support_app_solution/tests/test_settings_and_provider.py) ו-[`test_offline_model.py`](../project/support_app_solution/tests/test_offline_model.py).
