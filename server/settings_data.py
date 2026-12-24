"""Validation for editable project metadata and user settings."""
import re

from .storage import Problem

LANGUAGES = {
    "ar": "Arabic",
    "az": "Azerbaijani",
    "de": "German",
    "en": "English",
    "es": "Spanish",
    "fa": "Persian",
    "fr": "French",
    "it": "Italian",
    "ja": "Japanese",
    "ko": "Korean",
    "nl": "Dutch",
    "pt": "Portuguese",
    "ru": "Russian",
    "tr": "Turkish",
    "zh-CN": "Simplified Chinese",
    "zh-TW": "Traditional Chinese",
}


def bounded_text(value, limit, label, *, required=False):
    if not isinstance(value, str) or len(value.strip()) > limit or (required and not value.strip()):
        raise Problem(f"{label}必须为{'非空' if required else ''}文本，最多 {limit} 个字符")
    return value.strip()


def project_preferences(body):
    settings = {}
    if "response_language" in body:
        language = body["response_language"]
        if not isinstance(language, str) or language not in ("", *LANGUAGES):
            raise Problem("AI 回应语言无效")
        settings["response_language"] = language
    if "description" in body:
        settings["description"] = bounded_text(body["description"], 1000, "项目描述")
    if "description_fields" in body:
        fields = body["description_fields"]
        if not isinstance(fields, list) or len(fields) > 20:
            raise Problem("项目描述最多可添加 20 个字段")
        normalized = []
        names = set()
        for field in fields:
            if not isinstance(field, dict) or field.get("kind") not in ("includes", "excludes", "custom"):
                raise Problem("项目描述字段类型无效")
            kind = field["kind"]
            name = kind
            if kind == "custom":
                name = bounded_text(field.get("name"), 60, "自定义字段名称", required=True)
            if name.casefold() in names or kind == "custom" and name.casefold() in ("includes", "excludes"):
                raise Problem("项目描述字段名称重复或保留")
            names.add(name.casefold())
            normalized.append({"kind": kind, "name": name, "value": bounded_text(field.get("value"), 1000, "字段内容", required=True)})
        settings["description_fields"] = normalized
    return settings


def normalize_profile_email(value):
    email = bounded_text(value, 254, "邮箱")
    if email and not email_for_account({"name": email}):
        raise Problem("请输入有效的邮箱地址")
    return email


def email_for_account(account):
    name = account["name"]
    return name if re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", name) else ""
