# Automatic meeting-language recognition

Speech recognition is independent of interface and summary language. On Mac,
Getting started saves the engine, model and language in `stt.choice`.
Migration can copy the old `transcription.language` value. Use `auto` only
with a model that supports language detection. Live recognition requires a
downloaded local model. Nemotron uses the selected language prompt.
Parakeet uses a sliding window. Each input has its own recognizer.

Ending a Nemotron utterance flushes its final words, then resets neural/language state
without unloading the model. `finish()` alone clears tokens but retains that
state. Callback generations reject late results from a closed utterance;
per-channel partial state is cleared so a repeated phrase is not lost.

After a meeting, the web bridge uses the final transcript when it appears,
even if the live JSON has not changed. It checks the recording start time
and skips invalid lines. If it cannot use the file, it keeps the live version.
On Mac, `keep_audio` is off by default. Successful transcription can delete the audio.
Live speaker evidence now carries the first and last actual decoded observation.
Final text inherits a live voice only with unambiguous overlapping evidence;
legacy blocks without an observed end remain unassigned, never extrapolated
across a disabled/stalled recognizer. Original live files are preserved.

## Reproduce locally

Choose a downloaded multilingual model in Getting started. From the repository
root on macOS, run `bash scripts/check-language-switching.sh` with `ffmpeg`,
Swift and the Samantha, Milena and Mónica voices installed. It tests English,
English/Russian switching, and English/Russian/Spanish with and without added
utterance pauses. Use the exact installed Spanish voice name `Mónica`;
`Monica` without the accent produces a different, unsuitable speech fixture on
this Mac. Models are not downloaded by these tests; no real meeting
audio or transcript is added to Git. Fixtures stay in a temporary directory.

These checks are not a guarantee of perfect recognition of arbitrary speech,
noise, accents, overlap or every code-switch. Synthetic speech acceptance is
not a substitute for a consented multilingual real-call acceptance recording.
Provider-specific multilingual cloud behavior has not been certified by local
CoreML tests.

Web regression: `python3 -m unittest discover -s copilot/web -p 'test_*.py' -q`.
Run the Swift tests with `swift test --package-path capture`. The
acceptance script includes the explicit framework/C++ paths required by
this Mac's CLT 6.3.2 installation.
