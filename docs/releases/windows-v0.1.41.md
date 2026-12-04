# MeetOnTrack 0.1.41 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required. Initial setup downloads local
speech models. AI answers are optional and use an AI tool you already have.

- A call that you paused or stopped right before the next call started now
  gets its final transcript and report (MEETONTRACK-224). The app finishes
  such a call from its recording once the recording has really ended.
- When Gmail refuses a report's PDF as a virus after accepting the mail (a
  false positive), a report sent to another address now goes out again
  without the PDF, with the Google Drive links, instead of counting as sent
  (MEETONTRACK-225). With your own Google sign-in, a report that could not be
  printed as PDF is now attached as the HTML file it is.
- Ask a question across all your past meetings (MEETONTRACK-215). Past calls ›
  Ask across all meetings answers with numbered sources; each number opens the
  meeting it came from. The AI you chose receives only the matching excerpts.
- AI apps on this computer can read your meetings through a local MCP server
  (MEETONTRACK-214). Off by default and read-only; Settings › AI apps turns it
  on. Such an app may send what it reads to its own online model.
- Each meeting can be saved as a Markdown file in a folder you choose
  (MEETONTRACK-219, Settings › Markdown copy, off by default). A file the app
  did not write is never overwritten, and nothing is deleted there.
- Names in the transcript are spelled the way the meeting knows them from the
  participants, attendees and named speakers (MEETONTRACK-218).

Everything from 0.1.40 is included. The Capture recorder is rebuilt from the
same `windows/` sources (see Build identity). The new call-audio recording and
the summary change of this release (MEETONTRACK-209, 210, 89, 220) are in the
Mac recorder and change nothing on Windows.

Known: the local web API used by the MCP server has no per-app sign-in yet, so
the switch is a consent setting, not an access control. A few calendar sign-in
states are still worded loosely (MEETONTRACK-184). The Windows recorder does
not report per-side audio activity yet, so "heard" relies on the transcript.
The assistant window is a browser window (MEETONTRACK-113). The Windows
recorder does not use your AI choice for its own tasks yet (MEETONTRACK-106).
Telegram delivery cannot be set up on Windows yet (MEETONTRACK-135). Calendar
attendee names do not reach the report yet, and there is no preview of how
recipients will see the report (MEETONTRACK-179, 180). The speech recognition
choice from the Mac release is not available on Windows yet (MEETONTRACK-69).

The calendar is read from Google with your own sign-in and stays on this
computer. The memo, the check after the call and Ask across all meetings send
text only to the AI you chose. The CRM, when set up, receives only the meeting
note.

On 0.1.26 to 0.1.40, use the Install button. Otherwise finish the call and close
Capture before installing or updating:

```powershell
irm https://meetontrack.com/install.ps1 | iex
```

Version 0.1.10 and 0.1.11 do not show this update in the app: the project's
GitHub address changed, and those versions reject release pages at the new
address. Run the command above once. Version 0.1.12 and later check the new
address.

Recordings, model data and settings live outside the versioned app directory.
The installer verifies the package checksum. Nothing installs by itself: the
Install button or the command above starts it.

## Build identity

Application source: `2b0ff4969981f8c0d1c67be5f0fa95d22d6f277e`.
Native recorder: built from this repository's `windows/` at the same revision
([windows-candidate run 47368757258](https://github.com/AIAgentLbs/meetontrack/actions/runs/47368757258),
`managed.zip` SHA-256 `c6d80f686136aede49776cc5615f31c3663034a560a19b8b4315c3692898d111`).
ZIP SHA-256: `1697066ef1f93978607713fa8bf4437f027f8c9b99305cb8fb02a6fdb2cae79a`.
The integrated package version is 0.1.41 (`0.1.41-windows-beta.1`); its
independently versioned native component retains 0.6.6. The web update
checker compares integrated versions.

## Limits

Unsigned technical beta; keep SmartScreen and antivirus enabled. Real-device
audio, permissions, headphone reconnects and installed tray acceptance are not
claimed for this release. This release's changes were checked by tests, not on a real
Windows machine. Test a short call and inspect both sides before relying on a
long recording. Memos and fact checks come from the AI you chose; open the
source before relying on them. Local PDF/Office extraction and optional screen
OCR dependencies are not included. Speaker labels may need correction.
