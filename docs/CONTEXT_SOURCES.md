# Connected context sources

MeetOnTrack connects sources instead of importing individual files. The context
button opens the source chooser; Google account controls remain in Settings.
Git repositories are optional and continue to use the existing project selector.

## Local folders

1. Choose a directory with the native folder picker, or enter its absolute path.
2. Click **Connect folder (read-only)** to authorize retrieval. Merely choosing a
   path does not connect it.
3. Ask about the project during a meeting. The AI proposes search words; the local
   broker searches only connected directories and includes matching paths/lines.
4. Disconnect the source to exclude it from subsequent requests. This resets the
   reasoning thread on the next question without deleting visible chat or files.

The preference file stores folder IDs, names and paths.
Sources remain connected across meetings until removed. Retrieval reads current
files when searching. Search is read-only. Your own memo or calendar event naming a
[knowledge hub](INTEGRATIONS.md#knowledge-hub-call-outcome-in-your-notes)
can also cause MeetOnTrack to write files, commit and push changes.
Relevant excerpts are passed to the configured AI, which may be a cloud service.
A request already sent cannot be recalled by disconnecting its source.

Current limits: ten folders, UTF-8 text/Markdown/CSV/source code, 250 KB per file,
2,000 directory entries, 4 MB read, three-second cooperative search budget, twelve
matching lines of at most 1,200 characters. PDF and Office binaries are not parsed.
Slow filesystem calls can exceed the cooperative deadline; avoid network mounts.
Hidden entries, common generated directories, symlinks and credential-like
filenames are skipped. This is not content-level secret detection: only connect
folders whose contents the AI is allowed to read.

## Google Drive

Google is opt-in; connect/disconnect the account and enable Drive in Settings.
Calendar and Gmail remain independent switches. Search uses your Google OAuth
client or a selected `gws` profile. The AI can propose a query from the question
and transcript. Google receives the query. Matching excerpts can go to the AI.

Up to five search hits are returned. For the first two hits, Google Docs text
excerpts or Google Sheets first-sheet `A1:Z80` values can be read. Other formats,
missing permissions and API failures retain the title/link but are explicitly
labelled metadata-only. Returned excerpts are bounded and do not prove exhaustive
coverage. The AI can use the latest results for up to ten minutes. A new search
or a change of sources clears them. Disconnect does not log out shared `gws`
used for report delivery.

## Install the calendar reader (gws)

Home reads today's and tomorrow's events without changing them. It can also
read your Gmail sender names and addresses to identify you. On Windows or
without a named `gws` profile, grant context access with
[your own Google OAuth client](DELIVERY.md#own-google-oauth-client-advanced-optional)
and skip to step 3.

1. Install `gws` as its [installation guide](https://github.com/googleworkspace/cli#installation)
   describes. With Homebrew the package is `googleworkspace-cli`. The Homebrew
   package named `gws` is a different tool.
2. Sign in with the selected profile (`gws-personal` or `gws-work`).
   MeetOnTrack cannot use a default `gws` login alone.
3. In Settings, open **Google: mail, calendar, files**. Click **Connect Google**
   if needed and tick **Calendar**.

<a id="ru-calendar"></a>
## Программа для чтения календаря (по-русски)

Главный экран показывает события на сегодня и завтра и не меняет их.
Чтобы узнать вас, приложение может прочитать ваши имена и адреса отправителя
в Gmail. Если у вас Windows или нет отдельного профиля `gws`, разрешите чтение
контекста через [свой OAuth-клиент Google](DELIVERY.md#own-google-oauth-client-advanced-optional)
и перейдите к шагу 3.

1. Установите `gws` по [инструкции](https://github.com/googleworkspace/cli#installation).
   Через Homebrew пакет называется `googleworkspace-cli`. Пакет Homebrew с именем `gws` -
   это другая программа.
2. Войдите через выбранный профиль (`gws-personal` или `gws-work`).
   Одного входа в `gws` по умолчанию недостаточно.
3. В настройках откройте **Google: почта, календарь, файлы**. При необходимости
   нажмите **Подключить Google** и отметьте **Календарь**.

## Regression checks

```sh
cd copilot/web
python3 -m unittest test_local_context test_local_context_llm test_context_sources_api test_google_context test_google_llm
cd ../..
node scripts/test-context-sources-ui.cjs
```

All fixtures are synthetic and temporary. Tests cover opt-in, fresh reads,
disconnect, source preservation, symlink/hidden-file exclusion, bounded search,
Google content/error states, LLM prompt integration, HTTP origin validation,
native-picker confirmation semantics, and removal of the upload endpoint.
The JavaScript handler test is not a rendered-browser acceptance test.
