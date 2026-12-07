# Runbook

## מודל לא עונה

1. הריצו `make check-env`. חפשו שם חסר, לא ערך.
2. בדקו `/health` ואז `/ready`. `model_config: false` אומר שאין מפתח לספק שב־`MODEL_NAME`.
3. כדי להמשיך בלי ספק: `MODEL_NAME=offline:demo` וגם `LIGHT_MODEL_NAME=` וגם `EMBEDDING_MODEL=offline:demo`.
4. כשל זמני אמור לעבור ל־`FALLBACK_MODEL_NAMES`. שגיאת מפתח לא עוברת הלאה.
5. `python -m scripts.show_run --last` מראה את הכוונה, הצמתים, ו־`fallback_events`.

## מסד הנתונים כבוי

1. `make db-up` ואז `docker compose ps`.
2. `/ready` יחזיר 503 עם `database: false` עד ש־`SELECT 1` מצליח.
3. הצ'קפוינט של השיחה הוא קובץ SQLite תחת `data/runtime/`. הוא לא תלוי ב־Postgres.
4. כתיבה למעקב דורשת את Postgres. עד אז אפשר לאשר טיוטה מקומית רק אחרי שהמסד עלה.

## אישור תקוע

1. הכרטיס שייך ל־`thread_id` אחד. דחייה סוגרת אותו בלי כתיבה.
2. אישור פג אחרי `APPROVAL_TTL_SECONDS`. צריך כרטיס חדש, לא לשלוח שוב את אותו מזהה.
3. אותו `approval_id` לא רץ פעמיים. שורה ב־audit עם `refused` מסבירה סירוב, בלי גוף סודי.
4. שיחה חדשה מתחילה בלי הכרטיס הישן.
