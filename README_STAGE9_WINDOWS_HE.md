# VILLAINTRADE Stage 9 — תיקון אימות ו־Watchtower (Windows)

## מה תוקן

- הודעת 503 של `API_ACCESS_KEY`: נוצר כלי Python שמגדיר מפתח אקראי **מקומית**, ללא PowerShell לא חתום וללא חשיפת המפתח.
- `GET /auth/status` מחזיר סטטוס הגדרה בלבד (לעולם לא סוד); `GET /auth/check` נשאר מוגן ומאמת מפתח.
- Watchtower: שגיאות 401/503/404 מופרדות והכפתור **AUTH SETTINGS** מוביל להגדרות. אחרי שמירת הגדרות נעשית בדיקה נוספת בלי לרענן את העמוד.
- Base wallet ו־0x מוצגים כרכיבים אופציונליים ב־Solana. **לא הוגדר להם ארנק או מפתח שלא קיימים**.
- Groq עדיין דורש `GROQ_API_KEY` אמיתי מחשבון המשתמש; לא ניתן לייצר מפתח Groq מקומי.
- תצוגת AI Council, Phantom והמסכים המקוריים נשמרו. לא התווסף מנגנון ביצוע עסקאות.

## התקנה — אל תדרוס פרויקט קיים

1. עצור את תהליכי Uvicorn הישנים (Ctrl+C). חלץ לתיקייה חדשה, לדוגמה `VILLAINTRADE_SAFE_STAGE9`. גבה בנפרד את מסדי הנתונים, `.env` וקוד המקור המקומיים שלך. הקובץ המצורף כולל גיבוי של Stage 8 בלבד.
2. פתח PowerShell **בתיקיית Stage 9**, הרץ:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-base.txt
.\.venv\Scripts\python.exe setup_local_auth.py
```

3. פתח את `.env` בתיקייה שלך עם עורך טקסט מקומי. העתק **רק אצלך במחשב** את הערך של `API_ACCESS_KEY` (לא לפרסם בצ'אט) אל האתר Settings → Backend Connection. `GROQ_API_KEY` יש למלא רק אם כבר יש לך מפתח ספק תקף. לעולם אל תשתף seed phrase או מפתח של Phantom. השאר `TRADING_ENABLED=false`.
4. הפעל את השרת (מחייב שהפורט 8000 אינו תפוס):

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

5. פתח PowerShell נוסף באותה תיקייה:

```powershell
py -3.12 -m http.server 5500 --bind 127.0.0.1
```

6. פתח `http://127.0.0.1:5500/index.html`, עבור אל Settings וכתוב URL `http://127.0.0.1:8000` + את ה־API Access Key המקומי, לחץ Save Settings ואז Test Connection.

7. ודא `http://127.0.0.1:8000/auth/status` מחזיר `configured: true` (אינו חושף סוד). ב־AI Agents לחץ **START AGENT MONITOR** (סריקת שוק עם תיעוד, **לא ביצוע מסחר**).

## מגבלות

ל־Base wallet נדרש ארנק EVM נפרד, ול־0x נדרש מפתח 0x אמיתי — אלה **לא** נדרשים לתצפיות Solana. אין להכניס מפתח פרטי כדי לטפל בכיתוב סטטוס. Groq Chat מחייב מפתח ספק זמין; נוכחות המפתח אינה מוכיחה שהספק מחובר.

**אין מסחר Solana אוטומטי בכסף אמיתי בגרסה זו.** סריקת Watchtower מתבצעת ברקע בזמן שהשרת פתוח ומחזירה דוחות אמיתיים או שגיאות ספק. אין חתימה, אין פקודות Jupiter ואין ביצוע הוראות. הקוד הישן של Base נמצא בקובץ, ופעילותו עדיין כפופה למנגנוני בטיחות נפרדים; אין לפרש את הבדיקות כמוכנות למסחר.
