# Integrations: after-call hook, knowledge hub, MCP

What MeetOnTrack offers to your own scripts and tools, and exactly what each one does.

## After-call hook (`on_stop`)

Runs your program once per recorded meeting, after the transcript and summary are written.

- Mac: Settings, Advanced, "Run after each session". A shell command; it gets the meeting folder
  as its only argument (`$1` in a script).
- Windows: Settings, Advanced, "Run after each session". A program and its arguments, one per line;
  `{session}` is replaced with the meeting folder. The program starts in that folder.
- Once per meeting. On Windows the folder's `processing.json` records `hook_ran: true` the moment
  the hook is started; `hook_ran: false` means processing of that meeting has not finished yet (or
  stopped before the hook), not that live analysis did not run.
- It fires also when transcription is off. It is not retried; on Windows a program that fails to
  start is noted in the folder's `transcribe.log`.

## Knowledge hub (call outcome in your notes)

After a call, MeetOnTrack writes the call's outcome next to the client's hub file in your own
knowledge base (`copilot/web/knowledge_hub.py`).

- Which hub: only one that your own memo file or a calendar event you organize names, as a path ending in `.md`
  (`clients/acme/PROFILE.md`) or a GitLab or GitHub blob link to it. The file must exist inside a
  repository or folder you connected in MeetOnTrack. No named hub, or names in two different client
  folders: nothing is written. Other people's invites, and memos the app writes from them, are not read for this.
  A report on hold is not written until you release it. Dated files (`2026-12-10-...md`) are never taken for the hub; when a
  folder has several candidates, `PROFILE.md` wins.
- What is written: one file next to the hub, `<YYYY-MM-DD>-call.md` (a second call that day gets a
  short suffix), and one link line under a `## Звонки` heading in the hub. A call written again
  replaces its own file (it carries a `<!-- meetontrack:<meeting id> -->` marker).
- Git: in a repository only those two files are committed. It is pushed only when the branch has
  an upstream and the working tree has no other uncommitted tracked change; with your own unfinished
  changes it commits and leaves the push to you. A rejected push is retried once after
  `pull --rebase`; a failed rebase is aborted.
- Settings, Knowledge base, "Push call outcomes to the remote repository" (config.json `kb_push`,
  on by default): turned off, the outcome is still committed and the push is left to you.
- A call without a hub found is checked again hourly for 14 days, so a hub named later is picked up.

## MCP server (AI apps read your meetings)

`copilot/web/mcp_server.py`, a stdio MCP server, off until Settings, AI apps, turns on "Let AI apps read
your meetings" (`ai_apps_read: true`). It talks only to the MeetOnTrack running on this computer.

| Tool | What it does |
|---|---|
| `list_meetings` | Meetings, newest first, optional word search |
| `get_meeting` | One meeting: summary, open questions, what was found during the call |
| `get_transcript` | The transcript, one line per remark with `[mm:ss]` |
| `ask` | A question answered from your meetings with sources; `meeting_ids` limits what it reads |

All four only read; none changes a meeting. `ask` runs the AI you chose in MeetOnTrack, so it uses
that AI's account. There is no per-meeting access list: once on, an AI app can read every meeting.
