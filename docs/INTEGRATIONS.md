# Integrations: after-call hook, knowledge hub, MCP

What MeetOnTrack offers to your own scripts and tools, and exactly what each one does.

## After-call hook (`on_stop`)

Runs your program after processing, even if there is no summary.

- Mac: Settings, Advanced, "Run after each session". A shell command; it gets the meeting folder
  as its last argument (`$1` in a script with no other arguments).
  Transcribing the recording again can run the hook again.
- Windows: Settings, Advanced, "Run after each session". A program and its arguments, one per line;
  `{session}` is replaced with the meeting folder. The program starts in that folder.
- Windows records `hook_ran: true` in `processing.json` before checking for a command
  or starting it. This prevents a second attempt even if the program failed to start.
- Both platforms run the hook when transcription is off. Windows logs a launch
  failure in the folder's `transcribe.log`.

## Knowledge hub (call outcome in your notes)

After a call, MeetOnTrack writes the call's outcome next to the client's hub file in your own
knowledge base (`copilot/web/knowledge_hub.py`).

- Your own memo file or a calendar event you organize must name a `.md` file by a path that includes a folder
  or by a GitLab or GitHub blob link. The file must exist in a connected folder
  or a repository in the catalog, even if it is not selected. No named hub, or names in two different client
  folders: nothing is written. Other people's invites, and memos the app writes from them, are not read for this.
  A report on hold is not written until you release it. Dated files (`2026-12-10-...md`) are never taken for the hub; when a
  folder has several candidates, `PROFILE.md` wins.
- What is written: one file next to the hub, `<YYYY-MM-DD>-call.md` (a second call that day gets a
  short suffix), and one link at the end of the hub. It adds `## Звонки` if missing. A call written again
  replaces its own file (it carries a `<!-- meetontrack:<meeting id> -->` marker).
- If the root contains `.git`, MeetOnTrack commits those two files, including edits
  already in them. A push can include earlier commits on the branch. It requires
  an upstream and no other uncommitted tracked changes. A rejected push is retried once after
  `pull --rebase`; a failed rebase is aborted.
- Settings, Knowledge base, "Push call outcomes to the remote repository" (config.json `kb_push`,
  on by default): turned off, the outcome is still committed and the push is left to you.
- A call without a hub found is checked again hourly for 14 days, so a hub named later is picked up.

## MCP server (AI apps read your meetings)

`copilot/web/mcp_server.py`, a stdio MCP server, off until Settings, AI apps, turns on "Let AI apps read
your meetings" (`ai_apps_read: true`). It talks only to the MeetOnTrack running on this computer.

| Tool | What it does |
|---|---|
| `list_meetings` | Meetings, newest first, optional word search. Default 30, maximum 200 |
| `get_meeting` | One meeting: summary, open questions, what was found during the call |
| `get_transcript` | First 4,000 remarks with `[mm:ss]` |
| `ask` | Answers with sources. A nonempty `meeting_ids` list limits the search |

All four only read; none changes a meeting. `ask` runs the AI you chose in MeetOnTrack, so it uses
that AI's account. There is no per-meeting access list: once on, an AI app can read every meeting.
