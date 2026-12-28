"""Replay a recorded call through the teleprompter with the AI chosen in the app (MEETONTRACK-234).

    python3 teleprompter_replay.py meeting.json [--context memo.md] [--speed 1] [--final-delay 1.2] > answers.jsonl

`meeting.json`: any JSON with a `segments` list (timestamp, source microphone|system, text), such as
the live transcript file or an archived meeting. Speed 0 (default) waits for every answer, so no turn
is skipped; speed 1 replays in real time, so slow answers miss turns as they would on a call. Each
output line is one AI answer, shown or not, with its latency, mode and the line it answered; a
summary goes to stderr. The owner marks the answers useful or not (spec: Evaluation).
"""
import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

from ai_providers import AIService
import teleprompter
from teleprompter import Teleprompter, _seconds


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("transcript")
    parser.add_argument("--context", help="a text file with the call's context pack (memo, CRM notes)")
    parser.add_argument("--speed", type=float, default=0)
    parser.add_argument("--final-delay", type=float, default=0, metavar="N",
                        help="delay final lines by N seconds")
    args = parser.parse_args()
    if not math.isfinite(args.final_delay) or args.final_delay < 0:
        parser.error("--final-delay must be finite and nonnegative")
    data = json.loads(Path(args.transcript).read_text(encoding="utf-8"))
    segments = [item for item in data.get("segments") or []
                if str(item.get("text") or "").strip() and _seconds(item.get("timestamp")) is not None]
    # Keep speech on the call clock. Delaying every event equally would never
    # let the next speaker take the floor before a late final (MEETONTRACK-251).
    events = []
    estimated = 0
    for index, item in enumerate(segments):
        start = _seconds(item["timestamp"])
        end = _seconds(item.get("end_timestamp"))
        if end is None:
            estimated += 1
            end = start
        if args.final_delay:
            events.append((start, False, index))
        events.append((max(start, end) + args.final_delay, True, index))
    events.sort()  # Speech starts precede finals at the same instant.
    if estimated:
        print(f"{estimated} of {len(segments)} lines have no end time: released at their start", file=sys.stderr)
    if not segments:
        raise SystemExit("no timed segments")
    context = Path(args.context).read_text(encoding="utf-8") if args.context else ""
    clock = [events[0][0]]
    teleprompter.ON_BY_DEFAULT = True
    env = os.environ | ({"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"} if os.name != "nt" else {})
    ai = AIService(Path.home() / ".config/meeting-copilot/config.json", env)
    prompter = Teleprompter(ai, lambda _: context, clock=lambda: clock[0],
                            log=lambda message: print(message, file=sys.stderr))
    prompter.history_limit = len(segments)
    visible = {}
    for at, final, index in events:
        if args.speed:
            time.sleep(max(0.0, at - clock[0]) / args.speed)
        clock[0] = at
        segment = segments[index]
        if final:
            visible[index] = {**segment, "provisional": False}
        else:
            visible[index] = {"source": segment["source"], "timestamp": segment["timestamp"],
                              "text": "…", "provisional": True}
        prompter.observe({"meeting_id": "replay", "status": "recording",
                          "segments": list(visible.values())})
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
