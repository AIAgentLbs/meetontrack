# MeetOnTrack 0.1.51 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

- The window no longer loses the local service during a long call: requests
  the page gave up on used to pile up until nothing answered
  (MEETONTRACK-279).
- Reports go out sooner: with a long history, checking one report re-read
  every past call and could delay sending by tens of minutes (MEETONTRACK-287).
- An automatic recording ends after 5 minutes without call sound instead of
  10. A value you set yourself stays (MEETONTRACK-282).
- A call that starts right after another gets its own recording when the call
  app's sound goes off and comes back (MEETONTRACK-283).
- Zoom: remote speakers take the names shown on their tiles (MEETONTRACK-197).
- Questions from the other side stay readable, and your answers are checked
  against the preparation file during and after the call (MEETONTRACK-194).

Known: with an API-key provider chosen, the recorder's own tasks (the meeting
summary and speaker names) still say they are unavailable on Windows
(MEETONTRACK-259). A cloud transcription that times out fails instead of
falling back to this computer (MEETONTRACK-260).

Everything from [windows-v0.1.50](windows-v0.1.50.md) is included. The Capture
recorder is rebuilt from this revision (see Build identity).

On 0.1.26 to 0.1.50, use the Install button. Otherwise finish the call and close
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

Application source: `1ecb87e35ed58213c6042d0fe504a7871f63bb42`.
Native recorder: built from this repository's `windows/` at the same revision
([windows-candidate run 51148163305](https://github.com/AIAgentLbs/meetontrack/actions/runs/51148163305),
`managed.zip` SHA-256 `71de24b536cee65e76872e2c4004c5b9ad8deb4276ad1f69b8a5ab36912c3324`).
ZIP SHA-256: `eaf8ea0aeee88036f4c0b13798d855a2626daf00248ca288ada72fa6203a47f3`.
The integrated package version is 0.1.51 (`0.1.51-windows-beta.1`); its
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
