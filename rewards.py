from __future__ import annotations

from typing import Optional, Set

import discord

import database
import settings


async def update_reward_roles(bot: discord.Client, member: discord.Member) -> None:
    if member.guild is None:
        return

    total_seconds, _ = database.get_total_duration(member.id)
    total_hours = total_seconds / 3600

    guild = member.guild

    rules = settings.get_reward_rules()
    if not rules:
        return

    target_role: Optional[discord.Role] = None
    all_reward_role_ids: Set[int] = set()

    for rule in rules:
        role_id = int(rule["role_id"])
        min_hours = float(rule["min_hours"])
        all_reward_role_ids.add(role_id)

        role = guild.get_role(role_id)
        if role is None:
            continue

        if total_hours >= min_hours and target_role is None:
            target_role = role

    current_reward_roles = [r for r in member.roles if r.id in all_reward_role_ids]

    roles_to_remove = [r for r in current_reward_roles if r is not target_role]
    if roles_to_remove:
        await member.remove_roles(*roles_to_remove, reason="Attendance reward update")

    if target_role is not None and target_role not in member.roles:
        await member.add_roles(target_role, reason="Attendance reward update")


async def revoke_reward_roles(member: discord.Member, reason: str | None = None) -> None:
    if member.guild is None:
        return

    rules = settings.get_reward_rules()
    if not rules:
        return

    reward_role_ids: Set[int] = {int(rule["role_id"]) for rule in rules}
    roles_to_remove = [r for r in member.roles if r.id in reward_role_ids]
    if roles_to_remove:
        await member.remove_roles(
            *roles_to_remove,
            reason=reason or "Attendance warnings threshold reached",
        )

