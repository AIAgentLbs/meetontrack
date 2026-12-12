# MeetOnTrack 0.1.48 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

- Cloud transcription is easier to follow (MEETONTRACK-254). When cloud
  transcription fails and the app transcribes on this computer instead, it now
  says so. A dropped upload is retried once. A transcription engine that hangs
  is stopped after twice the length of the audio (at least 20 minutes), and the
  meeting is marked failed so the Finish button can run it again.
- Your own OpenAI-compatible server (MEETONTRACK-255): choose "Custom
  (OpenAI-compatible)" in Getting started and enter its base URL, for example
  a local LiteLLM, vLLM or LM Studio. The key is optional.
- Knowledge hub: a switch to commit call notes without pushing them
  (MEETONTRACK-256). Off keeps the commits on this computer.
- Google Drive: the plain transcript (transcript.txt) now goes next to the
  report, and the settings say "Google Drive: report copies" (MEETONTRACK-257).
  Audio is not copied to Drive.

Known: with an API-key provider chosen, the recorder's own tasks (the meeting
summary and speaker names) still say they are unavailable on Windows; on Mac
they work from this version (MEETONTRACK-252). A cloud transcription that times
out fails instead of falling back to this computer.

Everything from [windows-v0.1.47](windows-v0.1.47.md) is included. The Capture
recorder is rebuilt from this revision (see Build identity).

On 0.1.26 to 0.1.47, use the Install button. Otherwise finish the call and close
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

Application source: `88a659a1a55ae9b58f6a9052d9f5126d1e46e8e9`.
Native recorder: built from this repository's `windows/` at the same revision
([windows-candidate run 49037975152](https://github.com/AIAgentLbs/meetontrack/actions/runs/49037975152),
`managed.zip` SHA-256 `5ce477a127a6ea0fb9245c0d0d8bb5086170dc7dabc3cdce557730fc26f31682`).
ZIP SHA-256: `8689935f8728196cb1f2aecd4f4d242fb86b3d357d8ce0fd32f98f0c6cc0ded4`.
The integrated package version is 0.1.48 (`0.1.48-windows-beta.1`); its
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
