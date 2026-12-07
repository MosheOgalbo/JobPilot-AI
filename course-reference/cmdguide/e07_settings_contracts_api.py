# מודול 07: Settings (pydantic-settings), חוזי API (Pydantic), ‏TypeAdapter + discriminated union, ‏FastAPI עם Annotated/Depends
import os                                                      # נדמה משתני סביבה
from typing import Annotated, Literal                          # Annotated: מטא-דאטה לטיפוס (Field / Depends)
from pydantic import BaseModel, ConfigDict, Field, SecretStr, TypeAdapter, ValidationError  # כל כלי ה-Pydantic של 07
from pydantic_settings import BaseSettings, SettingsConfigDict  # הגדרות מתוך env / .env
from fastapi import Depends, FastAPI                           # שרת ה-API
from fastapi.testclient import TestClient                      # בדיקת API בלי לפתוח פורט

os.environ["SUPPORT_OPENAI_API_KEY"] = "sk-not-real"           # "מפתח" מזויף רק להדגמה
os.environ["SUPPORT_MODEL_TIMEOUT_SECONDS"] = "45"             # מגיע כמחרוזת; Pydantic ימיר ל-float

class Settings(BaseSettings):                                  # BaseSettings: כמו BaseModel, אבל קורא מהסביבה
    model_config = SettingsConfigDict(env_prefix="SUPPORT_", env_file=None, extra="ignore")  # תחילית למשתני הסביבה
    openai_api_key: SecretStr                                  # SecretStr: לא יודפס בטעות ללוג
    model_name: str = "gpt-5-mini"                             # ברירת מחדל
    model_timeout_seconds: float = Field(default=60.0, gt=0, allow_inf_nan=False)  # חייב להיות חיובי וסופי

s = Settings()                                                 # קורא את הסביבה עכשיו
print("settings:", s)                                          # המפתח מוסתר
print("timeout type:", type(s.model_timeout_seconds).__name__, s.model_timeout_seconds)  # הומר ל-float
print("real key only on purpose:", s.openai_api_key.get_secret_value()[:6] + "...")  # get_secret_value: גישה מכוונת בלבד

class ChatRequest(BaseModel):                                  # גבול ה-API (כמו app/schemas.py)
    model_config = ConfigDict(extra="forbid")                  # שדה לא מוכר => שגיאה (תופס שגיאות כתיב של לקוחות)
    message: str = Field(min_length=1, max_length=4000)        # הודעה
    thread_id: str | None = None                               # שיחה קיימת או חדשה
try: ChatRequest.model_validate({"message": "hi", "threadId": "x"})  # camelCase בטעות
except ValidationError as e: print("extra=forbid:", e.errors()[0]["type"], e.errors()[0]["loc"])  # נדחה

class Completed(BaseModel):                                    # תשובה רגילה
    status: Literal["completed"]                               # המפריד (discriminator)
    message: str                                               # הטקסט
class ApprovalRequired(BaseModel):                             # תשובה שמחכה לאישור
    status: Literal["approval_required"]                       # המפריד
    action: str                                                # מה מחכה
AgentResponse = Annotated[Completed | ApprovalRequired, Field(discriminator="status")]  # union שבוחר מחלקה לפי status
ta = TypeAdapter(AgentResponse)                                # TypeAdapter: ולידציה לטיפוס שאינו מחלקה
print("union picks:", type(ta.validate_python({"status": "approval_required", "action": "refund"})).__name__)  # בחר לפי status
print("schema has oneOf:", "oneOf" in ta.json_schema())        # json_schema של ה-union (כמו model_json_schema)

class Service:                                                 # "שירות" פשוט במקום SupportService
    def reply(self, req: ChatRequest) -> Completed:            # לוגיקה עסקית בלי HTTP
        return Completed(status="completed", message=f"echo: {req.message}")  # תשובה
def get_service() -> Service: return Service()                 # ספק התלות
ServiceDep = Annotated[Service, Depends(get_service)]          # Annotated + Depends: התבנית של 07 (SupportServiceDep)
app = FastAPI()                                                # האפליקציה
@app.post("/chat", response_model=Completed)                   # response_model: FastAPI מוודא גם את היציאה
def chat(req: ChatRequest, service: ServiceDep) -> Completed:  # FastAPI מאמת את גוף הבקשה מול ChatRequest
    return service.reply(req)                                  # route דק: רק מעביר לשירות
c = TestClient(app)                                            # לקוח בדיקה
print("POST ok:", c.post("/chat", json={"message": "hi"}).json())  # 200
print("POST bad:", c.post("/chat", json={"message": ""}).status_code)  # 422: הוולידציה עצרה
app.dependency_overrides[get_service] = lambda: type("Stub", (), {"reply": lambda self, r: Completed(status="completed", message="stub")})()  # החלפת תלות בבדיקות
print("override:", c.post("/chat", json={"message": "hi"}).json()["message"])  # השירות הוחלף
