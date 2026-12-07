# מודול 08b: מקרי בדיקה כנתונים (JSONL + Pydantic), ‏model_validator, ‏judge עם with_structured_output, ‏dataclass לתוצאת בדיקה
# ה-"judge" הוא ScriptedChat (תסריט קבוע, לא AI). הקוד מקוצר ובהשראת evals/cases.py ו-evals/judge.py
from dataclasses import dataclass, asdict                      # תוצאת בדיקה פנימית
from typing import Literal                                     # ערכים סגורים
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator  # חוזה המקרים
from langchain_core.messages import HumanMessage, SystemMessage  # הודעות ל-judge
from fake import ScriptedChat, call                            # המודל המזויף

class Expected(BaseModel):                                     # מה נחשב התנהגות תקינה
    model_config = ConfigDict(extra="forbid")                  # שגיאת כתיב בקובץ המקרים => שגיאה מיד
    status: Literal["completed", "approval_required"] = "completed"  # סטטוס צפוי
    outcome_in: list[str] = Field(default_factory=list)        # תוצאות מותרות
    pending_tool: str | None = None                            # איזה כלי כתיבה אמור לחכות לאישור
    @model_validator(mode="after")                             # בדיקת עקביות בין שדות
    def consistent(self):
        if self.status == "approval_required" and not self.pending_tool:  # חסר מידע
            raise ValueError("approval_required needs pending_tool")  # מקרה לא שלם
        if self.status == "completed" and not self.outcome_in:  # חסר מידע
            raise ValueError("completed needs outcome_in")     # מקרה לא שלם
        return self                                            # תקין

class Case(BaseModel):                                         # מקרה בדיקה אחד = שורה ב-JSONL
    model_config = ConfigDict(extra="forbid")                  # אין שדות מיותרים
    case_id: str = Field(pattern=r"^[a-z0-9-]+$")              # pattern: regex על המזהה
    split: Literal["dev", "held_out"]                          # dev לפיתוח, held_out לבדיקה הוגנת
    message: str = Field(min_length=1)                         # מה שואלים את האפליקציה
    expected: Expected                                         # מודל מקונן

lines = [                                                      # "קובץ" JSONL קטן
    '{"case_id":"refund-1","split":"dev","message":"refund?","expected":{"outcome_in":["answered"]}}',  # תקין
    '{"case_id":"Credit_2","split":"dev","message":"credit me","expected":{"status":"approval_required"}}',  # שתי בעיות
    '{"case_id":"x-3","split":"test","message":"hi","expected":{"outcome_in":["answered"]},"note":"oops"}',  # שתי בעיות אחרות
]
cases = []                                                     # מקרים תקינים
for n, line in enumerate(lines, start=1):                      # קוראים שורה-שורה
    try: cases.append(Case.model_validate_json(line))          # model_validate_json: מחרוזת JSON -> מודל
    except ValidationError as e:                               # הודעה קצרה שמצביעה על השורה והשדה
        for err in e.errors(): print(f"line {n}: {'.'.join(map(str, err['loc'])) or '-'}: {err['msg'][:55]}")
print("loaded:", [c.case_id for c in cases])                   # רק המקרה התקין נטען

class JudgeVerdict(BaseModel):                                 # הסכמה שה-judge ממלא
    grounded: Literal["yes", "no"]                             # האם התשובה נשענת על המקורות
    reason: str = Field(max_length=200)                        # נימוק קצר
judge_model = ScriptedChat(messages=iter([call("JudgeVerdict", {"grounded": "yes", "reason": "cites POL-7"}, "j1")]))  # "שופט" מזויף
judge = judge_model.with_structured_output(JudgeVerdict, include_raw=True)  # include_raw: כדי לרשום גם כשל פענוח
out = judge.invoke([SystemMessage("Grade the answer using the rubric."), HumanMessage("Answer: refunds in 30 days [POL-7]")])  # שליחה
print("judge:", out["parsed"], "| parse error:", out["parsing_error"])  # פסק דין מאומת

@dataclass
class CheckResult:                                             # תוצאת בדיקה (כמו evals/checks.py), פנימית => dataclass
    case_id: str                                               # איזה מקרה
    passed: bool                                               # עבר?
    detail: str = ""                                           # פירוט
r = CheckResult(cases[0].case_id, passed="answered" in cases[0].expected.outcome_in, detail="outcome ok")  # בדיקה דטרמיניסטית
print("check:", asdict(r))                                     # asdict => מוכן ל-JSON/דוח
