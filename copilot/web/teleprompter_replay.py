"""Replay a recorded call through the teleprompter with the AI chosen in the app (MEETONTRACK-234).

    python3 teleprompter_replay.py meeting.json [--context memo.md] [--speed 1] > answers.jsonl

`meeting.json`: any JSON with a `segments` list (timestamp, source microphone|system, text), such as
the live transcript file or an archived meeting. Speed 0 (default) waits for every answer, so no turn
is skipped; speed 1 replays in real time, so slow answers miss turns as they would on a call. Each
output line is one AI answer, shown or not, with its latency, mode and the line it answered; a
summary goes to stderr. The owner marks the answers useful or not (spec: Evaluation).
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

from ai_providers import AIService
import teleprompter
from teleprompter import Teleprompter, _seconds

teleprompter.ON_BY_DEFAULT = True  # a replay measures the teleprompter switched on

# The app's own AI choice; importing the server would open the person's archive and plans.
AI = AIService(Path.home() / ".config/meeting-copilot/config.json",
               os.environ | ({"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"} if os.name != "nt" else {}))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("transcript")
    parser.add_argument("--context", help="a text file with the call's context pack (memo, CRM notes)")
    parser.add_argument("--speed", type=float, default=0)
    args = parser.parse_args()
    data = json.loads(Path(args.transcript).read_text(encoding="utf-8"))
    # A final line exists only once it has been said: released at its end, its start when no end is known.
    done = lambda item: _seconds(item.get("end_timestamp")) or _seconds(item["timestamp"])
    segments = sorted((item for item in data.get("segments") or []
                       if str(item.get("text") or "").strip() and _seconds(item.get("timestamp")) is not None), key=done)
    estimated = sum(not _seconds(item.get("end_timestamp")) for item in segments)
    if estimated:
        print(f"{estimated} of {len(segments)} lines have no end time: released at their start", file=sys.stderr)
    if not segments:
        raise SystemExit("no timed segments")
    context = Path(args.context).read_text(encoding="utf-8") if args.context else ""
    clock = [done(segments[0])]
    prompter = Teleprompter(AI, lambda _: context, clock=lambda: clock[0],
                            log=lambda message: print(message, file=sys.stderr))
    prompter.history_limit = len(segments)
    for index, segment in enumerate(segments):
        at = done(segment)
        if args.speed:
            time.sleep(max(0.0, at - clock[0]) / args.speed)
        clock[0] = at
        prompter.observe({"meeting_id": "replay", "status": "recording",
                          "segments": [{**item, "provisional": False} for item in segments[:index + 1]]})
        if not args.speed:
            prompter.pool.submit(lambda: None).result()
    prompter.pool.submit(lambda: None).result()
    for item in prompter.history:
        print(json.dumps(item, ensure_ascii=False))
    latencies = sorted(item["latency"] for item in prompter.history) or [0]
    print(f"answers {len(prompter.history)}, shown {sum(bool(item.get('show')) for item in prompter.history)}, "
          f"latency p50 {latencies[len(latencies) // 2]} s, p95 {latencies[int(len(latencies) * 0.95)]} s",
          file=sys.stderr)


if __name__ == "__main__":
    main()
