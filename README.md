# TitinskyOnline (טיטנסקי) — השוואת סלי קניות בין 5 רשתות שיווק

מערכת סוכנים להשוואת סלי קניות בין 5 רשתות שיווק בישראל (**שופרסל**, **ויקטורי**, **רמי לוי**, **קרפור**, **יוחננוף**) עם הפקת דוח PDF מעוצב בעברית (RTL), מדדי איכות סחורה ושירות, והמלצה משוקללת.

## מבנה הפרויקט

- **סקיל סוכן-העל (`titansky`)**: `.agents/skills/titansky/SKILL.md`
  - תומך ב-3 מצבי הרצה:
    - **מצב סופר-מהיר (`super_fast`)**: בדיקת מחירים באתר מאגד אחד (`Pricez`, עם גיבוי ל-`CHP`) ← הפקת PDF והמלצה ← מילוי ושמירת עגלה **רק ברשת המנצחת** לאחר אישור.
    - **מצב מהיר (`fast`)**: סריקת מחירים ומלאי חיים ב-5 אתרי הרשתות בלי לגעת בעגלות ← הפקת PDF והמלצה ← מילוי ושמירת עגלה **רק ברשת המנצחת** לאחר אישור.
    - **מצב איטי/מלא (`slow`)**: מילוי ושמירת עגלה בכל 5 הרשתות במקביל + הפקת PDF.
  - מאחד את התוצאות לקובץ JSON, משלב דירוגי איכות ושירות מתוך [store_ratings.json](store_ratings.json), ומפיק דוח PDF בעברית (RTL) בתיקיית `reports/` עם המלצה משוקללת.
- **קובץ דירוגים ומשקולות**: [store_ratings.json](store_ratings.json)
  - כולל לכל רשת: `goods_quality` (1–10), `service_quality` (1–10), מקור הדירוג (`source`), ומשקולות חישוב ההמלצה (`weights`).
- **מחולל ה-PDF**: [generate_comparison_pdf.py](generate_comparison_pdf.py)
  - ממיר JSON מובנה של תוצאות הרשתות לקובץ PDF מעוצב בעברית (RTL) באמצעות Edge/Chrome במצב headless (A4 לרוחב עבור 4–5 רשתות, A4 לאורך עבור עד 3 רשתות).
- **קובץ דוגמה לבדיקה**: [sample_comparison.json](sample_comparison.json)
- **תבנית הגדרות משתמש (בלי סיסמאות)**: [user_config.example.json](user_config.example.json) (יש להעתיק ל-`user_config.json` ולמלא כתובת משלוח)
- **סקילים ניידים לשיתוף**: `.agents/skills/` (כולל `titansky` ו-5 סקילי הרשתות).

## שיתוף והרצה אצל משתמש חדש

1. שכפלו את הריפו `TitinskyOnline`.
2. העתיקו את `user_config.example.json` לקובץ `user_config.json` ומלאו את **כתובת המשלוח**, הרשתות הרצויות, ומצב ההרצה המועדף (אין צורך בסיסמאות בקבצים — המשתמש מתחבר פעם אחת בדפדפן אצלו).
3. מדברים עם **טיטנסקי** ושולחים רשימת קניות!

## הרצה ידנית של מחולל ה-PDF

```powershell
python generate_comparison_pdf.py `
  --input sample_comparison.json `
  --output reports\sample_comparison.pdf
```
