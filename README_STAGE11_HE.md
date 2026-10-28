# VILLAINTRADE — Stage 11 (Automated Research Workbench)

## מה מקבלים

- **Auto Research ON/OFF** מפעיל/עוצר את Watchtower הקיים; כל סריקה פועלת על כתובות Mint ציבוריות בלבד.
- **6 סוכנים**, לכל אחד שדה סכום ייחוס היפותטי בדולרים ($0.01–$1,000). ההגדרה נשמרת ב־SQLite, אך לעולם אינה מגיעה למנגנון ביצוע עסקאות.
- **Early-Pair Risk Radar** מציג רק תצפיות אמיתיות שנשמרו ביומן: גיל בריכה כפי שדווח על ידי ספק חיצוני (לא מאומת), נזילות נצפית, שינוי מחיר שעתי וחוסרי אימות אבטחה.
- שימור ה־3D AI Council, Phantom הצפייה בלבד, Settings למפתחות API וה־Backend הקודם ללא שינוי במסלולי העסקאות המקוריים.

## מצב אבטחה

Stage 11 **אינו מפעיל או מאפשר להפעיל מסחר אוטונומי בכסף אמיתי**, אינו מעביר הרשאות חתימה ל־Phantom, אינו מציע קוד Sniping ואינו מסיר מגבלות סיכון. המתג מפעיל אך ורק **מחקר אוטומטי**. הקריאה לסכומי סוכנים היא ייחוס אנליטי, ולא הרשאת הוצאה. מצב ברירת המחדל של המסחר בקובץ הדוגמה: `TRADING_ENABLED=false`.

ה־Watchtower מוסיף כתובות Mint (עד שש, כפי שהיה קודם) ומבצע בדיקות כל 75 שניות, אם נבחרה הפעלה והשרת פועל. מחקר אינו חוזה רווח. הזמן של תצפית HTTP אינו זמן אירוע מאומת בבלוקצ'יין, ולא נעשתה בדיקת אבטחה מלאה ל־Meme Coins. שום עסקה אמיתית לא נשלחה בבדיקות Stage 11.

## הוראות Windows (PowerShell)

1. חלץ את קובץ ה־ZIP לתיקייה **נפרדת** `VILLAINTRADE_SAFE_STAGE11`. אל תדרוס את התיקייה של Stage 10.
2. עצור את שני שרתי Stage 10 בלחיצה על `Ctrl+C` בכל חלון.
3. אם יש לך `.env` מקומי תקין מ־Stage 10, ניתן להעתיק אותו **במחשב שלך בלבד** לתיקייה החדשה. ודא ש־`TRADING_ENABLED=false`. **לעולם אל תעלה או תשתף את `.env`**. העתקה זו לא בוצעה באריזה.
4. פתח PowerShell בתוך תיקיית Stage 11 והריץ:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-base.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

5. ב־PowerShell שני, **באותה תיקייה**, הרץ:

```powershell
py -3.12 serve_frontend.py
```

6. פתח `http://127.0.0.1:5500/index.html` ובדוק `Settings → Backend Connection`. בעמוד `AI Agents` תראה **Six-Agent Automation & Early-Pair Radar**.
7. הוסף Mint ציבורי ב־Watchtower (מתחת ל־Workbench), לחץ `Start Automatic Research`. לחץ `Stop Research` כדי להפסיק. שמור סכום ייחוס בכל כרטיס בנפרד.

אם טרם הגדרת `API_ACCESS_KEY`, השתמש ב־Settings בהליך ההגדרה המקומי של Stage 10. אל תוסיף מפתחות פרטיים, סיד או סודות ארנק לאתר.

## נקודות בדיקה

- API readiness: `http://127.0.0.1:8000/docs`
- Workbench endpoints: `GET /solana/workbench/state`, `POST /solana/workbench/automation`, `POST /solana/workbench/agents/{name}/reference` (דורשים `X-API-Key`).
- אם ה־Backend אינו עולה עקב `No module named web3`, ההתקנה של `requirements-base.txt` לא הסתיימה בסביבה הנכונה.
- כשמופיע `BACKEND UNAVAILABLE`, בדוק את `API_ACCESS_KEY`, פורט 8000, הפעלת Stage 11 ולא Stage 10.

## בדיקות ומגבלות

ראה `STAGE11_REPORT.md`. בדיקות יחידה ואינטגרציה מקומיות בוצעו על נתונים סינתטיים; לא אומתו ארנק אמיתי, מבצעי Jupiter, RPC חי, רינדור WebGL בפועל, או Windows מלא. בדיקה מול תלות `web3` לא הייתה אפשרית בסביבת הבדיקות שבה ה־`web3` לא מותקן; לכן הסטטוס מוגדר **לא אומת במלואו**.

## Stage 11.1 — UI improvements, PnL, Phantom review gate

- **3D Orbit:** שישה כוכבי לכת קטנים, בלי דמויות או רובוטים. התצוגה דורשת WebGL2; נפילה לתצוגה סטטית מסומנת בבירור.
- **Dashboard:** כרטיס המחיר של BTC וקריאת המחיר החיצונית הוסרו בלבד; נוספה תצוגת PnL בדגש על נתונים מאומתים.
- **PnL:** השרת מחזיר סטטיסטיקת עסקאות מתועדת ב־Base בלבד. נתוני SOL ו־Phantom אינם מאוחדים לחשבונאות. כשחסר בסיס עלות/מחיר ביצוע/עמלות, PnL מוצג כלא זמין, לא כ־$0 או רווח מחושב.
- **Phantom → Account → AI wallet requests · REVIEW ONLY:** מתג OFF/ON לתצוגת הצעות מחקר ולמעבר לכרטיסי הסוכנים. המתג זמין רק לאחר Connect Phantom, ומאופס ב־Disconnect, שינוי כתובת וטעינת עמוד מחדש. הוא אינו מעניק הרשאה להשתמש בארנק אוטומטית, אינו מאפשר חתימה או שליחת טרנזקציות ואינו מפעיל קוד מסחר.
- מתג המחקר האוטומטי ב־AI Agents נשאר נפרד מ־Phantom ומהרשאות הארנק. הוא מפעיל סריקה בלבד.

### בדיקות Stage 11.1

בבדיקות מקומיות ב־Linux/Python 3.13 הופעלו `python -m pytest -q`: **106 passed**. כל שלושת מקטעי JavaScript הפנימיים ב־index.html עברו `node --check`, וגם `assets/solana_workbench.js` עבר. `compileall` לקבצי Python עבר. ניסיון לייבא את FastAPI עם התלויות האמיתיות נכשל בגלל `ModuleNotFoundError: No module named 'web3'` בסביבת הבנייה; לא בוצעה בדיקה מלאה ב־Windows, לא נבדקה תצוגת WebGL2 עם GPU, לא אומתו ספקים אמיתיים ולא נשלחו עסקאות. אין הבטחת 100% זמינות או רווח.

ב־Windows, השתמש בקובץ `serve_frontend.py` כדי להגיש את תיקיית `public/` בלבד. אל תשתמש ב־`python -m http.server` מתוך שורש הפרויקט כי הוא עלול להגיש קובצי הגדרות.
