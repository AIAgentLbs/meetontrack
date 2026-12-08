# MeetOnTrack 0.1.43 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required. Initial setup downloads local
speech models. AI answers are optional and use an AI tool you already have.

- Telegram delivery now works on Windows, through your own bot
  (MEETONTRACK-135). Create a bot with @BotFather, paste its token in Settings,
  open the bot from the link the app shows, press Start and confirm your name.
  Nothing is sent before you confirm. The token is kept with Windows DPAPI.
- Settings: Google search asks for read access when you connect it (Connect
  failed on Windows before), the AI model and speech recognition are at the top
  of Settings, and the CRM money switch is gone (MEETONTRACK-235).
- Reports of back-to-back calls arrive right after each call (MEETONTRACK-237),
  instead of waiting until the last call of the series ended.
- The report's "Суть звонка" and "Следующие шаги" are no longer empty when the
  live notes have nothing for them, a chosen repository that no longer exists
  is skipped, and products and services read off the screen are marked as shown
  on screen (MEETONTRACK-238).
- The other person's name in more calls (MEETONTRACK-197): one calendar invitee
  and one far voice names that voice, and a Zoom tab in the browser titled
  "<name>'s Personal Meeting Room" names the one far voice unless the room is
  yours.
- Teleprompter, first version (MEETONTRACK-234): during a call the Call view can
  show one short phrase to say next, written live by the AI you chose. Off by
  default: turn it on per call with the switch in the Call view. While it is
  on, each new line of the call goes to the AI you chose.
- The hidden app window polls its local service every 15 seconds instead of
  2.5, and delivery status no longer re-reads every past report each time
  (MEETONTRACK-236).

Everything from 0.1.41 is included. The Capture recorder is rebuilt from the
same `windows/` sources (see Build identity). The echo and transcription
changes of the Mac release (MEETONTRACK-236) are in the Mac recorder.

Known: the teleprompter is a first version; its phrases come from the AI you
chose and are not checked against your sources yet. The local web API used by
the MCP server has no per-app sign-in yet (MEETONTRACK-127). The Windows
recorder does not use your AI choice for its own tasks yet (MEETONTRACK-106).
The speech recognition choice from the Mac release is not available on Windows
yet (MEETONTRACK-69).

On 0.1.26 to 0.1.41, use the Install button. Otherwise finish the call and close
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

Application source: `38b5ec03347d5b3757ee1fda1d2fa2a179ae486a`.
Native recorder: built from this repository's `windows/` at `f6e1b9c`, unchanged up to the source
([windows-candidate run 48103528085](https://github.com/AIAgentLbs/meetontrack/actions/runs/48103528085),
`managed.zip` SHA-256 `aaa07448d99e7d46f6af1e50cd6f20a251bb4aed8bbf4654b3167c5c33b1ddfe`).
ZIP SHA-256: `024c59279dcad659bf22f518b342f5f9364c97af976baab5c84c7043d0fbfb73`.
The integrated package version is 0.1.43 (`0.1.43-windows-beta.1`); its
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
