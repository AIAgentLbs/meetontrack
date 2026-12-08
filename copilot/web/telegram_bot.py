"""Telegram delivery through the user's own bot (MEETONTRACK-135).

The user creates a bot with @BotFather, pastes its token in Settings and presses Start in the bot's
chat; reports then arrive in that chat. No personal Telegram session, no extra library: the Bot API
over HTTPS, the same on macOS and Windows.
"""
import json
import re
import secrets
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.telegram.org"
TOKEN = re.compile(r"\d{5,15}:[A-Za-z0-9_-]{30,60}")
KEY_SERVICE, KEY_FILE = "com.aiagentlbs.meetontrack.telegram", "telegram-bot.dpapi"


class TelegramError(Exception):
    """unauthorized (token revoked), chat_unavailable (the user blocked the bot), unreachable, timeout, failed."""


def _call(token: str, method: str, data: bytes | None = None, content_type: str = "", timeout: float = 20) -> object:
    if not TOKEN.fullmatch(token or ""):
        raise TelegramError("invalid_token")
    request = urllib.request.Request(f"{API}/bot{token}/{method}", data=data,
                                     headers={"Content-Type": content_type} if content_type else {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read())
        except ValueError:
            raise TelegramError("failed") from None
        code = body.get("error_code")
        raise TelegramError("unauthorized" if code in {401, 404} else "chat_unavailable" if code in {400, 403}
                            else "failed") from None
    except TimeoutError:  # the upload may have arrived: delivery calls it unknown, never retried silently
        raise TelegramError("timeout") from None
    except urllib.error.URLError as error:
        raise TelegramError("timeout" if isinstance(error.reason, TimeoutError) else "unreachable") from None
    except OSError:
        raise TelegramError("unreachable") from None
    except ValueError:
        raise TelegramError("failed") from None
    if not isinstance(body, dict) or body.get("ok") is not True:
        raise TelegramError("failed")
    return body.get("result")


def bot_name(token: str) -> str:
    result = _call(token, "getMe")
    name = str((result or {}).get("username") or "")
    if not re.fullmatch(r"[A-Za-z0-9_]{5,64}", name):
        raise TelegramError("failed")
    return name


def find_chat(token: str) -> int | None:
    """The private chat that pressed Start most recently, or None while nobody has."""
    chat = None
    for update in _call(token, "getUpdates", json.dumps({"allowed_updates": ["message"]}).encode(),
                        "application/json") or []:
        message = update.get("message") or {}
        if (message.get("chat") or {}).get("type") == "private" and str(message.get("text") or "").startswith("/start"):
            chat = message["chat"].get("id")
    return chat if isinstance(chat, int) else None


def send_document(token: str, chat_id: int, path: Path, caption: str, timeout: float = 120) -> int:
    boundary = secrets.token_hex(16)
    parts = []
    for name, value in (("chat_id", str(chat_id)), ("caption", caption[:1024])):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    filename = re.sub(r'[^A-Za-z0-9._ -]', "_", Path(path).name) or "report.pdf"
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{filename}"\r\n'
                 f'Content-Type: application/octet-stream\r\n\r\n'.encode() + Path(path).read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    result = _call(token, "sendDocument", b"".join(parts), f"multipart/form-data; boundary={boundary}", timeout)
    message_id = (result or {}).get("message_id")
    if not isinstance(message_id, int):
        raise TelegramError("failed")
    return message_id
