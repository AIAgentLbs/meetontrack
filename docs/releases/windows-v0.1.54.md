# MeetOnTrack 0.1.54 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

- Past calls opens over the whole window. Right after a call it used to open
  under that call's screen, squeezed to the bottom; closing it brings the call
  back with an unsaved draft in place (MEETONTRACK-297).
- Calls in a personal Zoom room, Google Meet, Teams or Telemost are named after
  the people on them ("Zoom: Ann Lee — Bob Ray") instead of the window title,
  or by date when no name is known. Older calls get the new names too; your own
  names and calendar titles stay (MEETONTRACK-298).
- CRM: a record picked for one call in your Zoom room is no longer reused for
  every other call in that room (MEETONTRACK-298).
- Much less processor use while no call is being recorded: on a library of 160
  calls the request an open window makes every 2.5 seconds takes about 0.01 s
  instead of 1.4 s of processor time (MEETONTRACK-290).

Known: with an API-key provider chosen, the recorder's own tasks (the meeting
summary and speaker names) still say they are unavailable on Windows
(MEETONTRACK-259). A cloud transcription that times out fails instead of
falling back to this computer (MEETONTRACK-260).

Everything from [windows-v0.1.53](windows-v0.1.53.md) is included. The Capture
recorder is rebuilt from this revision (see Build identity).

On 0.1.26 to 0.1.53, use the Install button. Otherwise finish the call and close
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

Application source: `5db2c0bc8976244c40d4ac5afd1def3229b7e84a`.
Native recorder: built from this repository's `windows/` at the same revision
([windows-candidate run 51997431972](https://github.com/AIAgentLbs/meetontrack/actions/runs/51997431972),
`managed.zip` SHA-256 `fedc4d932ade6276a6ea99bebc00e05d6be0891fe0cffa3c411f652673be83ab`).
ZIP SHA-256: `d15206f405ffc5bc655a4ceb36570fddc4292e4bf95671c4077b8dfca32d3e44`.
The integrated package version is 0.1.54 (`0.1.54-windows-beta.1`); its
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
