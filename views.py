import logging
from typing import Optional

import discord

from database import (
    add_manual_hours,
    end_session,
    format_duration,
    get_total_duration,
    start_session,
    subtract_manual_hours,
)
from rewards import revoke_reward_roles, update_reward_roles

logger = logging.getLogger("attendance_bot.views")


def _is_attendance_admin_member(member: discord.Member) -> bool:
    if member.guild_permissions.administrator:
        return True

    try:
        from settings import get_admin_role_ids
    except Exception:
        return False

    admin_role_ids = set(get_admin_role_ids())
    return any(role.id in admin_role_ids for role in member.roles)


def _resolve_member_from_text(guild: discord.Guild, raw: str) -> Optional[discord.Member]:
    text = raw.strip()
    if not text:
        return None

    if text.startswith("<@") and text.endswith(">"):
        text = text[2:-1]
        if text.startswith("!"):
            text = text[1:]

    try:
        user_id = int(text)
    except ValueError:
        return None

    return guild.get_member(user_id)


class CheckInView(discord.ui.View):
    def __init__(self, bot: discord.Client):
        super().__init__(timeout=None)
        self.bot = bot

    async def _send_dm_safe(self, user: discord.User, message: str) -> None:
        try:
            await user.send(message)
        except discord.Forbidden:
            logger.warning("لم يتمكن البوت من إرسال DM إلى %s", user.id)
        except Exception:
            logger.exception("حدث خطأ أثناء إرسال DM للمستخدم %s", user.id)

    async def _send_log_embed(
        self,
        *,
        user: discord.abc.User,
        action: str,
        description: str,
        color: discord.Color,
    ) -> None:
        from settings import get_log_channel_id

        channel_id = get_log_channel_id()
        channel: Optional[discord.TextChannel] = self.bot.get_channel(channel_id)  # type: ignore[assignment]
        if channel is None:
            return

        embed = discord.Embed(
            title="سجل حضور",
            description=description,
            color=color,
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="المستخدم", value=user.mention, inline=False)
        embed.add_field(name="الإجراء", value=action, inline=True)
        embed.set_footer(text=f"ID: {user.id}")

        try:
            await channel.send(embed=embed)
        except Exception:
            logger.exception("فشل إرسال رسالة اللوج إلى الروم المخصص.")

    @discord.ui.button(
        label="تسجيل دخول (Check In)",
        style=discord.ButtonStyle.green,
        custom_id="attendance_checkin_button",
    )
    async def check_in_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("لا يمكن استخدام هذا الزر خارج السيرفر.", ephemeral=True)
            return

        from settings import get_checkin_voice_channel_id

        user = interaction.user
        if not isinstance(user, discord.Member):
            await interaction.response.send_message("تعذر تحديد عضويتك في السيرفر.", ephemeral=True)
            return

        voice_ch_id = get_checkin_voice_channel_id()
        target_vc: Optional[discord.VoiceChannel] = None
        if voice_ch_id != 0:
            ch = interaction.guild.get_channel(voice_ch_id)
            if not isinstance(ch, discord.VoiceChannel):
                await interaction.response.send_message(
                    "إعداد قناة الصوت غير صالح. راجع `CHECKIN_VOICE_CHANNEL_ID` في الإعدادات.",
                    ephemeral=True,
                )
                return
            target_vc = ch
            if user.voice is None:
                await interaction.response.send_message(
                    "يجب أن تكون متصلاً بقناة صوتية أولاً لتسجيل الدخول، ثم اضغط مرة أخرى.",
                    ephemeral=True,
                )
                return

        success = start_session(user.id)
        if not success:
            await interaction.response.send_message("لديك بالفعل جلسة حضور مفتوحة. يجب تسجيل الخروج أولاً.", ephemeral=True)
            return

        if target_vc is not None:
            try:
                await user.move_to(target_vc)
            except discord.HTTPException:
                end_session(user.id)
                await interaction.response.send_message(
                    "تعذر نقلك إلى قناة الصوت المطلوبة. تأكد من صلاحيات البوت (اتصال + نقل أعضاء) في تلك القناة.",
                    ephemeral=True,
                )
                return
            except Exception:
                end_session(user.id)
                logger.exception("فشل نقل العضو إلى قناة الصوت عند تسجيل الدخول.")
                await interaction.response.send_message(
                    "حدث خطأ أثناء نقلك إلى قناة الصوت. حاول لاحقاً.",
                    ephemeral=True,
                )
                return

        await interaction.response.send_message("تم تسجيل دخولك بنجاح ✅", ephemeral=True)
        await self._send_dm_safe(user, "تم تسجيل دخولك بنجاح ✅")
        await self._send_log_embed(
            user=user,
            action="تسجيل دخول",
            description="قام المستخدم بتسجيل الدخول إلى نظام الحضور.",
            color=discord.Color.green(),
        )

    @discord.ui.button(
        label="تسجيل خروج (Check Out)",
        style=discord.ButtonStyle.red,
        custom_id="attendance_checkout_button",
    )
    async def check_out_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("لا يمكن استخدام هذا الزر خارج السيرفر.", ephemeral=True)
            return

        user = interaction.user
        duration_seconds = end_session(user.id)
        if duration_seconds is None:
            await interaction.response.send_message("لا توجد جلسة حضور مفتوحة لتسجيل خروجك منها.", ephemeral=True)
            return

        duration_text = format_duration(duration_seconds)
        await interaction.response.send_message(f"تم تسجيل خروجك ✅\nمدة الجلسة: **{duration_text}**", ephemeral=True)
        await self._send_dm_safe(user, f"تم تسجيل خروجك ✅\nمدة الجلسة: **{duration_text}**")
        await self._send_log_embed(
            user=user,
            action="تسجيل خروج",
            description=f"قام المستخدم بتسجيل الخروج.\nمدة الجلسة: **{duration_text}**",
            color=discord.Color.red(),
        )

        if isinstance(user, discord.Member):
            await update_reward_roles(self.bot, user)


class StatusPanelView(discord.ui.View):
    def __init__(self, bot: discord.Client):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(
        label="إحصائياتي السريعة",
        style=discord.ButtonStyle.blurple,
        custom_id="attendance_quick_stats_button",
    )
    async def quick_stats_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("يمكن استخدام هذا الزر داخل السيرفر فقط.", ephemeral=True)
            return

        total_seconds, session_count = get_total_duration(interaction.user.id)
        duration_text = format_duration(total_seconds)

        embed = discord.Embed(
            title="إحصائيات حضورك السريعة",
            color=discord.Color.gold(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="العضو", value=interaction.user.mention, inline=False)
        embed.add_field(name="إجمالي الوقت", value=duration_text, inline=True)
        embed.add_field(name="عدد الجلسات", value=str(session_count), inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(
        label="تسجيل خروج عضو مخالف",
        style=discord.ButtonStyle.danger,
        custom_id="attendance_force_checkout_button",
    )
    async def force_checkout_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("يمكن استخدام هذا الزر داخل السيرفر فقط.", ephemeral=True)
            return

        if not _is_attendance_admin_member(interaction.user):
            await interaction.response.send_message("ليس لديك الصلاحيات لاستخدام هذا الزر.", ephemeral=True)
            return

        await interaction.response.send_modal(ForceCheckoutModal(self.bot))

    @discord.ui.button(
        label="إضافة ساعات لعضو",
        style=discord.ButtonStyle.success,
        custom_id="attendance_add_hours_button",
    )
    async def add_hours_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("يمكن استخدام هذا الزر داخل السيرفر فقط.", ephemeral=True)
            return

        if not _is_attendance_admin_member(interaction.user):
            await interaction.response.send_message("ليس لديك الصلاحيات لاستخدام هذا الزر.", ephemeral=True)
            return

        await interaction.response.send_modal(AdjustHoursModal(self.bot, mode="add"))

    @discord.ui.button(
        label="نقص ساعات من عضو",
        style=discord.ButtonStyle.secondary,
        custom_id="attendance_sub_hours_button",
    )
    async def subtract_hours_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("يمكن استخدام هذا الزر داخل السيرفر فقط.", ephemeral=True)
            return

        if not _is_attendance_admin_member(interaction.user):
            await interaction.response.send_message("ليس لديك الصلاحيات لاستخدام هذا الزر.", ephemeral=True)
            return

        await interaction.response.send_modal(AdjustHoursModal(self.bot, mode="subtract"))


class ForceCheckoutModal(discord.ui.Modal):
    def __init__(self, bot: discord.Client):
        super().__init__(title="تسجيل خروج عضو مخالف")
        self.bot = bot

        self.member_input = discord.ui.TextInput(
            label="العضو (منشن أو ID)",
            placeholder="@User أو 1234567890",
            style=discord.TextStyle.short,
            required=True,
            max_length=50,
        )
        self.reason_input = discord.ui.TextInput(
            label="السبب (اختياري)",
            style=discord.TextStyle.paragraph,
            required=False,
            max_length=200,
        )

        self.add_item(self.member_input)
        self.add_item(self.reason_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("يمكن استخدام هذا الإجراء داخل السيرفر فقط.", ephemeral=True)
            return

        member = _resolve_member_from_text(interaction.guild, self.member_input.value)
        if member is None:
            await interaction.response.send_message("تعذر العثور على العضو. تأكد من إدخال منشن أو ID صحيح.", ephemeral=True)
            return

        duration_seconds = end_session(member.id)
        if duration_seconds is None:
            await interaction.response.send_message("لا توجد جلسة حضور مفتوحة لهذا العضو حالياً.", ephemeral=True)
            return

        duration_text = format_duration(duration_seconds)
        reason = self.reason_input.value.strip() or "لم يتم توضيح السبب."

        await interaction.response.send_message(
            f"تم تسجيل خروج {member.mention}.\nمدة الجلسة: **{duration_text}**.\nالسبب: {reason}",
            ephemeral=True,
        )


class AdjustHoursModal(discord.ui.Modal):
    def __init__(self, bot: discord.Client, mode: str):
        super().__init__(title="إضافة ساعات لعضو" if mode == "add" else "نقص ساعات من عضو")
        self.bot = bot
        self.mode = mode

        self.member_input = discord.ui.TextInput(
            label="العضو (منشن أو ID)",
            placeholder="@User أو 1234567890",
            style=discord.TextStyle.short,
            required=True,
            max_length=50,
        )
        self.hours_input = discord.ui.TextInput(
            label="عدد الساعات",
            placeholder="مثال: 1.5",
            style=discord.TextStyle.short,
            required=True,
            max_length=20,
        )

        self.add_item(self.member_input)
        self.add_item(self.hours_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("يمكن استخدام هذا الإجراء داخل السيرفر فقط.", ephemeral=True)
            return

        member = _resolve_member_from_text(interaction.guild, self.member_input.value)
        if member is None:
            await interaction.response.send_message("تعذر العثور على العضو. تأكد من إدخال منشن أو ID صحيح.", ephemeral=True)
            return

        try:
            hours_value = float(self.hours_input.value.replace(",", "."))
        except ValueError:
            await interaction.response.send_message("قيمة الساعات غير صالحة. استخدم رقمًا مثل 1 أو 1.5.", ephemeral=True)
            return

        if hours_value <= 0:
            await interaction.response.send_message("يجب أن يكون عدد الساعات أكبر من صفر.", ephemeral=True)
            return

        if self.mode == "add":
            seconds_changed = add_manual_hours(member.id, hours_value)
        else:
            seconds_changed = subtract_manual_hours(member.id, hours_value)

        if seconds_changed <= 0:
            await interaction.response.send_message("لم يتم تعديل أي وقت.", ephemeral=True)
            return

        await update_reward_roles(self.bot, member)

        total_seconds, _ = get_total_duration(member.id)
        total_text = format_duration(total_seconds)

        action_text = "إضافة" if self.mode == "add" else "نقص"
        changed_hours = round(seconds_changed / 3600, 2)

        await interaction.response.send_message(
            f"تم {action_text} **{changed_hours} ساعة**.\nالإجمالي الجديد لـ {member.mention}: **{total_text}**.",
            ephemeral=True,
        )


class AdminPanelView(discord.ui.View):
    def __init__(self, bot: discord.Client):
        super().__init__(timeout=300)
        self.bot = bot

    async def _ensure_admin(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("يمكن استخدام هذه الواجهة داخل السيرفر فقط.", ephemeral=True)
            return False

        if not _is_attendance_admin_member(interaction.user):
            await interaction.response.send_message("ليس لديك الصلاحيات لاستخدام هذه الواجهة.", ephemeral=True)
            return False

        return True

    @discord.ui.button(
        label="عرض إعدادات النظام الحالية",
        style=discord.ButtonStyle.primary,
        custom_id="attendance_admin_show_settings",
    )
    async def show_settings_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._ensure_admin(interaction):
            return

        import settings

        log_channel_id = settings.get_log_channel_id()
        panel_channel_id = settings.get_panel_channel_id()
        status_channel_id = settings.get_status_channel_id()
        admin_role_ids = settings.get_admin_role_ids()
        warning_threshold = settings.get_warning_threshold()

        guild = interaction.guild

        def ch(cid: int) -> str:
            if cid == 0 or guild is None:
                return "غير معيّن"
            channel = guild.get_channel(cid)
            return channel.mention if channel else f"`{cid}` (غير موجود)"

        roles_text = "، ".join(
            guild.get_role(rid).mention if guild and guild.get_role(rid) else f"`{rid}`"
            for rid in admin_role_ids
        ) or "لا توجد رتب إدارة محددة بعد."

        embed = discord.Embed(
            title="إعدادات نظام الحضور الحالية",
            color=discord.Color.blurple(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="قناة اللوج", value=ch(log_channel_id), inline=False)
        embed.add_field(name="قناة لوحة التسجيل", value=ch(panel_channel_id), inline=False)
        embed.add_field(name="قناة حالة الحضور", value=ch(status_channel_id), inline=False)
        embed.add_field(name="رتب إدارة الحضور", value=roles_text, inline=False)
        embed.add_field(name="حد الإنذارات قبل الإجراء", value=str(warning_threshold), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(
        label="تعيين قناة اللوج لهذه القناة",
        style=discord.ButtonStyle.secondary,
        custom_id="attendance_admin_set_log_here",
    )
    async def set_log_here_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._ensure_admin(interaction):
            return

        import settings

        if interaction.channel is None or not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("لا يمكن استخدام هذه العملية في هذا النوع من القنوات.", ephemeral=True)
            return

        settings.set_log_channel_id(interaction.channel.id)
        await interaction.response.send_message(f"تم تعيين قناة اللوج إلى: {interaction.channel.mention}", ephemeral=True)

    @discord.ui.button(
        label="تعيين قناة الحالة لهذه القناة",
        style=discord.ButtonStyle.secondary,
        custom_id="attendance_admin_set_status_here",
    )
    async def set_status_here_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._ensure_admin(interaction):
            return

        import settings

        if interaction.channel is None or not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("لا يمكن استخدام هذه العملية في هذا النوع من القنوات.", ephemeral=True)
            return

        settings.set_status_channel_id(interaction.channel.id)
        await interaction.response.send_message(f"تم تعيين قناة الحالة إلى: {interaction.channel.mention}", ephemeral=True)

    @discord.ui.button(
        label="تعيين قناة اللوحة لهذه القناة",
        style=discord.ButtonStyle.secondary,
        custom_id="attendance_admin_set_panel_here",
    )
    async def set_panel_here_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._ensure_admin(interaction):
            return

        import settings

        if interaction.channel is None or not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("لا يمكن استخدام هذه العملية في هذا النوع من القنوات.", ephemeral=True)
            return

        settings.set_panel_channel_id(interaction.channel.id)
        await interaction.response.send_message(f"تم تعيين قناة اللوحة إلى: {interaction.channel.mention}", ephemeral=True)

    @discord.ui.button(
        label="عرض رتب الإدارة الحاضرة الآن",
        style=discord.ButtonStyle.success,
        custom_id="attendance_admin_show_online_admins",
    )
    async def show_online_admins_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._ensure_admin(interaction):
            return

        import settings

        guild = interaction.guild
        admin_role_ids = settings.get_admin_role_ids()
        if not admin_role_ids:
            await interaction.response.send_message("لا توجد رتب إدارة حضور محددة حالياً.", ephemeral=True)
            return

        lines: list[str] = []
        for rid in admin_role_ids:
            role = guild.get_role(rid) if guild else None
            if role is None:
                lines.append(f"رتبة غير موجودة: `{rid}`")
                continue
            members = [m for m in role.members]
            if not members:
                lines.append(f"{role.mention}: لا يوجد أعضاء حالياً.")
            else:
                lines.append(f"{role.mention}: " + ", ".join(m.mention for m in members))

        embed = discord.Embed(
            title="رتب إدارة الحضور والأعضاء المرتبطين بها",
            description="\n".join(lines),
            color=discord.Color.green(),
            timestamp=discord.utils.utcnow(),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

