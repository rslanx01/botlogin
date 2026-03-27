import os

# التوكن يتم قراءته من متغير بيئة (مهم للأمان ولـ Railway)
TOKEN = os.getenv("DISCORD_TOKEN", "")

# القيم الافتراضية هنا 0، ويمكن ضبطها من settings.json أو بأوامر السلاش داخل السيرفر
LOG_CHANNEL_ID = 1486951284287340604
PANEL_CHANNEL_ID = 1486916883641798666
STATUS_CHANNEL_ID = 1486916777412919426

# قناة صوتية إجبارية عند تسجيل الدخول (0 = معطّل)
CHECKIN_VOICE_CHANNEL_ID = 0

# ترتيب الرتب المراد عرضها في لوحة الحالة (حسب IDs)
STATUS_ROLE_GROUP_IDS = []

