# התחלה כאן — JobPilot (ערכת Cursor הרזה)

<div dir="rtl">

זו ערכה **מקוצרת**: במקום פרומפט אחד של ~1,500 שורות, יש כלל ליבה קצר שתמיד נטען, וקובץ אחד לכל שלב. כך Cursor לא שורף טוקנים על חומר של שלבים אחרים.

## לפני שמתחילים

1. חלצו את `jobpilot-lean.zip` לתיקייה חדשה בשם `jobpilot` ופתחו אותה ב-Cursor.
2. העתיקו את מסמך התכנון: `JobPilot-Design-Doc.docx` → `docs/design/`.
3. צרו סביבה ובדקו שהדוגמאות עובדות (בלי מפתח OpenAI):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r examples/requirements.lock.txt
cp .env.example .env
# צרו APPROVAL_SECRET ארוך (32 תווים לפחות) ב-.env, והשאירו MODEL_NAME=offline:demo
python -m pytest -q examples/tests    # מצפים ל: 31 passed
```

4. פתחו **שיחת Agent חדשה לכל שלב** (Ctrl/Cmd+I) וכתבו בדיוק:

```text
Do phases/phase-0.md
```

ואחרי שהוא עוצר בירוק: `Continue` — ואז בשיחה **חדשה**: `Do phases/phase-1.md`, וכן הלאה עד `phase-8`.

למה שיחה חדשה? כדי שההקשר יישאר קטן: נטענים רק כלל הליבה, קובץ השלב, וההסבר/הדוגמה שהוא מבקש.

## מה כבר נמצא בערכת (לא צריך לכתוב מחדש)

- `.cursor/rules/00-jobpilot-core.mdc` — משימה, חוקים, שכבות, READ/WRITE (תמיד דלוק).
- `phases/phase-0.md` … `phase-8.md` — הצעדים, המפרט, מה לקרוא, וקריטריוני קבלה.
- `examples/` — 8 דוגמאות רצות + 31 בדיקות (מודל מזויף, לא AI).
- `course-reference/explanations/` — הסברים בעברית; וקבצי קורס **רק** אלה שהשלב מבקש לקרוא.
- `.agents/skills/` — שבעה Skills (Cursor טוען אותם מכאן).
- `.env.example`, `docker-compose.yml`, `db/init.sql`, `Makefile`, `pyproject.toml`, CI.

אין בערכה הזו את הפרומפט הארוך ואין עותק כפול של Skills / Copilot.

## אם משהו נכשל

כתבו `Fix it and re-run` באותה שיחה. בלי Docker או בלי מפתח: הסוכן חייב לומר זאת במפורש ולהשתמש במצב offline/fixtures.

</div>
