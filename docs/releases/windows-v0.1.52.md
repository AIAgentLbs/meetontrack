# MeetOnTrack 0.1.52 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

- The app no longer keeps a processor core busy when nothing is recording.
  Every minute it rebuilt old reports that could never be sent; now each is
  checked once (MEETONTRACK-290).
- The silence setting is in seconds: "Stop when there is no sound, sec",
  300 by default. A value saved in minutes is converted (MEETONTRACK-282).
- CRM: when no record matches the call, the report still says so, and a new
  "No CRM" button closes the reminder for a meeting that needs no CRM record,
  such as a webinar (MEETONTRACK-291).

Known: with an API-key provider chosen, the recorder's own tasks (the meeting
summary and speaker names) still say they are unavailable on Windows
(MEETONTRACK-259). A cloud transcription that times out fails instead of
falling back to this computer (MEETONTRACK-260).

Everything from [windows-v0.1.51](windows-v0.1.51.md) is included. The Capture
recorder is rebuilt from this revision (see Build identity).

On 0.1.26 to 0.1.51, use the Install button. Otherwise finish the call and close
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

Application source: `134f6d2c3c6c884b6dfb9654180bbc577232388a`.
Native recorder: built from this repository's `windows/` at the same revision
([windows-candidate run 51549550316](https://github.com/AIAgentLbs/meetontrack/actions/runs/51549550316),
`managed.zip` SHA-256 `77a493b890e5869cfeabbe49f354a793e7473c58bcb59f7d859d20e38008cf19`).
ZIP SHA-256: `93f991c71a37f185824fd2a62e285a5d860b0e69f6f39d088455bb605b6eec3c`.
The integrated package version is 0.1.52 (`0.1.52-windows-beta.1`); its
independently versioned native component retains 0.6.6. The web update
checker compares integrated versions.

## Limits

Unsigned technical beta; keep SmartScreen and antivirus enabled. Real-device
audio, permissions, headphone reconnects and installed tray acceptance are not
claimed for this release; the changes are proven by tests. Test a short call
and inspect both sides before relying on a long recording. Memos and fact
checks come from the AI you chose; open the source before relying on them.
Local PDF/Office extraction and optional screen OCR dependencies are not
included. Speaker labels may need correction.
