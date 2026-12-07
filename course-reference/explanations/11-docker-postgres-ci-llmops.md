# 11 · Docker, Postgres, CI/CD ו-LLMOps

> קבצי קורס: [`llmops-scan/docker-example/04-postgres/compose.yaml`](../llmops-scan/docker-example/04-postgres/compose.yaml), [`llmops-scan/docker-example/04-postgres/init.sql`](../llmops-scan/docker-example/04-postgres/init.sql), [`llmops-scan/docker-example/README.md`](../llmops-scan/docker-example/README.md), [`llmops-scan/slides_text/LLMOps-CICD.md`](../llmops-scan/slides_text/LLMOps-CICD.md), [`llmops-scan/slides_text/LLMOps_docker.md`](../llmops-scan/slides_text/LLMOps_docker.md), [`llmops-scan/slides_text/LLMOps_From_Backend_to_Production.md`](../llmops-scan/slides_text/LLMOps_From_Backend_to_Production.md)
> קבצי ה-kit: [`docker-compose.yml`](../../docker-compose.yml), [`db/init.sql`](../../db/init.sql), [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml), [`Makefile`](../../Makefile)
> skill: [`docker-db-pilot`](../../.agents/skills/docker-db-pilot/SKILL.md)

## חלק א: LLMOps בקצרה (מודול 10, חלק א)

הקורס משנה את השאלה מ"האם השרת עלה?" ל**"האם המערכת מתנהגת כמו שצריך?"**. שמונה ממדים שמנהלים: **פרומפטים** (גרסאות), **ספקי מודלים** (הפשטה, ניתוב, חלופי), **מחסני וקטורים**, **tracing**, **סטי הערכה**, **latency**, **עלות טוקנים**, **מצבי כשל**. המשפט המרכזי: *אפליקציית AI בפרודקשן היא מערכת מחוברת, לא קריאת API אחת.*

איך זה ממופה ל-JobPilot:

| ממד LLMOps | מה בפרויקט | הסבר |
|---|---|---|
| פרומפטים | `app/prompts/v1/*.md` + גרסה ב-run record | [00](00-architecture-overview.md) |
| ספק מודלים | `create_model`, retry, fallback | [01](01-settings-and-model-factory.md), [02](02-retry-fallback-middleware.md) |
| וקטורים | Chroma, cosine, evidence_id | [06](06-rag-pipeline.md) |
| tracing | LangSmith + run records | [09](09-observability-run-records-evals.md) |
| הערכה | `evals/` + `--gate` ב-CI | [09](09-observability-run-records-evals.md) |
| עלות/latency | `MAX_COST_PER_RUN_USD`, `MAX_MODEL_CALLS`, deadline | [02](02-retry-fallback-middleware.md) |
| כשלים | fault injection, בקשות חסומות | [02](02-retry-fallback-middleware.md), [10](10-tests-with-fake-models.md) |

הקורס מזהיר מ"פלטפורמה כבדה מדי": מתחילים ב-Git + קבצי פרומפט, ועוברים לכלי ייעודי רק כשצריך.

## חלק ב: Docker ל-DB של הפיילוט

**מה Docker נותן:** סביבה זהה אצל כולם (מחשב משה, CI, מחשב של בודק). **למה כאן רק ה-DB:** האפליקציה רצה על המחשב (`make run`) כדי שהפיתוח יהיה מהיר; רק מסד הנתונים בקונטיינר. **זה פיילוט:** עשרות-מאות שורות, ולכן הכי קל שאפשר: Postgres 16 alpine אחד, מגבלת זיכרון 256MB, volume אחד, healthcheck, פורט שקשור ל-`127.0.0.1`. בלי pgAdmin, בלי Redis, בלי שירותים נוספים.

```mermaid
flowchart LR
    APP["האפליקציה (המחשב)"] -->|"127.0.0.1:15432"| DB[("postgres:16-alpine")]
    DB --- VOL["volume: db-data"]
    INIT["db/init.sql"] -.->|"רץ פעם אחת, ביצירת ה-volume"| DB
    HC{"healthcheck: pg_isready"} --> DB
```

מסמכי הקורס (חלק ד, הדגמה 4) מסבירים `compose.yaml`: `environment` (משתני DB), `ports` (`"127.0.0.1:15432:5432"`: מארח:קונטיינר), `volumes` (הנתונים שורדים), `healthcheck`. ה-kit מוסיף: סיסמה חובה מ-`.env` (`${POSTGRES_PASSWORD:?...}`), `restart`, ומגבלת זיכרון. בדיקה (רץ) שהקובץ תקין ושומר על הכללים:

```python run
# בדיקת YAML ל-docker-compose של ה-kit (אין Docker על המכונה הזו: זו בדיקת מבנה בלבד)
import yaml

cfg = yaml.safe_load(open("docker-compose.yml", encoding="utf-8"))
db = cfg["services"]["db"]
print("image      :", db["image"])
# הפורט קשור ל-localhost בלבד
print("port bound :", db["ports"][0])
assert db["ports"][0].startswith("127.0.0.1:")
# healthcheck קיים, וה-volume נשמר
assert "healthcheck" in db and "db-data" in cfg["volumes"]
print("services   :", list(cfg["services"]))      # רק db: בלי שירותים מיותרים
```

פקודות (במחשב עם Docker): `make db-up` (מחכה ל-healthy) · `make seed` (פעמיים: אותן ספירות) · `make test-int` · `make db-down` · `make db-reset` (**מוחק נתונים**).

**חשוב:** `init.sql` רץ **רק כשה-volume נוצר**. שינוי סכמה אחר כך = migration קטן או `db-reset`. סקריפטי סכמה וזריעה אידמפוטנטיים (`CREATE TABLE IF NOT EXISTS`, `ON CONFLICT DO NOTHING`).

## Dockerfile: שכבות ומטמון (קורס, חלק ב)

הטיפ מהקורס: מעתיקים קודם את `requirements.txt` ומתקינים (שכבה במטמון), ורק אחר כך את הקוד, כדי ששינוי קוד לא יתקין מחדש את כל החבילות. ב-JobPilot אין Dockerfile לאפליקציה בשלב זה (לא נדרש), אבל זה התבנית אם מוסיפים:

```text
# שלד (לא חלק מה-kit): שכבות נכונות
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt   # נשמר במטמון כל עוד requirements לא משתנה
COPY . .
CMD ["python", "-m", "uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

## חלק ג: CI/CD (GitHub Actions)

הקורס מלמד: CI = בדיקות אוטומטיות על כל push; CD = פריסה. ב-JobPilot CI **לעולם לא צריך מפתח**: `MODEL_NAME=offline:demo`, `FALLBACK_ENABLED=false`, `LANGSMITH_TRACING=false`, סוד אישור פיקטיבי. שלבים: התקנה ← `pytest examples/tests` ← lint ← `mypy` ← `pytest` (כולל integration מול Postgres service) ← `smoke_e2e` ← `evals.run` (שער רגרסיה offline).

```python run
# בדיקת מבנה ל-CI של ה-kit: אין סודות אמיתיים, והמודל לא מקוון
import yaml

ci = yaml.safe_load(open(".github/workflows/ci.yml", encoding="utf-8"))
env = ci["jobs"]["test"]["env"]
print("MODEL_NAME :", env["MODEL_NAME"])
assert env["MODEL_NAME"] == "offline:demo"
assert "OPENAI_API_KEY" not in env
print("steps      :", len(ci["jobs"]["test"]["steps"]))
```

## מה שונה מהקורס

- הקורס: DB לתרגול (`classroom`/`student`); ה-kit: `jobpilot`, סיסמה חובה, `127.0.0.1`, מגבלת זיכרון, `init.sql` של JobPilot.
- הקורס מונה בעצמו מלכודות (מסמך המודול, "מלכודות נפוצות"): `init.sql` רץ רק על volume חדש; `EXPOSE` לא פותח פורט; התג `latest` שברירי (תייגו גרסה); ניסיון חוזר על כל שגיאה עלול להחמיר תקלה; לוגים של פרומפטים הם סיכון פרטיות (צריך redaction); ו**"מודל חלופי הוא לא עוד אותו מודל"**: בודקים יכולת, פורמט פלט ואיכות, לא רק זמינות. הנקודה האחרונה היא הסיבה שבדיקות ה-fallback ב-JobPilot כוללות פלט מובנה (`with_structured_output`) על כל מודל.

## מלכודות

1. `init.sql` לא רץ שוב על volume קיים.
2. פורט שקשור ל-`0.0.0.0` חושף את ה-DB לרשת.
3. סיסמה קבועה בקובץ שנכנס ל-git.
4. טסטי integration שרצים בלי Docker ונכשלים בשקט: סמנו אותם `integration` ודווחו "לא רץ" כשאין Docker.
5. CI שמשתמש במפתח אמיתי או קורא למודל: איטי, יקר, לא דטרמיניסטי.

## בדיקה עצמית

- למה מריצים רק את ה-DB בקונטיינר?
- מה ההבדל בין `make db-down` ל-`make db-reset`?
