import logging
import os
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

import config
import database
import settings
from rewards import revoke_reward_roles, update_reward_roles
from views import AdminPanelView, CheckInView, StatusPanelView


def setup_logging() -> None:
    os.makedirs("logs", exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[
            logging.FileHandler("logs/bot.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


setup_logging()
logger = logging.getLogger("attendance_bot")

intents = discord.Intents.default()
intents.members = True

bot = commands.Bot(command_prefix="!", intents=intents)

status_messages: dict[int, int] = {}


def is_attendance_admin():
    async def predicate(interaction: discord.Interaction) -> bool:  # type: ignore[override]
        user = interaction.user
        if not isinstance(user, discord.Member):
            return False
        if user.guild_permissions.administrator:
            return True
        admin_role_ids = set(settings.get_admin_role_ids())
        return any(role.id in admin_role_ids for role in user.roles)

    return app_commands.check(predicate)


def _format_short_duration(seconds: int) -> str:
    if seconds <= 0:
        return "0s"
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if not parts:
        parts.append(f"{sec}s")
    return " ".join(parts)


@bot.event
async def on_ready() -> None:
    logger.info("تم تسجيل الدخول كبوت: %s (ID: %s)", bot.user, bot.user.id)
    database.init_db()
    bot.add_view(CheckInView(bot))
    bot.add_view(StatusPanelView(bot))
    if not update_status_embed.is_running():
        update_status_embed.start()
    try:
        # مزامنة محلية لكل سيرفر لتظهر أوامر السلاش فوراً بدون انتظار الانتشار العالمي.
        total_synced = 0
        for guild in bot.guilds:
            synced_guild = await bot.tree.sync(guild=guild)
            total_synced += len(synced_guild)
            logger.info("تمت مزامنة %s أمر في السيرفر %s.", len(synced_guild), guild.id)
        # نحتفظ بالمزامنة العامة كنسخة احتياطية للتسجيل العالمي.
        synced_global = await bot.tree.sync()
        logger.info(
            "تمت مزامنة %s أمر محلي + %s أمر عالمي.",
            total_synced,
            len(synced_global),
        )
    except Exception:
        logger.exception("فشل مزامنة أوامر السلاش.")


@bot.command(name="panel")
@commands.has_permissions(administrator=True)
async def panel_command(ctx: commands.Context) -> None:
    if ctx.guild is None:
        await ctx.send("يمكن استخدام هذا الأمر داخل السيرفر فقط.")
        return

    target_channel = ctx.guild.get_channel(settings.get_panel_channel_id())
    if target_channel is None:
        if ctx.channel.id == settings.get_panel_channel_id():
            target_channel = ctx.channel
        else:
            await ctx.send("لم يتم العثور على روم اللوحة. اضبط PANEL_CHANNEL_ID.")
            return

    embed = discord.Embed(
        title="نظام تسجيل الحضور",
        description=(
            "اضغط على الأزرار بالأسفل لتسجيل **الدخول** أو **الخروج**.\n\n"
            "> ✅ **تسجيل الدخول**\n"
            "> ⛔ **تسجيل الخروج**"
        ),
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    view = CheckInView(bot)
    await target_channel.send(embed=embed, view=view)


@bot.tree.command(name="attendance_panel", description="يرسل لوحة التسجيل (Admins فقط).")
@app_commands.guild_only()
async def panel_slash_command(interaction: discord.Interaction) -> None:
    if not interaction.user.guild_permissions.administrator:  # type: ignore[union-attr]
        await interaction.response.send_message("مطلوب Administrator.", ephemeral=True)
        return
    if interaction.guild is None:
        await interaction.response.send_message("داخل السيرفر فقط.", ephemeral=True)
        return

    target_channel = interaction.guild.get_channel(settings.get_panel_channel_id())
    if target_channel is None:
        target_channel = interaction.channel
        if target_channel is None or target_channel.id != settings.get_panel_channel_id():
            await interaction.response.send_message("لم يتم العثور على روم اللوحة.", ephemeral=True)
            return

    embed = discord.Embed(
        title="نظام تسجيل الحضور",
        description=(
            "اضغط على الأزرار بالأسفل لتسجيل **الدخول** أو **الخروج**.\n\n"
            "> ✅ **تسجيل الدخول**\n"
            "> ⛔ **تسجيل الخروج**"
        ),
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    view = CheckInView(bot)
    if target_channel.id == interaction.channel_id:
        await interaction.response.send_message(embed=embed, view=view)
    else:
        await target_channel.send(embed=embed, view=view)
        await interaction.response.send_message("تم إرسال اللوحة.", ephemeral=True)


@tasks.loop(seconds=30)
async def update_status_embed() -> None:
    if settings.get_status_channel_id() == 0:
        return

    from datetime import datetime, timezone

    active_sessions = database.get_active_sessions()
    active_map = {user_id: checkin_time for user_id, checkin_time in active_sessions}

    for guild in bot.guilds:
        channel = guild.get_channel(settings.get_status_channel_id())
        if channel is None or not isinstance(channel, discord.TextChannel):
            continue
        member_role_id = settings.get_member_role_id()
        if member_role_id == 0:
            logger.warning("لم يتم ضبط MEMBER_ROLE_ID في settings.json.")
            continue
        member_role = guild.get_role(member_role_id)
        if member_role is None:
            logger.warning("لم يتم العثور على رول MEMBER_ROLE_ID=%s في السيرفر %s.", member_role_id, guild.id)
            continue

        now = datetime.now(timezone.utc)
        total_active_count = 0
        total_active_duration = 0
        total_inactive_count = 0

        group_ids = settings.get_status_role_group_ids()
        role_groups: list[discord.Role] = []
        for role_id in group_ids:
            role = guild.get_role(role_id)
            if role is not None:
                role_groups.append(role)

        lines: list[str] = []
        max_description_chars = 3800

        def append_line(text: str) -> bool:
            projected_size = len("\n".join(lines)) + len(text) + 1
            if projected_size > max_description_chars:
                return False
            lines.append(text)
            return True

        grouped_members: dict[int, list[discord.Member]] = {role.id: [] for role in role_groups}
        ungrouped_members: list[discord.Member] = []
        for member in guild.members:
            if member.bot or member_role not in member.roles:
                continue
            placed = False
            for role in role_groups:
                if role in member.roles:
                    grouped_members[role.id].append(member)
                    placed = True
                    break
            if not placed:
                ungrouped_members.append(member)

        ordered_groups: list[tuple[str, list[discord.Member]]] = [
            (role.mention, grouped_members.get(role.id, [])) for role in role_groups
        ]
        if ungrouped_members:
            ordered_groups.append(("بدون رتبة مصنفة", ungrouped_members))

        for group_name, members in ordered_groups:
            if not append_line(f"────────── {group_name} ──────────"):
                break
            if not members:
                if not append_line("لا يوجد أعضاء في هذه المجموعة حالياً."):
                    break
                if not append_line(""):
                    break
                continue

            for member in members:
                if member.id in active_map:
                    checkin_time_str = active_map[member.id]
                    try:
                        checkin_dt = datetime.fromisoformat(checkin_time_str)
                        if checkin_dt.tzinfo is None:
                            checkin_dt = checkin_dt.replace(tzinfo=timezone.utc)
                    except Exception:
                        checkin_dt = now
                    duration_seconds = int((now - checkin_dt).total_seconds())
                    total_active_count += 1
                    total_active_duration += duration_seconds
                    line = f"🟢 {member.mention} • `داخل` • `{_format_short_duration(duration_seconds)}`"
                else:
                    total_inactive_count += 1
                    line = f"🔴 {member.mention} • `خارج`"

                if not append_line(line):
                    break
            if not append_line(""):
                break

        if not lines:
            lines = ["لا يوجد أعضاء لعرضهم حالياً."]

        avg_active = int(total_active_duration / total_active_count) if total_active_count else 0
        embed = discord.Embed(
            title="الحضور الحيّ",
            description="\n".join(lines),
            color=discord.Color.teal(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="عدد المسجلين حالياً", value=str(total_active_count), inline=True)
        embed.add_field(name="عدد المسجلين خروج", value=str(total_inactive_count), inline=True)
        embed.add_field(
            name="متوسط مدة الجلسة الحالية",
            value=f"`{_format_short_duration(avg_active) if avg_active else '0s'}`",
            inline=True,
        )
        embed.set_footer(text="Auto-updates every 30s.")

        message_id = status_messages.get(channel.id)
        try:
            if message_id is not None:
                msg = await channel.fetch_message(message_id)
                await msg.edit(embed=embed)
            else:
                msg = await channel.send(embed=embed, view=StatusPanelView(bot))
                status_messages[channel.id] = msg.id
        except discord.NotFound:
            msg = await channel.send(embed=embed, view=StatusPanelView(bot))
            status_messages[channel.id] = msg.id
        except discord.Forbidden:
            logger.warning("لا يمكن إرسال/تعديل رسالة في قناة الحالة.")
        except Exception:
            logger.exception("خطأ أثناء تحديث لوحة الحالة.")


@bot.tree.command(name="stats", description="يعرض إجمالي وقت حضورك أو حضور عضو محدد.")
@app_commands.describe(member="العضو (اختياري).")
async def stats_command(interaction: discord.Interaction, member: Optional[discord.Member] = None) -> None:
    await interaction.response.defer(ephemeral=True)
    target = member or interaction.user
    total_seconds, session_count = database.get_total_duration(target.id)
    duration_text = database.format_duration(total_seconds)
    embed = discord.Embed(title="إحصائيات الحضور", color=discord.Color.gold(), timestamp=discord.utils.utcnow())
    embed.add_field(name="العضو", value=target.mention, inline=False)
    embed.add_field(name="إجمالي الوقت", value=duration_text, inline=True)
    embed.add_field(name="عدد الجلسات", value=str(session_count), inline=True)
    await interaction.followup.send(embed=embed, ephemeral=True)


@bot.tree.command(name="leaderboard", description="يعرض أكثر الأعضاء حضوراً.")
async def leaderboard_command(interaction: discord.Interaction) -> None:
    await interaction.response.defer(ephemeral=False)
    leaderboard = database.get_leaderboard(limit=10)
    if not leaderboard:
        await interaction.followup.send("لا توجد بيانات لعرضها حالياً.")
        return
    lines = []
    for idx, (user_id, total_seconds) in enumerate(leaderboard, start=1):
        member = interaction.guild.get_member(user_id) if interaction.guild else None
        name = member.mention if member else f"<@{user_id}>"
        lines.append(f"**#{idx}** - {name} • `{database.format_duration(total_seconds)}`")
    embed = discord.Embed(
        title="المتصدرين في الحضور",
        description="\n".join(lines),
        color=discord.Color.brand_green(),
        timestamp=discord.utils.utcnow(),
    )
    await interaction.followup.send(embed=embed)


@bot.tree.command(name="set_log_channel", description="تعيين روم اللوج (Admins حضور فقط).")
@is_attendance_admin()
@app_commands.guild_only()
async def set_log_channel(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None) -> None:
    target = channel or interaction.channel
    if target is None:
        await interaction.response.send_message("تعذر تحديد القناة.", ephemeral=True)
        return
    settings.set_log_channel_id(target.id)
    await interaction.response.send_message(f"تم تعيين قناة اللوج إلى: {target.mention}", ephemeral=True)


@bot.tree.command(name="set_panel_channel", description="تعيين روم اللوحة (Admins حضور فقط).")
@is_attendance_admin()
@app_commands.guild_only()
async def set_panel_channel(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None) -> None:
    target = channel or interaction.channel
    if target is None:
        await interaction.response.send_message("تعذر تحديد القناة.", ephemeral=True)
        return
    settings.set_panel_channel_id(target.id)
    await interaction.response.send_message(f"تم تعيين قناة اللوحة إلى: {target.mention}", ephemeral=True)


@bot.tree.command(name="set_status_channel", description="تعيين روم الحالة (Admins حضور فقط).")
@is_attendance_admin()
@app_commands.guild_only()
async def set_status_channel(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None) -> None:
    target = channel or interaction.channel
    if target is None:
        await interaction.response.send_message("تعذر تحديد القناة.", ephemeral=True)
        return
    settings.set_status_channel_id(target.id)
    await interaction.response.send_message(f"تم تعيين قناة الحالة إلى: {target.mention}", ephemeral=True)


@bot.tree.command(name="set_reward_role", description="ربط رول تحفيزي بحد أدنى ساعات (Admins حضور فقط).")
@is_attendance_admin()
@app_commands.guild_only()
async def set_reward_role(interaction: discord.Interaction, role: discord.Role, min_hours: app_commands.Range[float, 0.0]) -> None:
    settings.set_reward_rule(role.id, float(min_hours))
    await interaction.response.send_message(f"تم ربط {role.mention} بحد أدنى **{min_hours} ساعة**.", ephemeral=True)


@bot.tree.command(name="clear_reward_role", description="حذف قاعدة رول تحفيزي (Admins حضور فقط).")
@is_attendance_admin()
@app_commands.guild_only()
async def clear_reward_role(interaction: discord.Interaction, role: discord.Role) -> None:
    settings.clear_reward_rule(role.id)
    await interaction.response.send_message(f"تم حذف قاعدة الرول {role.mention}.", ephemeral=True)


@bot.tree.command(name="add_hours", description="إضافة ساعات حضور يدوياً لعضو (Admins حضور فقط).")
@is_attendance_admin()
@app_commands.checks.cooldown(1, 10.0)
@app_commands.guild_only()
async def add_hours_command(interaction: discord.Interaction, member: discord.Member, hours: app_commands.Range[float, 0.0]) -> None:
    seconds_added = database.add_manual_hours(member.id, float(hours))
    if seconds_added <= 0:
        await interaction.response.send_message("لم يتم إضافة أي وقت.", ephemeral=True)
        return
    await update_reward_roles(bot, member)
    total_seconds, _ = database.get_total_duration(member.id)
    await interaction.response.send_message(
        f"تم إضافة **{hours} ساعة** إلى {member.mention}.\nالإجمالي: **{database.format_duration(total_seconds)}**.",
        ephemeral=True,
    )


@bot.tree.command(name="clear_hours", description="حذف كل ساعات الحضور لعضو (Admins حضور فقط).")
@is_attendance_admin()
@app_commands.checks.cooldown(1, 10.0)
@app_commands.guild_only()
async def clear_hours_command(interaction: discord.Interaction, member: discord.Member) -> None:
    removed = database.clear_user_hours(member.id)
    await update_reward_roles(bot, member)
    await interaction.response.send_message(
        f"تم حذف ساعات {member.mention}.\nالمحذوف: **{database.format_duration(removed)}**.",
        ephemeral=True,
    )


@bot.tree.command(name="add_attendance_admin_role", description="إضافة رتبة كإدارة حضور.")
@app_commands.checks.has_permissions(administrator=True)
@app_commands.guild_only()
async def add_attendance_admin_role(interaction: discord.Interaction, role: discord.Role) -> None:
    settings.add_admin_role_id(role.id)
    await interaction.response.send_message(f"تمت إضافة {role.mention} كإدارة حضور.", ephemeral=True)


@bot.tree.command(name="remove_attendance_admin_role", description="إزالة رتبة من إدارة حضور.")
@app_commands.checks.has_permissions(administrator=True)
@app_commands.guild_only()
async def remove_attendance_admin_role(interaction: discord.Interaction, role: discord.Role) -> None:
    settings.remove_admin_role_id(role.id)
    await interaction.response.send_message(f"تمت إزالة {role.mention} من إدارة حضور.", ephemeral=True)


@bot.tree.command(name="warn_member", description="إعطاء إنذار حضور لعضو (Admins حضور فقط).")
@is_attendance_admin()
@app_commands.guild_only()
async def warn_member_command(interaction: discord.Interaction, member: discord.Member, reason: Optional[str] = None) -> None:
    if member == interaction.user:
        await interaction.response.send_message("لا يمكنك إعطاء إنذار لنفسك.", ephemeral=True)
        return
    warnings_count = database.add_warning(member.id, interaction.user.id, reason or "")
    threshold = settings.get_warning_threshold()
    extra = ""
    if warnings_count >= threshold:
        await revoke_reward_roles(member, reason="Reached attendance warning threshold")
        extra = "\n\nتم سحب الرتب التحفيزية بسبب تجاوز حد الإنذارات."
    await interaction.response.send_message(
        f"تم إعطاء إنذار لـ {member.mention}. إجمالي الإنذارات: **{warnings_count}**.{extra}",
        ephemeral=True,
    )


@bot.tree.command(name="admin_panel", description="لوحة إدارة نظام الحضور (Admins حضور فقط).")
@is_attendance_admin()
@app_commands.guild_only()
async def admin_panel_command(interaction: discord.Interaction) -> None:
    embed = discord.Embed(
        title="لوحة إدارة نظام الحضور",
        description="استخدم الأزرار لإدارة الإعدادات بسرعة.",
        color=discord.Color.dark_blue(),
        timestamp=discord.utils.utcnow(),
    )
    await interaction.response.send_message(embed=embed, view=AdminPanelView(bot), ephemeral=True)


def main() -> None:
    if not config.TOKEN:
        logger.error("لم يتم ضبط التوكن. اضبط DISCORD_TOKEN.")
        raise SystemExit("يرجى ضبط DISCORD_TOKEN ثم إعادة التشغيل.")
    bot.run(config.TOKEN)


if __name__ == "__main__":
    main()

