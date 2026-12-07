# ארכיטקטורה

```mermaid
flowchart TD
    ui[app/api static page] --> routes[routes_chat and routes_meta]
    routes --> service[app/service.py]
    service --> graph[app/graph supervisor]
    graph --> flows[apply skills links people]
    flows --> llm[app/llm factory and provider]
    flows --> rag[app/rag evidence bank]
    flows --> nlp[app/nlp]
    flows --> guard[app/guardrails]
    service --> mcp[app/mcp client]
    mcp --> tools[app/tools]
    tools --> db[app/db Postgres]
    graph --> sqlite[SQLite checkpointer]
    service --> runs[app/observability JSONL]
```

| מודול | תפקיד |
|---|---|
| `api` | FastAPI, SSE, הגבלת קצב, דף סטטי |
| `service` | שיחה, חידוש, מוכנות, רשומת ריצה |
| `graph` | מפקח וארבעה מסלולים, בלי כתיבה לפני אישור |
| `llm` | מפעל מודלים, ניסיונות חוזרים, מודל דמה |
| `mcp` | סיווג כלים וטוקן אישור |
| `rag` | בנק ראיות ומשרות |
| `nlp` | שרשרת עברית |
| `guardrails` | טקסט לא מהימן, PII, ציטוטים |
| `db` | מעקב, אישורים, audit |
| `observability` | עלות, LangSmith אופציונלי, JSONL |
| `i18n` | עברית ואנגלית |
| `prompts` | קבצי v1 |
| `tools` | משרות, חיפוש, טיוטות, תקלות מתוכננות |
