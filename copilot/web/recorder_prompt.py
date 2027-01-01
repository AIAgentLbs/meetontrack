"""One spelling pass for the server and the recorders' bundled offline runtime."""
import re
import sys
from pathlib import Path

from ai_providers import OllamaAdapter
from interface_preferences import interface_preferences
from respell import glossary_hint, respell_segments


def prepare_summary(prompt, glossary, phase, budget=...):
    if not glossary:
        return prompt
    if phase == "merge":
        return glossary_hint(glossary) + prompt
    if prompt.startswith("Transcript:\n"):  # TranscriptWriter.RenderMarkdown, including later chunks
        header, separator, body = prompt.partition("\n")
        label = r"\*\*\[\d+:\d\d(?::\d\d)?\] .+?:\*\* "
    else:
        header, separator, body = prompt.partition("\n\n---\n")
        label = r"[^:\n]{1,80}: "
    limit = 60_000  # Summarizer.maxCharsPerCall and SummaryChunker.Split
    lines = body.split("\n")
    speech = [{"index": i, "label": m[0], "text": line[m.end():]} for i, line in enumerate(lines)
              if (m := re.match(label, line))]
    for line in respell_segments(None, speech, glossary):
        lines[line["index"]] = line["label"] + line["text"]
    body = "\n".join(lines)
    if phase == "before_split" and budget is not ...:
        if not isinstance(budget, str) or not budget.isdecimal() or len(budget) > 10:
            raise ValueError("Invalid request body")
        hint = glossary_hint(glossary, int(budget), measure=OllamaAdapter.tokens)
    else:
        room = limit if phase == "before_split" else limit - len(body)
        hint = glossary_hint(glossary, room)
    return hint + header + separator + body


if __name__ == "__main__":
    config = Path.home() / ".config/meeting-copilot/config.json"
    entries = interface_preferences(config).get("glossary", [])
    # Binary streams preserve Windows transcript line endings.
    prepared = prepare_summary(sys.stdin.buffer.read().decode("utf-8"), entries, *sys.argv[1:])
    sys.stdout.buffer.write(prepared.encode("utf-8"))
