# 12 · עברית ואנגלית: i18n, זיהוי שפה ו-NLP בסיסי

> קבצי קורס/תכנון: [`cmdguide/e07_settings_contracts_api.py`](../cmdguide/e07_settings_contracts_api.py) (תצורה ולוגים), [`המלצת-פרויקט-גמר.md`](../המלצת-פרויקט-גמר.md), מסמך התכנון `JobPilot-Design-Doc.docx` פרק 11
> דוגמה: [`examples/ex07_i18n_hebrew.py`](../../examples/ex07_i18n_hebrew.py) · skill: [`add-i18n-string`](../../.agents/skills/add-i18n-string/SKILL.md)
> מסמכים: <https://www.w3.org/International/questions/qa-html-dir> · <https://en.wikipedia.org/wiki/Hebrew_(Unicode_block)>

> הערה: בחומרי הקורס שהועתקו לכאן אין פרק ייעודי ל-i18n/NLP עברי; החומר כאן נשען על מסמך התכנון ועל עקרונות התצורה והבדיקות מהקורס. הדוגמה היא **חוקים בלבד** (לא מודל), ומסומנת ככזו.

## הרעיון

JobPilot תומך **בעברית ובאנגלית**: הממשק, הודעות השגיאה, ותשובות המודל. ארבעה חלקים:

1. **זיהוי שפה** מהודעת המשתמש (אות עברית = עברית), עם הכרעה: פרמטר מפורש > זיהוי > ברירת מחדל.
2. **הודעות לפי שפה** (`he.json`, `en.json`) עם **מפתחות זהים** (בדיקה מוכיחה זאת).
3. **כיוון טקסט**: `dir="rtl"` לעברית, `dir="ltr"` לקוד/כתובות/מזהים, ו-`dir="auto"` לבועות משתמש.
4. **הנחיית שפה לפרומפט**: "ענה בעברית, השאר מונחים טכניים באנגלית".

## דוגמה 1: זיהוי שפה והכרעה

```python run
from examples.ex07_i18n_hebrew import detect_language, resolve_language

for text in ["חפש משרות Backend בתל אביב", "Find backend jobs", "Python developer, ניסיון 3 שנים", "123 ???"]:
    print(f"{text!r:42} detect={detect_language(text):6} resolve={resolve_language(None, text)}")
# פרמטר מפורש גובר על הזיהוי
print(resolve_language("en", "חפש משרות"))
```

## דוגמה 2: הודעות בשתי שפות, בלי מפתח חסר

```python run
from examples.ex07_i18n_hebrew import MESSAGES, missing_keys, t, html_dir, language_directive

key = next(iter(MESSAGES["en"]))
print(t(key, "he", company="JFrog"))
print(t(key, "en", company="JFrog"))
# בדיקת זהות מפתחות: שתי הקבוצות ריקות = תקין
print(missing_keys())
print(html_dir("he"), html_dir("en"))
print(language_directive("he"))
```

## דוגמה 3: נרמול עברי מבוסס חוקים (עם מילים מוגנות)

הסרת תחילית (ה, ו, ב, ל, מ, ש, כ) מקרבת "הניסיון" ל"ניסיון", אבל **שוברת מילים רגילות** ("משרה" ← "שרה"!). לכן: רשימת **מילים מוגנות** ודילוג על אותיות בודדות.

```python run
from examples.ex07_i18n_hebrew import normalize_hebrew, strip_prefix

print(normalize_hebrew("הניסיון שלי בפיתוח Python ו-Docker למשרה"))
print(strip_prefix("משרה"), "(מוגנת: לא משתנה)")
print(strip_prefix("הניסיון"))
```

> זו **לא** למטיזציה אמיתית. מסמך התכנון (פרק 11) קובע שרשרת ספקים: Melingo (ממשק בלבד, אין API ציבורי מאומת) → DictaBERT / Stanza (קוד פתוח) → טקסט גולמי עם `provider_status="failed"`. אין להמציא נקודות קצה.

## מה חשוב ב-UI (RTL)

- `<html lang="he" dir="rtl">` מתחלף לפי שפה; בועות משתמש עם `dir="auto"`.
- קוד, כתובות URL ומזהים (`evidence_id`) עם `dir="ltr"` כדי שלא יתהפכו.
- CSS עם **logical properties** (`margin-inline-start` במקום `margin-left`).
- מספרים וסימני פיסוק בשילוב עברית-אנגלית: בדקו ידנית; ה-bidi algorithm לא תמיד מצליח.

## מלכודות

1. הסרת תחילית עיוורת שמשבשת מילים (למעלה).
2. מחרוזות UI קבועות בקוד במקום ב-`t(key, lang)`.
3. הודעות שגיאה ב-API בשפה אחת בלבד: קוד יציב באנגלית + הודעה מתורגמת.
4. תרגום מילולי מגוגל: עברית טבעית, לא מילה במילה.
5. שפה "mixed" (עברית + מונחים באנגלית) היא **הנורמה** בתחום; אל תתייחסו אליה כשגיאה.

## בדיקה עצמית

- מה ההכרעה כשהפרמטר `lang=en` אבל ההודעה בעברית?
- איך מוכיחים שאין מפתח חסר בין `he` ל-`en`?
