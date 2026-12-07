# ארבע הדגמות Docker לכיתה

הפעילו את Docker Desktop והריצו את הפקודות ב־PowerShell. בכל תיקייה אפשר לפתוח את ה־`Dockerfile` כדי לראות בדיוק איך נבנה האימג׳.

## 1. הרצת קובץ Python

בדוגמה הראשונה `docker build` יוצר אימג׳, ו־`docker run` יוצר ממנו קונטיינר. הקונטיינר מדפיס שורה ומסיים.

```powershell
Set-Location -LiteralPath 'C:\Users\kuyu1\docker exmple\01-python-hello'
docker build -t classroom-python-hello .
docker run --rm classroom-python-hello
```

הפלט הצפוי הוא `Hello from Python in Docker!`.

## 2. העברת ארגומנט ל־Python

`ENTRYPOINT` מפעיל את הסקריפט. `CMD` מספק את שם ברירת המחדל, ואפשר להעביר שם אחר אחרי שם האימג׳.

```powershell
Set-Location -LiteralPath 'C:\Users\kuyu1\docker exmple\02-python-args'
docker build -t classroom-python-args .
docker run --rm classroom-python-args
docker run --rm classroom-python-args Maya
```

בשתי ההרצות מתקבלים `Hello, Student!` ו־`Hello, Maya!`, בהתאמה.

## 3. שרת HTTP ומיפוי פורטים

`-d` מפעיל את הקונטיינר ברקע. `-p` ממפה את פורט `8082` במחשב לפורט `8000` בתוך הקונטיינר.

```powershell
Set-Location -LiteralPath 'C:\Users\kuyu1\docker exmple\03-python-web'
docker build -t classroom-python-web .
docker run --rm -d --name classroom-python-web -p 127.0.0.1:8082:8000 classroom-python-web
Invoke-RestMethod http://127.0.0.1:8082/
docker logs classroom-python-web
```

פתחו את [דף ההדגמה](http://127.0.0.1:8082/) בדפדפן. בסיום עצרו את הקונטיינר.

```powershell
docker stop classroom-python-web
```

## 4. חיבור ל־PostgreSQL עם DBeaver

### הפעלת המסד

```powershell
Set-Location -LiteralPath 'C:\Users\kuyu1\docker exmple\04-postgres'
docker compose up --build -d --wait
```

בהפעלה עם volume חדש, PostgreSQL מריץ את `init.sql` ויוצר את הטבלה `students` עם שתי רשומות לדוגמה.

### חיבור ב־DBeaver

1. פתחו את אשף **New Database Connection**, בחרו **PostgreSQL** ולחצו **Next**.
2. בלשונית **Main**, בחרו חיבור לפי **Host** והזינו את הפרטים מהטבלה.

   | שדה | ערך |
   | --- | --- |
   | Host | `127.0.0.1` |
   | Port | `15432` |
   | Database | `classroom` |
   | Username | `student` |
   | Password | `classroom` |

3. לחצו **Test Connection**. אם DBeaver מציע להוריד את הדרייבר, לחצו **Download**. אחרי שהבדיקה מצליחה, לחצו **Finish**. [תיעוד החיבור של DBeaver](https://dbeaver.com/docs/dbeaver/Create-Connection/)

ב־DBeaver השתמשו בפורט `15432` של המחשב. Docker מעביר ממנו את החיבור לפורט `5432` בתוך הקונטיינר.

### בדיקת הטבלה

פתחו **SQL Editor** על החיבור החדש והריצו:

```sql
SELECT id, name
FROM public.students
ORDER BY id;
```

התוצאה הצפויה היא שתי שורות, `1 | Maya` ו־`2 | Noah`.

### עצירת המסד

```powershell
docker compose down
```

הנתונים נשמרים ב־volume `db-data` להפעלה הבאה.
