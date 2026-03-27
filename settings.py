import json
import os
from typing import Any, Dict, List, TypedDict

import config

SETTINGS_PATH = "settings.json"


class RewardRule(TypedDict):
    role_id: int
    min_hours: float


def _load_settings() -> Dict[str, Any]:
    if not os.path.exists(SETTINGS_PATH):
        return {}
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_settings(data: Dict[str, Any]) -> None:
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _get_value(key: str, fallback: Any) -> Any:
    data = _load_settings()
    return data.get(key, fallback)


def _set_value(key: str, value: Any) -> None:
    data = _load_settings()
    data[key] = value
    _save_settings(data)


def get_log_channel_id() -> int:
    return int(_get_value("LOG_CHANNEL_ID", getattr(config, "LOG_CHANNEL_ID", 0)))


def set_log_channel_id(channel_id: int) -> None:
    _set_value("LOG_CHANNEL_ID", int(channel_id))


def get_panel_channel_id() -> int:
    return int(_get_value("PANEL_CHANNEL_ID", getattr(config, "PANEL_CHANNEL_ID", 0)))


def set_panel_channel_id(channel_id: int) -> None:
    _set_value("PANEL_CHANNEL_ID", int(channel_id))


def get_status_channel_id() -> int:
    return int(_get_value("STATUS_CHANNEL_ID", getattr(config, "STATUS_CHANNEL_ID", 0)))


def set_status_channel_id(channel_id: int) -> None:
    _set_value("STATUS_CHANNEL_ID", int(channel_id))


def get_member_role_id() -> int:
    return int(_get_value("MEMBER_ROLE_ID", getattr(config, "MEMBER_ROLE_ID", 0)))


def set_member_role_id(role_id: int) -> None:
    _set_value("MEMBER_ROLE_ID", int(role_id))


def get_checkin_voice_channel_id() -> int:
    return int(_get_value("CHECKIN_VOICE_CHANNEL_ID", getattr(config, "CHECKIN_VOICE_CHANNEL_ID", 0)))


def set_checkin_voice_channel_id(channel_id: int) -> None:
    _set_value("CHECKIN_VOICE_CHANNEL_ID", int(channel_id))


def get_status_role_group_ids() -> List[int]:
    raw = _get_value("STATUS_ROLE_GROUP_IDS", getattr(config, "STATUS_ROLE_GROUP_IDS", []))
    ids: List[int] = []
    if isinstance(raw, list):
        for item in raw:
            try:
                ids.append(int(item))
            except Exception:
                continue
    return ids


def set_status_role_group_ids(role_ids: List[int]) -> None:
    _set_value("STATUS_ROLE_GROUP_IDS", [int(role_id) for role_id in role_ids])


def get_reward_rules() -> List[RewardRule]:
    raw = _get_value("REWARD_RULES", [])
    rules: List[RewardRule] = []
    if isinstance(raw, list):
        for item in raw:
            try:
                role_id = int(item["role_id"])
                min_hours = float(item["min_hours"])
            except Exception:
                continue
            rules.append(RewardRule(role_id=role_id, min_hours=min_hours))
    rules.sort(key=lambda r: r["min_hours"], reverse=True)
    return rules


def set_reward_rule(role_id: int, min_hours: float) -> None:
    rules = get_reward_rules()
    rules = [r for r in rules if r["role_id"] != role_id]
    rules.append(RewardRule(role_id=int(role_id), min_hours=float(min_hours)))
    rules.sort(key=lambda r: r["min_hours"], reverse=True)
    _set_value("REWARD_RULES", rules)


def clear_reward_rule(role_id: int) -> None:
    rules = get_reward_rules()
    rules = [r for r in rules if r["role_id"] != int(role_id)]
    _set_value("REWARD_RULES", rules)


def get_admin_role_ids() -> List[int]:
    raw = _get_value("ADMIN_ROLE_IDS", [])
    ids: List[int] = []
    if isinstance(raw, list):
        for item in raw:
            try:
                ids.append(int(item))
            except Exception:
                continue
    return ids


def add_admin_role_id(role_id: int) -> None:
    ids = get_admin_role_ids()
    if role_id not in ids:
        ids.append(int(role_id))
        _set_value("ADMIN_ROLE_IDS", ids)


def remove_admin_role_id(role_id: int) -> None:
    ids = [rid for rid in get_admin_role_ids() if rid != int(role_id)]
    _set_value("ADMIN_ROLE_IDS", ids)


def get_warning_threshold() -> int:
    try:
        return int(_get_value("WARNING_THRESHOLD", 3))
    except Exception:
        return 3


def set_warning_threshold(value: int) -> None:
    _set_value("WARNING_THRESHOLD", int(value))

