# VILLAINTRADE — Stage 7 · 3D AI Council + API authorization repair

## מה תוקן?

- התצוגה **THE AI COUNCIL** קיימת בכרטיסייה AI Agents. קוד WebGL2 + CSS שלה מוטמע גם בתוך `index.html` עצמו כדי שלא ייעלם אם העתקת רק את HTML. קובצי המקור המקוריים עדיין נמצאים בתוך `assets/`.
- סצנת התלת־ממד מראה **שישה רובוטים וליבת AI** בהדמיית WebGL2 פרוצדורלית. **לא** מדובר עדיין בדמויות AAA מוכנות (אין בקבצים מודלי GLB/FBX מקצועיים). כשהדפדפן אינו תומך ב-WebGL2, מוצג גיבוי חזותי **2D המסומן בבירור**. מצב "OFFLINE" פירושו שלא הגיע סטטוס מהשרת; אין מצבי AI או עסקאות מזויפים.
- **Start All** מפעיל את ששת הסוכנים *לניטור קיים* בשרת, לא למסחר אוטומטי. לפני ההפעלה הוא בודק עכשיו `GET /auth/check` שמחייב את **אותה** הרשאה שהשרת דורש מלכתחילה. 401 = מפתח מקומי שגוי; 503 = חסרה הגדרת הרשאה בשרת; 404 = גרסת backend ישנה. לא בוצע מעקף אבטחה.
- `API_ACCESS_KEY` מוגדר במחשב המקומי ב-`.env` ומתאים לשדה Settings → Backend Connection. **אינו** מפתח Groq / Jupiter / 0x / ארנק. הממשק כבר לא שומר אותו ב-localStorage, רק בסשן הדפדפן. לאחר סגירת הטאב תצטרך להזין שוב.
- Phantom הקיים נשאר מחובר באמצעות קוד ה-UI שעבד אצלך. הקריאה לכתובת backend ליתרת SOL משתמשת בהגדרת `villaintrade_api_url` של אותו Dashboard.
- Stage 6 Watchtower (ניטור ציבורי, opt-in, ללא מסחר) נשמר גם ב-Stage 7.

## התקנה לבדיקה: אל תחליף את הפרויקט הקיים

1. חלץ את ה-ZIP **לתיקייה חדשה נפרדת**, לדוגמה `C:\VILLAINTRADE_SAFE_STAGE7`. אל תדרוס את `.env`, מסד הנתונים, הקבצים הישנים או קובצי ארנק. עצור backend ישן לפני הפעלת החדש; הפסקת השרת עם `Ctrl+C`.
2. פתח **PowerShell חדש** בתוך התיקייה החדשה והריץ:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-base.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

3. יצר ערך חדש **מקומית** ל-`API_ACCESS_KEY` (אל תשלח את התוצאה בצ'אט):

```powershell
py -3.12 -c "import secrets; print(secrets.token_urlsafe(32))"
```

ערוך את `.env` בתיקייה *החדשה* בעזרת עורך טקסט מקומי; החלף `REPLACE_WITH_RANDOM_LOCAL_SECRET` בערך החדש. הישאר עם `TRADING_ENABLED=false`, ללא מפתחות ארנק. אם יש צורך במפתחות ספקי AI, שמור אותם מקומית בלבד. לעולם אל תעלה `.env`.

4. בחלון PowerShell אחד הרץ Backend (ללא Activate.ps1, כדי שלא תיתקע בהגבלת החתימות של Windows):

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

5. בחלון PowerShell נוסף **מאותה תיקייה חדשה** הרץ שרת HTML:

```powershell
py -3.12 -m http.server 5500 --bind 127.0.0.1
```

פתח **http://127.0.0.1:5500/index.html** ב-Chrome/Edge עם Phantom, ולחץ **AI Agents**. אם WebGL2 פעיל תופיע סצנה תלת־ממדית; אם אינו פעיל יופיע הסבר וגיבוי חזותי. בעת בעיית GPU, בדוק האצת חומרה בדפדפן והפעל אותו מחדש.

6. תחת **Settings → Backend Connection** השאר את הכתובת `http://127.0.0.1:8000`, הזן את **אותו** `API_ACCESS_KEY` מקומי ושמור / בדוק. כעת עבור אל **AI Agents → Start All**. ניתן לבדוק הרשאה גם ישירות עם ה-UI; `/health` לבדו לא מעיד על הרשאת API.

**אם ה-Backend לא עולה:** בדוק שהוא נטען מתוך התיקייה החדשה; וודא ש-Python 3.12 מותקן וש-`requirements-base.txt` הותקן. אם פורט 8000 תפוס, סגור את השרת הישן — אל תריץ שתי גרסאות על אותו הפורט. המסמכים המקוריים כוללים הסבר להפעלה ב-Windows.

## בדיקות ומה שלא אומת

- **64 בדיקות סטטיות / mock עברו** בסביבת Linux Python 3.13.5; נבדק תחביר Python ו-JavaScript (כולל הטמעה בתוך HTML). אין כאן מסחר אמיתי ולא בוצעו עסקאות.
- בדיקת Playwright של ממשק המשתמש אימתה שהכפתור Start All מציג הסבר ברור כשהמפתח חסר ושמעבר ל-Settings עובד. סביבת Chromium של הבדיקה לא סיפקה WebGL2, ולכן נבדק **רק** הגיבוי החזותי של 2D. **לא ניתן לטעון שהתצוגה 3D אומתה על Windows שלך.**
- ה-Backend המלא לא הופעל בקונטיינר הבדיקות משום ש-Web3 וגישה למפתחות ספקים לא היו זמינים; עד שלא תבדוק ב-Windows, אין להכריז על מוכנות מסחר.
- רכיבי Solana signing / Jupiter / ביצוע עסקאות, backtest ו-PnL דורשים ביקורת ואימות נפרדים; הם לא הופעלו או אושרו. **אין הפעלה אוטומטית של מסחר בכסף אמיתי**.

## גיבוי

גיבוי ללא שינוי של תיקיית Stage 6 נוצר לפני Stage 7, עם SHA-256 לכל קובץ. זה **לא** גיבוי של תיקיית Windows המקומית שלך או של מסד הנתונים שאצלך.
