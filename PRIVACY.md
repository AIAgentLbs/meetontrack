# Privacy

MeetOnTrack keeps your data on your computer unless a feature below sends it out.
The UI listens on the loopback interface only. The app contacts GitHub to check
for a new version; you can turn those checks off.

The app sends no usage statistics unless you sign in to MeetOnTrack Cloud. After
that it sends the app version, Mac or Windows, and events from a fixed list, such
as a finished recording or an error code, never titles, names, text, audio or
file paths. You can turn this off in Settings. The list is in
[cloud_usage.py](copilot/web/cloud_usage.py).

Local transcription keeps audio on the computer. If you choose a cloud speech
provider, call audio is sent to it.

AI features use the AI tool or API provider and the model you chose once in
Getting started; every AI task uses that one choice, and nothing is sent to an
AI before a choice is made. Transcript text, meeting titles, participants, OCR
excerpts and connected-source excerpts may be sent to it for chat and automatic
analysis, and screenshots only when the chosen model accepts images. A model
running in Ollama on this computer keeps that data here; other choices send it
to their cloud service under your own account or API key. A fact check can
search the web for a statement from the call and open the pages it cites.

Reports leave the computer only through the delivery you turn on: email, Google
Drive, Telegram, CRM or MeetOnTrack Cloud. See
[report delivery](docs/DELIVERY.md). Cloud sync is off by default. Once on, it
uploads the report, title, transcript, screenshots and any kept audio of calls
that end after you enable it.

For live English translation, macOS detects the transcript language locally.
Only transcript text detected as neither Russian nor English is sent to the
tool chosen for live translation; raw audio is not sent by this feature. The
original text remains available beside the English translation.

AI apps on this computer (Claude Code, Codex, Cursor and others) can read
meetings, transcripts and summaries through MeetOnTrack's local MCP server only
after the user turns on Settings › AI apps; it is off by default and read-only.
Such an app may send what it reads to its own online model. The switch is a
consent setting, not an access control: the local web API it uses has no
per-app authentication yet, so any program running under the same user account
can already reach it.

Settings › Markdown copy (off by default) writes each meeting's summary, notes
and transcript as a Markdown file into the folder the user picks. If that folder
is synced by Dropbox, Google Drive, iCloud or Obsidian Sync, those services then
receive the meeting text under their own terms. MeetOnTrack never deletes these
files; removing a meeting from MeetOnTrack does not remove its copy.

Repository search is read-only. MeetOnTrack records paths, current branches,
HEAD revisions and working-tree status. The one feature that writes to a
repository is the [knowledge hub](docs/INTEGRATIONS.md#knowledge-hub-call-outcome-in-your-notes):
when your own memo or calendar event names a client's file, the call outcome is
written next to it, committed and, unless you turn that off, pushed.

Before sharing logs or bug reports, remove transcripts, screenshots, participant
details, repository paths and configuration files. Never publish files from
`~/.config/meeting-copilot` or `~/.local/share/meeting-copilot`.
