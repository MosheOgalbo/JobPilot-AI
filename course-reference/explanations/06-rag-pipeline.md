# 06 · צינור RAG: בנק ראיות (Evidence Bank) על ChromaDB

> קבצי קורס: [`m06/rag_load_utils.py`](../m06/rag_load_utils.py), [`cmdguide/e04_rag_building_blocks.py`](../cmdguide/e04_rag_building_blocks.py), [`app/retrieval.py`](../project/support_app_solution/app/retrieval.py), [`app/evidence.py`](../project/support_app_solution/app/evidence.py), [`tests/test_retrieval.py`](../project/support_app_solution/tests/test_retrieval.py)
> דוגמה: [`examples/ex05_rag_chroma.py`](../../examples/ex05_rag_chroma.py)
> מסמכים רשמיים: <https://docs.langchain.com/oss/python/integrations/vectorstores/chroma> · <https://docs.trychroma.com/docs/overview/introduction>

## הרעיון

**RAG (Retrieval-Augmented Generation)**: במקום לסמוך על זיכרון המודל, **שולפים** קטעי מידע רלוונטיים ממאגר שלנו ו**מגישים** אותם למודל כראיה. ב-JobPilot המאגר הוא **בנק ראיות** על פרופיל אנונימי (קו"ח, README-ים של פרויקטים, הישגים), והכלל הוא **"אין ראיה ⇒ אין טענה"**: דרישת משרה ללא ראיה מתאימה מסומנת `missing`, וה-Writer לא רשאי לטעון שיש לך אותה.

```mermaid
flowchart LR
    A["חילוץ (PDF/MD)"] --> B["ניקוי ונרמול"]
    B --> C["חיתוך ל-chunks"]
    C --> D["Embedding"]
    D --> E[("Chroma (cosine)")]
    Q["דרישת משרה"] --> F["Embedding של השאילתה"]
    F --> E
    E --> G{"ציון ≥ סף?"}
    G -->|כן| H["evidence_id + טקסט"]
    G -->|לא| M["missing: אין טענה"]
```

## שלבי הצינור (כמו בקורס, מודול 4)

1. **חילוץ וניקוי:** מוציאים טקסט, מסירים כותרות/תחתיות חוזרות שמזהמות כל chunk (`rag_load_utils.py`: `strip_patterns`).
2. **חיתוך (chunking):** `RecursiveCharacterTextSplitter(chunk_size, chunk_overlap)`. chunk צריך "לעמוד לבד" (תרגיל `Can_your_Chunks_Stand_Alone`). בפרופיל קצר: chunk לפי פסקה/סעיף.
3. **Embedding:** וקטור לכל chunk. **בדמו שלנו ובבדיקות: embeddings מזויף דטרמיניסטי (לא AI)**, כי בדיקות לא צריכות רשת.
4. **אחסון ב-Chroma:** חשוב **מרחק cosine**. Chroma קובע את פונקציית המרחק **ביצירת האוסף** בלבד (ברירת המחדל L2 בריבוע), ולכן `collection_metadata={"hnsw:space": "cosine"}` מההתחלה, וסירוב לפתוח אוסף עם מרחק אחר (`open_vector_store` בקורס).
5. **שליפה:** `similarity_search_with_relevance_scores` מחזיר ציון בין 0 ל-1; **סף** (`SIMILARITY_THRESHOLD`) מפריד "נמצאה ראיה" מ-"missing".
6. **אינדוקס אידמפוטנטי:** `evidence_id` יציב (hash של מקור + תוכן). הרצה שנייה לא מוסיפה כלום ולא משלמת שוב על embeddings.

## דוגמה 1: אינדוקס פעמיים, ושלוש דרישות

```python run
# בנק ראיות קטן: ingest אידמפוטנטי + סף => met / missing
import tempfile
from examples import ex05_rag_chroma as rag

with tempfile.TemporaryDirectory() as tmp:
    store = rag.open_store(tmp)
    # הפעם הראשונה מוסיפה 3; השנייה 0 (אותם evidence_id)
    print("added:", rag.ingest(store, rag.PROFILE), rag.ingest(store, rag.PROFILE))
    for req in ["FastAPI and Docker backend", "ניסיון ב-RAG בעברית", "Kubernetes operator in Go"]:
        found = rag.find_evidence(store, req)
        # רשימה ריקה => missing => ה-Writer לא רשאי לטעון
        print(req, "->", "met" if found else "missing", found)
```

## דוגמה 2: `evidence_id` יציב

```python run
from examples.ex05_rag_chroma import evidence_id

a = evidence_id("cv.md#exp1", "Built a FastAPI backend")
b = evidence_id("cv.md#exp1", "Built a FastAPI backend")
c = evidence_id("cv.md#exp1", "Built a Django backend")
# אותו מקור ותוכן => אותו מזהה; שינוי תוכן => מזהה חדש
print(a == b, a == c, len(a))
```

## דוגמה 3: חיתוך (chunking) עם פיצול רקורסיבי

```python run
# חיתוך טקסט ארוך ל-chunks עם חפיפה (offline, בלי מודל)
from langchain_text_splitters import RecursiveCharacterTextSplitter

text = ("הובלתי מעבר של מערכת מונוליטית לשירותים. " * 12) + "\n\n" + ("Built CI/CD with GitHub Actions and Docker. " * 12)
# chunk_size קטן כדי לראות כמה חלקים; בפרויקט האמיתי 500-1000 לפרופיל, עם overlap קטן
splitter = RecursiveCharacterTextSplitter(chunk_size=200, chunk_overlap=30)
chunks = splitter.split_text(text)
print(len(chunks), "chunks; first:", chunks[0][:40])
```

## ראיה לפני טענה: איך זה מתחבר למודל ולבדיקות

- ה-Writer מקבל **רק** chunks שנשלפו בריצה הנוכחית, כל אחד עם `evidence_id`.
- כל משפט טענה בטיוטה מצטט `evidence_id`; **validator** דטרמיניסטי דוחה מזהה שלא נשלף (בקורס: כלל 1 ב-`validation.py`, "מותר לצטט רק סעיפים שהחיפוש החזיר בתור הזה"; ראו [07](07-structured-output-and-guardrails.md)).
- בקורס `evidence.py` **קורא את הראיות מההיסטוריה**: המודל *אומר* באילו סעיפים השתמש, אבל האפליקציה *יודעת* מה החיפוש החזיר, כי כל תוצאת כלי נמצאת בשיחה. אותו רעיון ב-JobPilot עם `evidence_id`.
- בדיקות: אינדוקס אידמפוטנטי, סף (`missing`), מזהה יציב, ושאילתה עברית מוצאת ראיה עברית ([`test_examples.py`](../../examples/tests/test_examples.py)).

## מה שונה מהקורס

- הקורס משתמש ב-embeddings אמיתי של OpenAI ובקבצי PDF; בדוגמה שלנו `HashingEmbeddings` (שקית מילים, **לא סמנטי**) כדי לרוץ offline. באפליקציה האמיתית: `text-embedding-3-small` דרך `EMBEDDING_MODEL_NAME`, ומודל מזויף רק בבדיקות.
- פרופיל קצר בעברית ובאנגלית: הנורמליזציה העברית (הסרת תחילית) בדוגמה היא רמז בלבד; ב-JobPilot יש פרק NLP נפרד ([12](12-i18n-and-hebrew-nlp.md)).

## מלכודות

1. **מרחק L2 כברירת מחדל**: ציוני הדמיון והסף לא יעבדו כמצופה. קבעו cosine בעת יצירה.
2. **סף שרירותי.** כווננו אותו מול מקרי בדיקה; סף גבוה מדי = `missing` מוגזם, נמוך מדי = טענות לא מבוססות.
3. **אינדוקס כפול** שמכפיל chunks (בלי `evidence_id` יציב).
4. **PII בבנק הראיות**: פרופיל דוגמה אנונימי בלבד; יש נתיב מחיקה (`DELETE /api/profile/data`).
5. **embeddings מזויף בייצור**: מסומן "NOT AI" ונבדק שאינו בשימוש כש-`MODEL_NAME` אמיתי.

## בדיקה עצמית

- איך מוכיחים ש-ingest אידמפוטנטי? (ספירה: 3 ואז 0.)
- מה גורם ל-`Kubernetes operator in Go` להיות `missing` ולא "נמצא בכל זאת"?
