# MeetOnTrack Windows recorder

This directory is the source of MeetOnTrack's Windows recorder
(`MeetingCopilotCapture.exe`, product "MeetOnTrack Capture"). It is derived
from [Amanu](https://github.com/gsamat/amanu) under the MIT license; keep
[LICENSE](LICENSE) and [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) with
it. It moved here on 2026-11-04 from `AIAgentLbs/meetontrack-recorder` (now
archived) at commit `50e7448`, with its history.

[`.github/workflows/windows-candidate.yml`](../.github/workflows/windows-candidate.yml)
runs the recorder tests, builds it, composes the Windows package with
`scripts/windows/package_candidate.py` and checks the installed package.
The macOS recorder lives in [`capture/`](../capture).

For Windows 11 24H2 or later on x64, see the [installation instructions](../INSTALL.md#windows).

## Build and test

Run from `windows/` with the .NET SDK pinned in [global.json](global.json).

For managed-code development:

```powershell
dotnet restore Amanu.Windows.slnx
dotnet build Amanu.Windows.slnx -c Release --no-restore
dotnet test tests\Amanu.Core.Tests\Amanu.Core.Tests.csproj -c Release --no-restore
dotnet test tests\Amanu.Live.Tests\Amanu.Live.Tests.csproj -c Release --no-restore
dotnet run --project src\Amanu.App\Amanu.App.csproj -c Release
```

A managed build alone does not bundle the native transcription runtimes.
The candidate workflow adds them and Python to the Windows ZIP.

Builds, tests, and audio/device checks must run on Windows. Cross-compiling on
macOS or a green CI build does not replace testing the actual Windows recording
flow. The release notes record the checks performed for each shipped version.
