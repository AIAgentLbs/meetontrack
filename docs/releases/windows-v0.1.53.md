# MeetOnTrack 0.1.53 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

- Zoom: a one-to-one call lists the two people who were on it. Buttons of the
  open participants panel ("Invite", "Mute All") are no longer read as names,
  cropped text and tags such as "(Guest)" are removed from names, and the name
  the app gave the other voice is joined with the Zoom name, also in older
  recordings when their report is rebuilt (MEETONTRACK-296).
- CRM: the record search in the report also finds people, by first or last
  name, in Latin or Cyrillic letters ("kazakov" finds "Казаков"), and shows up
  to 10 results of each kind. The search field is wide and the "No CRM" button
  sits next to it (MEETONTRACK-294).
- CRM: when the person is not in the CRM yet, "Create in CRM" adds them from
  the report (name, optional e-mail and company) and attaches the call to the
  new record; an e-mail already in the CRM reuses that person (MEETONTRACK-295).

Known: with an API-key provider chosen, the recorder's own tasks (the meeting
summary and speaker names) still say they are unavailable on Windows
(MEETONTRACK-259). A cloud transcription that times out fails instead of
falling back to this computer (MEETONTRACK-260).

Everything from [windows-v0.1.52](windows-v0.1.52.md) is included. The Capture
recorder is rebuilt from this revision (see Build identity).

On 0.1.26 to 0.1.52, use the Install button. Otherwise finish the call and close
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

Application source: `5298e774d1d98a7ab0341e951a651bba5e3a3a01`.
Native recorder: built from this repository's `windows/` at the same revision
([windows-candidate run 51964293581](https://github.com/AIAgentLbs/meetontrack/actions/runs/51964293581),
`managed.zip` SHA-256 `70920bc25496a30332a63afa4cae4d195f3f2b5b259c65deb031813b643af6b8`).
ZIP SHA-256: `1c6d7e85cba53a3842f1000966ca796cb57b57197994e35dcd086d2589b09150`.
The integrated package version is 0.1.53 (`0.1.53-windows-beta.1`); its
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
