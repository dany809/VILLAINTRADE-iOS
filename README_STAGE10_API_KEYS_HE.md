# VILLAINTRADE — Stage 10: מסך הזנת API Keys באתר

הגרסה מוסיפה ל־**Settings** טופס מאובטח להזנת API Keys דרך האתר, עם שמירה מקומית בקובץ `.env` של שרת FastAPI. אין צורך לערוך `.env` ידנית בהתקנה חדשה. המערכת **אינה מפעילה מסחר חי אוטומטי** ואין בה טופס ל־seed phrase או למפתח פרטי של ארנק.

## התקנה ללא מחיקת הגרסה הקודמת

1. חלץ את ה־ZIP **לתיקייה חדשה** `VILLAINTRADE_SAFE_STAGE10`; אל תדרוס את Stage 9.
2. אם יש בתיקיית Stage 9 קובץ `.env` קיים עם הגדרות ששמרת, ניתן להעתיק אותו *באופן מקומי במחשב* לתיקיית Stage 10 לפני ההפעלה. **אל תעלה אותו לכאן ואל תכניס אותו ל־ZIP.** אם לא קיים `.env`, אפשר להגדיר את מפתח הגישה דרך האתר באמצעות קוד חד־פעמי.
3. פתח PowerShell בתיקייה החדשה והריץ:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-base.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

4. בחלון PowerShell נוסף, מאותה תיקייה, **הפעל את שרת האתר המאובטח שמגיש רק `public/`**:

```powershell
py -3.12 serve_frontend.py
```

5. היכנס לכתובת `http://127.0.0.1:5500/index.html` ואז `Settings → API Keys & Provider Settings`.

**חשוב במיוחד:** אל תריץ `py -m http.server 5500` מתוך תיקיית הפרויקט! שרת קבצים כללי שמוגש משורש הפרויקט עלול להגיש גם את `.env`, כולל מפתחות ספקים. השתמש ב־`serve_frontend.py` (או ב־`python -m http.server --directory public`), שמגיש רק קבצי frontend מתוך `public/`.

## הגדרת מפתח API_ACCESS_KEY דרך האתר

- אם לשרת אין מפתח: ב־PowerShell של ה־Backend יוצג `VILLAINTRADE LOCAL SETUP CODE` חד־פעמי, תקף ל־15 דקות. העתק אותו לשדה `One-time local setup code` ולחץ `Initialize Secure Local Access`.
- הדפדפן ייצור מפתח גישה ארוך ואקראי, ישמור אותו בשרת המקומי ויחזיק אותו **רק בלשונית הנוכחית** ב־`sessionStorage`. בפעם הבאה שתסגור את הטאב, ניתן לקרוא אותו מקובץ `.env` המקומי ולהזינו שוב בשדה `Local Backend API Access Key`.
- אם לשרת כבר מוגדר `API_ACCESS_KEY`, אין צורך ב־setup code. בשדה `Backend Connection` הזן את המפתח הקיים, לחץ `Save Settings`, ואז אפשר לעדכן את שדות הספקים.
- מפתח גישה ל־Backend שונה לחלוטין ממפתח Groq, 0x או Jupiter.

## שדות הספקים

| שדה | נחוץ ל־Solana? | מה קורה לאחר שמירה |
|---|---|---|
| Groq API Key | רק אם רוצים להשתמש ב־AI Chat | נשמר בשרת ונכנס לשימוש בצ'אט. זה לא מבטיח שמפתח הספק או המודל תקינים. |
| 0x API Key | לא; Base בלבד | נשמר במערכת Base בלבד. |
| Jupiter API Key | לא בשלב זה | נשמר לעתיד **בלבד**. קוד Jupiter לביצוע עסקאות אינו מחובר כאן. |
| Solana RPC HTTPS URL | אופציונלי (יש RPC ציבורי) | משמש לקריאת מידע ציבורי ומצב חיבור, ללא חתימה. ניתן לשלב URL פרטי של ספק RPC אם השרת המקומי נגיש רק לך. |

השדות ריקים תמיד בעת טעינה מחדש של האתר; זו התנהגות מכוונת. כיתוב `Saved` אומר שהמפתח מוגדר בשרת — לא שספק חיצוני אומת בהצלחה. שמירת מפתח לא מוסיפה ארנק Base, לא משנה מצב מסחר, ולא מפעילה עסקאות Solana או Jupiter.

## שמירה ואבטחה

- הטופס עובד **רק על `127.0.0.1:8000` או `localhost:8000`**, עם בדיקת origin וכתובת מחשב מקומית.
- מפתחות הספקים נשמרים ב־`.env` של ה־Backend. בכל עדכון קובץ קיים נוצר גיבוי מתוארך `.env.backup_*` **מקומית בלבד**. קבצים אלה מכילים סודות ויש להגן עליהם.
- ה־API מחזיר רק סטטוס `configured`, לא ערכי מפתחות. המפתחות אינם נשמרים ב־localStorage של הדפדפן.
- אין להזין בשום מקום בממשק מפתח פרטי, seed phrase, או סיסמת Phantom. אין לשתף `.env` / `.env.backup_*` עם אחרים.
- אם אין setup code או פג תוקפו, הפעל מחדש את ה־Backend ונסה שוב. אחרי 5 ניסיונות שגויים יש להפעיל מחדש כדי לקבל קוד חדש.

## בדיקת המערכת

```powershell
Invoke-RestMethod http://127.0.0.1:8000/local-settings/status
Invoke-RestMethod http://127.0.0.1:8000/health
```

יש לוודא ש־`authentication_configured` הוא `True` לאחר האתחול. כדי להפעיל Start Agents יש לבצע גם בדיקת גישה בשדה Backend Connection; Agent Watchtower ממשיך בניטור בלבד ולא מבצע מסחר אמיתי.

## מה נבדק ומה לא

בוצעו בדיקות מקומיות של הרשאות, תוקף קוד setup, שימור `.env`, הגבלת RPC, היעדר מפתחות בתשובות ה־API, תחביר JS ו־Python, וכן בדיקות הפרויקט הקודמות. חיבור Windows אמיתי ל־Groq, 0x, Jupiter, RPC וביצוע עסקאות **לא נבדקו** במחשב שלך. לא ניתן להסיק משמירת מפתח שעסקאות זמינות או שמנגנוני הסחר מוכנים.
