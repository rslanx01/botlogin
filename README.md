# Loginbot Copy (Discord Attendance Bot)

نسخة جديدة من نفس بوت الحضور (Check-in / Check-out) لكن في فولدر مستقل وبـ **بيانات جديدة**.

## أين أضع البيانات الجديدة؟

### 1) التوكن
لا تضع التوكن في أي ملف.

- محلياً (PowerShell):
```powershell
$env:DISCORD_TOKEN="PUT_YOUR_TOKEN_HERE"
python main.py
```

- على Railway:
Variables → أضف `DISCORD_TOKEN` بقيمة التوكن.

### 2) القنوات والرتب
ضعها في `settings.json` داخل نفس الفولدر.

مثال:
```json
{
  "LOG_CHANNEL_ID": 0,
  "PANEL_CHANNEL_ID": 0,
  "STATUS_CHANNEL_ID": 0,
  "ADMIN_ROLE_IDS": [],
  "WARNING_THRESHOLD": 3,
  "REWARD_RULES": []
}
```

يمكنك أيضاً ضبط القنوات من داخل السيرفر عبر:
- `/set_log_channel`
- `/set_panel_channel`
- `/set_status_channel`

## التشغيل

```bash
pip install -r requirements.txt
python main.py
```

## Railway

المشروع جاهز لـ Railway عبر `railway.toml` ويشتغل بالأمر:
`python main.py`

