import os
from pydantic import Field, SecretStr                          # SecretStr מסתיר את הערך בהדפסה
from pydantic_settings import BaseSettings, SettingsConfigDict # BaseSettings = BaseModel שקורא ממשתני סביבה/.env

class Settings(BaseSettings):                                  # אותו רעיון כמו app/settings.py בפרויקט
    model_config = SettingsConfigDict(env_file=None, extra="ignore")
    model_name: str = "offline:demo"
    max_model_calls: int = Field(default=6, gt=0)              # אילוץ: חייב להיות חיובי
    openai_api_key: SecretStr | None = None                    # סוד: לא יודפס בטעות בלוג

os.environ["MAX_MODEL_CALLS"] = "4"                            # משתנה סביבה (מחרוזת!)
os.environ["OPENAI_API_KEY"] = "sk-fake-123"                   # מפתח מזויף לדוגמה
s = Settings()
print("settings:", s)                                          # המפתח מוצג כ-**********
print("type of max_model_calls:", type(s.max_model_calls).__name__)  # '4' הומר ל-int
print("real key only when asked:", s.openai_api_key.get_secret_value()[:5] + "...")
os.environ["MAX_MODEL_CALLS"] = "0"
try:
    Settings()
except Exception as e:
    print("bad env ->", type(e).__name__, e.errors()[0]["msg"])  # האפליקציה נכשלת בעלייה, לא באמצע בקשה
