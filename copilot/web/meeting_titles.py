"""Default call-window titles are app labels, not recurring events (MEETONTRACK-298)."""

import re


def default_app(title: str) -> str:
    title = re.sub(r"-\d+$", "", title.replace("🔊", "").strip()).casefold()
    if re.fullmatch(r"zoom(?:\.us| meeting)?|.+['’]s (?:zoom meeting|personal meeting room)|"
                    r"конференция zoom(?:[ :—-].*)?", title):
        return "Zoom"
    if re.fullmatch(r"google meet|(?:google )?meet\s*[-–—]\s*[a-z]{3}-[a-z]{4}-[a-z]{3}", title):
        return "Google Meet"
    return {"microsoft teams": "Microsoft Teams", "yandex telemost": "Yandex Telemost",
            "яндекс телемост": "Яндекс Телемост"}.get(title, "")
