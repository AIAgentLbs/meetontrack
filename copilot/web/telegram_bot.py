"""Telegram delivery through the user's own bot (MEETONTRACK-135).

The user creates a bot with @BotFather, pastes its token in Settings and presses Start in the bot's
chat; reports then arrive in that chat. No personal Telegram session, no extra library: the Bot API
over HTTPS, the same on macOS and Windows.
"""
import json
import re
import secrets
import http.client
import ssl
import urllib.request
from pathlib import Path

HOST = "api.telegram.org"
TOKEN = re.compile(r"\d{5,15}:[A-Za-z0-9_-]{30,60}")
KEY_SERVICE, KEY_FILE = "com.aiagentlbs.meetontrack.telegram", "telegram-bot.dpapi"


class TelegramError(Exception):
    """unauthorized (token revoked), chat_unavailable (the user blocked the bot), unreachable, timeout, failed."""


# Only HTTPS: no file:, ftp: or plain http: handler exists to be reached, whatever the URL (MEETONTRACK-135).
_OPENER = urllib.request.OpenerDirector()
_OPENER.add_handler(urllib.request.HTTPSHandler(context=ssl.create_default_context()))


def _call(token: str, method: str, data: bytes | None = None, content_type: str = "", timeout: float = 20) -> object:
    # A fixed host; the token and the method name are checked, so nothing else can choose where the request goes.
    if not TOKEN.fullmatch(token or "") or not re.fullmatch(r"[A-Za-z]{3,30}", method):
        raise TelegramError("invalid_token")
    request = urllib.request.Request(f"https://{HOST}/bot{token}/{method}", data=data,
                                     headers={"Content-Type": content_type} if content_type else {})
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            raw = response.read()
    except TimeoutError:  # the upload may have arrived: delivery calls it unknown, never retried silently
        raise TelegramError("timeout") from None
    except (OSError, http.client.HTTPException) as error:
        raise TelegramError("timeout" if isinstance(getattr(error, "reason", None), TimeoutError)
                            else "unreachable") from None
    try:
        body = json.loads(raw)
    except ValueError:
        raise TelegramError("failed") from None
    if not isinstance(body, dict) or body.get("ok") is not True:
        code = body.get("error_code") if isinstance(body, dict) else None
        raise TelegramError("unauthorized" if code in {401, 404} else "chat_unavailable" if code in {400, 403}
                            else "failed")
    return body.get("result")


def bot_name(token: str) -> str:
    result = _call(token, "getMe")
    name = str((result or {}).get("username") or "")
    if not re.fullmatch(r"[A-Za-z0-9_]{5,64}", name):
        raise TelegramError("failed")
    return name


def find_chat(token: str, code: str) -> dict | None:
    """The private chat that opened the bot with this install's one-time code, or None while none has.

    Bot names are public: a plain Start from anyone else never becomes the recipient."""
    found = None
    for update in _call(token, "getUpdates", json.dumps({"allowed_updates": ["message"]}).encode(),
                        "application/json") or []:
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        if chat.get("type") == "private" and isinstance(chat.get("id"), int) and message.get("text") == f"/start {code}":
            name = " ".join(str(chat.get(key) or "") for key in ("first_name", "last_name")).strip()
            found = {"id": chat["id"], "name": name[:100], "username": str(chat.get("username") or "")[:64]}
    return found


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
