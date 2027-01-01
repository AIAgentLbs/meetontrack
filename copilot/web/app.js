const elements = {
  newMeeting: document.querySelector("#new-meeting-button"),
  newMeetingDialog: document.querySelector("#new-meeting-dialog"),
  newMeetingTitle: document.querySelector("#new-meeting-title"),
  newMeetingConfirm: document.querySelector("#new-meeting-confirm"),
  newMeetingCancel: document.querySelector("#new-meeting-cancel"),
  newMeetingError: document.querySelector("#new-meeting-error"),
  newMeetingStatus: document.querySelector("#new-meeting-status"),
  swapPanels: document.querySelector("#swap-panels"),
  transcriptHide: document.querySelector("#transcript-hide"),
  transcriptShow: document.querySelector("#transcript-show"),
  meetingTitle: document.querySelector("#meeting-title"),
  liveStatus: document.querySelector("#live-status"),
  captureStatus: document.querySelector("#capture-status"),
  recognitionNotice: document.querySelector("#recognition-notice"),
  recognitionNoticeText: document.querySelector("#recognition-notice-text"),
  recognitionResume: document.querySelector("#recognition-resume"),
  repoStatus: document.querySelector("#repo-button"),
  archiveButton: document.querySelector("#archive-button"),
  deliveryAlert: document.querySelector("#delivery-alert"),
  deliverySummary: document.querySelector("#delivery-summary"),
  deliveryChannels: document.querySelector("#delivery-channels"),
  deliveryUndelivered: document.querySelector("#delivery-undelivered"),
  deliveryNotice: document.querySelector("#delivery-notice"),
  deliveryNoticeText: document.querySelector("#delivery-notice-text"),
  deliveryNoticeDetails: document.querySelector("#delivery-notice-details"),
  deliveryNoticeDismiss: document.querySelector("#delivery-notice-dismiss"),
  archiveDialog: document.querySelector("#archive-dialog"),
  archiveDescription: document.querySelector("#archive-description"),
  archiveClose: document.querySelector("#archive-close"),
  archiveList: document.querySelector("#archive-list"),
  archiveSearch: document.querySelector("#archive-search"),
  archiveDetail: document.querySelector("#archive-detail"),
  transcriptMeta: document.querySelector("#transcript-meta"),
  transcript: document.querySelector("#transcript"),
  frames: document.querySelector("#frames"),
  framesGrid: document.querySelector("#frames-grid"),
  frameCount: document.querySelector("#frame-count"),
  frameStatus: document.querySelector("#frame-status"),
  captureFrame: document.querySelector("#capture-frame"),
  copyDialog: document.querySelector("#copy-dialog"),
  speakerEdit: document.querySelector("#speaker-edit"),
  speakerDialog: document.querySelector("#speaker-dialog"),
  speakerEditClose: document.querySelector("#speaker-edit-close"),
  speakerNameList: document.querySelector("#speaker-name-list"),
  speakerUtteranceList: document.querySelector("#speaker-utterance-list"),
  speakerEditHelp: document.querySelector("#speaker-edit-help"),
  speakerEditStatus: document.querySelector("#speaker-edit-status"),
  speakerSelectionCount: document.querySelector("#speaker-selection-count"),
  speakerAssignmentTarget: document.querySelector("#speaker-assignment-target"),
  speakerAssignmentName: document.querySelector("#speaker-assignment-name"),
  speakerAssignmentSave: document.querySelector("#speaker-assignment-save"),
  speakerSelectPending: document.querySelector("#speaker-select-pending"),
  speakerSelectClear: document.querySelector("#speaker-select-clear"),
  translationJump: document.querySelector("#translation-jump"),
  chat: document.querySelector("#chat"),
  chatLatest: document.querySelector("#chat-latest"),
  welcome: document.querySelector("#welcome"),
  form: document.querySelector("#chat-form"),
  question: document.querySelector("#question"),
  send: document.querySelector("#send-button"),
  note: document.querySelector("#note-button"),
  help: document.querySelector("#composer-help"),
  journal: document.querySelector("#journal"),
  callPlan: document.querySelector("#call-plan"),
  callBoard: document.querySelector("#call-board"),
  callPlanTab: document.querySelector("#call-plan-tab"),
  callPlanCount: document.querySelector("#call-plan-count"),
  callScript: document.querySelector("#call-script"),
  callScriptTab: document.querySelector("#call-script-tab"),
  callScriptCount: document.querySelector("#call-script-count"),
  journalList: document.querySelector("#journal-list"),
  journalCounts: {
    notes: document.querySelector("#notes-count"),
    entities: document.querySelector("#entities-count"),
  },
  repoDialog: document.querySelector("#repo-dialog"),
  projectDialog: document.querySelector("#project-dialog"),
  projectClose: document.querySelector("#project-close"),
  projectHelp: document.querySelector("#project-help"),
  projectOptions: document.querySelector("#project-options"),
  projectEditRepos: document.querySelector("#project-edit-repos"),
  repoSearch: document.querySelector("#repo-search"),
  repoList: document.querySelector("#repo-list"),
  repoSelectionCount: document.querySelector("#repo-selection-count"),
  repoSave: document.querySelector("#repo-save"),
  repoHelp: document.querySelector("#repo-help"),
};

const translations = {
  ru: {
    "home.title": "Ближайшие встречи",
    "home.today": "Сегодня, {date}",
    "home.tomorrow": "Завтра, {date}",
    "home.in_minutes": "через {n} мин",
    "home.in_hours": "через {h} ч {m} мин",
    "home.in_hours_whole": "через {h} ч",
    "home.now": "идет сейчас",
    "home.goal": "Цель:",
    "home.sources.one": "Откуда это: {n} источник",
    "home.sources.few": "Откуда это: {n} источника",
    "home.sources.many": "Откуда это: {n} источников",
    "home.sources.other": "Откуда это: {n} источника",
    "home.open_memo": "Открыть мемо",
    "home.call_link": "Перейти в звонок",
    "home.skip": "Не записывать этот звонок",
    "home.skipped": "Этот звонок не будет записан",
    "home.unskip": "Вернуть",
    "home.preparing_since": "Мемо готовится с {time},",
    "home.preparing_note": "обычно 2-3 минуты. Появится здесь само.",
    "home.preparing": "Мемо готовится,",
    "home.preparing_late": "дольше обычного. Появится здесь само.",
    "home.nothing_found": "О собеседнике в ваших источниках пока ничего нет.",
    "home.add_contact": "Добавить контакт",
    "home.add_contact_to": "Куда добавить людей из приглашения:",
    "home.contact_dest.crm": "CRM {label}, с компанией по домену почты",
    "home.contact_dest.folder": "Папка {path}, карточкой как у остальных контактов",
    "home.contact_done": "добавлено",
    "home.contact_failed": "не получилось",
    "home.add_contact_partial": "Добавилось не везде. Повторить можно только там, где не получилось.",
    "home.memo_refresh_failed": "Контакты добавлены, но памятку не удалось написать заново.",
    "home.retry_memo": "Написать памятку заново",
    "home.add_contact_retry": "Повторить",
    "home.add_contact_changed": "Подключения изменились. Проверьте, куда добавить, и подтвердите еще раз.",
    "home.add_contact_name": "Имя и фамилия для {email}",
    "home.add_contact_confirm": "Добавить",
    "home.add_contact_failed": "Не получилось добавить. Проверьте подключение CRM или папки и попробуйте еще раз.",
    "home.connect_folder": "Подключить папку",
    "home.failed": "Мемо не получилось: {reason}.",
    "home.reason.ai_no_answer": "ИИ не ответил",
    "home.reason.ai_needs_choice": "не выбран ИИ",
    "home.reason.timeout": "ИИ не успел",
    "home.reason.error": "ошибка при подготовке",
    "home.retry_at": "Ничего делать не нужно, попробуем снова в {time}.",
    "home.retry": "Повторить",
    "home.stale": "Не удалось обновить звонки, показаны данные на {time}.",
    "home.retry_now": "Повторить сейчас",
    "home.choose_ai": "Выбрать ИИ",
    "home.action_failed": "Не получилось. Попробуйте еще раз.",
    "home.cannot_skip": "Программа записи не умеет пропускать звонок. Обновите приложение.",
    "home.recording_active": "Сейчас идет запись. Остановите ее, чтобы не записывать звонок.",
    "home.more_people": "и еще {n}",
    "home.tool_title": "Нет программы для чтения календаря",
    "home.tool_text": "Чтобы читать Google Календарь, нужна программа gws от Google.",
    "home.tool_link": "Как ее установить",
    "home.check_again": "Проверить снова",
    "home.calendar_off_title": "Календарь не подключен",
    "home.calendar_off_text": "Звонки и мемо появятся после подключения.",
    "home.calendar_connect": "Подключить календарь",
    "home.empty_title": "Больше звонков сегодня и завтра нет",
    "home.empty_text_wide": "Прошедшие звонки - вверху.",
    "home.empty_text_narrow": "Прошедшие звонки - в меню.",
    "home.load_failed_title": "Не удалось загрузить звонки",
    "home.load_failed_text": "Попробуем снова через минуту или нажмите Повторить.",
    "call.ask": "Спросите",
    "call.say": "Скажите",
    "call.clarify": "Уточните",
    "call.asks": "{name} спрашивает",
    "call.asks_plain": "Собеседник спрашивает",
    "call.answer": "Ответьте",
    "call.own": "Ответ на ваш вопрос",
    "call.just_now": "только что",
    "call.min_ago": "{n}\u00a0мин назад",
    "call.for_sec": "{n}\u00a0сек",
    "call.for_min": "{n}\u00a0мин",
    "call.from_memo": "Из подготовки, вопрос {n}",
    "call.source": "Источник: {text}",
    "call.said": "{name}: {quote}",
    "call.per": "По {source}",
    "call.board_details": "Источник",
    "call.where": "Откуда это",
    "call.where_hide": "Свернуть",
    "call.heard_wait": "Готовлю ответ, обычно это несколько секунд.",
    "call.heard_later": "Ответ появится позже: первые минуты автоматической записи ИИ не разбирает.",
    "call.waiting_heard": "Слушаю разговор. Подсказка появится здесь, когда будет что сказать или спросить.",
    "call.waiting": "Запись идет. Подсказка появится здесь, когда будет что сказать или спросить.",
    "call.stopped": "Запись остановлена.",
    "call.saved": "Запись сохранена.",
    "call.stopped_until": "Через {time} можно будет открыть итоги, до тех пор запись можно продолжить.",
    "call.open_results": "Открыть итоги звонка",
    "call.board_mine": "Спросить у собеседника",
    "call.board_incoming": "Вопросы к вам",
    "call.board_empty_incoming": "Здесь появятся вопросы собеседника из расшифровки.",
    "call.transcript_empty": "Жду расшифровку",
    "call.transcript_failed": "Не удалось обновить расшифровку",
    "call.ask_waiting": "Один вопрос уже ждет ответа.",
    "call.ask_changed": "Вопрос не отправлен: звонок сменился.",
    "call.return_question": "Вернуть вопрос",
    "call.no_source": "Без источника - проверьте, прежде чем обещать",
    "call.stop_pending": "Запись на паузе. Подсказок по этому звонку больше не будет.",
    "call.waiting_help": "Свой вопрос можно задать внизу. Весь разговор текстом в «Расшифровке», вопросы и риски на «Доске».",
    "call.paused": "Подсказки на паузе: ИИ не ответил.",
    "call.prompt": "Скажите",
    "call.prompter": "Телесуфлер",
    "call.prompter_note": "ИИ получает реплики звонка и подсказывает, что сказать дальше.",
    "memo.tab": "Мемо",
    "memo.note": "цель, вопросы и риски",
    "memo.more": "Еще",
    "call.paused_retry": "Запись идет, следующая попытка через {n}\u00a0мин.",
    "call.paused_next": "Запись идет, следующая попытка будет со следующим анализом.",
    "call.other_lost": "Собеседника не слышно {time}",
    "call.other_lost_now": "Собеседника не слышно",
    "call.other_lost_text": "Вас слышно. Когда звук вернется, подсказки пойдут снова.",
    "call.you_lost": "Вас не слышно {time}",
    "call.you_lost_now": "Вас не слышно",
    "call.you_lost_text": "Собеседника слышно. Ваши слова не попадут в расшифровку, пока микрофон не заработает.",
    "action.sound_output": "Выбрать, откуда слушать звонок",
    "call.earlier": "Прошлые подсказки ({n})",
    "call.earlier_hide": "Скрыть прошлые подсказки",
    "call.transcript": "Расшифровка",
    "call.board": "Доска",
    "call.board_note": "вопросы, риски и проверка фактов",
    "call.transcript_note": "весь разговор текстом",
    "call.more": "Еще",
    "call.ask_placeholder": "Спросить про звонок",
    "call.ask_label": "Вопрос про этот звонок",
    "call.send": "Отправить",
    "call.open_chat": "Все вопросы и ответы",
    "call.back": "Вернуться к звонку",
    "call.check_ai": "Проверить ИИ в настройках",
    "call.you": "Вы",
    "call.other": "Собеседник",
    "call.heard": "слышно",
    "call.not_heard": "не слышно",
    "call.checking": "проверяю",
    "call.last_phrase": "{who}: {text}",
    "meeting.connecting": "Подключение к записи...",
    "status.checking": "Проверка",
    "shell.home": "Главная",
    "shell.past_calls": "Прошедшие звонки",
    "shell.menu": "Меню",
    "shell.settings": "Настройки",
    "shell.settings_note": "ИИ, распознавание речи, источники, куда отправлять отчет",
    "shell.sources": "Папки с файлами",
    "shell.sources_note": "на компьютере и в Google Диске",
    "shell.getting_started": "Начало работы",
    "shell.updates": "Обновления",
    "shell.notes": "Заметки к звонку «{title}»",
    "shell.notes_note": "ваш текст, который учтут подсказки",
    "shell.keys": "Клавиши",
    "shell.key.memo": "Открыть мемо следующего звонка",
    "shell.key.join": "Перейти в звонок",
    "shell.key.skip": "Не записывать следующий звонок",
    "status.waiting": "Запись включится сама, когда начнется звонок",
    "status.waiting_at": "Ждет звонка в {time}, запись включится сама",
    "status.waiting_tomorrow_at": "Ждет звонка завтра в {time}, запись включится сама",
    "status.waiting_tomorrow_at_manual": "Ждет звонка завтра в {time}",
    "status.waiting_manual": "Ждет звонка",
    "status.disconnected": "Нет связи с MeetOnTrack, пробуем снова",
    "status.waiting_at_manual": "Ждет звонка в {time}",
    "status.recording": "Запись",
    "status.mic_missing": "Нет доступа к микрофону: запись в {time} не включится",
    "status.mic_missing_mac": "Нет доступа к микрофону: ваш голос в звонке в {time} не запишется",
    "status.call_audio_missing": "Нет доступа к звуку звонка: запись в {time} будет без собеседника",
    "status.not_recording": "Запись не идет: {reason}",
    "status.reason.mic": "нет доступа к микрофону",
    "status.reason.recorder": "программа записи не запущена",
    "status.reason.not_detected": "звонок не замечен",
    "status.reason.paused": "запись на паузе",
    "status.reason.stalled": "звук перестал записываться",
    "status.reason.stale": "нет свежих данных от программы записи",
    "action.back_to_call": "Вернуться к текущему звонку",
    "action.start": "Начать запись",
    "action.open_mic": "Открыть настройки микрофона",
    "action.open_call_audio": "Открыть настройки записи звука",
    "action.open_recorder": "Открыть программу записи",
    "action.how_to_fix": "Как исправить",
    "action.stop": "Остановить запись",
    "action.stop_short": "Остановить",
    "action.resume": "Продолжить запись",
    "action.resume_short": "Продолжить",
    "status.stopped": "Остановлено {time}",
    "status.stopped_final": "Запись остановлена.",
    "status.left": "еще {n}\u00a0сек",
    "status.error.meeting_changed": "Звонок уже сменился, обновите страницу",
    "status.error.too_late": "Запись уже остановлена",
    "status.error.stop_failed": "Запись не остановилась, откройте программу записи",
    "status.error.recorder_outdated": "Запись не остановилась. Обновите программу записи",
    "status.error.resume_failed": "Запись не продолжилась, откройте программу записи",
    "language.label": "Язык интерфейса",
    "owner.label": "Ваше имя",
    "common.save": "Сохранить",
    "common.saved": "Сохранено.",
    "glossary.heading": "Словарь имен и названий",
    "glossary.name": "Имя или название",
    "glossary.mishearings": "Ошибочные варианты распознавания",
    "glossary.add": "Добавить имя или название",
    "glossary.help": "Укажите слова, которые распознаются неправильно.",
    "owner.hint": "Так подписываются ваши реплики. Сначала берется из имен вашей почты Google, можно поменять.",
    "aria.transcript_view": "Вид левой панели",
    "aria.workspace_filter": "Чат и сигналы встречи",
    "nav.swap_panels": "Поменять панели",
    "common.close": "Закрыть",
    "common.cancel": "Отмена",
    "transcript.heading": "Расшифровка",
    "transcript.loading": "Получаю последние реплики",
    "transcript.tab": "Расшифровка",
    "transcript.copy": "Копировать диалог",
    "transcript.hide": "Скрыть",
    "transcript.hide_label": "Скрыть расшифровку",
    "transcript.show": "Показать расшифровку",
    "transcript.copied": "Диалог скопирован",
    "transcript.copy_empty": "Нет реплик для копирования",
    "transcript.copy_failed": "Не удалось скопировать",
    "transcript.translation_jump": "EN: {count} · к последнему",
    "transcript.translation_hint": "Последний перевод: {time}. Новые реплики на английском не переводятся.",
    "transcript.translation_needs_ai": "EN: выберите ИИ для перевода в разделе «Начать работу»",
    "frames.tab": "Кадры",
    "speakers.open": "Изменить имена",
    "speakers.title": "Участники и реплики",
    "speakers.help": "Имя меняется во всей встрече. Если два голоса слиплись, выберите реплики и назначьте участника.",
    "speakers.rename_title": "Переименовать во всей встрече",
    "speakers.assign_title": "Исправить, кто говорит",
    "speakers.select_pending": "Выбрать неразмеченные",
    "speakers.clear_selection": "Снять выбор",
    "speakers.selected": "Выбрано: {count}",
    "speakers.target": "Кто говорит",
    "speakers.new_name": "Или новое имя",
    "speakers.assign": "Назначить выбранным",
    "speakers.rename": "Переименовать все",
    "speakers.saved": "Сохранено. Имена обновлены в расшифровке и архиве; отчет обновится автоматически.",
    "speakers.pending": "Разметить",
    "speakers.edit_hint": "Нажмите, чтобы переименовать спикера или изменить автора реплики",
    "speaker.me": "Я",
    "transcript.capture_lost": "Потеря аудио",
    "transcript.capture_lost_hint": "Звук звонка пропал из записи. Речь собеседников на этом участке не записана.",
    "transcript.other_lost": "Звук собеседников не поступает в запись с {time}",
    "speaker.others": "Остальные",
    "transcript.empty_title": "Жду расшифровку",
    "transcript.empty_text": "MeetOnTrack передает локальную расшифровку примерно раз в секунду.",
    "frames.local_note": "Кадры хранятся только локально вместе с записью.",
    "frames.capture": "Снять кадр сейчас",
    "frames.armed": "Съемка готова.",
    "frames.ok": "Последний кадр: {time}.",
    "frames.error": "Ошибка съемки: {error}",
    "copilot.heading": "Карта звонка и помощник",
    "view.chat": "Чат",
    "plan.tab": "Подготовка",
    "script.tab": "Скрипт",
    "script.note": "что сказать и что уже сказано",
    "script.pitch": "Питч: здесь больше говорите вы. Идите по шагам.",
    "script.listen": "Больше слушайте: пусть говорит собеседник. Ваши реплики короткие.",
    "script.file": "Ваш скрипт из файла подготовки.",
    "script.progress": "Сказано: {said} из {total}",
    "script.delay": "Отметки ставятся по вашему микрофону, с задержкой живой расшифровки.",
    "script.said": "сказано",
    "script.partly": "сказано частично",
    "script.skipped": "пропущено",
    "script.unsaid": "не сказано",
    "script.next": "следующий шаг",
    "plan.links": "Источники",
    "plan.memo": "Мемо перед встречей",
    "plan.talk_track": "Шпаргалка ведущего",
    "plan.memo_open": "Открыть документ мемо",
    "plan.unscheduled": "Подготовка без события в календаре",
    "plan.question": "Вопросы",
    "plan.risk": "Риски",
    "plan.objection": "Возражения",
    "plan.evidence": "Из разговора: {quote}",
    "plan.tentative": "Подобрано по времени. Проверьте, что это нужная встреча.",
    "plan.calendar": "Подобрано по событию календаря. Проверьте, что это нужная встреча.",
    "plan.source": "Подготовка из {source}",
    "plan.score": "Пунктов закрыто: {resolved} из {total} · уточнить: {clarify}",
    "plan.group_score": "{label}: {resolved}/{total}",
    "plan.question.open": "Без ответа",
    "plan.question.resolved": "Ответ получен",
    "plan.question.clarify": "Уточнить ответ",
    "plan.risk.open": "Риск открыт",
    "plan.risk.resolved": "Риск снят",
    "plan.risk.clarify": "Риск уточнен",
    "plan.objection.open": "Не отработано",
    "plan.objection.resolved": "Отработано",
    "plan.objection.clarify": "Нужны детали",
    "welcome.title": "Спросите по ходу разговора",
    "welcome.text": "Ответ будет проверен по локальным источникам. Репозитории открываются только для чтения.",
    "suggestion.latest": "Что они только что сказали?",
    "suggestion.repos": "Проверь это по репозиториям",
    "suggestion.history": "Что мы решали раньше?",
    "suggestion.challenge": "Что здесь стоит оспорить?",
    "journal.notes": "Мои заметки",
    "journal.entities": "Ссылки и сервисы",
    "composer.label": "Вопрос или заметка к текущему созвону",
    "composer.placeholder": "Спросите MeetOnTrack или запишите мысль по ходу разговора.",
    "composer.ask": "Спросить",
    "composer.help": "Enter спрашивает · ⌘Enter сохраняет заметку · Shift+Enter переносит строку",
    "repos.title": "Репозитории для контекста",
    "repos.description": "Выберите до 15 уже клонированных GitHub/GitLab-репозиториев. Файлы и Git остаются только для чтения.",
    "repos.search": "Имя, путь или remote URL",
    "repos.help": "Список берется из локального каталога — клонирования и сетевых Git-команд нет.",
    "repos.save": "Сохранить набор",
    "note.button": "Сохранить заметку",
    "age.none": "нет реплик",
    "age.now": "только что",
    "age.seconds": "{value} сек назад",
    "age.minutes": "{value} мин назад",
    "age.hours": "{value} ч назад",
    "status.waiting_recording": "Ожидание записи",
    "status.live": "Расшифровка идет",
    "status.finished": "Созвон завершен · контекст сохранен",
    "status.model_loading": "Загрузка модели",
    "status.unavailable": "Live-расшифровка выключена",
    "status.overloaded": "Live-расшифровка перегружена",
    "status.no_fresh": "Нет свежих реплик",
    "transcript.overloaded_meta": "Расшифровка отстает. Последняя реплика: {age}",
    "transcript.latest_meta": "Последняя реплика: {age}",
    "transcript.failed": "Не удалось обновить расшифровку",
    "speaker.name_hint": "Имя определено по активной рамке Zoom",
    "speaker.window_hint": "Имя из окна звонка",
    "frames.empty_title": "Кадров пока нет",
    "frames.empty_text": "Во время Zoom MeetOnTrack сохраняет окно примерно раз в 15 секунд.",
    "frames.alt_speaker": "Кадр Zoom, говорит {speaker}",
    "frames.alt": "Кадр Zoom",
    "frames.speaker_unknown": "Спикер не определен",
    "message.you": "Вы",
    "message.note": "Ваша заметка",
    "message.thinking": "Ищу в расшифровке и репозиториях",
    "message.latest": "К последнему ответу",
    "speaker.voice": "Собеседник {value}",
    "speaker.voice_hint": "Голос различен локально по аудио; имя появится, когда Zoom покажет активного участника",
    "provider.other": "Другой Git remote",
    "repos.selected": "Выбраны · {count}",
    "repos.empty": "Ничего не найдено в локальном каталоге",
    "repos.selection_count": "{count} из {max}",
    "repos.loading": "Загружаю локальный каталог…",
    "repos.loaded": "Выбранные закреплены сверху. GitLab git.aiagentlbs.com: {count}. Никакого pull/fetch/clone не выполняется.",
    "repos.saving": "Сохраняю локальный набор…",
    "journal.empty_title": "Журнал пока пуст",
    "journal.empty_text": "Вопросы и важные блоки из ответов MeetOnTrack появятся здесь автоматически.",
    "journal.anchor_title": "Перейти к ближайшей реплике",
    "traffic.red": "Красный: риск или противоречие",
    "traffic.yellow": "Желтый: открытый вопрос",
    "traffic.green": "Зеленый: решение или обязательство",
    "meeting.no_title": "Без названия",
    "meeting_chat.participant": "Участник",
    "project.all_hint": "Проект не выбран. MeetOnTrack ищет по всем выбранным репозиториям.",
    "project.manual_hint": "Вы выбрали контекст только для этой встречи.",
    "project.auto_hint": "Проект определен по названию или репликам. Вы можете изменить выбор.",
    "project.choose_title": "Папки с файлами",
    "project.choose_description": "Подключите папки на компьютере или Google Диск: в них MeetOnTrack ищет, что известно о собеседнике и теме звонка.",
    "project.loading": "Загружаю варианты…",
    "project.choose_help": "Сейчас поиск идет по {count}. Можно оставить как есть или сузить контекст.",
    "project.no_meeting": "Проект для звонка можно выбрать, когда идет запись. Папки подключаются в любое время.",
    "project.group_modes": "Режим поиска",
    "project.group_projects": "Проекты",
    "project.group_repositories": "Отдельные репозитории",
    "project.auto": "Автоматически",
    "project.auto_detail": "Если проект не распознан — поиск по всем выбранным.",
    "project.all": "Все выбранные репозитории",
    "project.all_detail": "Искать по {count} без привязки к проекту.",
    "project.only_repo": "Только {name}",
    "project.selected": "Выбрано",
    "project.local_note": "Папки и Google Диск подключаются отдельно. Git-репозитории необязательны.",
    "project.edit_repos": "Изменить набор репозиториев",
    "project.saving": "Сохраняю выбор…",
    "ui.disconnected": "UI отключен",
    "error.unreachable": "MeetOnTrack не отвечает. Проверьте, что приложение запущено, и обновите страницу.",
    "error.generic": "Не получилось. Повторите через минуту; если не помогает, перезапустите MeetOnTrack.",
    "error.transcript": "Расшифровка пока недоступна. MeetOnTrack пробует снова автоматически.",
    "error.AI_LIMIT": "Лимит аккаунта ИИ исчерпан. Проверьте тариф или дождитесь сброса лимита, затем повторите запрос. Запись звука работает независимо.",
    "error.AI_BUSY": "Сервис ИИ сейчас перегружен и временно отклоняет запросы. Это не лимит вашего тарифа. Повторите через минуту. Запись звука работает независимо.",
    "error.AI_LOGIN": "Нужно войти в выбранный инструмент ИИ и повторить проверку. Запись звука работает независимо.",
    "error.AI_UPDATE": "Инструмент ИИ устарел для выбранной модели. Обновите его или выберите другую модель, затем снова проверьте ИИ. Запись звука работает независимо.",
    "error.AI_MODEL": "Провайдер ИИ отклонил выбранную модель. Возможно, ваш тариф ее не включает. Выберите другую модель в разделе «Начать работу». Запись звука работает независимо.",
    "error.AI_MISSING": "Выбранный инструмент ИИ не установлен. Установите его и войдите или выберите другой. Для локальной записи и расшифровки ИИ не нужен.",
    "error.AI_CHOICE": "Для этой задачи не выбраны инструмент и модель ИИ. Выберите их в разделе «Начать работу» и повторите. Запись звука работает независимо.",
    "error.AI_NETWORK": "ИИ не ответил. Проверьте интернет и повторите запрос. Запись звука работает независимо.",
    "error.AI_SANDBOX": "Codex отказался читать файлы: в этой учетной записи Windows он не может ограничить чтение выбранными папками. Откройте Codex в терминале, введите /setup-default-sandbox и один раз подтвердите запрос администратора, затем снова проверьте ИИ. Остальные задачи ИИ работают и без этого.",
    "error.AI_FAILED": "Запрос к ИИ завершился ошибкой. Проверьте доступ в разделе «Начать работу», затем повторите вопрос.",
    "error.AI_UNAVAILABLE": "Выбранный ИИ сейчас недоступен. Откройте «Начать работу» и проверьте ИИ.",
    "help.ai": "ИИ проверяет стенограмму и локальные источники",
    "note.saving": "Сохраняю заметку локально",
    "note.current": "текущий момент",
    "note.saved": "Заметка сохранена @ {time}",
    "analysis.searching": "Ищу важные сигналы",
    "analysis.checking": "Проверяю новые реплики",
    "frames.capturing": "Снимаю…",
    "archive.title": "Архив встреч",
    "archive.description": "Стенограммы, заметки, чат, кадры и отчеты хранятся локально.",
    "archive.count_description": "Записей: {count} · сгруппированы по дням. Материалы хранятся локально.",
    "archive.unknown_day": "Дата не указана",
    "archive.copy_dialog": "Копировать диалог",
    "archive.select_title": "Выберите встречу",
    "archive.select_text": "Здесь появятся ее материалы и готовые отчеты.",
    "archive.empty": "Записей пока нет",
    "archive.utterances": "реплик",
    "archive.notes": "заметок",
    "archive.frames": "кадров",
    "archive.no_transcript": "Стенограмма для этой старой записи не была сохранена.",
    "archive.summary": "Заметки и саммари",
    "archive.transcript": "Стенограмма",
    "archive.screenshots": "Скриншоты",
    "archive.meeting_chat": "Чат встречи",
    "archive.report": "Отчет",
    "archive.generate": "Сформировать HTML и PDF",
    "archive.generating": "Формирую отчет…",
    "archive.open_html": "Открыть HTML",
    "archive.open_pdf": "Открыть PDF",
    "archive.drive_folder": "Папка на Google Диске",
    "archive.drive_pdf": "PDF на Google Диске",
  },
  en: {
    "home.title": "Upcoming meetings",
    "home.today": "Today, {date}",
    "home.tomorrow": "Tomorrow, {date}",
    "home.in_minutes": "in {n} min",
    "home.in_hours": "in {h} h {m} min",
    "home.in_hours_whole": "in {h} h",
    "home.now": "on now",
    "home.goal": "Goal:",
    "home.sources.one": "Where this comes from: {n} source",
    "home.sources.few": "Where this comes from: {n} sources",
    "home.sources.many": "Where this comes from: {n} sources",
    "home.sources.other": "Where this comes from: {n} sources",
    "home.open_memo": "Open memo",
    "home.call_link": "Join the call",
    "home.skip": "Do not record this call",
    "home.skipped": "This call will not be recorded",
    "home.unskip": "Undo",
    "home.preparing_since": "Memo in progress since {time},",
    "home.preparing_note": "usually 2-3 minutes. It will appear here by itself.",
    "home.preparing": "Memo in progress,",
    "home.preparing_late": "longer than usual. It will appear here by itself.",
    "home.nothing_found": "Nothing about this contact in your sources yet.",
    "home.add_contact": "Add contact",
    "home.add_contact_to": "Where the people from the invite go:",
    "home.contact_dest.crm": "CRM {label}, with their company by e-mail domain",
    "home.contact_dest.folder": "Folder {path}, as a card like the other contacts there",
    "home.contact_done": "added",
    "home.contact_failed": "failed",
    "home.add_contact_partial": "Not added everywhere. You can retry only where it failed.",
    "home.memo_refresh_failed": "The contacts are added, but the memo could not be written again.",
    "home.retry_memo": "Write the memo again",
    "home.add_contact_retry": "Retry",
    "home.add_contact_changed": "What is connected has changed. Check where to add and confirm again.",
    "home.add_contact_name": "First and last name for {email}",
    "home.add_contact_confirm": "Add",
    "home.add_contact_failed": "Could not add them. Check the CRM or folder connection and try again.",
    "home.connect_folder": "Connect a folder",
    "home.failed": "Memo not ready: {reason}.",
    "home.reason.ai_no_answer": "the AI did not answer",
    "home.reason.ai_needs_choice": "no AI is chosen",
    "home.reason.timeout": "the AI ran out of time",
    "home.reason.error": "something went wrong",
    "home.retry_at": "Nothing to do, we will try again at {time}.",
    "home.retry": "Retry",
    "home.stale": "Could not refresh your calls, showing them as of {time}.",
    "home.retry_now": "Retry now",
    "home.choose_ai": "Choose the AI",
    "home.action_failed": "That did not work. Try again.",
    "home.cannot_skip": "The recorder cannot skip a call. Update the app.",
    "home.recording_active": "A recording is in progress. Stop it first to skip this call.",
    "home.more_people": "and {n} more",
    "home.tool_title": "The calendar reader is not installed",
    "home.tool_text": "To read Google Calendar, MeetOnTrack needs gws, a program from Google.",
    "home.tool_link": "How to install it",
    "home.check_again": "Check again",
    "home.calendar_off_title": "The calendar is not connected",
    "home.calendar_off_text": "Calls and memos appear once it is connected.",
    "home.calendar_connect": "Connect the calendar",
    "home.empty_title": "No more calls today or tomorrow",
    "home.empty_text_wide": "Past calls are in the top bar.",
    "home.empty_text_narrow": "Past calls are in the menu.",
    "home.load_failed_title": "Could not load your calls",
    "home.load_failed_text": "We will try again in a minute, or press Retry.",
    "call.ask": "Ask",
    "call.say": "Say",
    "call.clarify": "Clarify",
    "call.asks": "{name} asks",
    "call.asks_plain": "The other side asks",
    "call.answer": "Answer",
    "call.own": "Answer to your question",
    "call.just_now": "just now",
    "call.min_ago": "{n} min ago",
    "call.for_sec": "{n}\u00a0sec", // the bar says "sec" too (H1, L3)
    "call.for_min": "{n} min",
    "call.from_memo": "From the preparation, question {n}",
    "call.source": "Source: {text}",
    "call.said": "{name} said: {quote}",
    "call.per": "Per {source}",
    "call.board_details": "Source",
    "call.where": "Where this comes from",
    "call.where_hide": "Hide",
    "call.heard_wait": "The answer is being prepared, usually a few seconds. It will appear here.",
    "call.heard_later": "The answer comes later: the AI skips the first minutes of an automatic recording.",
    "call.waiting_heard": "Listening. A hint appears here when there is something to say or ask.",
    "call.waiting": "Recording. A hint appears here when there is something to say or ask.",
    "call.stopped": "Recording stopped.",
    "call.saved": "The recording is saved.",
    "call.stopped_until": "In {time} you can open the call results, until then you can resume recording.",
    "call.open_results": "Open the call results",
    "call.board_mine": "Ask the other side",
    "call.board_incoming": "Asked of you",
    "call.board_empty_incoming": "Questions the other side asks appear here.",
    "call.transcript_empty": "Waiting for the transcript",
    "call.transcript_failed": "Could not refresh the transcript",
    "call.ask_waiting": "One question is already waiting for its answer.",
    "call.ask_changed": "The question was not sent: the call changed.",
    "call.return_question": "Bring the question back",
    "call.no_source": "No source - check before you promise",
    "call.stop_pending": "The recording is paused. No more hints for this call.",
    "call.waiting_help": "You can ask your own question below. The whole conversation is in Transcript, questions and risks are on the Board.",
    "call.paused": "Hints paused: the AI did not answer.",
    "call.prompt": "Say",
    "call.prompter": "Teleprompter",
    "call.prompter_note": "AI receives the call’s lines and suggests what to say next.",
    "memo.tab": "Memo",
    "memo.note": "goal, questions and risks",
    "memo.more": "More",
    "call.paused_retry": "Recording continues, next try in {n}\u00a0min.",
    "call.paused_next": "Recording continues, the next try comes with the next analysis.",
    "call.other_lost": "The other side has not been heard for {time}",
    "call.other_lost_now": "The other side is not heard",
    "call.other_lost_text": "You are heard. Hints on what the other side says come back once their sound does.",
    "call.you_lost": "You have not been heard for {time}",
    "call.you_lost_now": "You are not heard",
    "call.you_lost_text": "The other side is heard. Your words are not transcribed until the microphone is back.",
    "action.sound_output": "Choose where to listen to the call from",
    "call.earlier": "Earlier hints ({n})",
    "call.earlier_hide": "Hide earlier hints",
    "call.transcript": "Transcript",
    "call.board": "Board",
    "call.board_note": "questions, risks and fact checks",
    "call.transcript_note": "the whole conversation as text",
    "call.more": "More",
    "call.ask_placeholder": "Ask about this call",
    "call.ask_label": "A question about this call",
    "call.send": "Send",
    "call.open_chat": "All questions and answers",
    "call.back": "Back to the call",
    "call.check_ai": "Check the AI in settings",
    "call.you": "You",
    "call.other": "Other side",
    "call.heard": "heard",
    "call.not_heard": "not heard",
    "call.checking": "checking",
    "call.last_phrase": "{who}: {text}",
    "meeting.connecting": "Connecting to the recording...",
    "status.checking": "Checking",
    "shell.home": "Home",
    "shell.past_calls": "Past calls",
    "shell.menu": "Menu",
    "shell.settings": "Settings",
    "shell.settings_note": "AI, speech recognition, sources, where the report goes",
    "shell.sources": "File folders",
    "shell.sources_note": "on this computer and in Google Drive",
    "shell.getting_started": "Getting started",
    "shell.updates": "Updates",
    "shell.notes": "Notes for the call {title}",
    "shell.notes_note": "your text the hints take into account",
    "shell.keys": "Keys",
    "shell.key.memo": "Open the next call's memo",
    "shell.key.join": "Join the call",
    "shell.key.skip": "Do not record the next call",
    "status.waiting": "Recording starts by itself when a call begins",
    "status.waiting_at": "Waiting for the {time} call, recording starts by itself",
    "status.waiting_tomorrow_at": "Waiting for tomorrow's {time} call, recording starts by itself",
    "status.waiting_tomorrow_at_manual": "Waiting for tomorrow's {time} call",
    "status.waiting_manual": "Waiting for a call",
    "status.disconnected": "No connection to MeetOnTrack, trying again",
    "status.waiting_at_manual": "Waiting for the {time} call",
    "status.recording": "Recording",
    "status.mic_missing": "No microphone access: the {time} call will not be recorded",
    "status.mic_missing_mac": "No microphone access: your voice in the {time} call will not be recorded",
    "status.call_audio_missing": "No access to call audio: the {time} call will be recorded without the other side",
    "status.not_recording": "Not recording: {reason}",
    "status.reason.mic": "no microphone access",
    "status.reason.recorder": "the recorder is not running",
    "status.reason.not_detected": "the call was not detected",
    "status.reason.paused": "recording is paused",
    "status.reason.stalled": "audio stopped being saved",
    "status.reason.stale": "no fresh data from the recorder",
    "action.back_to_call": "Back to the current call",
    "action.start": "Start recording",
    "action.open_mic": "Open microphone settings",
    "action.open_call_audio": "Open audio recording settings",
    "action.open_recorder": "Open the recorder",
    "action.how_to_fix": "How to fix",
    "action.stop": "Stop recording",
    "action.stop_short": "Stop",
    "action.resume": "Resume recording",
    "action.resume_short": "Resume",
    "status.stopped": "Stopped {time}",
    "status.stopped_final": "Recording stopped.",
    "status.left": "{n}\u00a0sec left",
    "status.error.meeting_changed": "The call has changed, reload the page",
    "status.error.too_late": "The recording has already stopped",
    "status.error.stop_failed": "The recording did not stop, open the recorder",
    "status.error.recorder_outdated": "The recording did not stop. Update the recorder",
    "status.error.resume_failed": "The recording did not resume, open the recorder",
    "language.label": "Interface language",
    "owner.label": "Your name",
    "common.save": "Save",
    "common.saved": "Saved.",
    "glossary.heading": "Name glossary",
    "glossary.name": "Name",
    "glossary.mishearings": "Mishearings",
    "glossary.add": "Add name",
    "glossary.help": "Enter the words that speech recognition gets wrong.",
    "owner.hint": "Your own lines are signed with it. It starts from the names on your Google mail; change it if you like.",
    "aria.transcript_view": "Left pane view",
    "aria.workspace_filter": "Meeting chat and signals",
    "nav.swap_panels": "Swap panels",
    "common.close": "Close",
    "common.cancel": "Cancel",
    "transcript.heading": "Transcript",
    "transcript.loading": "Loading the latest utterances",
    "transcript.tab": "Transcript",
    "transcript.copy": "Copy dialogue",
    "transcript.hide": "Hide",
    "transcript.hide_label": "Hide transcript",
    "transcript.show": "Show transcript",
    "transcript.copied": "Dialogue copied",
    "transcript.copy_empty": "No utterances to copy",
    "transcript.copy_failed": "Could not copy",
    "transcript.translation_jump": "EN: {count} · show latest",
    "transcript.translation_hint": "Latest translation: {time}. New English utterances are not translated.",
    "transcript.translation_needs_ai": "EN: choose AI for translation in Getting started",
    "frames.tab": "Frames",
    "speakers.open": "Edit names",
    "speakers.title": "Participants and utterances",
    "speakers.help": "A name changes throughout this meeting. If voices were merged, select utterances and assign a participant.",
    "speakers.rename_title": "Rename throughout the meeting",
    "speakers.assign_title": "Correct who is speaking",
    "speakers.select_pending": "Select unassigned",
    "speakers.clear_selection": "Clear selection",
    "speakers.selected": "Selected: {count}",
    "speakers.target": "Who is speaking",
    "speakers.new_name": "Or a new name",
    "speakers.assign": "Assign selected",
    "speakers.rename": "Rename all",
    "speakers.saved": "Saved. Transcript and archive updated; the report will refresh automatically.",
    "speakers.pending": "Assign",
    "speakers.edit_hint": "Click to rename this speaker or correct the utterance author",
    "speaker.me": "Me",
    "transcript.capture_lost": "Audio dropout",
    "transcript.capture_lost_hint": "The call audio dropped out of the recording. The other side's speech is not recorded in this stretch.",
    "transcript.other_lost": "No call audio reaching the recording since {time}",
    "speaker.others": "Others",
    "transcript.empty_title": "Waiting for the transcript",
    "transcript.empty_text": "MeetOnTrack publishes the local transcript about once per second.",
    "frames.local_note": "Frames are stored only locally with the recording.",
    "frames.capture": "Capture frame now",
    "frames.armed": "Capture is armed.",
    "frames.ok": "Last frame: {time}.",
    "frames.error": "Capture error: {error}",
    "copilot.heading": "Call map & assistant",
    "view.chat": "Chat",
    "plan.tab": "Preparation",
    "script.tab": "Script",
    "script.note": "what to say and what you said",
    "script.pitch": "Pitch: you do most of the talking here. Follow the steps.",
    "script.listen": "Listen more: let them talk. Keep your lines short.",
    "script.file": "Your script from the preparation file.",
    "script.progress": "Said: {said} of {total}",
    "script.delay": "Marks follow your microphone, with the live transcript delay.",
    "script.said": "said",
    "script.partly": "partly said",
    "script.skipped": "skipped",
    "script.unsaid": "not said",
    "script.next": "next step",
    "plan.links": "Sources",
    "plan.memo": "Pre-call memo",
    "plan.talk_track": "Talk track",
    "plan.memo_open": "Open memo document",
    "plan.unscheduled": "Preparation without a calendar event",
    "plan.question": "Questions",
    "plan.risk": "Risks",
    "plan.objection": "Objections",
    "plan.evidence": "From this call: {quote}",
    "plan.tentative": "Matched by time only. Check this is the right meeting.",
    "plan.calendar": "Matched to a calendar event. Check this is the right meeting.",
    "plan.source": "Preparation from {source}",
    "plan.score": "Resolved: {resolved} of {total} · clarify: {clarify}",
    "plan.group_score": "{label}: {resolved}/{total}",
    "plan.question.open": "Unanswered",
    "plan.question.resolved": "Answered",
    "plan.question.clarify": "Needs clarification",
    "plan.risk.open": "Open risk",
    "plan.risk.resolved": "Risk cleared",
    "plan.risk.clarify": "Risk clarified",
    "plan.objection.open": "Not addressed",
    "plan.objection.resolved": "Addressed",
    "plan.objection.clarify": "More information needed",
    "welcome.title": "Ask during the conversation",
    "welcome.text": "The answer will be checked against local sources. Repositories are opened read-only.",
    "suggestion.latest": "What did they just say?",
    "suggestion.repos": "Check this against my repositories",
    "suggestion.history": "What did we decide earlier?",
    "suggestion.challenge": "What should I challenge here?",
    "journal.notes": "My notes",
    "journal.entities": "Links and services",
    "composer.label": "Question or note for the current meeting",
    "composer.placeholder": "Ask MeetOnTrack or capture a thought during the conversation.",
    "composer.ask": "Ask",
    "composer.help": "Enter asks · ⌘Enter saves a note · Shift+Enter adds a line",
    "repos.title": "Repositories for context",
    "repos.description": "Select up to 15 already cloned GitHub/GitLab repositories. Files and Git remain read-only.",
    "repos.search": "Name, path, or remote URL",
    "repos.help": "The list comes from the local catalog—no clone, pull, or fetch is performed.",
    "repos.save": "Save selection",
    "note.button": "Save note",
    "age.none": "no utterances",
    "age.now": "just now",
    "age.seconds": "{value}s ago",
    "age.minutes": "{value}m ago",
    "age.hours": "{value}h ago",
    "status.waiting_recording": "Waiting for recording",
    "status.live": "Transcription live",
    "status.finished": "Meeting ended · context retained",
    "status.model_loading": "Loading model",
    "status.unavailable": "Live transcript off",
    "status.overloaded": "Live transcription overloaded",
    "status.no_fresh": "No recent utterances",
    "transcript.overloaded_meta": "Transcription is behind. Latest utterance: {age}",
    "transcript.latest_meta": "Latest utterance: {age}",
    "transcript.failed": "Could not refresh the transcript",
    "speaker.name_hint": "Name detected from Zoom's active-speaker frame",
    "speaker.window_hint": "Name from the call window",
    "frames.empty_title": "No frames yet",
    "frames.empty_text": "During Zoom calls, MeetOnTrack saves the window about every 15 seconds.",
    "frames.alt_speaker": "Zoom frame, {speaker} speaking",
    "frames.alt": "Zoom frame",
    "frames.speaker_unknown": "Speaker not identified",
    "message.you": "You",
    "message.note": "Your note",
    "message.thinking": "Searching the transcript and repositories",
    "message.latest": "Jump to latest",
    "speaker.voice": "Participant {value}",
    "speaker.voice_hint": "The voice was separated locally from audio; a name appears when Zoom shows the active participant",
    "provider.other": "Other Git remote",
    "repos.selected": "Selected · {count}",
    "repos.empty": "Nothing found in the local catalog",
    "repos.selection_count": "{count} of {max}",
    "repos.loading": "Loading the local catalog…",
    "repos.loaded": "Selected repositories are pinned. GitLab git.aiagentlbs.com: {count}. No pull, fetch, or clone is performed.",
    "repos.saving": "Saving the local selection…",
    "journal.empty_title": "The Journal is empty",
    "journal.empty_text": "Questions and important MeetOnTrack response blocks will appear here automatically.",
    "journal.anchor_title": "Jump to the nearest utterance",
    "traffic.red": "Red: risk or contradiction",
    "traffic.yellow": "Yellow: open question",
    "traffic.green": "Green: decision or commitment",
    "meeting.no_title": "Untitled meeting",
    "meeting_chat.participant": "Participant",
    "project.all_hint": "No project is selected. MeetOnTrack searches all selected repositories.",
    "project.manual_hint": "You selected this context for this meeting only.",
    "project.auto_hint": "The project was inferred from the meeting title or transcript. You can change it.",
    "project.choose_title": "File folders",
    "project.choose_description": "Connect folders on this computer or Google Drive: MeetOnTrack looks in them for what is known about the people and the topic of the call.",
    "project.loading": "Loading choices…",
    "project.choose_help": "MeetOnTrack currently searches {count}. Keep this scope or narrow it.",
    "project.no_meeting": "You can choose a project for the call while it is recorded. Folders can be connected at any time.",
    "project.group_modes": "Search mode",
    "project.group_projects": "Projects",
    "project.group_repositories": "Individual repositories",
    "project.auto": "Automatic",
    "project.auto_detail": "Search all selected repositories when no project is recognized.",
    "project.all": "All selected repositories",
    "project.all_detail": "Search {count} without choosing a project.",
    "project.only_repo": "Only {name}",
    "project.selected": "Selected",
    "project.local_note": "Folders and Google Drive are connected separately. Git repositories are optional.",
    "project.edit_repos": "Change repository set",
    "project.saving": "Saving selection…",
    "ui.disconnected": "UI disconnected",
    "error.unreachable": "MeetOnTrack is not responding. Make sure the app is running, then reload this page.",
    "error.generic": "That did not work. Try again in a minute; if it keeps failing, restart MeetOnTrack.",
    "error.transcript": "The live transcript is not available yet. MeetOnTrack keeps trying automatically.",
    "error.AI_UNAVAILABLE": "The chosen AI is unavailable right now. Open Getting started and check AI.",
    "help.ai": "AI is checking the transcript and local sources",
    "note.saving": "Saving the note locally",
    "note.current": "current moment",
    "note.saved": "Note saved @ {time}",
    "analysis.searching": "Searching for important signals",
    "analysis.checking": "Checking new utterances",
    "frames.capturing": "Capturing…",
    "archive.title": "Meeting archive",
    "archive.description": "Transcripts, notes, chat, frames and reports are stored locally.",
    "archive.count_description": "{count} recordings · grouped by day. Materials are stored locally.",
    "archive.unknown_day": "Date unavailable",
    "archive.copy_dialog": "Copy dialogue",
    "archive.select_title": "Select a meeting",
    "archive.select_text": "Its materials and generated reports appear here.",
    "archive.empty": "No recordings yet",
    "archive.utterances": "utterances",
    "archive.notes": "notes",
    "archive.frames": "frames",
    "archive.no_transcript": "The transcript was not preserved for this older recording.",
    "archive.summary": "Notes and summary",
    "archive.transcript": "Transcript",
    "archive.screenshots": "Screenshots",
    "archive.meeting_chat": "Meeting chat",
    "archive.report": "Report",
    "archive.generate": "Generate HTML and PDF",
    "archive.generating": "Generating report…",
    "archive.open_html": "Open HTML",
    "archive.open_pdf": "Open PDF",
    "archive.drive_folder": "Folder on Google Drive",
    "archive.drive_pdf": "PDF on Google Drive",
  },
};

// config.json (via /api/preferences) is the one store; localStorage only paints the first frame.
const cachedUiLanguage = localStorage.getItem("meeting-copilot-language");
// No saved choice yet: Russian when the system's first language is Russian, English otherwise.
const systemUiLanguage = /^ru\b/i.test((navigator.languages && navigator.languages[0]) || navigator.language || "") ? "ru" : "en";
let uiLanguage = ["en", "ru"].includes(cachedUiLanguage) ? cachedUiLanguage : systemUiLanguage;
let preferenceEpoch = 0;
let preferenceSaves = 0;
let preferenceQueue = Promise.resolve();
let transcriptHidden = false;
let panelsSwapped = localStorage.getItem("meeting-copilot-panels-swapped") === "true";
function applyPanelOrder() {
  const workspace = document.querySelector(".workspace");
  const transcript = workspace.querySelector(".transcript-pane");
  const copilot = workspace.querySelector(".copilot-pane");
  workspace.append(...(panelsSwapped ? [copilot, transcript] : [transcript, copilot]));
  workspace.classList.toggle("panels-swapped", panelsSwapped);
  elements.swapPanels.setAttribute("aria-pressed", String(panelsSwapped));
}
elements.swapPanels.addEventListener("click", () => {
  panelsSwapped = !panelsSwapped;
  localStorage.setItem("meeting-copilot-panels-swapped", String(panelsSwapped));
  applyPanelOrder();
});
applyPanelOrder();

// Focus goes back to the control that opened an overlay; a control inside the closed menu hands it to Menu.
function returnFocus(opener) {
  (opener?.getClientRects().length ? opener : document.querySelector("#menu-button")).focus();
}
// A closed dialog gives focus back to its opener: when that was a menu item, focus would fall to the page.
// The browser restores that focus after the close event, so the check waits a task.
document.addEventListener("close", () => setTimeout(() => {
  const active = document.activeElement;
  if (!active || active === document.body || !active.getClientRects().length) returnFocus(null);
}), true);

function t(key, variables = {}) {
  const template = translations[uiLanguage][key] || translations.ru[key] || key;
  return Object.entries(variables).reduce(
    (value, [name, replacement]) => value.replaceAll(`{${name}}`, String(replacement)),
    template,
  );
}

// Every failure shown to a person goes through plainError. Raw text (exception class names,
// tracebacks, HTTP codes) never reaches the screen: a dropped connection or a timeout becomes
// "check the app is running", a server fault becomes "try again", AI codes become instructions,
// and only a plain sentence the server wrote for people is passed through.
function apiError(data, response) {
  return Object.assign(new Error(String(data?.error || "")), { status: response.status });
}

function plainError(error) {
  const text = String(error?.message ?? error ?? "").replace(/^Error:\s*/, "").trim();
  const [, code, detail] = text.match(/^(AI_[A-Z]+):\s*([\s\S]*)$/) || [];
  const technical = value => !value || /\w(?:Error|Exception)\b|Traceback|Errno|\bHTTP\b|[{}<>[\]]|\.(?:py|js|swift)\b/.test(value);
  if (code) {
    const known = translations[uiLanguage][`error.${code}`];
    if (known && (uiLanguage === "ru" || technical(detail))) return known;
    // A code with no Russian line: the detail is the server's English, so Russian gets the plain AI failure.
    if (uiLanguage === "ru") return t("error.AI_FAILED");
    return technical(detail) ? t("error.generic") : detail;
  }
  if (!error?.status && ["TypeError", "TimeoutError", "AbortError"].includes(error?.name)) return t("error.unreachable");
  return error?.status >= 500 || technical(text) ? t("error.generic") : text;
}

// GETs retry quietly: a timeout or a dropped connection is usually gone a second later.
async function getJSON(path, { signal, timeout } = {}) {
  for (let attempt = 1; ; attempt++) {
    try {
      const response = await fetch(path, { cache: "no-store", signal: signal || (timeout ? AbortSignal.timeout(timeout) : undefined) });
      const data = await response.json();
      if (!response.ok || data.ok === false) throw apiError(data, response);
      return data;
    } catch (error) {
      if (attempt === 3 || error?.status || signal?.aborted) throw error;
      await new Promise(resolve => setTimeout(resolve, 1000 * attempt));
    }
  }
}

function repositoryCountLabel(count) {
  if (uiLanguage === "en") return `${count} ${count === 1 ? "repository" : "repositories"}`;
  const remainder = count % 100;
  const suffix = remainder >= 11 && remainder <= 14 ? "репозиториев"
    : count % 10 === 1 ? "репозиторий"
      : [2, 3, 4].includes(count % 10) ? "репозитория" : "репозиториев";
  return `${count} ${suffix}`;
}

function applyLanguage() {
  document.documentElement.lang = uiLanguage;
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    node.textContent = t(node.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
    node.placeholder = t(node.dataset.i18nPlaceholder);
  });
  document.querySelectorAll("[data-i18n-aria-label]").forEach((node) => {
    node.setAttribute("aria-label", t(node.dataset.i18nAriaLabel));
  });
  const languageSelect = document.querySelector("#interface-language");
  if (languageSelect) languageSelect.value = uiLanguage;
  const googleAccount = document.querySelector("#google-account");
  if (googleAccount?.dataset.auth) googleAccountLine(googleAccount, false);
}

let transcriptSignature = "";
let renderedMessages = "";
let requestBusy = false;
let autoAnalysisPrimed = false;
let analysisSkipped = null; // the meeting whose last automatic analysis the server skipped as a short automatic recording
let heardPrimed = ""; // the heard question the last automatic analysis was started for
// After an urgent request the server skipped (inside its 15 s gap), the time from which the next
// poll asks again while a heard question still waits, even if the transcript has not changed.
let urgentRetryAt = 0;
const URGENT_GAP_MS = 15000;
let journalSignature = "";
let journalFilter = "notes";
let repositoryCatalog = [];
let selectedRepositoryPaths = new Set();
let maxActiveRepositories = 15;
let projectChoices = [];
let projectSelection = "auto";
let projectMeetingId = "";
let transcriptView = "transcript";
let frameSignature = "";
let stateRequestInFlight = false;
// Release this page was loaded from; a reused window reloads once the service is upgraded.
let pageVersion = "";
// ponytail: an edit since load blocks the automatic reload after an update (no draft is ever lost), except
// in a control saved the moment it changes (data-saves-at-once); an edited page stays on the old release
// until reloaded by hand. Per-form dirty tracking if that matters.
let pageEdited = false;
const markEdited = ({ target }) => { if (!target.closest?.("[data-saves-at-once]")) pageEdited = true; };
document.addEventListener("input", markEdited, true);
document.addEventListener("change", markEdited, true);
let stateConnectionFailed = false;
let stateFailures = 0;
let activeTranscript = null;
let recordingHealth = {};
let recognitionResumeBusy = false;
let recognitionResumeError = "";
let noteBusy = false;
let chatPinnedToLatest = true;
Object.assign(translations.en, {
  "cloud.server": "Server URL", "cloud.login": "Sign in by email", "cloud.connect": "Connect",
  "cloud.token": "App token from your account", "cloud.invalid": "Enter an HTTPS server URL or a local server.",
  "cloud.sync": "Share audio, transcript, report and screenshots of new meetings with everyone in the workspace",
  "cloud.uploaded": "Cloud upload complete", "cloud.uploading": "Uploading to Cloud", "cloud.failed": "Cloud upload failed",
  "cloud.expired": "Sign in to Cloud again", "cloud.full": "Cloud storage full",
  "cloud.logout": "Sign out", "cloud.own": "Own server",
  "cloud.usage": "After signing in, share usage statistics without meeting content",
  "cloud.code": "Check that your browser shows {code}",
  "cloud.denied": "Connection denied.", "cloud.timeout": "Code expired. Sign in again.",
  "cloud.retry": "Could not connect. Try again.",
  "cloud.until": "Until {date}", "cloud.used": "Used {hours} h and {storage} GB",
  "cloud.self_hosted": "Own server", "cloud.none": "No plan", "cloud.trial": "Trial",
  "cloud.personal": "Personal", "cloud.team": "Team",
  "cloud.waiting": "Waiting for plan", "cloud.audio_local": "Uploaded. Audio stayed on this computer.",
  "kb.heading": "Knowledge base", "kb.push": "Push call outcomes to the remote repository (git push)",
  "kb.help": "A call outcome is written next to the client card its memo or event names, and committed. With this off the commit stays with you and you push yourself.",
  "ai_apps.heading": "AI apps", "ai_apps.read": "Let AI apps read your meetings",
  "ai_apps.help": "Claude Code, Codex, Cursor and other apps on this computer can search and read your meetings, transcripts and summaries, and ask questions across them. They cannot change anything. An app may send what it reads to its own online model.",
  "ai_apps.command_help": "Add MeetOnTrack as a local MCP server. For Claude Code, run in a terminal:",
  "ai_apps.copy": "Copy command", "ai_apps.copied": "Copied",
  "markdown.heading": "Markdown copy",
  "markdown.help": "Each meeting is saved as a Markdown file in the folder you choose: an Obsidian vault, or a folder Dropbox or Google Drive syncs. Files MeetOnTrack did not write are never overwritten, and nothing is deleted.",
  "markdown.folder": "Folder:", "markdown.none": "not chosen", "markdown.choose": "Choose folder", "markdown.off": "Stop copying",
  "markdown.saved": "Saved. Earlier meetings are being copied now; new ones follow each report.",
  "archive.title": "Meetings",
  "library.search": "Search titles, participants and content", "library.return": "Return to current call",
  "library.hide": "Hide library", "library.no_results": "No meetings match this search.",
  "library.ask_label": "Ask across all meetings", "library.ask_placeholder": "What did we decide about pricing?",
  "library.ask_button": "Ask", "library.ask_empty": "No finished meetings to read yet.",
  "library.ask_sources": "Sources", "library.ask_summary": "summary", "library.ask_notes": "notes",
  "library.recording": "Recording",
  "library.gap_until_end": "The other side's audio stopped at {start} and did not return before the recording ended ({duration}): their last words may be missing.",
  "library.gap_once": "The other side's audio was lost from {start} to {end}: their words in that stretch may be missing.",
  "library.gap_many": "The other side's audio was lost {count} times, {duration} in total, first at {start}: their words in those stretches may be missing.",
  "library.report_ready": "Report ready", "library.analysis_ready": "Analysis ready",
  "library.transcript_ready": "Transcript ready", "library.no_speech": "No recognized speech",
  "library.overview": "At a glance", "library.questions": "Open questions", "library.no_overview": "No verified summary yet. Read the transcript or generate a report.",
  "library.short": "Limited material: this recording is short or contains very little speech. Check the transcript before relying on the summary.",
  "library.rename": "Rename meeting", "library.title": "Meeting title", "library.save": "Save title", "library.cancel": "Cancel",
  "library.copy": "Copy summary", "library.no_questions": "No open questions recorded.",
  "library.feedback": "What should change in this summary?", "library.rewrite": "Update summary",
  "library.open_audio": "Open recording", "library.open_folder": "Open meeting folder",
  "library.rewrite_help": "Processes the selected meeting in a separate session of the AI chosen for summary rewrites in Getting started. Updates the summary here, not the live assistant, PDFs or delivered reports.",
  "library.rewriting": "Updating this meeting's summary…", "library.rewrite_failed": "Could not update the summary. Check AI access in Getting started and try again. The previous result is unchanged.",
  "library.browsing": "You are viewing a past meeting. Current recording and assistant context are unchanged.",
  "library.rebuild": "Rebuild analysis", "library.rebuild_missing": "The analysis of this meeting is missing or failed. Build it from the stored transcript.",
  "library.rebuilding": "Building the analysis… {done} of {total}", "library.rebuild_done": "Analysis rebuilt from the transcript.",
  "library.rebuild_failed": "Could not build the analysis. Check AI access in Getting started; it is retried automatically."
});
Object.assign(translations.ru, {
  "cloud.server": "Адрес сервера", "cloud.login": "Войти по email", "cloud.connect": "Подключить",
  "cloud.token": "Токен приложения из личного кабинета", "cloud.invalid": "Укажите адрес HTTPS или локального сервера.",
  "cloud.sync": "Загружать аудио, текст, отчет и снимки экрана новых встреч для всех участников рабочего пространства",
  "cloud.uploaded": "Загружено в облако", "cloud.uploading": "Загрузка в облако", "cloud.failed": "Ошибка загрузки в облако",
  "cloud.expired": "Войдите в облако снова", "cloud.full": "В облаке нет места",
  "cloud.logout": "Выйти", "cloud.own": "Свой сервер",
  "cloud.usage": "После входа отправлять статистику использования без содержимого встреч",
  "cloud.code": "Проверьте, что в браузере показан код {code}",
  "cloud.denied": "Подключение отклонено.", "cloud.timeout": "Срок действия кода истек. Войдите снова.",
  "cloud.retry": "Не удалось подключиться. Попробуйте снова.",
  "cloud.until": "До {date}", "cloud.used": "Использовано {hours} ч и {storage} ГБ",
  "cloud.self_hosted": "Свой сервер", "cloud.none": "Нет тарифа", "cloud.trial": "Пробный период",
  "cloud.personal": "Личный", "cloud.team": "Командный",
  "cloud.waiting": "Ожидание тарифа", "cloud.audio_local": "Загружено. Аудио осталось на этом компьютере.",
  "kb.heading": "База знаний", "kb.push": "Отправлять итоги звонков в удаленный репозиторий (git push)",
  "kb.help": "Итоги звонка записываются рядом с карточкой клиента, которую называет памятка или событие, и коммитятся. Без этого переключателя коммит остается у вас, а push вы делаете сами.",
  "ai_apps.heading": "ИИ-приложения", "ai_apps.read": "Разрешить ИИ-приложениям читать встречи",
  "ai_apps.help": "Claude Code, Codex, Cursor и другие приложения на этом компьютере смогут искать и читать встречи, стенограммы и итоги и задавать по ним вопросы. Изменять ничего не смогут. Приложение может отправить прочитанное своей онлайн-модели.",
  "ai_apps.command_help": "Добавьте MeetOnTrack как локальный MCP-сервер. Для Claude Code выполните в терминале:",
  "ai_apps.copy": "Скопировать команду", "ai_apps.copied": "Скопировано",
  "markdown.heading": "Копия в Markdown",
  "markdown.help": "Каждая встреча сохраняется файлом Markdown в выбранную папку: хранилище Obsidian или папку, которую синхронизирует Dropbox или Google Диск. Файлы, созданные не MeetOnTrack, не перезаписываются, и ничего не удаляется.",
  "markdown.folder": "Папка:", "markdown.none": "не выбрана", "markdown.choose": "Выбрать папку", "markdown.off": "Не копировать",
  "markdown.saved": "Сохранено. Прошлые встречи копируются сейчас, новые появятся после каждого отчета.",
  "archive.title": "Встречи",
  "library.search": "Поиск по названию, участникам и содержимому", "library.return": "Вернуться к текущему звонку",
  "library.hide": "Скрыть историю", "library.no_results": "По этому запросу встречи не найдены.",
  "library.ask_label": "Спросить по всем встречам", "library.ask_placeholder": "Что решили про цены?",
  "library.ask_button": "Спросить", "library.ask_empty": "Пока нет завершенных встреч, по которым можно ответить.",
  "library.ask_sources": "Источники", "library.ask_summary": "итоги", "library.ask_notes": "заметки",
  "library.recording": "Записывается",
  "library.gap_until_end": "Звук собеседников пропал в {start} и не вернулся до конца записи ({duration}): их последние реплики могут отсутствовать.",
  "library.gap_once": "Звук собеседников пропадал с {start} до {end}: их реплики в этом отрезке могут отсутствовать.",
  "library.gap_many": "Пропусков звука собеседников: {count}, всего {duration}, первый в {start}. Их реплики в эти отрезки могут отсутствовать.",
  "library.report_ready": "Отчет готов", "library.analysis_ready": "Анализ готов",
  "library.transcript_ready": "Стенограмма готова", "library.no_speech": "Нет распознанной речи",
  "library.overview": "Главное", "library.questions": "Открытые вопросы", "library.no_overview": "Проверенного краткого итога пока нет. Откройте стенограмму или сформируйте отчет.",
  "library.short": "Материалов мало: запись короткая или содержит мало речи. Сверьте итог со стенограммой.",
  "library.rename": "Переименовать встречу", "library.title": "Название встречи", "library.save": "Сохранить название", "library.cancel": "Отмена",
  "library.copy": "Скопировать итог", "library.no_questions": "Открытые вопросы не зафиксированы.",
  "library.feedback": "Что изменить в кратком итоге?", "library.rewrite": "Обновить итог",
  "library.open_audio": "Открыть запись", "library.open_folder": "Открыть папку встречи",
  "library.rewrite_help": "Обрабатывает выбранную встречу в отдельной сессии ИИ, выбранного для переписывания итога в разделе «Начать работу». Меняет итог здесь, не затрагивает живого помощника, PDF и отправленные отчеты.",
  "library.rewriting": "Обновляю итог этой встречи…", "library.rewrite_failed": "Не удалось обновить итог. Проверьте доступ к ИИ в разделе «Начать работу» и повторите. Предыдущий результат сохранен.",
  "library.browsing": "Вы просматриваете прошлую встречу. Текущая запись и контекст помощника не изменились.",
  "library.rebuild": "Построить разбор", "library.rebuild_missing": "Разбора этой встречи нет или он не удался. Постройте его по сохраненной стенограмме.",
  "library.rebuilding": "Строю разбор… {done} из {total}", "library.rebuild_done": "Разбор построен по стенограмме.",
  "library.rebuild_failed": "Не удалось построить разбор. Проверьте доступ к ИИ в разделе «Начать работу»; повтор будет автоматически."
});
let archiveMeetings = [];
let selectedArchiveMeeting = "";
let libraryCallActive = null;
let archiveRequest = 0;
let archiveDetailRequest = 0;
let archiveAbort;
let archiveSearchTimer;
let deliverySignature = "";
let deliveryAcknowledgedThrough = 0;
let deliveryDismissBusy = false;
let deliveryHealth = {};
let callPlanSignature = "";
let selectedPlanMeetingId = "";
let currentCallPlan = null;
let currentJournal = [];
let callBoardSignature = "";
const boardExpanded = new Set();
const BOARD_STATUSES = ["open", "clarify", "resolved"];
// Which statuses Call overview shows; saved in the shared preferences (config.json).
let boardStatuses = new Set(BOARD_STATUSES);

Object.assign(translations.ru, {
  "meeting.new": "Начать новую встречу", "meeting.cancel": "Отмена",
  "meeting.new_question": "Начать новую встречу?", "meeting.new_confirm": "Да, начать новую встречу",
  "meeting.new_explanation": "Текущая встреча останется в истории. Новая стенограмма и карта будут собираться с момента подтверждения. Звук продолжит записываться в исходный файл.",
  "meeting.new_title": "Название новой встречи (необязательно)",
  "meeting.saving": "Сохраняю разделение…",
  "meeting.new_success": "Начата встреча «{title}». Предыдущая сохранена в истории.",
  "meeting.new_retry": "Не удалось подтвердить разделение. Нажмите еще раз — повтор не создаст лишнюю встречу.",
  "meeting.new_conflict": "Состояние записи изменилось. Проверьте текущую встречу и подтвердите еще раз.",
  "meeting.audio_range": "Часть непрерывной записи: {start} — {end}. Исходный звук сохранен локально; в отчет не включается звук других встреч.",
  "meeting.ongoing": "продолжается",
  "meeting.crossing": "Реплика пересекает границу встреч; сохранена целиком в части, где началась.",
  "meeting.unassigned": "Время неизвестно; принадлежность к части встречи не подтверждена.",
  "meeting.inferred_time": "Дата сообщения восстановлена по времени в чате и дате записи.",
});
Object.assign(translations.en, {
  "meeting.new": "Start new meeting", "meeting.cancel": "Cancel",
  "meeting.new_question": "Start a new meeting?", "meeting.new_confirm": "Yes, start new meeting",
  "meeting.new_explanation": "This meeting will remain in history. The new transcript and map will start when you confirm. Audio will continue in the original recording file.",
  "meeting.new_title": "New meeting title (optional)",
  "meeting.saving": "Saving meeting boundary…",
  "meeting.new_success": "Started “{title}”. The previous meeting is saved in history.",
  "meeting.new_retry": "Could not confirm the split. Retry — the same request will not create another meeting.",
  "meeting.new_conflict": "Recording state changed. Check the current meeting and confirm again.",
  "meeting.audio_range": "Continuous recording range: {start} — {end}. Original audio stays local; other meetings’ audio is not included in this report.",
  "meeting.ongoing": "ongoing",
  "meeting.crossing": "This utterance crosses the meeting boundary; kept whole in the section where it started.",
  "meeting.unassigned": "Time unknown; assignment to this meeting section is unverified.",
  "meeting.inferred_time": "Message date inferred from chat time and recording date.",
});
let boundaryBusy = false;
let boundaryRequest = null;
elements.newMeeting.addEventListener("click", () => {
  boundaryRequest = null;
  elements.newMeetingTitle.value = "";
  elements.newMeetingTitle.disabled = false;
  elements.newMeetingError.textContent = "";
  elements.newMeetingDialog.showModal();
  elements.newMeetingTitle.focus();
});
elements.newMeetingCancel.addEventListener("click", () => {
  if (!boundaryBusy) elements.newMeetingDialog.close();
});
elements.newMeetingDialog.addEventListener("cancel", event => {
  if (boundaryBusy) event.preventDefault();
});
elements.newMeetingConfirm.addEventListener("click", async () => {
  if (boundaryBusy || !activeTranscript?.meeting_id) return;
  boundaryRequest ||= { expected_meeting_id: activeTranscript.meeting_id,
    request_id: crypto.randomUUID(), title: elements.newMeetingTitle.value.trim() };
  boundaryBusy = true;
  elements.newMeetingTitle.disabled = true;
  elements.newMeetingConfirm.disabled = true;
  elements.newMeetingCancel.disabled = true;
  elements.newMeetingConfirm.textContent = t("meeting.saving");
  elements.newMeetingError.textContent = "";
  try {
    const response = await fetch("/api/meeting/new", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(boundaryRequest), signal: AbortSignal.timeout(12000) });
    if (!response.ok) {
      if (response.status === 409) {
        boundaryRequest = null;
        elements.newMeetingTitle.disabled = false;
        await state();
        throw new Error(t("meeting.new_conflict"));
      }
      throw new Error(t("meeting.new_retry"));
    }
    const result = await response.json();
    transcriptSignature = frameSignature = renderedMessages = journalSignature = callPlanSignature = callBoardSignature = "";
    boardExpanded.clear();
    autoAnalysisPrimed = false;
    elements.newMeetingStatus.textContent = t("meeting.new_success", { title: result.title });
    elements.newMeetingDialog.close();
    await state();
  } catch (error) {
    elements.newMeetingError.textContent = plainError(error);
  } finally {
    boundaryBusy = false;
    elements.newMeetingConfirm.disabled = false;
    elements.newMeetingCancel.disabled = false;
    elements.newMeetingConfirm.textContent = t("meeting.new_confirm");
    renderRecordingHealth(recordingHealth);
  }
});

Object.assign(translations.ru, {
  "delivery.heading": "Доставка отчетов", "delivery.button": "Доставка", "delivery.details": "Подробнее",
  "delivery.dismiss": "Прочитано", "delivery.dismiss_failed": "Не удалось сохранить. Повторите.",
  "delivery.local_note": "Запись и отчет остаются локально. Ошибки доставки не останавливают звонок.",
  "delivery.auth_pill": "{channel}: войдите снова", "delivery.open_settings": "Открыть настройки",
  "delivery.pill.undelivered": "Проверить отправку отчета", "delivery.pill.unsure": "Отчет мог не дойти",
  "delivery.pill.missing": "Отчет не найден", "delivery.pill.failed": "Отчет не создан",
  "delivery.pill.nopdf": "PDF отчета не создан", "delivery.pill.final": "Нет итоговой расшифровки",
  "delivery.undelivered.title_date": "Отчет по встрече «{title}» от {date} не отправлен",
  "delivery.undelivered.title": "Отчет по встрече «{title}» не отправлен",
  "delivery.undelivered.date": "Отчет по встрече от {date} не отправлен",
  "delivery.undelivered.plain": "Отчет по встрече не отправлен",
  "delivery.unsure.title_date": "Отчет по встрече «{title}» от {date} мог не дойти",
  "delivery.unsure.title": "Отчет по встрече «{title}» мог не дойти",
  "delivery.unsure.date": "Отчет по встрече от {date} мог не дойти",
  "delivery.unsure.plain": "Отчет по встрече мог не дойти",
  "delivery.unsure_hint": "Возможно, он уже пришел. Проверьте почту и Telegram, если его нет, нажмите «Отправить снова».",
  "delivery.reason.outcome_unknown": "Неизвестно, дошел ли отчет. Проверьте почту и Telegram, если его нет, нажмите «Подробнее», затем «Отправить снова».",
  "delivery.resend": "Отправить снова", "delivery.resending": "Отправляю...",
  "delivery.resend_failed": "Не получилось отправить. Проверьте интернет и нажмите «Отправить снова» еще раз.",
  "delivery.resend_meeting_not_finished": "Встреча еще записывается. Отправьте отчет после ее завершения.",
  "delivery.resend_final_transcript_missing": "Итоговая расшифровка еще не готова. Отчет уйдет сам, когда она будет готова.",
  "delivery.resend_report_not_ready": "Файл отчета не найден. Откройте отчет в истории встреч и создайте его заново.",
  "delivery.state.not_configured": "Не подключен", "delivery.state.idle": "Нет отчетов за последние 3 дня",
  "delivery.state.sent": "Готово · {count}", "delivery.state.pending": "Ожидает отправки · {count}",
  "delivery.state.waiting": "После завершения звонка · {count}",
  "delivery.state.on_request": "Отправка кнопкой ниже: встреча старше 3 дней",
  "delivery.state.failed": "Не доставлено · {count}", "delivery.state.action_required": "Нужно действие · {count}",
  "delivery.reason.auth_required": "Вход в аккаунт больше не действует. Откройте настройки и подключите аккаунт снова.",
  "delivery.reason.links_missing": "Не получены корректные ссылки Drive. Приложение повторит загрузку.",
  "delivery.reason.delivery_failed": "Отправка не удалась. Приложение повторит ее автоматически.",
  "delivery.reason.retry_overdue": "Доставка задерживается. Автоматические повторы продолжаются.",
  "delivery.reason.retry_expired": "Отчет никуда не отправлен. Нажмите «Подробнее», затем «Отправить снова».",
  "delivery.reason.metadata_invalid": "Файл состояния отчета поврежден. Приложение восстановит его автоматически.",
  "delivery.reason.report_missing": "Файл отчета не найден. Нажмите «Подробнее», затем «Создать отчет заново».",
  "delivery.reason.needs_choice": "Запись CRM не найдена или подходит несколько. Откройте отчет и выберите запись или «Без CRM».",
  "delivery.missing.title_date": "Отчет по встрече «{title}» от {date} не найден",
  "delivery.missing.title": "Отчет по встрече «{title}» не найден",
  "delivery.missing.date": "Отчет по встрече от {date} не найден",
  "delivery.missing.plain": "Отчет по встрече не найден",
  "delivery.recreate": "Создать отчет заново", "delivery.recreating": "Создаю отчет...",
  "delivery.nopdf.title_date": "PDF отчета по встрече «{title}» от {date} не создан",
  "delivery.nopdf.title": "PDF отчета по встрече «{title}» не создан",
  "delivery.nopdf.date": "PDF отчета по встрече от {date} не создан",
  "delivery.nopdf.plain": "PDF отчета по встрече не создан",
  "delivery.failed.title_date": "Отчет по встрече «{title}» от {date} не создан",
  "delivery.failed.title": "Отчет по встрече «{title}» не создан",
  "delivery.failed.date": "Отчет по встрече от {date} не создан",
  "delivery.failed.plain": "Отчет по встрече не создан",
  "delivery.final.title_date": "Итоговая расшифровка встречи «{title}» от {date} не получилась",
  "delivery.final.title": "Итоговая расшифровка встречи «{title}» не получилась",
  "delivery.final.date": "Итоговая расшифровка встречи от {date} не получилась",
  "delivery.final.plain": "Итоговая расшифровка встречи не получилась",
  "delivery.capture.title_date": "Встреча «{title}» от {date} не записалась",
  "delivery.capture.title": "Встреча «{title}» не записалась",
  "delivery.capture.date": "Встреча от {date} не записалась",
  "delivery.capture.plain": "Встреча не записалась",
  "delivery.pill.capture": "Встреча не записалась",
  "delivery.pill.list": "Не отправлены: {names}", "delivery.pill.unsure_list": "Могли не дойти: {names}",
  "delivery.pill.more": "{names} и еще {count}", "delivery.pill.meeting": "встреча",
  "delivery.row.retried": "Приложение трижды пыталось отправить отчет ({channels}), но не смогло.",
  "final_wait.waiting": "Отчет ждет итоговую расшифровку и уйдет, как только она будет готова.",
  "final_wait.final_transcript": "Приложение трижды пыталось сделать итоговую расшифровку, но не смогло. Отчет не отправлен: предварительная расшифровка не отправляется.",
  "final_wait.needs_choice": "Для итоговой расшифровки не выбрана модель распознавания речи. Выберите ее, и отчет уйдет сам.",
  "final_wait.choose_model": "Выбрать модель",
  "final_wait.capture_permission.call_audio": "Звук встречи не записался: у приложения нет разрешения на запись системного звука. Разрешите его, и следующие встречи запишутся.",
  "final_wait.capture_permission.microphone": "Звук встречи не записался: у приложения нет доступа к микрофону. Разрешите его, и следующие встречи запишутся.",
  "final_wait.open_permission": "Открыть разрешение",
  "speaker_review": "Итоговая расшифровка применена. Часть исправлений спикеров из предварительной расшифровки не удалось перенести уверенно: проверьте спикеров ({count} реплик{names}).",
  "report_failure.pdf_html": "PDF не создан: на компьютере не найден браузер Chrome или Edge, либо он не смог сохранить файл. Отчет сохранен как HTML, и письмо и Telegram, если они включены, получают его HTML-файлом вместо PDF. Попыток: {attempts}, последняя в {time}. Приложение само повторит попытку через 30 минут, или нажмите «Создать отчет заново».",
  "report_failure.pdf": "Отчет не создан: Chrome не смог сохранить PDF. Попыток: {attempts}, последняя в {time}. Приложение само повторит попытку через 30 минут, или нажмите «Создать отчет заново».",
  "report_failure.other": "Отчет не создан ({message}). Попыток: {attempts}, последняя в {time}. Приложение само повторит попытку через 30 минут, или нажмите «Создать отчет заново».",
  "report_failure.short": "Отчет не создан. Откройте встречу и нажмите «Создать отчет заново».",
  "delivery.event.failed": "{channel}: сбой доставки. {reason}",
  "delivery.event.action_required": "{channel}: нужно ваше действие. {reason}",
  "delivery.event.recovered": "{channel}: доставка отчета восстановлена.",
  "delivery.more": "Еще событий: {count}", "delivery.open_report": "Открыть отчет",
  "delivery.explain": "Причина и что делать",
});
Object.assign(translations.en, {
  "delivery.heading": "Report delivery", "delivery.button": "Delivery", "delivery.details": "Details",
  "delivery.dismiss": "Mark as read", "delivery.dismiss_failed": "Could not save. Try again.",
  "delivery.local_note": "Recordings and reports stay locally. Delivery errors do not interrupt the call.",
  "delivery.auth_pill": "{channel}: sign in again", "delivery.open_settings": "Open settings",
  "delivery.pill.undelivered": "Review failed delivery", "delivery.pill.unsure": "Report may not have arrived",
  "delivery.pill.missing": "Report not found", "delivery.pill.failed": "Report not created",
  "delivery.pill.nopdf": "Report PDF not created", "delivery.pill.final": "No final transcript",
  "delivery.undelivered.title_date": "Report for “{title}” on {date} was not sent",
  "delivery.undelivered.title": "Report for “{title}” was not sent",
  "delivery.undelivered.date": "Report for the meeting on {date} was not sent",
  "delivery.undelivered.plain": "A meeting report was not sent",
  "delivery.unsure.title_date": "Report for “{title}” on {date} may not have arrived",
  "delivery.unsure.title": "Report for “{title}” may not have arrived",
  "delivery.unsure.date": "Report for the meeting on {date} may not have arrived",
  "delivery.unsure.plain": "A meeting report may not have arrived",
  "delivery.unsure_hint": "It may already be there. Check email and Telegram; if it is missing, press Send again.",
  "delivery.reason.outcome_unknown": "It is unknown whether the report arrived. Check email and Telegram; if it is missing, press Details, then Send again.",
  "delivery.resend": "Send again", "delivery.resending": "Sending...",
  "delivery.resend_failed": "Could not send. Check the internet connection and press Send again.",
  "delivery.resend_meeting_not_finished": "The meeting is still recording. Send the report after it ends.",
  "delivery.resend_final_transcript_missing": "The final transcript is not ready yet. The report is sent by itself when it is.",
  "delivery.resend_report_not_ready": "The report file is missing. Open the report in meeting history and create it again.",
  "delivery.state.not_configured": "Not connected", "delivery.state.idle": "No reports in the last 3 days",
  "delivery.state.sent": "Ready · {count}", "delivery.state.pending": "Awaiting delivery · {count}",
  "delivery.state.waiting": "After the call ends · {count}",
  "delivery.state.on_request": "Send with a button below: the meeting is older than 3 days",
  "delivery.state.failed": "Not delivered · {count}", "delivery.state.action_required": "Action needed · {count}",
  "delivery.reason.auth_required": "The account sign-in has expired. Open settings and connect the account again.",
  "delivery.reason.links_missing": "Valid Drive links are missing. The app will retry the upload.",
  "delivery.reason.delivery_failed": "Delivery failed. The app will retry automatically.",
  "delivery.reason.retry_overdue": "Delivery is delayed. Automatic retries continue.",
  "delivery.reason.retry_expired": "The report was not sent anywhere. Press Details, then Send again.",
  "delivery.reason.metadata_invalid": "The report's status file is damaged. The app will repair it automatically.",
  "delivery.reason.report_missing": "The report file was not found. Press Details, then Create the report again.",
  "delivery.reason.needs_choice": "No single CRM record matched. Open the report and choose a record or No CRM.",
  "delivery.missing.title_date": "Report for “{title}” on {date} was not found",
  "delivery.missing.title": "Report for “{title}” was not found",
  "delivery.missing.date": "Report for the meeting on {date} was not found",
  "delivery.missing.plain": "A meeting report was not found",
  "delivery.recreate": "Create the report again", "delivery.recreating": "Creating the report...",
  "delivery.nopdf.title_date": "The PDF of the report for “{title}” on {date} was not created",
  "delivery.nopdf.title": "The PDF of the report for “{title}” was not created",
  "delivery.nopdf.date": "The PDF of the report for the meeting on {date} was not created",
  "delivery.nopdf.plain": "The PDF of a meeting report was not created",
  "delivery.failed.title_date": "Report for “{title}” on {date} was not created",
  "delivery.failed.title": "Report for “{title}” was not created",
  "delivery.failed.date": "Report for the meeting on {date} was not created",
  "delivery.failed.plain": "A meeting report was not created",
  "delivery.final.title_date": "The final transcript of “{title}” on {date} could not be made",
  "delivery.final.title": "The final transcript of “{title}” could not be made",
  "delivery.final.date": "The final transcript of the meeting on {date} could not be made",
  "delivery.final.plain": "The final transcript of a meeting could not be made",
  "delivery.capture.title_date": "“{title}” on {date} was not recorded",
  "delivery.capture.title": "“{title}” was not recorded",
  "delivery.capture.date": "The meeting on {date} was not recorded",
  "delivery.capture.plain": "A meeting was not recorded",
  "delivery.pill.capture": "Meeting not recorded",
  "delivery.pill.list": "Not sent: {names}", "delivery.pill.unsure_list": "May not have arrived: {names}",
  "delivery.pill.more": "{names} and {count} more", "delivery.pill.meeting": "meeting",
  "delivery.row.retried": "The app tried three times to send the report ({channels}) and could not.",
  "final_wait.waiting": "The report waits for the final transcript and is sent as soon as it is ready.",
  "final_wait.final_transcript": "The app tried three times to make the final transcript and could not. The report is not sent: the preliminary transcript is never sent.",
  "final_wait.needs_choice": "No speech recognition model is chosen for the final transcript. Choose one and the report is sent by itself.",
  "final_wait.choose_model": "Choose a model",
  "final_wait.capture_permission.call_audio": "The meeting audio was not recorded: the app has no permission to record system audio. Allow it and the next meetings are recorded.",
  "final_wait.capture_permission.microphone": "The meeting audio was not recorded: the app has no access to the microphone. Allow it and the next meetings are recorded.",
  "final_wait.open_permission": "Open the permission",
  "speaker_review": "The final transcript is applied. Some speaker corrections from the preliminary transcript could not be carried over with confidence: check the speakers ({count} lines{names}).",
  "report_failure.pdf_html": "The PDF was not created: no Chrome or Edge browser was found on this computer, or it could not save the file. The report is saved as HTML, and email and Telegram, if turned on, get it as an HTML file instead of a PDF. Attempts: {attempts}, last at {time}. The app tries again by itself in 30 minutes, or press Create the report again.",
  "report_failure.pdf": "The report was not created: Chrome could not save the PDF. Attempts: {attempts}, last at {time}. The app tries again by itself in 30 minutes, or press Create the report again.",
  "report_failure.other": "The report was not created ({message}). Attempts: {attempts}, last at {time}. The app tries again by itself in 30 minutes, or press Create the report again.",
  "report_failure.short": "Report not created. Open the meeting and press Create the report again.",
  "delivery.event.failed": "{channel}: delivery failed. {reason}",
  "delivery.event.action_required": "{channel}: your action is needed. {reason}",
  "delivery.event.recovered": "{channel}: report delivery recovered.",
  "delivery.more": "More events: {count}", "delivery.open_report": "Open report",
  "delivery.explain": "Cause and next step",
});

Object.assign(translations.ru, {
  "capture.recording": "Звук записывается", "capture.verifying": "Проверяю запись звука",
  "capture.stalled": "Проблема с записью звука", "capture.inactive": "Запись звука неактивна",
  "capture.paused": "Запись на паузе", "capture.disconnected": "Запись не подтверждена · нет связи",
  "recognition.heading": "Состояние расшифровки", "recognition.resume": "Возобновить расшифровку",
  "recognition.recovering": "Восстанавливаю расшифровку",
  "recognition.recovering_note": "Звук сохраняется. Восстанавливается только распознавание — в том же звонке.",
  "recognition.waiting": "Расшифровка зависла. Проверяю запись звука перед безопасным возобновлением.",
  "recognition.exhausted": "Автовосстановление не помогло. Звук сохраняется; повторите расшифровку позже из записи.",
  "recognition.audio_failed": "Аудиодорожка перестала расти. Проверьте доступ к микрофону и системному звуку; запись может быть неполной.",
  "recognition.resume_failed": "Не удалось возобновить расшифровку. Аудиозапись не перезапускалась.",
  "recognition.resuming": "Отправляю команду…",
  "recognition.paused": "Расшифровка на паузе", "recognition.error": "Сбой расшифровки",
  "recognition.unverified": "Не могу проверить запись и расшифровку: нет свежего ответа приложения. Аудиозапись не перезапускалась.",
});
Object.assign(translations.en, {
  "capture.recording": "Audio recording", "capture.verifying": "Checking audio recording",
  "capture.stalled": "Audio recording issue", "capture.inactive": "Audio recording inactive",
  "capture.paused": "Recording paused", "capture.disconnected": "Recording unverified · disconnected",
  "recognition.heading": "Transcription status", "recognition.resume": "Resume transcription",
  "recognition.recovering": "Recovering transcription",
  "recognition.recovering_note": "Audio is being saved. Only recognition is being recovered, in the same call.",
  "recognition.waiting": "Transcription stalled. Checking audio recording before a safe resume.",
  "recognition.exhausted": "Automatic recovery did not help. Audio is being saved; transcribe the recording later.",
  "recognition.audio_failed": "An audio track stopped growing. Check microphone and system audio access; the recording may be incomplete.",
  "recognition.resume_failed": "Could not resume transcription. Audio recording was not restarted.",
  "recognition.resuming": "Sending command…",
  "recognition.paused": "Transcription paused", "recognition.error": "Transcription failed",
  "recognition.unverified": "Cannot verify recording or transcription: no fresh response from the app. Audio recording was not restarted.",
});

// A recording claim needs a capture check under 20 s old from a server that still answers (shell.js uses it too).
const recordingFresh = (health, now = Date.now()) =>
  !stateConnectionFailed && Number.isFinite(health?.checked_at) && now / 1000 - health.checked_at < 20;

function renderRecordingHealth(health = {}) {
  recordingHealth = health;
  const capture = health.capture;
  const matched = health.meeting_id && health.meeting_id === (activeTranscript?.physical_meeting_id || activeTranscript?.meeting_id);
  const fresh = recordingFresh(health);
  elements.newMeeting.disabled = boundaryBusy || !matched || !fresh || !capture?.audio_recording;
  elements.captureStatus.hidden = !matched || !capture;
  elements.captureStatus.classList.toggle("live", Boolean(fresh && capture?.audio_recording));
  elements.captureStatus.classList.toggle("error", Boolean(!fresh || capture?.state === "stalled"));
  if (matched && capture) {
    elements.captureStatus.lastChild.textContent = t(fresh ? `capture.${capture.state}` : "capture.disconnected");
  }
  const state = matched && fresh ? health.state : "";
  const problem = matched && ["waiting", "recovering", "action_required"].includes(health.state);
  elements.recognitionNotice.hidden = !problem && !recognitionResumeError;
  const reasonKey = !fresh ? "recognition.unverified"
    : health.reason === "audio_track_stalled" ? "recognition.audio_failed"
    : health.reason === "recognition_retries_exhausted" ? "recognition.exhausted"
    : health.reason === "recognition_resume_failed" ? "recognition.resume_failed"
    : state === "recovering" ? "recognition.recovering_note" : "recognition.waiting";
  elements.recognitionNoticeText.textContent = recognitionResumeError || t(reasonKey);
  elements.recognitionResume.hidden = !fresh || !capture?.audio_recording || health.reason === "audio_track_stalled";
  elements.recognitionResume.disabled = recognitionResumeBusy || state === "recovering";
  elements.recognitionResume.setAttribute("aria-busy", String(recognitionResumeBusy));
  elements.recognitionResume.textContent = t(recognitionResumeBusy ? "recognition.resuming" : "recognition.resume");
  if (state === "recovering") elements.liveStatus.lastChild.textContent = t("recognition.recovering");
}

elements.recognitionResume.addEventListener("click", async () => {
  if (recognitionResumeBusy || !activeTranscript?.meeting_id) return;
  const meetingId = activeTranscript.meeting_id;
  recognitionResumeBusy = true;
  recognitionResumeError = "";
  renderRecordingHealth(recordingHealth);
  try {
    const data = await post("/api/recognition/resume", { meeting_id: meetingId });
    if (activeTranscript?.meeting_id !== meetingId) return;
    renderRecordingHealth(data.recording_health);
  } catch (error) {
    if (activeTranscript?.meeting_id === meetingId) recognitionResumeError = t("recognition.resume_failed");
  } finally {
    recognitionResumeBusy = false;
    renderRecordingHealth(recordingHealth);
  }
});

// "reports", not meetings: a user took "Google Drive: not connected" for the meeting copy (MEETONTRACK-257).
const deliveryChannelNames = { get drive() { return uiLanguage === "ru" ? "Google Drive: отчеты" : "Google Drive: reports"; }, get gmail() { return uiLanguage === "ru" ? "Почта" : "Email"; }, telegram: "Telegram", twenty: "Twenty CRM" };

const deliveryResend = {};

// MEETONTRACK-94: a report is sent only from the final transcript; say why it waits.
// MEETONTRACK-189 step 7: shown only after the app's own attempts; never elapsed minutes.
function finalWaitText(wait) {
  if (wait.reason === "capture_permission") return t(`final_wait.capture_permission.${wait.permission}`);
  if (wait.reason === "needs_choice") return t("final_wait.needs_choice");
  return t(wait.state === "missing" ? "final_wait.final_transcript" : "final_wait.waiting");
}

// The one thing the person can do about a final-transcript problem, if any.
function finalWaitAction(wait) {
  if (wait.reason === "capture_permission") {
    return [t("final_wait.open_permission"), () => void post("/api/permissions/open", { which: wait.permission })];
  }
  if (wait.reason === "needs_choice") {
    return [t("final_wait.choose_model"), event => {
      if (!elements.archiveDialog.hidden) closeArchive();
      openGuideStep("speech-heading", "speech-choice", event.currentTarget);
    }];
  }
  return null;
}

// MEETONTRACK-117: corrections made on live text that the final transcript could not take with confidence.
function speakerReviewText(review) {
  const names = (review.names || []).join(", ");
  return t("speaker_review", {count: (review.segment_ids || []).length, names: names ? `; ${names}` : ""});
}

const deliveryFamily = item => (item.failed?.fallback === "html" ? "nopdf" : item.failed ? "failed" : item.missing ? "missing"
  : item.final_wait?.reason === "capture_permission" ? "capture" : item.final_wait ? "final"
  : item.uncertain ? "unsure" : "undelivered");

// Which meeting, in two or three words: its title, else its date.
function deliveryShortName(item) {
  const started = new Date(item.started_at || "");
  if (item.title) return uiLanguage === "ru" ? `«${item.title}»` : `“${item.title}”`;
  return Number.isNaN(started.getTime()) ? t("delivery.pill.meeting")
    : started.toLocaleDateString(uiLanguage, { day: "numeric", month: "long" });
}

function undeliveredLabel(item) {
  const started = new Date(item.started_at || "");
  const values = {
    title: item.title || "",
    date: Number.isNaN(started.getTime()) ? "" : started.toLocaleDateString(uiLanguage, { day: "numeric", month: "long" }),
  };
  const family = deliveryFamily(item);
  return t(`delivery.${family}.${["title", "date"].filter(key => values[key]).join("_") || "plain"}`, values);
}

// Mirrors DeliveryHealth.auth_reasons: failures only a new sign-in fixes.
const deliveryAuthReasons = ["authorization_expired", "authorization_required", "authorization_missing", "permission_missing", "smtp_auth_failed"];

function deliveryAuthChannels(channels) {
  return Object.keys(deliveryChannelNames)
    .filter(key => (channels[key]?.issues || []).some(issue => issue.reason === "auth_required"));
}

function openDeliverySettings() {
  if (!elements.archiveDialog.hidden) closeArchive();
  // Opening reloads the saved settings over the form: an open panel only scrolls, keeping unsaved edits.
  if (document.querySelector("#settings-panel").hidden) document.querySelector("#settings-open").click();
  document.querySelector("#delivery-settings").scrollIntoView({ block: "start" });
}

// One button per undelivered report: re-sends every channel that failed for it.
async function resendReport(item) {
  // The server runs one delivery job at a time; so do the buttons.
  if (Object.values(deliveryResend).includes("sending")) return;
  deliveryResend[item.meeting_id] = "sending";
  deliverySignature = "";
  renderDeliveryHealth(deliveryHealth);
  const fields = { email: "mail_status", drive: "drive_status", telegram: "telegram_status", twenty: "twenty_status" };
  let sent = false, auth = false, unsure = false, blocked = "";
  try {
    const request_id = crypto.randomUUID();
    // The button itself is the person's confirmation to send again.
    let job = (await post("/api/delivery/retry", { meeting_id: item.meeting_id, channels: item.channels, request_id, confirm: true })).job;
    const deadline = Date.now() + 300000;
    while (job.state === "sending" && job.request_id === request_id && Date.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, 1500));
      job = (await getJSON("/api/delivery/job")).job;
    }
    sent = job.request_id === request_id && job.state === "complete"
      && item.channels.some(channel => ["sent", "uploaded"].includes(job.report?.[fields[channel]]));
    auth = item.channels.some(channel => job.report?.[fields[channel]] === "auth_required")
      || (item.channels.includes("email") && deliveryAuthReasons.includes(job.report?.mail_error?.reason))
      || (item.channels.includes("drive") && deliveryAuthReasons.includes(job.report?.drive_error?.reason));
    // Still sending at the deadline: it may yet arrive, so never "Could not send" (MEETONTRACK-93).
    unsure = (job.state === "sending" && job.request_id === request_id)
      || item.channels.some(channel => job.report?.[fields[channel]] === "unknown");
    blocked = ["meeting_not_finished", "report_not_ready", "final_transcript_missing"].includes(job.error) ? job.error : "";
  } catch (_error) {
    sent = false;
  }
  deliveryResend[item.meeting_id] = sent ? "" : auth ? "auth" : blocked || (unsure ? "unsure" : "failed");
  deliverySignature = "";
  try {
    renderDeliveryHealth((await getJSON("/api/delivery")).delivery);
  } catch (_error) {
    renderDeliveryHealth(deliveryHealth);
  }
}

// A report whose file is gone: create it again (that also sends it) instead of resending.
const deliveryRecreateError = {};
async function recreateReport(item) {
  if (Object.values(deliveryResend).includes("sending")) return;
  deliveryResend[item.meeting_id] = "sending";
  delete deliveryRecreateError[item.meeting_id];
  deliverySignature = "";
  renderDeliveryHealth(deliveryHealth);
  try {
    await post("/api/archive/report", { meeting_id: item.meeting_id });
  } catch (error) {
    deliveryRecreateError[item.meeting_id] = plainError(error);
  }
  deliveryResend[item.meeting_id] = "";
  deliverySignature = "";
  try {
    renderDeliveryHealth((await getJSON("/api/delivery")).delivery);
  } catch (_error) {
    renderDeliveryHealth(deliveryHealth);
  }
}

function renderDeliveryHealth(health = {}) {
  deliveryHealth = health;
  const signature = `${uiLanguage}:${deliveryAcknowledgedThrough}:${JSON.stringify([health.channels, health.notifications, health.undelivered, deliveryResend, deliveryRecreateError])}`;
  if (signature === deliverySignature) return;
  deliverySignature = signature;
  const channels = health.channels || {};
  const undelivered = health.undelivered || [];
  const authChannels = deliveryAuthChannels(channels);
  // The pill names the concrete problem; automatic retries are not the person's problem.
  const problems = [];
  if (authChannels.length) problems.push(t("delivery.auth_pill", { channel: authChannels.map(key => deliveryChannelNames[key]).join(", ") }));
  // A few words that never get cut; the meeting's title and date are in the dialog the pill opens.
  if (undelivered.length === 1) problems.push(t(`delivery.pill.${deliveryFamily(undelivered[0])}`));
  else if (undelivered.length) {
    // Which reports, never a bare count (MEETONTRACK-189 step 7). An unknown
    // outcome is never stated as a confirmed failure.
    const shown = undelivered.slice(0, 2).map(deliveryShortName).join(", ");
    const names = undelivered.length > 2 ? t("delivery.pill.more", { names: shown, count: undelivered.length - 2 }) : shown;
    problems.push(t(undelivered.some(item => item.uncertain) ? "delivery.pill.unsure_list" : "delivery.pill.list", { names }));
  }
  elements.deliveryAlert.hidden = !problems.length;
  elements.deliveryAlert.dataset.state = problems.length ? "action_required" : "idle";
  elements.deliveryAlert.dataset.action = authChannels.length && !undelivered.length ? "settings" : "archive";
  elements.deliveryAlert.textContent = problems.join(" · ") || t("delivery.button");
  const resendRows = document.createDocumentFragment();
  for (const item of undelivered) {
    const state = deliveryResend[item.meeting_id] || "";
    const row = textNode("div", "delivery-undelivered", "");
    row.append(textNode("p", "", undeliveredLabel(item)));
    if (item.final_wait) {
      // A button only when the person can fix it: a permission, a model choice.
      row.append(textNode("p", "delivery-reason", finalWaitText(item.final_wait)));
      const action = finalWaitAction(item.final_wait);
      if (action) {
        const fix = textNode("button", "primary-button", action[0]);
        fix.type = "button";
        fix.addEventListener("click", action[1]);
        row.append(fix);
      }
      resendRows.append(row);
      continue;
    }
    if (!item.missing && !item.failed && !item.uncertain && (item.channels || []).length) {
      // The automatic attempts are spent: say what failed, then offer the retry.
      const names = item.channels.map(key => ({ email: deliveryChannelNames.gmail }[key] || deliveryChannelNames[key] || key));
      row.append(textNode("p", "delivery-reason", t("delivery.row.retried", { channels: names.join(", ") })));
    }
    const [busyText, idleText] = item.missing ? ["delivery.recreating", "delivery.recreate"] : ["delivery.resending", "delivery.resend"];
    const button = textNode("button", "primary-button", t(state === "sending" ? busyText : idleText));
    button.type = "button";
    button.disabled = Object.values(deliveryResend).includes("sending");
    button.addEventListener("click", () => void (item.missing ? recreateReport(item) : resendReport(item)));
    row.append(button);
    if (item.failed && !deliveryRecreateError[item.meeting_id]) row.append(textNode("p", "delivery-reason", reportFailureText(item.failed)));
    if (deliveryRecreateError[item.meeting_id]) row.append(textNode("p", "delivery-reason", deliveryRecreateError[item.meeting_id]));
    if ((item.uncertain && !state) || state === "unsure") row.append(textNode("p", "delivery-reason", t("delivery.unsure_hint")));
    if (["failed", "meeting_not_finished", "report_not_ready", "final_transcript_missing"].includes(state)) {
      row.append(textNode("p", "delivery-reason", t(`delivery.resend_${state}`)));
    }
    if (state === "auth") {
      // A resend blocked by sign-in: say so and offer the fix, not another retry.
      const reason = textNode("p", "delivery-reason", t("delivery.reason.auth_required"));
      const settings = textNode("button", "quiet-button delivery-issue-link", t("delivery.open_settings"));
      settings.type = "button";
      settings.addEventListener("click", openDeliverySettings);
      reason.append(settings);
      row.append(reason);
    }
    resendRows.append(row);
  }
  elements.deliveryUndelivered.replaceChildren(resendRows);
  const fragment = document.createDocumentFragment();
  const hints = [];
  for (const [key, name] of Object.entries(deliveryChannelNames)) {
    if (key === "twenty" && !channels.twenty?.configured) continue;  // MEETONTRACK-146: invisible until connected.
    const channel = channels[key] || { state: "not_configured" };
    const state = channel.state || "not_configured";
    const count = channel[state] || 0;
    const label = t(`delivery.state.${state}`, { count });
    hints.push(`${name}: ${label}`);
    const row = textNode("div", "delivery-channel", "");
    row.dataset.channel = key;
    row.append(textNode("dt", "", name));
    const value = textNode("dd", "", "");
    const status = textNode("span", "delivery-state", label);
    status.dataset.state = state;
    value.append(status);
    const reasons = new Set();
    const explanation = document.createElement("details");
    explanation.className = "delivery-explanation";
    explanation.open = !window.matchMedia("(max-width: 600px)").matches;
    explanation.append(textNode("summary", "", t("delivery.explain")));
    for (const issue of channel.issues || []) {
      // Undelivered reports already have their own "send again" row above.
      const choice = issue.reason === "needs_choice";
      const key = choice ? `${issue.reason}:${issue.meeting_id}` : issue.reason;
      if (reasons.has(key) || ["retry_expired", "outcome_unknown", "report_missing"].includes(issue.reason)) continue;
      reasons.add(key);
      const reason = textNode("p", "delivery-reason", t(`delivery.reason.${issue.reason}`));
      const auth = issue.reason === "auth_required";
      const open = textNode("button", "quiet-button delivery-issue-link", t(auth ? "delivery.open_settings" : "delivery.open_report"));
      if (choice) open.append(` · ${deliveryShortName(issue)}`);
      open.type = "button";
      open.addEventListener("click", () => {
        if (auth) openDeliverySettings();
        else if (choice) void openMeetingReport(issue.meeting_id);
        else void loadArchiveMeeting(issue.meeting_id);
      });
      reason.append(open);
      explanation.append(reason);
    }
    if (reasons.size) value.append(explanation);
    row.append(value);
    fragment.append(row);
  }
  elements.deliveryAlert.title = [...problems, ...undelivered.map(undeliveredLabel), ...hints].join("\n");
  elements.deliveryChannels.replaceChildren(fragment);
  elements.deliverySummary.hidden = !Object.keys(channels).length;
  const notices = (health.notifications || []).filter(item => item.id > deliveryAcknowledgedThrough);
  elements.deliveryNotice.hidden = !notices.length;
  if (notices.length) {
    const event = notices.at(-1);
    elements.deliveryNotice.dataset.kind = event.kind;
    const message = t(`delivery.event.${event.kind}`, {
      channel: deliveryChannelNames[event.channel] || "",
      reason: t(`delivery.reason.${event.reason}`),
    });
    const text = message + (notices.length > 1 ? ` ${t("delivery.more", { count: notices.length - 1 })}` : "");
    if (elements.deliveryNoticeText.textContent !== text) elements.deliveryNoticeText.textContent = text;
  }
}

async function acknowledgeDeliveryNotices() {
  if (deliveryDismissBusy) return;
  deliveryDismissBusy = true;
  elements.deliveryNoticeDismiss.disabled = true;
  const through = Math.max(0, ...(deliveryHealth.notifications || []).map(item => item.id));
  try {
    const data = await post("/api/delivery/ack", { through });
    deliveryAcknowledgedThrough = Math.max(deliveryAcknowledgedThrough, through);
    renderDeliveryHealth(data.delivery);
  } catch (_error) {
    elements.deliveryNoticeDismiss.textContent = t("delivery.dismiss_failed");
  } finally {
    deliveryDismissBusy = false;
    elements.deliveryNoticeDismiss.disabled = false;
  }
}

Object.assign(translations.ru, {
  "board.tab": "Обзор звонка", "board.mine": "Мне задать", "board.incoming": "Ко мне и общие",
  "board.risks": "Риски и возражения", "board.open": "Открыто", "board.clarify": "Нужно уточнение",
  "board.resolved": "Закрыто", "board.count": "{open} открыто · {closed} закрыто",
  "board.details": "Основание и источник", "board.prepared": "Подготовка", "board.live": "По ходу звонка",
  "board.suggestion": "Возможный ответ", "board.answer": "Ваш ответ",
  "board.to_me": "Ко мне", "board.general": "Общий вопрос", "board.risk": "Риск", "board.objection": "Возражение",
  "board.empty.mine": "Здесь появятся вопросы из подготовки и подсказки, что спросить.",
  "board.empty.incoming": "Здесь появятся вопросы собеседников из расшифровки.",
  "board.empty.risks": "Здесь появятся риски и возражения из подготовки и разговора.",
  "board.filter": "Показывать пункты со статусом",
  "board.filter_none": "Все статусы скрыты. Включите хотя бы один статус выше.",
  "board.filter_empty": "Нет пунктов с выбранными статусами.",
});
Object.assign(translations.en, {
  "board.tab": "Call overview", "board.mine": "Questions to ask", "board.incoming": "To me & the group",
  "board.risks": "Risks & objections", "board.open": "Open", "board.clarify": "Needs clarification",
  "board.resolved": "Closed", "board.count": "{open} open · {closed} closed",
  "board.details": "Evidence & source", "board.prepared": "Preparation", "board.live": "During this call",
  "board.suggestion": "Suggested reply", "board.answer": "Your answer",
  "board.to_me": "To me", "board.general": "General question", "board.risk": "Risk", "board.objection": "Objection",
  "board.empty.mine": "Prepared questions and suggestions for what to ask appear here.",
  "board.empty.incoming": "Questions captured from the conversation appear here.",
  "board.empty.risks": "Prepared and live risks and objections appear here.",
  "board.filter": "Show items with status",
  "board.filter_none": "All statuses are hidden. Turn at least one status on above.",
  "board.filter_empty": "No items with the selected statuses.",
});

// After (after.js): the send block and the board's memo line.
Object.assign(translations.ru, {
  "after.send.draft": "Отчет уйдет сам, когда будет готова полная расшифровка, обычно через 2-3 минуты.",
  "after.send.send_now_pending": "Отчет уйдет, как только будет готова полная расшифровка.",
  "after.send.preparing": "Отчет готовится.",
  "after.send.showing": "Итог уточнен по полной расшифровке. Отчет уйдет через 30 секунд.",
  "after.send.changes": "Отчет ждет ваших правок и уйдет через 30 секунд после последней.",
  "after.send.sending": "Отчет отправляется.",
  "after.send.held": "Отчет не уйдет сам. Он уйдет, только когда вы нажмете «Отправить сейчас».",
  "after.send.sent": "Отчет отправлен.",
  "after.send.edited": "Вы изменили отчет после отправки.",
  "after.send.failed": "Отчет дошел не везде.",
  "after.send.no_channels": "Отправка отчетов не настроена. Отчет сохранен на этом компьютере.",
  "after.rule.changes": "Правки итога, шагов или доски задерживают отправку на 30 секунд.",
  "after.rule.keep": "Уточненный итог не заменяет ваш текст.",
  "after.to": "Получите вы: {list}. Собеседнику отчет не уходит.", "after.to_sent": "Получили вы: {list}. Собеседнику отчет не ушел.",
  "after.to.email": "почта {to}", "after.to.email_plain": "почта", "after.to.telegram": "Telegram ({to})", "after.to.telegram_me": "Telegram (Избранное)",
  "after.to.twenty": "заметка в CRM", "after.to.twenty_named": "заметка в CRM, карточка {to}", "after.to.drive": "копия в Google Drive",
  "after.channel.email": "Почта", "after.channel.telegram": "Telegram", "after.channel.twenty": "CRM", "after.channel.drive": "Google Drive",
  "after.ch.sent": "{channel}: отправлено в {time}", "after.ch.waiting": "{channel}: ждет", "after.ch.held": "{channel}: не отправляется",
  "after.ch.failed": "{channel}: не доставлено, следующая попытка в {time}", "after.ch.needs_choice": "{channel}: выберите карточку",
  "after.ch.sent_plain": "{channel}: отправлено", "after.ch.failed_plain": "{channel}: не доставлено",
  "after.ch.unknown": "{channel}: возможно, уже доставлено",
  "after.busy": "Приложение сейчас отправляет отчет. Повторите через несколько секунд.",
  "after.sending": "Отчет уже отправляется, остановить его нельзя.",
  "after.not_ready": "Отчет обновляется после правки. Нажмите еще раз через несколько секунд.",
  "after.memo_checked": "То, что прозвучало на звонке, сверено с мемо.",
  "after.memo_waiting": "Сверка с мемо будет готова вместе с полной расшифровкой.",
  "after.memo_failed": "Сверки с мемо нет: {reason}. Отчет уйдет без нее.",
  "after.memo_reason.timeout": "ИИ не ответил вовремя", "after.memo_reason.ai_no_answer": "ИИ не дал ответа",
  "after.memo_reason.ai_needs_choice": "ИИ не выбран в настройках", "after.memo_reason.too_long": "звонок слишком длинный для сверки",
  "after.memo_reason.error": "сверка не удалась", "after.memo_reason.not_checked": "сверка идет только для недавних звонков",
  "after.memo_reason.ai_unavailable": "выбранный ИИ сейчас недоступен, проверьте его в разделе «Начать работу»",
  "after.differs_memo": "Мемо к звонку: «{text}»", "after.differs_fact": "{source}: «{text}»", "after.quoted": "«{text}»",
});
Object.assign(translations.en, {
  "after.send.draft": "The report goes by itself once the final transcript is ready, usually in 2-3 minutes.",
  "after.send.send_now_pending": "The report goes as soon as the final transcript is ready.",
  "after.send.preparing": "The report is being prepared.",
  "after.send.showing": "The summary is refined from the final transcript. The report goes in 30 seconds.",
  "after.send.changes": "The report waits for your changes and goes 30 seconds after the last one.",
  "after.send.sending": "The report is being sent.",
  "after.send.held": "The report will not go by itself. It goes only when you press Send now.",
  "after.send.sent": "The report is sent.",
  "after.send.edited": "You changed the report after it was sent.",
  "after.send.failed": "The report did not reach every channel.",
  "after.send.no_channels": "Report delivery is not set up. The report is saved on this computer.",
  "after.rule.changes": "Changes to the summary, the next steps or the board hold the report for 30 seconds.",
  "after.rule.keep": "The refined summary never replaces your text.",
  "after.to": "You receive it: {list}. The other side does not receive the report.",
  "after.to_sent": "You received it: {list}. The other side did not receive the report.",
  "after.to.email": "e-mail {to}", "after.to.email_plain": "e-mail", "after.to.telegram": "Telegram ({to})", "after.to.telegram_me": "Telegram (Saved messages)",
  "after.to.twenty": "a note in your CRM", "after.to.twenty_named": "a note in your CRM, record {to}", "after.to.drive": "a copy in Google Drive",
  "after.channel.email": "E-mail", "after.channel.telegram": "Telegram", "after.channel.twenty": "CRM", "after.channel.drive": "Google Drive",
  "after.ch.sent": "{channel}: sent at {time}", "after.ch.waiting": "{channel}: waiting", "after.ch.held": "{channel}: not sending",
  "after.ch.failed": "{channel}: not delivered, next try at {time}", "after.ch.needs_choice": "{channel}: choose the record",
  "after.ch.sent_plain": "{channel}: sent", "after.ch.failed_plain": "{channel}: not delivered",
  "after.ch.unknown": "{channel}: may already have arrived",
  "after.busy": "The app is sending a report right now. Try again in a few seconds.",
  "after.sending": "The report is already being sent and cannot be stopped.",
  "after.not_ready": "The report is being updated after your edit. Press again in a few seconds.",
  "after.memo_checked": "What was said on the call, checked against the memo.",
  "after.memo_waiting": "The check against the memo comes with the final transcript.",
  "after.memo_failed": "No check against the memo: {reason}. The report goes without it.",
  "after.memo_reason.timeout": "the AI did not answer in time", "after.memo_reason.ai_no_answer": "the AI gave no answer",
  "after.memo_reason.ai_needs_choice": "no AI is chosen in settings", "after.memo_reason.too_long": "the call is too long to check",
  "after.memo_reason.error": "the check failed", "after.memo_reason.not_checked": "the memo check runs only for recent calls",
  "after.memo_reason.ai_unavailable": "the chosen AI is unavailable right now, check it in Getting started",
  "after.differs_memo": "Call memo: “{text}”", "after.differs_fact": "{source}: “{text}”", "after.quoted": "“{text}”",
});
// After (after.js): the view itself.
Object.assign(translations.ru, {
  "after.report": "Отчет", "after.back": "Назад", "after.open_transcript": "Открыть расшифровку",
  "after.meta": "{day}, {time}.", "after.stopped": "Запись остановлена на {time}.",
  "after.capture.far_end_not_recorded": "Собеседник не записан: звук звонка не поступал всю встречу. Отчет составлен только по вашему микрофону.",
  "after.capture.mic_not_recorded": "Ваш микрофон не записан: он не включился. Отчет составлен только по звуку собеседника.",
  "after.change": "Изменить получателей", "after.change_setup": "Настроить отправку", "after.send_now": "Отправить сейчас", "after.hold": "Не отправлять",
  "after.send_again": "Отправить еще раз",
  "after.send_again_note": "Письмо и сообщение в Telegram придут повторно.",
  "after.retry": "Повторить", "after.channel_settings": "Проверить настройки отправки",
  "after.summary": "Итог", "after.next_steps": "Следующие шаги", "after.draft": "черновик",
  "after.updated": "обновлен по полной расшифровке",
  "after.refining": "Итог уточняется по полной расшифровке.",
  "after.fields_note": "Уйдет в отчет как написано.",
  "after.fields_note_sent": "Правки не уйдут сами: после них появится «Отправить еще раз».",
  "after.fields_note_edited": "Правки не уйдут сами, нажмите «Отправить еще раз».",
  "after.placeholder": "Готовлю черновик итога, обычно несколько секунд",
  "after.placeholder_next": "Готовлю следующие шаги, обычно несколько секунд", "after.why_wait": "Станет доступно, когда появится черновик",
  "after.board": "Доска", "after.board_note": "Уйдет в отчет, лишнее можно убрать.", "after.board_note_sent": "Вошло в отчет.",
  "after.board_note_none": "Войдет в отчет, лишнее можно убрать.", "after.board_note_sending": "Входит в отчет.",
  "after.col_risks": "Риски и возражения", "after.col_facts": "Проверка фактов",
  "after.tag.no_answer": "Без ответа", "after.tag.answered": "Отвечено", "after.tag.differs": "Расходится", "after.tag.risk": "Риск",
  "after.tag.objection": "Возражение", "after.tag.confirmed": "Подтверждено", "after.from_memo": "Из мемо",
  "after.answered_n": "Отвечено: {n}", "after.confirmed_n": "Подтверждено: {n}",
  "after.quote": "«{quote}», {speaker}, {time}", "after.differs_call": "{speaker}, на этом звонке, {time}: «{quote}»",
  "after.remove": "Убрать", "after.removed": "Убрано из отчета.", "after.bring_back": "Вернуть", "after.empty": "Пусто",
});
Object.assign(translations.en, {
  "after.report": "Report", "after.back": "Back", "after.open_transcript": "Open the transcript",
  "after.meta": "{day}, {time}.", "after.stopped": "Recording stopped at {time}.",
  "after.capture.far_end_not_recorded": "The other side was not recorded: no call audio came in for the whole meeting. The report is built from your microphone only.",
  "after.capture.mic_not_recorded": "Your microphone was not recorded: it did not start. The report is built from the other side's audio only.",
  "after.change": "Change recipients", "after.change_setup": "Set up delivery", "after.send_now": "Send now", "after.hold": "Do not send", "after.send_again": "Send again",
  "after.send_again_note": "The e-mail and the Telegram message arrive a second time.",
  "after.retry": "Retry", "after.channel_settings": "Check the delivery settings",
  "after.summary": "Summary", "after.next_steps": "Next steps", "after.draft": "draft",
  "after.updated": "updated from the final transcript",
  "after.refining": "The summary is being refined from the final transcript.",
  "after.fields_note": "Goes into the report as written.",
  "after.fields_note_sent": "Edits do not go by themselves: Send again appears after them.",
  "after.fields_note_edited": "Edits do not go by themselves: press Send again.",
  "after.placeholder": "Preparing the draft summary, usually a few seconds",
  "after.placeholder_next": "Preparing the next steps, usually a few seconds", "after.why_wait": "Available once the draft appears",
  "after.board": "Board", "after.board_note": "Goes into the report, remove what does not belong.", "after.board_note_sent": "Went into the report.",
  "after.board_note_none": "Goes into the saved report, remove what does not belong.", "after.board_note_sending": "Is in the report.",
  "after.col_risks": "Risks and objections", "after.col_facts": "Fact check",
  "after.tag.no_answer": "No answer", "after.tag.answered": "Answered", "after.tag.differs": "Differs", "after.tag.risk": "Risk",
  "after.tag.objection": "Objection", "after.tag.confirmed": "Confirmed", "after.from_memo": "From the memo",
  "after.answered_n": "Answered: {n}", "after.confirmed_n": "Confirmed: {n}",
  "after.quote": "“{quote}”, {speaker}, {time}", "after.differs_call": "{speaker}, on this call, {time}: “{quote}”",
  "after.remove": "Remove", "after.removed": "Removed from the report.", "after.bring_back": "Bring back", "after.empty": "Nothing here",
});

const journalGroups = {
  notes: new Set(["NOTE"]),
  entities: new Set(["URL", "PRODUCT", "SERVICE"]),
};

const journalLabels = {
  ru: {
    QUESTION: "ВОПРОС",
    ASK: "ЧТО СПРОСИТЬ",
    INCOMING_QUESTION: "ВОПРОС КО МНЕ",
    OPEN_QUESTION: "ОБЩИЙ ВОПРОС",
    OBJECTION: "ВОЗРАЖЕНИЕ",
    CONTRADICTION: "ПРОТИВОРЕЧИЕ",
    RISK: "РИСК",
    DECISION: "РЕШЕНИЕ",
    COMMITMENT: "ОБЯЗАТЕЛЬСТВО",
    FACT: "ФАКТ",
    HISTORY: "ИСТОРИЯ",
    URL: "ССЫЛКА",
    PRODUCT: "ПРОДУКТ",
    SERVICE: "СЕРВИС",
    NOTE: "МОЯ ЗАМЕТКА",
  },
  en: {
    QUESTION: "QUESTION",
    ASK: "ASK",
    INCOMING_QUESTION: "QUESTION TO ME",
    OPEN_QUESTION: "GENERAL QUESTION",
    OBJECTION: "OBJECTION",
    CONTRADICTION: "CONTRADICTION",
    RISK: "RISK",
    DECISION: "DECISION",
    COMMITMENT: "COMMITMENT",
    FACT: "FACT",
    HISTORY: "HISTORY",
    URL: "LINK",
    PRODUCT: "PRODUCT",
    SERVICE: "SERVICE",
    NOTE: "MY NOTE",
  },
};

function localTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(uiLanguage === "ru" ? "ru-RU" : "en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}

function ageLabel(seconds) {
  if (seconds === null || seconds === undefined) return t("age.none");
  if (seconds < 10) return t("age.now");
  if (seconds < 60) return t("age.seconds", { value: seconds });
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return t("age.minutes", { value: minutes });
  return t("age.hours", { value: Math.floor(minutes / 60) });
}

function timecodeLabel(transcript) {
  if (!transcript?.started_at) return "--:--";
  const started = new Date(transcript.started_at);
  const anchor = transcript.live
    ? new Date()
    : new Date(transcript.latest_at || transcript.updated_at || transcript.started_at);
  if (Number.isNaN(started.getTime()) || Number.isNaN(anchor.getTime())) return "--:--";
  const total = Math.max(0, Math.floor((anchor.getTime() - started.getTime()) / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  return hours
    ? `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`
    : `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

function textNode(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function readableAnswer(text) {
  return text
    .replace(/\*\*/g, "")
    .replace(/`/g, "")
    .replace(/\[([^\]]+)]\(([^)]+)\)/g, "$1\n$2");
}

function speakerLabel(segment) {
  if (segment.source === "system" && (segment.speaker_identity === "unverified" || segment.speaker_confidence === "capture-channel-loss")) return t("call.other");
  if (segment.speaker_id === "unassigned") return t("speakers.pending");
  if (segment.speaker_identity === "manual") return segment.speaker_label || segment.speaker;
  // Call says "Вы" for the person everywhere, the heartbeat included (G4).
  if (segment.source === "microphone") return t(document.body.dataset.view === "call" ? "call.you" : "speaker.me");
  const label = segment.speaker_label || segment.speaker;
  if (label && !/^(Собеседник|Спикер)\s*\d*$/.test(label)) return label;
  // Call audio with no separated voice is everyone else (owner decision 2026-10-21).
  if (!segment.voice_id) return t("speaker.others");
  return t("speaker.voice", { value: segment.voice_id.replace(/^remote-/, "") });
}

let speakerEditorSnapshot = null;
let speakerEditorSelection = new Set();

function updateSpeakerSelection() {
  elements.speakerSelectionCount.textContent = t("speakers.selected", { count: speakerEditorSelection.size });
  elements.speakerAssignmentSave.disabled = !speakerEditorSelection.size;
  elements.speakerUtteranceList.querySelectorAll("input[type=checkbox]").forEach((input) => {
    input.checked = speakerEditorSelection.has(input.value);
  });
}

function openSpeakerEditor(snapshot, selectedSegment = "") {
  speakerEditorSnapshot = snapshot;
  speakerEditorSelection = new Set(selectedSegment ? [selectedSegment] : []);
  elements.speakerEditStatus.textContent = "";
  elements.speakerAssignmentName.value = "";
  elements.speakerEditHelp.textContent = t("speakers.help");
  const names = document.createDocumentFragment();
  const choices = document.createDocumentFragment();
  choices.append(new Option(t("speakers.target"), ""));
  for (const person of snapshot.speakers || []) {
    if (person.unassigned) continue;
    const row = document.createElement("form");
    row.className = "speaker-name-row";
    row.append(textNode("span", "", `${person.name} · ${person.count}`));
    const input = document.createElement("input");
    input.value = person.name;
    input.maxLength = 80;
    input.required = true;
    input.setAttribute("aria-label", `${t("speakers.rename")}: ${person.name}`);
    const save = textNode("button", "quiet-button", t("speakers.rename"));
    save.type = "submit";
    row.append(input, save);
    row.addEventListener("submit", (event) => {
      event.preventDefault();
      void saveSpeakerEdit({ operation: "rename", speaker_id: person.id, name: input.value }, save);
    });
    names.append(row);
    choices.append(new Option(person.name, person.id));
  }
  elements.speakerNameList.replaceChildren(names);
  elements.speakerAssignmentTarget.replaceChildren(choices);
  const utterances = document.createDocumentFragment();
  for (const segment of snapshot.segments || []) {
    const row = document.createElement("label");
    row.className = "speaker-edit-utterance";
    const check = document.createElement("input");
    check.type = "checkbox";
    check.value = segment.segment_id;
    check.checked = speakerEditorSelection.has(check.value);
    check.addEventListener("change", () => {
      if (check.checked) speakerEditorSelection.add(check.value);
      else speakerEditorSelection.delete(check.value);
      updateSpeakerSelection();
    });
    const author = textNode("strong", "", speakerLabel(segment));
    author.append(textNode("time", "", localTime(segment.timestamp)));
    row.append(check, author, textNode("span", "", segment.text));
    utterances.append(row);
  }
  elements.speakerUtteranceList.replaceChildren(utterances);
  updateSpeakerSelection();
  if (!elements.speakerDialog.open) elements.speakerDialog.showModal();
  if (selectedSegment) {
    const check = elements.speakerUtteranceList.querySelector(`input[value="${CSS.escape(selectedSegment)}"]`);
    check?.closest("label").scrollIntoView({ block: "center" });
  }
}

async function saveSpeakerEdit(payload, button) {
  const meetingId = speakerEditorSnapshot?.meeting_id;
  if (!meetingId) return;
  button.disabled = true;
  elements.speakerEditStatus.textContent = "…";
  try {
    const data = await post("/api/speakers", { ...payload, meeting_id: meetingId });
    openSpeakerEditor(data.transcript);
    elements.speakerEditStatus.textContent = t("speakers.saved");
    if (activeTranscript?.meeting_id === meetingId) {
      transcriptSignature = "";
      await state();
    }
    if (selectedArchiveMeeting === meetingId && !elements.archiveDialog.hidden) await loadArchiveMeeting(meetingId);
  } catch (error) {
    elements.speakerEditStatus.textContent = plainError(error);
  } finally {
    button.disabled = false;
  }
}

elements.speakerEdit.addEventListener("click", () => { if (activeTranscript) openSpeakerEditor(activeTranscript); });
elements.speakerEditClose.addEventListener("click", () => elements.speakerDialog.close());
elements.speakerSelectPending.addEventListener("click", () => {
  speakerEditorSelection = new Set((speakerEditorSnapshot?.segments || []).filter(s => s.speaker_id === "unassigned").map(s => s.segment_id));
  updateSpeakerSelection();
});
elements.speakerSelectClear.addEventListener("click", () => { speakerEditorSelection.clear(); updateSpeakerSelection(); });
elements.speakerAssignmentSave.addEventListener("click", () => void saveSpeakerEdit({
  operation: "assign", segment_ids: [...speakerEditorSelection],
  speaker_id: elements.speakerAssignmentTarget.value, name: elements.speakerAssignmentName.value,
}, elements.speakerAssignmentSave));

function renderTranscript(transcript) {
  if (activeTranscript?.meeting_id !== transcript.meeting_id) recognitionResumeError = "";
  const previous = activeTranscript;
  activeTranscript = transcript;
  elements.copyDialog.disabled = !transcript.segments.length;
  const translated = transcript.segments.filter((segment) => segment.translation_en);
  const latestTranslation = translated.at(-1);
  elements.translationJump.hidden = !latestTranslation;
  if (latestTranslation) {
    elements.translationJump.textContent = t("transcript.translation_jump", { count: translated.length });
    elements.translationJump.title = t("transcript.translation_hint", { time: localTime(latestTranslation.timestamp) });
  }
  if (["needs_choice", "unavailable"].includes(transcript.translation_state)) {
    // Translation waits for an AI choice; say so instead of silently not translating.
    elements.translationJump.hidden = false;
    elements.translationJump.textContent = t("transcript.translation_needs_ai");
    elements.translationJump.title = transcript.translation_error ? plainError(transcript.translation_error) : "";
  }
  elements.note.textContent = t("note.button", { time: timecodeLabel(transcript) });
  elements.meetingTitle.textContent = transcript.display_meeting || transcript.meeting || "Встреча";
  elements.liveStatus.classList.toggle("live", Boolean(transcript.live));
  elements.liveStatus.classList.toggle("error", Boolean(transcript.error || transcript.status === "error"));
  elements.liveStatus.title = ["unavailable", "error"].includes(transcript.status) ? plainError(transcript.status_reason) : "";
  if (transcript.error) {
    elements.liveStatus.lastChild.textContent = t("status.waiting_recording");
  } else if (transcript.live) {
    elements.liveStatus.lastChild.textContent = t("status.live");
  } else if (transcript.status === "finished") {
    elements.liveStatus.lastChild.textContent = t("status.finished");
  } else if (transcript.status === "loading") {
    elements.liveStatus.lastChild.textContent = t("status.model_loading");
  } else if (transcript.status === "unavailable") {
    elements.liveStatus.lastChild.textContent = t("status.unavailable");
  } else if (transcript.status === "overloaded") {
    elements.liveStatus.lastChild.textContent = t("status.overloaded");
  } else if (transcript.status === "paused") {
    elements.liveStatus.lastChild.textContent = t("recognition.paused");
  } else if (transcript.status === "error") {
    elements.liveStatus.lastChild.textContent = t("recognition.error");
  } else {
    elements.liveStatus.lastChild.textContent = t("status.no_fresh");
  }

  // In Call the transcript is stamped in elapsed call time, the bar's clock (G1); elsewhere in clock time.
  const start = ["call", "after"].includes(document.body.dataset.view) ? callStartIso({ ...window.appState, transcript }) : "";
  const signature = `${transcript.meeting_id}:${transcript.updated_at}:${transcript.segments.length}:${transcript.translation_revision || 0}:${transcript.speaker_revision || 0}:${start}`;
  // A glossary edit changes the displayed words without changing the recording revision.
  if (signature === transcriptSignature && transcript.segments.every((line, i) => line.text === previous.segments[i].text)) return;
  transcriptSignature = signature;

  const audioDropoutActive = transcript.capture_warnings?.some((warning) => !warning.ended_at);
  // The far end lost mid-call says so plainly, with since when (MEETONTRACK-207).
  const otherLost = (transcript.live || transcript.status === "recording") && transcript.capture_warnings?.find(
    (warning) => warning.reason === "system-audio-lost" && !warning.ended_at);
  const lostAt = new Date(otherLost?.started_at || "");
  elements.transcriptMeta.classList.toggle("fail", Boolean(otherLost) && !transcript.error);
  elements.transcriptMeta.textContent = transcript.error
    ? t("error.transcript")
    : otherLost
      ? t("transcript.other_lost", { time: Number.isNaN(lostAt.getTime()) ? "—"
        : new Intl.DateTimeFormat(uiLanguage === "ru" ? "ru-RU" : "en-GB", { timeStyle: "short" }).format(lostAt) })
    : audioDropoutActive
      ? t("transcript.capture_lost")
    : transcript.status === "overloaded"
      ? t("transcript.overloaded_meta", { age: ageLabel(transcript.latest_age_seconds) })
      : t("transcript.latest_meta", { age: ageLabel(transcript.latest_age_seconds) });
  elements.transcriptMeta.title = audioDropoutActive
    ? t("transcript.capture_lost_hint") : "";

  const nearBottom =
    elements.transcript.scrollHeight - elements.transcript.scrollTop - elements.transcript.clientHeight < 120;
  const fragment = document.createDocumentFragment();

  if (!transcript.segments.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.append(
      textNode("strong", "", transcript.error ? t(start ? "call.transcript_failed" : "transcript.failed") : t(start ? "call.transcript_empty" : "transcript.empty_title")),
      textNode(
        "span",
        "",
        transcript.error ? t("error.transcript") : t("transcript.empty_text"),
      ),
    );
    fragment.append(empty);
  } else {
    for (const segment of transcript.segments) {
      const row = document.createElement("article");
      row.className = `utterance ${segment.source}`;
      row.dataset.timestamp = segment.timestamp;
      const speaker = document.createElement("div");
      speaker.className = "speaker";
      const nameButton = textNode("button", "speaker-name-button", speakerLabel(segment));
      nameButton.type = "button";
      nameButton.title = t("speakers.edit_hint");
      nameButton.addEventListener("click", () => openSpeakerEditor(transcript, segment.segment_id));
      speaker.append(nameButton);
      if (segment.speaker_identity === "unverified") {
        speaker.title = t("transcript.capture_lost_hint");
      } else if (segment.speaker_confidence === "call-window") {
        speaker.title = t("speaker.window_hint");
      } else if (segment.speaker_confidence === "acoustic-diarization" || segment.voice_id) {
        speaker.title = ["visual-active-speaker", "visual-voice-map"].includes(segment.speaker_confidence)
          ? t("speaker.name_hint")
          : t("speaker.voice_hint");
      } else if (segment.speaker_confidence) {
        speaker.title = t("speaker.name_hint");
      }
      const body = document.createElement("div");
      body.className = "body";
      if (segment.translation_en) {
        body.append(
          textNode("p", "translation", segment.translation_en),
          textNode("p", "text original", segment.text),
        );
      } else {
        body.append(textNode("p", "text", segment.text));
      }
      if (segment.spans_boundary) body.append(textNode("small", "boundary-provenance", t("meeting.crossing")));
      if (segment.boundary_unassigned) body.append(textNode("small", "boundary-provenance", t("meeting.unassigned")));
      speaker.append(textNode("time", "", (start && callClock(start, Date.parse(segment.timestamp))) || localTime(segment.timestamp)));
      row.append(speaker, body);
      fragment.append(row);
    }
  }

  elements.transcript.replaceChildren(fragment);
  if (nearBottom || !elements.transcript.dataset.initialized) {
    elements.transcript.scrollTop = elements.transcript.scrollHeight;
    elements.transcript.dataset.initialized = "true";
  }
}

function renderFrames(frames) {
  elements.frameCount.textContent = String(frames.length);
  const signature = JSON.stringify(frames);
  if (signature === frameSignature) return;
  frameSignature = signature;
  const fragment = document.createDocumentFragment();
  if (!frames.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state frames-empty";
    empty.append(
      textNode("strong", "", t("frames.empty_title")),
      textNode("span", "", t("frames.empty_text")),
    );
    fragment.append(empty);
  } else {
    for (const frame of frames) {
      const link = document.createElement("a");
      link.className = "frame-card";
      link.href = frame.url;
      link.target = "_blank";
      link.rel = "noopener";
      const image = document.createElement("img");
      image.src = frame.url;
      image.loading = "lazy";
      image.alt = frame.speaker
        ? t("frames.alt_speaker", { speaker: frame.speaker })
        : t("frames.alt");
      const caption = document.createElement("div");
      caption.className = "frame-caption";
      caption.append(
        textNode("strong", "", frame.speaker || t("frames.speaker_unknown")),
        textNode("time", "", localTime(frame.captured_at)),
      );
      link.append(image, caption);
      fragment.append(link);
    }
  }
  elements.framesGrid.replaceChildren(fragment);
}

function renderFrameStatus(status) {
  const value = status || {};
  elements.frameStatus.classList.toggle("error", Boolean(value.last_error));
  if (value.last_error) {
    elements.frameStatus.textContent = t("frames.error", { error: plainError(value.last_error) });
  } else if (value.last_success_at) {
    elements.frameStatus.textContent = t("frames.ok", { time: localTime(value.last_success_at) });
  } else {
    elements.frameStatus.textContent = t("frames.armed");
  }
}

// The Chat tab is the owner's own conversation: his questions, the notes he saves from the
// composer and the answers to him. Auto-analysis never lands here (it feeds Call overview).
function chatEntries(messages, journal) {
  const entries = [];
  let at = "";
  for (const message of messages) {
    if (message.kind === "insight") continue;  // defence in depth; the server already leaves them out
    at = message.at || at;
    entries.push({ ...message, at });
  }
  for (const note of journal) {
    if (note.category === "NOTE" && note.source === "user_note") {
      entries.push({ role: "user", kind: "note", text: note.text || "", at: note.created_at || "" });
    }
  }
  // Older saved messages carry no time: they keep their order and come first.
  return entries.map((entry, index) => ({ entry, index }))
    .sort((a, b) => (a.entry.at || "").localeCompare(b.entry.at || "") || a.index - b.index)
    .map((item) => item.entry);
}

function renderMessages(copilot, journal = []) {
  const entries = chatEntries(copilot.messages, journal);
  // Busy with an auto-analysis is not an answer to the owner: no "thinking" bubble for it.
  const answering = requestBusy || (copilot.busy && copilot.messages.at(-1)?.role === "user");
  const signature = `${uiLanguage}:${answering}:${JSON.stringify(entries)}`;
  if (signature === renderedMessages) return;
  const wasInitialized = elements.chat.dataset.initialized === "true";
  const oldScrollTop = elements.chat.scrollTop;
  const distanceFromBottom = elements.chat.scrollHeight
    - elements.chat.scrollTop
    - elements.chat.clientHeight;
  const shouldFollowLatest = !wasInitialized || chatPinnedToLatest || distanceFromBottom < 72;
  renderedMessages = signature;
  const fragment = document.createDocumentFragment();

  if (!entries.length && !answering) {
    fragment.append(elements.welcome);
    elements.welcome.hidden = false;
  } else {
    elements.welcome.hidden = true;
    for (const message of entries) {
      const article = document.createElement("article");
      article.className = `message ${message.role} ${message.kind || "answer"}`;
      const label = message.kind === "note" ? t("message.note")
        : message.role === "user" ? t("message.you") : "MeetOnTrack";
      article.append(
        textNode("div", "message-label", label),
        textNode("p", "message-text", readableAnswer(message.text)),
      );
      fragment.append(article);
    }
    if (answering) {
      const thinking = document.createElement("article");
      thinking.className = "message assistant";
      thinking.append(
        textNode("div", "message-label", "MeetOnTrack"),
        textNode("p", "message-text thinking", t("message.thinking")),
      );
      fragment.append(thinking);
    }
  }
  elements.chat.replaceChildren(fragment);
  if (shouldFollowLatest) {
    elements.chat.scrollTop = elements.chat.scrollHeight;
    chatPinnedToLatest = true;
  } else {
    elements.chat.scrollTop = oldScrollTop;
  }
  elements.chat.dataset.initialized = "true";
  updateChatLatestButton();
  // AI and auto-analysis failures surface in the red blocker banner (getting-started.js);
  // the normal state needs no status line on the main screen.
}

function repositoryProvider(repo) {
  const remotes = repo.remotes || [];
  const remoteText = remotes
    .map((item) => `${item.name || ""} ${item.url || ""}`)
    .join(" ")
    .toLowerCase();
  if (remoteText.includes("git.aiagentlbs.com")) {
    return { key: "gitlab-aiagentlbs", label: "GitLab · git.aiagentlbs.com", rank: 0 };
  }
  if (remoteText.includes("github.com")) {
    return { key: "github", label: "GitHub", rank: 2 };
  }
  if (remoteText.includes("gitlab")) {
    return { key: "gitlab", label: "GitLab", rank: 1 };
  }
  return { key: "other", label: t("provider.other"), rank: 3 };
}

function renderRepositoryCatalog() {
  const query = elements.repoSearch.value.trim().toLowerCase();
  const fragment = document.createDocumentFragment();
  const visible = repositoryCatalog
    .filter((repo) => {
      const remote = (repo.remotes || []).map((item) => item.url || "").join(" ");
      return `${repo.name} ${repo.path} ${remote}`.toLowerCase().includes(query);
    })
    .sort((left, right) => {
      const leftSelected = selectedRepositoryPaths.has(left.path) ? 0 : 1;
      const rightSelected = selectedRepositoryPaths.has(right.path) ? 0 : 1;
      if (leftSelected !== rightSelected) return leftSelected - rightSelected;
      const providerRank = repositoryProvider(left).rank - repositoryProvider(right).rank;
      if (providerRank) return providerRank;
      return left.name.localeCompare(right.name, "ru", { sensitivity: "base" });
    });
  let previousGroup = "";
  for (const repo of visible) {
    const selected = selectedRepositoryPaths.has(repo.path);
    const provider = repositoryProvider(repo);
    const group = selected ? "selected" : provider.key;
    if (group !== previousGroup) {
      const heading = selected
        ? t("repos.selected", { count: selectedRepositoryPaths.size })
        : provider.label;
      fragment.append(textNode("div", "repo-group-title", heading));
      previousGroup = group;
    }
    const label = document.createElement("label");
    label.className = `repo-row${selected ? " selected" : ""}`;
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = selected;
    checkbox.disabled = !checkbox.checked && selectedRepositoryPaths.size >= maxActiveRepositories;
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) selectedRepositoryPaths.add(repo.path);
      else selectedRepositoryPaths.delete(repo.path);
      renderRepositoryCatalog();
    });
    const text = document.createElement("span");
    text.className = "repo-row-text";
    const title = document.createElement("span");
    title.className = "repo-title";
    title.append(
      textNode("strong", "", repo.name),
      textNode("span", `repo-provider ${provider.key}`, provider.label),
    );
    text.append(
      title,
      textNode("span", "repo-path", repo.path),
    );
    const remote = (repo.remotes || [])[0]?.url;
    if (remote) text.append(textNode("span", "repo-remote", remote));
    label.append(checkbox, text);
    fragment.append(label);
  }
  if (!visible.length) {
    fragment.append(textNode("div", "repo-empty", t("repos.empty")));
  }
  elements.repoList.replaceChildren(fragment);
  elements.repoSelectionCount.textContent = t("repos.selection_count", {
    count: selectedRepositoryPaths.size,
    max: maxActiveRepositories,
  });
  elements.repoSave.disabled = selectedRepositoryPaths.size < 1 || selectedRepositoryPaths.size > maxActiveRepositories;
}

function renderProjectOptions() {
  const fragment = document.createDocumentFragment();
  let previousGroup = "";
  for (const choice of projectChoices) {
    const group = choice.kind === "project" ? "projects"
      : choice.kind === "repository" ? "repositories" : "modes";
    if (group !== previousGroup) {
      fragment.append(textNode("div", "project-group-title", t(`project.group_${group}`)));
      previousGroup = group;
    }
    const button = document.createElement("button");
    button.type = "button";
    button.className = `project-option${choice.value === projectSelection ? " selected" : ""}`;
    button.disabled = !projectMeetingId;
    const label = choice.kind === "auto" ? t("project.auto")
      : choice.kind === "all" ? t("project.all")
        : choice.kind === "repository" ? t("project.only_repo", { name: choice.name })
          : choice.name;
    const detail = choice.kind === "auto" ? t("project.auto_detail")
      : choice.kind === "all" ? t("project.all_detail", {
          count: repositoryCountLabel(choice.repositories.length),
        }) : choice.repositories.join(" · ");
    button.append(
      textNode("strong", "project-option-name", label),
      textNode("span", "project-option-detail", detail),
    );
    if (choice.value === projectSelection) {
      button.append(textNode("span", "project-option-selected", t("project.selected")));
    }
    button.addEventListener("click", () => void chooseProject(choice.value));
    fragment.append(button);
  }
  elements.projectOptions.replaceChildren(fragment);
}

async function openProjectDialog() {
  elements.projectHelp.textContent = t("project.loading");
  elements.projectHelp.classList.remove("error");
  elements.projectDialog.showModal();
  try {
    const data = await getJSON("/api/projects");
    projectMeetingId = data.meeting_id || "";
    projectChoices = data.choices || [];
    projectSelection = data.selection || "auto";
    const count = projectChoices.find((choice) => choice.kind === "all")?.repositories.length || 0;
    elements.projectHelp.textContent = projectMeetingId
      ? t("project.choose_help", { count: repositoryCountLabel(count) })
      : t("project.no_meeting");
    renderProjectOptions();
  } catch (error) {
    elements.projectHelp.textContent = plainError(error);
    elements.projectHelp.classList.add("error");
  }
}

async function chooseProject(selection) {
  elements.projectHelp.textContent = t("project.saving");
  elements.projectOptions.querySelectorAll("button").forEach((button) => { button.disabled = true; });
  try {
    await post("/api/project", { meeting_id: projectMeetingId, selection });
    projectSelection = selection;
    elements.projectDialog.close();
    autoAnalysisPrimed = "";
    await state();
  } catch (error) {
    elements.projectHelp.textContent = plainError(error);
    elements.projectHelp.classList.add("error");
    renderProjectOptions();
  }
}

async function openRepositoryDialog() {
  elements.repoHelp.textContent = t("repos.loading");
  elements.repoHelp.classList.remove("error");
  elements.repoDialog.showModal();
  try {
    const data = await getJSON("/api/repositories");
    repositoryCatalog = data.repositories || [];
    selectedRepositoryPaths = new Set(data.active_paths || []);
    maxActiveRepositories = data.max_active || 15;
    elements.repoSearch.value = "";
    const aiAgentLabsGitLab = repositoryCatalog.filter(
      (repo) => repositoryProvider(repo).key === "gitlab-aiagentlbs",
    ).length;
    elements.repoHelp.textContent = t("repos.loaded", { count: aiAgentLabsGitLab });
    renderRepositoryCatalog();
    elements.repoSearch.focus();
  } catch (error) {
    elements.repoHelp.textContent = plainError(error);
    elements.repoHelp.classList.add("error");
  }
}

async function saveRepositorySelection() {
  elements.repoSave.disabled = true;
  elements.repoHelp.textContent = t("repos.saving");
  elements.repoHelp.classList.remove("error");
  try {
    await post("/api/repositories", { paths: [...selectedRepositoryPaths] });
    elements.repoDialog.close();
    await state();
  } catch (error) {
    elements.repoHelp.textContent = plainError(error);
    elements.repoHelp.classList.add("error");
    elements.repoSave.disabled = false;
  }
}

function memoDetails(markdown, label) {
  const details = document.createElement("details");
  details.className = "call-plan-memo";
  details.open = true;
  const body = textNode("div", "memo-details", "");
  body.append(...homeMemoBody(markdown, []));
  details.append(textNode("summary", "", label), body);
  return details;
}

function externalLink(label, url) {
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.target = "_blank";
  anchor.rel = "noopener noreferrer";
  anchor.textContent = label;
  return anchor;
}

function memoNodes(plan) {
  const nodes = [];
  if (plan.memo_markdown) nodes.push(memoDetails(plan.memo_markdown, t("plan.memo")));
  if (plan.talk_track_markdown) nodes.push(memoDetails(plan.talk_track_markdown, t("plan.talk_track")));
  if (plan.memo_url && homeSafeLink(plan.memo_url)) nodes.push(externalLink(t("plan.memo_open"), plan.memo_url));
  return nodes;
}

// MEETONTRACK-266: preserve reading position and expanded paragraphs across live plan updates.
let callMemoSignature = "";
function renderCallMemo(plan) {
  const available = Boolean(plan?.memo_markdown?.trim() || plan?.talk_track_markdown?.trim());
  const tab = document.getElementById("call-memo-tab");
  if (!available && tab.getAttribute("aria-selected") === "true") {
    document.querySelector('[data-content-view="board"]').click();
  }
  tab.hidden = !available;
  for (const id of ["call-memo-open", "call-more-memo"]) document.getElementById(id).hidden = !available;
  const signature = available ? JSON.stringify([uiLanguage, plan.meeting_id, plan.memo_markdown, plan.talk_track_markdown, plan.memo_url]) : "";
  if (signature === callMemoSignature) return;
  callMemoSignature = signature;
  const panel = document.getElementById("call-memo");
  panel.replaceChildren();
  if (available) {
    const body = textNode("div", "memo-details", "");
    body.append(...homeMemoBody(plan.memo_markdown, []));
    if (plan.talk_track_markdown) body.append(textNode("h4", "", t("plan.talk_track")), ...homeMemoBody(plan.talk_track_markdown, []));
    if (plan.memo_url && homeSafeLink(plan.memo_url)) body.append(externalLink(t("plan.memo_open"), plan.memo_url));
    panel.append(body);
  }
}

// Microphone, call audio and recorder, for the call status (shell.js). A failed fetch keeps the last answer.
async function refreshPermissions(fresh = false) {
  try {
    window.permissionsData = await getJSON(fresh ? "/api/permissions?fresh=1" : "/api/permissions");
  } catch {}
}

// Today's and tomorrow's meetings, polled for Home (home.js renders them), with the permissions. A failed fetch
// keeps the last agenda, marked stale on Home; before the first one arrives Home says it could not load them.
async function refreshAgenda() {
  const permissions = refreshPermissions();
  try {
    window.agendaData = await getJSON("/api/agenda");
    window.agendaFailed = false;
    window.agendaLoadedAt = Date.now();
  } catch {
    window.agendaFailed = true;
  }
  await permissions;
  window.renderShell?.();
}

// MEETONTRACK-265: the call script, each step marked by what the owner's microphone already said.
let callScriptSignature = "";
let callScriptNext = "";
function renderCallScript(plan) {
  const script = plan?.script?.steps?.length ? plan.script : null;
  const state = window.appState;
  const prompter = state?.transcript?.status === "recording" && state.teleprompter;
  const control = document.getElementById("call-prompter");
  control.hidden = !prompter;
  const toggle = control.querySelector("input");
  if (prompter && !toggle.disabled) toggle.checked = prompter.enabled;
  const available = Boolean(script || prompter);
  const steps = document.getElementById("call-script-steps");
  elements.callScriptCount.hidden = !script;
  if (!available && elements.callScriptTab.getAttribute("aria-selected") === "true") {
    document.querySelector('[data-content-view="board"]').click();
  }
  elements.callScriptTab.hidden = !available;
  for (const id of ["call-script-open", "call-more-script"]) document.getElementById(id).hidden = !available;
  if (!script) {
    callScriptSignature = "";
    steps.replaceChildren();
    return;
  }
  elements.callScriptCount.textContent = String(script.steps.filter((step) => step.status !== "said").length);
  const signature = `${uiLanguage}:${JSON.stringify(script)}`;
  if (signature === callScriptSignature) return;
  callScriptSignature = signature;
  const fragment = document.createDocumentFragment();
  fragment.append(textNode("p", "call-plan-intro", t(script.from === "file" ? "script.file"
    : script.kind === "pitch" ? "script.pitch" : "script.listen")));
  const score = document.createElement("div");
  score.className = "call-plan-score";
  score.append(textNode("strong", "", t("script.progress", { said: script.said ?? 0, total: script.total ?? script.steps.length })));
  const progress = document.createElement("progress");
  progress.max = Math.max(1, script.steps.length);
  progress.value = script.said ?? 0;
  score.append(progress, textNode("span", "call-plan-group-scores", t("script.delay")));
  fragment.append(score);
  const markers = { said: "✓", partly: "◐", skipped: "–", open: "○" };
  for (const step of script.steps) {
    const next = step.id === script.next;
    const status = step.status || "open";
    const card = document.createElement("article");
    card.className = `call-plan-item script-step ${status}${next ? " next" : ""}`;
    card.dataset.step = step.id;
    const marker = textNode("span", "call-plan-marker", next ? "→" : markers[status] || "○");
    marker.setAttribute("aria-hidden", "true");
    const body = document.createElement("div");
    const state = next ? t("script.next") : status === "open" ? "" : t(`script.${status}`);
    if (step.title || state) body.append(textNode("small", "script-step-title", [step.title, state].filter(Boolean).join(" · ")));
    body.append(textNode("p", "call-plan-item-text", step.say));
    card.append(marker, body);
    fragment.append(card);
  }
  steps.replaceChildren(fragment);
  if (script.next && script.next !== callScriptNext && !elements.callScript.hidden) {
    elements.callScript.querySelector(`[data-step="${CSS.escape(script.next)}"]`)?.scrollIntoView({ block: "nearest" });
  }
  callScriptNext = script.next || "";
}

function renderCallPlan(plan) {
  currentCallPlan = plan;
  renderCallScript(plan);
  renderCallMemo(plan);
  // The open Preparation tab going away hands the pane to Call overview, never a blank one.
  if (!plan && elements.callPlanTab.getAttribute("aria-selected") === "true") {
    document.querySelector('[data-content-view="board"]').click();
  }
  elements.callPlanTab.hidden = !plan;
  if (!plan) {
    callPlanSignature = "";
    selectedPlanMeetingId = "";
    elements.callPlan.replaceChildren();
    return;
  }
  selectedPlanMeetingId = plan.meeting_id;
  elements.callPlanCount.textContent = String(plan.items.filter((item) => item.status !== "resolved").length);
  const signature = `${uiLanguage}:${JSON.stringify(plan)}`;
  if (signature !== callPlanSignature) {
    callPlanSignature = signature;
    const fragment = document.createDocumentFragment();
    fragment.append(textNode("h3", "call-plan-title", plan.title));
    if (plan.match === "time-only") fragment.append(textNode("p", "call-plan-tentative", t("plan.tentative")));
    if (plan.match === "calendar") fragment.append(textNode("p", "call-plan-tentative", t("plan.calendar")));
    if (plan.source_label) fragment.append(textNode("p", "call-plan-source", t("plan.source", { source: plan.source_label })));
    if (plan.intro) fragment.append(textNode("p", "call-plan-intro", plan.intro));
    fragment.append(...memoNodes(plan));
    const score = document.createElement("div");
    score.className = "call-plan-score";
    score.append(textNode("strong", "", t("plan.score", plan.score)));
    const progress = document.createElement("progress");
    progress.max = Math.max(1, plan.score.total);
    progress.value = plan.score.resolved;
    score.append(progress);
    const groupScores = document.createElement("div");
    groupScores.className = "call-plan-group-scores";
    for (const kind of ["question", "risk", "objection"]) {
      const group = plan.score.by_kind?.[kind];
      if (!group?.total) continue;
      groupScores.append(textNode("span", "", t("plan.group_score", {
        label: t(`plan.${kind}`), resolved: group.resolved, total: group.total,
      })));
    }
    score.append(groupScores);
    fragment.append(score);
    if (plan.links.length) {
      fragment.append(textNode("h4", "call-plan-section-title", t("plan.links")));
      const links = document.createElement("div");
      links.className = "call-plan-links";
      for (const link of plan.links) {
        const anchor = document.createElement("a");
        anchor.href = link.url;
        anchor.target = "_blank";
        anchor.rel = "noopener noreferrer";
        anchor.textContent = link.label;
        links.append(anchor);
      }
      fragment.append(links);
    }
    for (const kind of ["question", "risk", "objection"]) {
      const items = plan.items.filter((item) => item.kind === kind);
      if (!items.length) continue;
      fragment.append(textNode("h4", "call-plan-section-title", t(`plan.${kind}`)));
      for (const item of items) {
        const card = document.createElement("article");
        card.className = `call-plan-item ${item.status}`;
        const marker = textNode("span", "call-plan-marker", item.status === "resolved" ? "✓" : item.status === "clarify" ? "?" : "○");
        marker.setAttribute("aria-hidden", "true");
        const text = textNode("p", "call-plan-item-text", item.text);
        const select = document.createElement("select");
        select.setAttribute("aria-label", `${item.text}: ${t("plan.tab")}`);
        for (const status of ["open", "resolved", "clarify"]) {
          const option = document.createElement("option");
          option.value = status;
          option.textContent = t(`plan.${kind}.${status}`);
          option.selected = item.status === status;
          select.append(option);
        }
        select.addEventListener("change", async () => {
          select.disabled = true;
          try {
            const result = await post("/api/call-plan/status", {
              meeting_id: plan.meeting_id, item_id: item.id, status: select.value,
            });
            callPlanSignature = "";
            renderCallPlan(result.call_plan);
            renderCallBoard(result.call_plan, currentJournal);
          } catch (error) {
            select.value = item.status;
            elements.help.textContent = plainError(error);
            elements.help.classList.add("error");
          } finally {
            select.disabled = false;
          }
        });
        card.append(marker, text, select);
        if (item.evidence) card.append(textNode("small", "call-plan-evidence", t("plan.evidence", { quote: item.evidence })));
        fragment.append(card);
      }
    }
    elements.callPlan.replaceChildren(fragment);
  }
}

// "0 открыто · 2 закрыто" -> "2 закрыто": every counter template puts the number first.
const nonZero = (text) => text.split(" · ").filter((part) => !/^0\s/u.test(part)).join(" · ");

function questionReply(item) {
  const resolved = item.status === "resolved";
  const text = resolved ? item.answer : item.reply;
  return text ? `${t(resolved ? "board.answer" : "board.suggestion")}: ${text}` : "";
}

function renderCallBoard(plan, journal) {
  currentJournal = journal;
  const call = document.body.dataset.view === "call";
  const signature = `${call}:${uiLanguage}:${[...boardStatuses]}:${activeTranscript?.meeting_id}:${JSON.stringify(plan)}:${JSON.stringify(journal)}`;
  if (signature === callBoardSignature) return;
  callBoardSignature = signature;
  const scrolls = Object.fromEntries([...elements.callBoard.querySelectorAll("[data-board-list]")]
    .map((list) => [list.dataset.boardList, list.scrollTop]));
  const entries = (plan?.items || []).map((item) => ({ ...item, origin: "plan",
    lane: item.kind === "question" ? "mine" : "risks", category: item.kind === "objection" ? "OBJECTION" : "RISK" }));
  for (const item of journal) {
    // A contradiction is a clarification to ask the client, never a risk (L5).
    const lane = ["ASK", "CONTRADICTION"].includes(item.category) ? "mine"
      : ["INCOMING_QUESTION", "OPEN_QUESTION"].includes(item.category) ? "incoming"
      : ["RISK", "OBJECTION"].includes(item.category) ? "risks" : "";
    if (lane) entries.push({ ...item, origin: "journal", lane, status: item.status || "open" });
  }
  // In Call the board has no status filter, and a live hint that repeats a prepared item of its own lane shows once
  // (C1); a question put to the user is never dropped for one prepared for the client (J6).
  const statuses = call ? new Set(BOARD_STATUSES) : boardStatuses;
  if (call) {
    const prepared = entries.filter((item) => item.origin === "plan");
    for (let index = entries.length - 1; index >= 0; index--) {
      const item = entries[index];
      if (item.origin === "journal" && prepared.some((plan) => plan.lane === item.lane
        && callSame(callLine(plan.text).rest, callLine(item.text).rest))) entries.splice(index, 1);
    }
  }
  const fragment = document.createDocumentFragment();
  const summary = document.createElement("div");
  summary.className = "board-summary";
  const filters = document.createElement("div");
  filters.className = "board-filters";
  filters.setAttribute("role", "group");
  filters.setAttribute("aria-label", t("board.filter"));
  for (const status of BOARD_STATUSES) {
    const count = entries.filter((item) => item.status === status).length;
    const toggle = textNode("button", `board-summary-status ${status}`, `${t(`board.${status}`)} ${count}`);
    toggle.type = "button";
    toggle.dataset.statusFilter = status;
    toggle.setAttribute("aria-pressed", String(boardStatuses.has(status)));
    toggle.addEventListener("click", () => {
      if (boardStatuses.has(status)) boardStatuses.delete(status);
      else boardStatuses.add(status);
      renderCallBoard(currentCallPlan, currentJournal);
      elements.callBoard.querySelector(`[data-status-filter="${status}"]`)?.focus();
      void savePreference({ call_overview_statuses: BOARD_STATUSES.filter((item) => boardStatuses.has(item)) }, helpStatus);
    });
    filters.append(toggle);
  }
  summary.append(filters);
  if (plan?.links?.length) {
    const materials = document.createElement("details");
    materials.className = "board-materials";
    materials.append(textNode("summary", "", t("plan.links")));
    const links = document.createElement("div");
    links.className = "call-plan-links";
    for (const link of plan.links) {
      const anchor = textNode("a", "", link.label);
      anchor.href = link.url;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      links.append(anchor);
    }
    materials.append(links);
    summary.append(materials);
  }
  fragment.append(summary);
  // The summary and the journal tabs are hidden in the live Call panel.
  (call ? fragment : summary).append(...productSites(journal));
  const columns = document.createElement("div");
  columns.className = "board-columns";
  for (const lane of ["mine", "incoming", "risks"]) {
    const group = entries.filter((item) => item.lane === lane).sort((a, b) =>
      ({ clarify: 0, open: 1, resolved: 2 }[a.status] - { clarify: 0, open: 1, resolved: 2 }[b.status]));
    const section = document.createElement("section");
    section.className = `board-column ${lane}`;
    const header = document.createElement("header");
    header.className = "board-column-header";
    // In Call the headings are plain words and a zero counter is not shown (G4).
    const count = t("board.count", {
      open: group.filter((item) => item.status !== "resolved").length,
      closed: group.filter((item) => item.status === "resolved").length,
    });
    header.append(textNode("h3", "", t(call && lane !== "risks" ? `call.board_${lane}` : `board.${lane}`)));
    header.append(textNode("p", "", call ? nonZero(count) : count));
    const list = document.createElement("div");
    list.className = "board-list";
    list.dataset.boardList = lane;
    const shown = group.filter((item) => statuses.has(item.status));
    const subtypeOf = (item) => (lane === "incoming" ? (item.category === "INCOMING_QUESTION" ? "to_me" : "general")
      : lane === "risks" ? (item.category === "OBJECTION" ? "objection" : "risk")
      : item.origin === "plan" ? "prepared" : "live");
    // In Call a tag every card of the column shares says nothing, so it is left out (G4).
    const sameTag = call && new Set(group.map(subtypeOf)).size === 1;
    if (!group.length) list.append(textNode("p", "board-empty", t(call && lane === "incoming" ? "call.board_empty_incoming" : `board.empty.${lane}`)));
    else if (!statuses.size) list.append(textNode("p", "board-empty", t("board.filter_none")));
    else if (!shown.length) list.append(textNode("p", "board-empty", t("board.filter_empty")));
    for (const item of shown) {
      const card = document.createElement("article");
      card.className = `board-item ${item.status}`;
      const heading = document.createElement("div");
      heading.className = "board-item-heading";
      const light = trafficLight(item.status === "resolved" ? "green" : item.status === "clarify" ? "yellow" : "red");
      light.setAttribute("aria-label", t(`board.${item.status}`));
      light.title = t(`board.${item.status}`);
      heading.append(light);
      const mainText = readableAnswer(item.question || item.text).split(/\n|(?:Основание|Источник|Evidence|Source):/u)[0].trim();
      heading.append(textNode("p", "", mainText));
      const controls = document.createElement("div");
      controls.className = "board-item-controls";
      if (!sameTag) controls.append(textNode("span", "board-item-type", t(`board.${subtypeOf(item)}`)));
      if (item.source === "meeting_chat") controls.append(textNode("span", "board-item-type", uiLanguage === "ru" ? "Из чата аудитории" : "Audience chat"));
      const select = document.createElement("select");
      select.setAttribute("aria-label", `${mainText}: ${t("board.tab")}`);
      for (const status of ["open", "clarify", "resolved"]) {
        const option = textNode("option", "", t(`board.${status}`));
        option.value = status;
        option.selected = item.status === status;
        select.append(option);
      }
      select.addEventListener("change", async () => {
        select.disabled = true;
        try {
          const result = await post(item.origin === "plan" ? "/api/call-plan/status" : "/api/journal/status", {
            meeting_id: activeTranscript.meeting_id, item_id: item.id, status: select.value,
          });
          if (result.call_plan) renderCallPlan(result.call_plan);
          if (result.journal) renderJournal(result.journal);
          renderCallBoard(result.call_plan || currentCallPlan, result.journal || currentJournal);
        } catch (error) {
          select.value = item.status;
          elements.help.textContent = plainError(error);
          elements.help.classList.add("error");
        } finally { select.disabled = false; }
      });
      controls.append(select);
      card.append(heading);
      if (lane === "incoming") {
        const at = afterTime(item.anchor_at || item.created_at, activeTranscript?.started_at || callStartIso(window.appState));
        if (at) controls.prepend(textNode("small", "", at));
        const reply = questionReply(item);
        if (reply) card.append(textNode("p", "board-evidence", reply));
      }
      card.append(controls);
      const detail = document.createElement("details");
      const key = `${activeTranscript?.meeting_id}:${item.origin}:${item.id}`;
      detail.open = boardExpanded.has(key);
      // In Call the detail says "Источник", the feed's one word for it, never "Основание" (G5).
      const body = readableAnswer(item.text);
      detail.append(textNode("summary", "", t(call ? "call.where" : "board.details")), // one name across Call (H2)
        textNode("p", "", call ? body.replace(/(?:Основание|Evidence):/gu, `${t("call.board_details")}:`) : body));
      if (item.status === "resolved" && item.answer_quote) {
        detail.append(textNode("p", "board-evidence", t("after.quoted", { text: item.answer_quote })));
      }
      if (item.evidence) detail.append(textNode("p", "board-evidence", t("plan.evidence", { quote: item.evidence })));
      if (item.origin === "plan" && plan.source_label) detail.append(textNode("small", "", plan.source_label));
      if (item.speaker) detail.append(textNode("small", "", item.speaker));
      detail.addEventListener("toggle", () => { if (detail.open) boardExpanded.add(key); else boardExpanded.delete(key); });
      card.append(detail);
      list.append(card);
    }
    section.append(header, list);
    columns.append(section);
  }
  // Fact check is the fourth column; it keeps its own states and is not filtered by the toggles above.
  const factScroll = factColumn.querySelector(".board-list")?.scrollTop || 0;  // read before it moves
  columns.append(factColumn);
  fragment.append(columns);
  elements.callBoard.replaceChildren(fragment);
  const factList = factColumn.querySelector(".board-list");
  if (factList) factList.scrollTop = factScroll;
  for (const list of elements.callBoard.querySelectorAll("[data-board-list]")) list.scrollTop = scrolls[list.dataset.boardList] || 0;
}

function journalLinks(item) {
  const root = document.createElement("div");
  if (!["URL", "PRODUCT", "SERVICE"].includes(item.category)) return root;
  root.className = "journal-links";
  const urls = new Set();
  const candidates = item.url_source === "web" && item.url ? [item.url]
    : ((item.text || "").match(/(?:https?:\/\/|www\.)[^\s<>"'\])}]+/giu) || [])
      .map(value => value.replace(/[.,;:!?]+$/u, "").replace(/^www\./iu, "https://www."));
  for (const candidate of candidates) {
    try {
      const url = new URL(candidate);
      if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || /(^|\.)zoom\.us$/iu.test(url.hostname)) continue;
      url.search = "";
      url.hash = "";
      urls.add(url.href);
    } catch { /* Malformed OCR is not a usable link. */ }
  }
  const homepage = item.url_source === "web" && urls.size;
  root.append(textNode("small", "", uiLanguage === "ru"
    ? (homepage ? "Сайт сервиса · не ссылка на конкретный материал" : urls.size ? "URL из встречи" : "URL не найден в материалах встречи")
    : (homepage ? "Service website · not a specific meeting resource" : urls.size ? "URL from meeting" : "No URL found in meeting materials")));
  for (const url of urls) {
    const link = textNode("a", "", url);
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    root.append(link);
  }
  return root;
}

function productSites(journal) {
  const links = document.createElement("div");
  links.className = "call-plan-links board-head";
  for (const item of journal) {
    if (item.url_source !== "web" || !item.url) continue;
    const link = journalLinks(item).querySelector("a");
    if (!link) continue;
    link.textContent = item.text;
    links.append(link);
  }
  return links.childElementCount ? [links] : [];
}

function renderJournal(items) {
  for (const [group, categories] of Object.entries(journalGroups)) {
    if (elements.journalCounts[group]) {
      elements.journalCounts[group].textContent = String(
        items.filter((item) => categories.has(item.category)).length,
      );
    }
  }
  const signature = `${journalFilter}:${JSON.stringify(items)}`;
  if (signature === journalSignature) return;
  journalSignature = signature;
  const accepted = journalGroups[journalFilter];
  const visible = accepted ? items.filter((item) => accepted.has(item.category)) : items;
  const fragment = document.createDocumentFragment();

  if (!visible.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state journal-empty";
    empty.append(
      textNode("strong", "", t("journal.empty_title")),
      textNode("span", "", t("journal.empty_text")),
    );
    fragment.append(empty);
  } else {
    for (const item of visible) {
      const card = document.createElement("article");
      card.className = `journal-card ${item.category.toLowerCase()}`;
      const header = document.createElement("div");
      header.className = "journal-card-header";
      const kind = document.createElement("div");
      kind.className = "journal-kind-wrap";
      const signal = trafficSignal(item.category);
      if (signal) kind.append(trafficLight(signal));
      kind.append(textNode(
        "span",
        "journal-kind",
        journalLabels[uiLanguage][item.category] || item.category,
      ));
      header.append(kind);
      const timing = document.createElement("div");
      timing.className = "journal-timing";
      if (item.timecode && item.anchor_at) {
        const anchor = document.createElement("button");
        anchor.type = "button";
        anchor.className = "timecode-link";
        anchor.textContent = `@ ${item.timecode.replace(/^00:/, "")}`;
        anchor.title = t("journal.anchor_title");
        anchor.addEventListener("click", () => jumpToTranscript(item.anchor_at));
        timing.append(anchor);
      }
      timing.append(textNode("time", "", localTime(item.created_at)));
      header.append(timing);
      card.append(
        header,
        textNode("p", "journal-text", readableAnswer(item.text)),
        journalLinks(item),
        textNode("div", "journal-meeting", item.meeting || t("meeting.no_title")),
      );
      fragment.append(card);
    }
  }
  elements.journalList.replaceChildren(fragment);
}

function trafficSignal(category) {
  if (["RISK", "CONTRADICTION"].includes(category)) return "red";
  if (["QUESTION", "ASK"].includes(category)) return "yellow";
  if (["DECISION", "COMMITMENT"].includes(category)) return "green";
  return "";
}

function trafficLight(active) {
  const light = document.createElement("span");
  light.className = `traffic-light active-${active}`;
  light.setAttribute("role", "img");
  light.setAttribute("aria-label", t(`traffic.${active}`));
  light.title = t(`traffic.${active}`);
  for (const color of ["red", "yellow", "green"]) {
    light.append(textNode("i", color, ""));
  }
  return light;
}

function transcriptDialogue(transcript) {
  if (!transcript?.segments?.length) return "";
  const lines = transcript.segments.map((segment) => {
    const speaker = speakerLabel(segment);
    const spoken = `[${localTime(segment.timestamp)}] ${speaker}: ${segment.text}`;
    return segment.translation_en ? `${spoken}\nEN: ${segment.translation_en}` : spoken;
  });
  return `${transcript.display_meeting || transcript.meeting || "Встреча"}\n\n${lines.join("\n")}`;
}

async function writeClipboard(text) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const helper = document.createElement("textarea");
  helper.value = text;
  helper.setAttribute("readonly", "");
  helper.style.position = "fixed";
  helper.style.opacity = "0";
  document.body.append(helper);
  helper.select();
  const copied = document.execCommand("copy");
  helper.remove();
  if (!copied) throw new Error("clipboard unavailable");
}

async function copyDialogue() {
  const text = transcriptDialogue(activeTranscript);
  const original = t("transcript.copy");
  if (!text) {
    elements.copyDialog.textContent = t("transcript.copy_empty");
  } else {
    try {
      await writeClipboard(text);
      elements.copyDialog.textContent = t("transcript.copied");
      elements.copyDialog.classList.add("copied");
    } catch (_error) {
      elements.copyDialog.textContent = t("transcript.copy_failed");
    }
  }
  setTimeout(() => {
    elements.copyDialog.textContent = original;
    elements.copyDialog.classList.remove("copied");
  }, 1800);
}

function jumpToTranscript(anchorAt) {
  transcriptView = "transcript";
  document.querySelectorAll("[data-transcript-view]").forEach((item) => {
    item.classList.toggle("active", item.dataset.transcriptView === "transcript");
  });
  elements.transcript.hidden = false;
  elements.frames.hidden = true;
  transcriptSignature = "";
  if (activeTranscript) renderTranscript(activeTranscript);

  const target = new Date(anchorAt).getTime();
  const rows = [...elements.transcript.querySelectorAll("[data-timestamp]")];
  if (Number.isNaN(target) || !rows.length) return;
  const nearest = rows.reduce((best, row) => {
    const distance = Math.abs(new Date(row.dataset.timestamp).getTime() - target);
    return !best || distance < best.distance ? { row, distance } : best;
  }, null);
  if (!nearest) return;
  nearest.row.scrollIntoView({ behavior: "smooth", block: "center" });
  nearest.row.classList.add("time-anchor");
  setTimeout(() => nearest.row.classList.remove("time-anchor"), 2400);
}

function archiveDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(uiLanguage === "ru" ? "ru-RU" : "en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function archiveDay(value) {
  const date = new Date(value || "");
  if (Number.isNaN(date.getTime())) {
    return { key: "unknown", label: t("archive.unknown_day") };
  }
  const key = [date.getFullYear(), String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0")].join("-");
  const label = new Intl.DateTimeFormat(uiLanguage === "ru" ? "ru-RU" : "en-GB", {
    dateStyle: "full",
  }).format(date);
  return { key, label };
}

// One plain sentence: which part of a finished call lost the other side's audio.
// A report that could not be created: what happened, and the one thing to press.
function reportFailureText(failure) {
  if (!failure) return "";
  const at = new Date(failure.failed_at || "");
  const time = Number.isNaN(at.getTime()) ? "" : new Intl.DateTimeFormat(uiLanguage === "ru" ? "ru-RU" : "en-GB", {timeStyle: "short"}).format(at);
  const key = failure.reason !== "pdf" ? "other" : failure.fallback === "html" ? "pdf_html" : "pdf";
  return t(`report_failure.${key}`, {attempts: failure.attempts || 1, time, message: failure.message || ""});
}

function audioGapText(meeting) {
  const gap = meeting.audio_gap;
  if (!gap) return "";
  const time = value => new Intl.DateTimeFormat(uiLanguage === "ru" ? "ru-RU" : "en-GB", {timeStyle: "medium"}).format(new Date(value));
  const values = {start: time(gap.started_at), count: gap.count, duration: archiveDuration(gap.seconds)};
  if (gap.count > 1) return t("library.gap_many", values);
  return gap.ended_at ? t("library.gap_once", {...values, end: time(gap.ended_at)}) : t("library.gap_until_end", values);
}

function archiveDuration(seconds) {
  const total = Math.max(0, Number(seconds) || 0);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  return `${hours ? `${hours}:` : ""}${String(minutes).padStart(hours ? 2 : 1, "0")}:${String(Math.floor(total % 60)).padStart(2, "0")}`;
}

function setArchiveMode() {
  const visible = !elements.archiveDialog.hidden;
  elements.archiveDialog.dataset.mode = libraryCallActive ? "drawer" : "library";
  if (visible && libraryCallActive) elements.archiveDialog.style.setProperty("--library-top", `${Math.ceil(document.querySelector(".topbar").getBoundingClientRect().bottom) + 8}px`);
  document.querySelector(".workspace").hidden = visible && !libraryCallActive;
  document.querySelector(".meeting-boundary-bar").hidden = visible && !libraryCallActive;
  elements.archiveButton.setAttribute("aria-expanded", String(visible));
  elements.archiveClose.textContent = t(libraryCallActive ? "library.return" : "library.hide");
}

function closeArchive() {
  const restoreFocus = elements.archiveDialog.contains(document.activeElement);
  elements.archiveDialog.hidden = true;
  archiveRequest += 1;
  archiveDetailRequest += 1;
  archiveAbort?.abort();
  setArchiveMode();
  if (restoreFocus) returnFocus(elements.archiveButton);
}

function updateLibraryMode(data) {
  const active = data.recording_health?.capture?.audio_recording === true
    || data.transcript?.live === true || ["recording", "loading", "overloaded"].includes(data.transcript?.status);
  const previous = libraryCallActive;
  libraryCallActive = active;
  // The past calls open only by hand; a call that starts takes the screen back from them.
  if (active && previous === false && !elements.archiveDialog.hidden) closeArchive();
  setArchiveMode();
}

async function openArchive() {
  elements.archiveDialog.hidden = false;
  setArchiveMode();
  elements.archiveSearch.focus();
  await refreshArchive();
}

async function refreshArchive() {
  const request = ++archiveRequest;
  archiveAbort?.abort();
  archiveAbort = new AbortController();
  elements.archiveList.replaceChildren(textNode("div", "archive-loading", "…"));
  try {
    const data = await getJSON(`/api/archive?q=${encodeURIComponent(elements.archiveSearch.value.trim())}`, { signal: archiveAbort.signal });
    if (request !== archiveRequest || elements.archiveDialog.hidden) return;
    archiveMeetings = data.meetings || [];
    if (data.delivery) renderDeliveryHealth(data.delivery);
    renderArchiveList();
    const preferred = archiveMeetings.find(item => item.meeting_id === selectedArchiveMeeting)?.meeting_id || archiveMeetings[0]?.meeting_id;
    if (preferred) await loadArchiveMeeting(preferred);
    else { archiveDetailRequest += 1; elements.archiveDetail.replaceChildren(textNode("p", "archive-empty", t("archive.select_text"))); }
  } catch (error) {
    if (request === archiveRequest && !archiveAbort.signal.aborted) elements.archiveList.replaceChildren(textNode("div", "archive-error", plainError(error)));
  }
}

function renderArchiveList() {
  elements.archiveDescription.textContent = archiveMeetings.length
    ? t("archive.count_description", { count: archiveMeetings.length })
    : t("archive.description");
  if (!archiveMeetings.length) {
    elements.archiveList.replaceChildren(textNode("div", "archive-empty", t(elements.archiveSearch.value.trim() ? "library.no_results" : "archive.empty")));
    return;
  }
  const fragment = document.createDocumentFragment();
  let currentDay = "";
  for (const meeting of archiveMeetings) {
    const day = archiveDay(meeting.started_at);
    if (day.key !== currentDay) {
      currentDay = day.key;
      const heading = textNode("h3", "archive-day-heading", day.label);
      fragment.append(heading);
    }
    const button = document.createElement("button");
    button.type = "button";
    button.className = "archive-item";
    button.classList.toggle("active", meeting.meeting_id === selectedArchiveMeeting);
    button.append(
      textNode("strong", "archive-item-title", meeting.title),
      textNode("span", "archive-item-date", archiveDate(meeting.started_at)),
      textNode("span", `archive-library-status ${meeting.library_status || ""}`, t(`library.${meeting.library_status || "transcript_ready"}`)),
      textNode("span", "archive-audio-gap", audioGapText(meeting)),
      textNode("span", "archive-report-failure", meeting.report_failure ? t("report_failure.short") : ""),
      textNode("span", "archive-final-wait", meeting.final_wait ? finalWaitText(meeting.final_wait)
        : meeting.speaker_review ? speakerReviewText(meeting.speaker_review) : ""),
      textNode("span", "archive-item-preview", meeting.preview || ""),
      textNode("span", "archive-item-counts", [
        ...(meeting.cloud_status ? [t(`cloud.${meeting.cloud_status}`)] : []),
        archiveDuration(meeting.duration_seconds), `${meeting.transcript_count} ${t("archive.utterances")}`,
        `${meeting.journal_count} ${t("archive.notes")}`,
        `${meeting.frame_count} ${t("archive.frames")}`,
      ].join(" · ")),
    );
    button.addEventListener("click", () => void loadArchiveMeeting(meeting.meeting_id));
    fragment.append(button);
  }
  elements.archiveList.replaceChildren(fragment);
}

function archiveSection(title, count, content, open = false) {
  const section = document.createElement("details");
  section.className = "archive-section";
  section.open = open;
  const summary = document.createElement("summary");
  summary.append(
    textNode("span", "", title),
    textNode("span", "archive-section-count", String(count)),
  );
  section.append(summary, content);
  return section;
}

function renderArchiveDetail(meeting) {
  const root = document.createDocumentFragment();
  if (libraryCallActive) root.append(textNode("p", "archive-context-note", t("library.browsing")));
  if (meeting.explicit_boundary && meeting.audio_range) {
    root.append(textNode("p", "archive-audio-range", t("meeting.audio_range", {
      start: archiveDuration(meeting.audio_range.start_seconds),
      end: meeting.audio_range.end_seconds == null ? t("meeting.ongoing") : archiveDuration(meeting.audio_range.end_seconds),
    })));
  }
  const heading = document.createElement("div");
  heading.className = "archive-detail-heading";
  heading.append(
    textNode("h2", "", meeting.title),
    textNode("p", "", `${archiveDate(meeting.started_at)} · ${archiveDuration(meeting.duration_seconds)}`),
  );
  root.append(heading);

  const renameButton = textNode("button", "quiet-button", t("library.rename"));
  renameButton.id = "archive-rename-button";
  renameButton.type = "button";
  const rename = document.createElement("form");
  rename.hidden = true;
  rename.className = "archive-rename";
  const titleLabel = textNode("label", "", t("library.title"));
  titleLabel.htmlFor = "archive-title-input";
  const titleInput = document.createElement("input");
  titleInput.id = "archive-title-input"; titleInput.maxLength = 200; titleInput.required = true; titleInput.value = meeting.title;
  const saveTitle = textNode("button", "quiet-button", t("library.save"));
  saveTitle.id = "archive-title-save"; saveTitle.type = "submit";
  const cancelTitle = textNode("button", "quiet-button", t("library.cancel"));
  cancelTitle.type = "button";
  const titleStatus = textNode("p", "", ""); titleStatus.setAttribute("role", "status");
  rename.append(titleLabel, titleInput, saveTitle, cancelTitle, titleStatus);
  renameButton.addEventListener("click", () => { rename.hidden = false; renameButton.hidden = true; titleInput.focus(); });
  cancelTitle.addEventListener("click", () => { rename.hidden = true; renameButton.hidden = false; renameButton.focus(); });
  rename.addEventListener("submit", async event => {
    event.preventDefault(); saveTitle.disabled = true;
    try {
      await post("/api/archive/rename", {meeting_id: meeting.meeting_id, title: titleInput.value});
      if (selectedArchiveMeeting === meeting.meeting_id && !elements.archiveDialog.hidden) {
        const restoreFocus = rename.contains(document.activeElement);
        await refreshArchive();
        if (restoreFocus && selectedArchiveMeeting === meeting.meeting_id && !elements.archiveDialog.hidden && document.activeElement === document.body) document.querySelector("#archive-rename-button")?.focus();
      }
    } catch (error) { titleStatus.textContent = plainError(error); }
    finally { saveTitle.disabled = false; }
  });
  root.append(renameButton, rename);

  const overview = document.createElement("section");
  overview.className = "archive-overview";
  overview.append(textNode("h3", "", t("library.overview")));
  if (meeting.audio_gap) overview.append(textNode("p", "archive-quality-note archive-audio-gap", audioGapText(meeting)));
  if (meeting.final_wait) overview.append(textNode("p", "archive-final-wait", finalWaitText(meeting.final_wait)));
  if (meeting.speaker_review) overview.append(textNode("p", "archive-final-wait", speakerReviewText(meeting.speaker_review)));
  if (meeting.report_failure) {
    const failure = textNode("div", "archive-report-failure archive-report-failure-detail", "");
    failure.append(textNode("p", "", reportFailureText(meeting.report_failure)));
    const again = textNode("button", "primary-button", t("delivery.recreate"));
    again.type = "button";
    again.addEventListener("click", () => void generateArchiveReport(meeting.meeting_id, again));
    failure.append(again);
    overview.append(failure);
  }
  const rebuild = meeting.analysis_rebuild || {};
  if (meeting.transcript?.length && !["recording", "loading", "overloaded"].includes(meeting.status) && rebuild.state !== "done") {
    // Rebuild analysis: the live analysis prompt over the stored transcript; never sends a report.
    const block = document.createElement("div"); block.className = "archive-rebuild";
    if (rebuild.suggested) block.append(textNode("p", "archive-quality-note", t("library.rebuild_missing")));
    const start = textNode("button", rebuild.suggested ? "primary-button" : "quiet-button", t("library.rebuild")); start.type = "button";
    const status = textNode("p", "", ""); status.setAttribute("role", "status");
    const show = state => {
      start.disabled = state.state === "running";
      status.textContent = state.state === "running" ? t("library.rebuilding", {done: state.done || 0, total: state.total || "…"})
        : state.state === "error" ? t("library.rebuild_failed") : "";
    };
    const watch = async () => {
      while (stillRebuild()) {
        try {
          const data = await getJSON(`/api/archive/analyze?meeting_id=${encodeURIComponent(meeting.meeting_id)}`);
          if (!stillRebuild()) return;
          show(data.analysis_rebuild);
          if (data.analysis_rebuild.state === "done") { status.textContent = t("library.rebuild_done"); await loadArchiveMeeting(meeting.meeting_id); return; }
          if (data.analysis_rebuild.state !== "running") return;
        } catch (error) { if (stillRebuild()) { start.disabled = false; status.textContent = plainError(error); } return; }
        await new Promise(resolve => setTimeout(resolve, 2000));
      }
    };
    const rebuildVersion = archiveDetailRequest;
    const stillRebuild = () => rebuildVersion === archiveDetailRequest && !elements.archiveDialog.hidden && selectedArchiveMeeting === meeting.meeting_id;
    start.addEventListener("click", async () => {
      start.disabled = true;
      try { show((await post("/api/archive/analyze", {meeting_id: meeting.meeting_id})).analysis_rebuild); void watch(); }
      catch (error) { start.disabled = false; status.textContent = plainError(error); }
    });
    show(rebuild);
    if (rebuild.state === "running") void watch();
    block.append(start, status);
    overview.append(block);
  }
  if (meeting.overview?.insufficient) overview.append(textNode("p", "archive-quality-note", t("library.short")));
  const points = meeting.overview?.points || [];
  const questions = meeting.overview?.questions || [];
  for (const line of points) overview.append(textNode("p", "", line));
  if (!points.length) overview.append(textNode("p", "", t("library.no_overview")));
  overview.append(textNode("h3", "", t("library.questions")));
  if (!questions.length) overview.append(textNode("p", "", t("library.no_questions")));
  const questionList = document.createElement("ul");
  for (const question of questions) questionList.append(textNode("li", "", question));
  overview.append(questionList);
  const copySummary = textNode("button", "quiet-button", t("library.copy"));
  copySummary.type = "button"; copySummary.disabled = !points.length && !questions.length;
  copySummary.addEventListener("click", async () => {
    try { await writeClipboard([meeting.title, ...points, ...(questions.length ? [t("library.questions"), ...questions] : [])].join("\n")); copySummary.textContent = t("transcript.copied"); }
    catch (_) { copySummary.textContent = t("transcript.copy_failed"); }
  });
  overview.append(copySummary);
  if (meeting.overview?.model) overview.append(textNode("small", "", meeting.overview.model));
  const feedback = document.createElement("form"); feedback.className = "archive-feedback";
  const feedbackLabel = textNode("label", "", t("library.feedback")); feedbackLabel.htmlFor = "archive-feedback-input";
  const instructions = document.createElement("textarea"); instructions.id = "archive-feedback-input"; instructions.maxLength = 2000; instructions.required = true; instructions.rows = 3;
  const feedbackHelp = textNode("p", "", t("library.rewrite_help")); feedbackHelp.id = "archive-feedback-help";
  instructions.setAttribute("aria-describedby", feedbackHelp.id);
  const rewriteButton = textNode("button", "quiet-button", t("library.rewrite")); rewriteButton.type = "submit";
  const canRewrite = Boolean(meeting.transcript?.length) && !["recording", "loading", "overloaded"].includes(meeting.status);
  rewriteButton.disabled = !canRewrite;
  const rewriteStatus = textNode("p", "", ""); rewriteStatus.setAttribute("role", "status");
  const renderVersion = archiveDetailRequest;
  const stillHere = () => renderVersion === archiveDetailRequest && !elements.archiveDialog.hidden && selectedArchiveMeeting === meeting.meeting_id;
  async function watchRewrite(submitted = false) {
    let waiting = submitted;
    while (stillHere()) {
      try {
        const response = await fetch(`/api/summary-rewrite?meeting_id=${encodeURIComponent(meeting.meeting_id)}`, {cache: "no-store", signal: AbortSignal.timeout(8000)});
        if (!response.ok) throw new Error("status unavailable");
        const data = await response.json();
        if (!stillHere()) return;
        if (data.rewrite?.state !== "running") {
          rewriteButton.disabled = !canRewrite;
          if (data.rewrite?.state === "failed") rewriteStatus.textContent = t("library.rewrite_failed");
          else if (waiting && data.rewrite?.state === "done") await loadArchiveMeeting(meeting.meeting_id);
          return;
        }
        waiting = true; rewriteButton.disabled = true; rewriteStatus.textContent = t("library.rewriting");
        await new Promise(resolve => setTimeout(resolve, 1500));
      } catch (_) { if (stillHere()) { rewriteButton.disabled = !canRewrite; rewriteStatus.textContent = t("library.rewrite_failed"); } return; }
    }
  }
  feedback.addEventListener("submit", async event => {
    event.preventDefault(); rewriteButton.disabled = true;
    try {
      await post("/api/archive/rewrite", {meeting_id: meeting.meeting_id, instructions: instructions.value});
      await watchRewrite(true);
    } catch (error) { if (stillHere()) { rewriteButton.disabled = !canRewrite; rewriteStatus.textContent = plainError(error); } }
  });
  feedback.append(feedbackLabel, instructions, feedbackHelp, rewriteButton, rewriteStatus);
  overview.append(feedback);
  void watchRewrite();
  root.append(overview);

  const report = document.createElement("section");
  report.className = "archive-report-card";
  report.append(textNode("strong", "", t("archive.report")));
  const reportActions = document.createElement("div");
  reportActions.className = "archive-report-actions";
  for (const [kind, allowed] of [["audio", Boolean(meeting.audio_file)], ["folder", Boolean(meeting.meeting_id)]]) {
    const open = textNode("button", "quiet-button", t(`library.open_${kind}`)); open.type = "button"; open.disabled = !allowed;
    open.addEventListener("click", async () => {
      open.disabled = true;
      try { await post("/api/archive/open-local", {meeting_id: meeting.meeting_id, kind}); }
      catch (error) { open.textContent = plainError(error); }
      finally { open.disabled = false; }
    });
    reportActions.append(open);
  }
  if (meeting.report?.html) {
    // A report saved without a PDF (MEETONTRACK-120) still opens as HTML.
    for (const [label, href] of [[t("archive.open_html"), meeting.report.html], [t("archive.open_pdf"), meeting.report.pdf]]) {
      if (!href) continue;
      const link = document.createElement("a");
      link.href = href;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = label;
      reportActions.append(link);
    }
  }
  if (meeting.drive_links?.folder_url) reportActions.append(externalLink(t("archive.drive_folder"), meeting.drive_links.folder_url));
  if (meeting.drive_links?.pdf_url) reportActions.append(externalLink(t("archive.drive_pdf"), meeting.drive_links.pdf_url));
  const generate = document.createElement("button");
  generate.type = "button";
  generate.className = "send-button";
  generate.textContent = t("archive.generate");
  generate.disabled = !(
    meeting.transcript?.length || meeting.journal?.length || meeting.frames?.length
  );
  generate.addEventListener("click", () => void generateArchiveReport(meeting.meeting_id, generate));
  reportActions.append(generate);
  const copy = document.createElement("button");
  copy.type = "button";
  copy.className = "quiet-button copy-dialog-button";
  copy.textContent = t("archive.copy_dialog");
  copy.disabled = !meeting.transcript?.length;
  copy.addEventListener("click", async () => {
    try {
      await writeClipboard(transcriptDialogue({
        meeting: meeting.title,
        segments: meeting.transcript || [],
      }));
      copy.textContent = t("transcript.copied");
      copy.classList.add("copied");
    } catch (_error) {
      copy.textContent = t("transcript.copy_failed");
    }
    setTimeout(() => {
      copy.textContent = t("archive.copy_dialog");
      copy.classList.remove("copied");
    }, 1800);
  });
  reportActions.append(copy);
  const names = textNode("button", "quiet-button", t("speakers.title"));
  names.type = "button";
  names.disabled = !meeting.transcript?.length;
  names.addEventListener("click", () => openSpeakerEditor({ ...meeting, segments: meeting.transcript }));
  reportActions.append(names);
  report.append(reportActions);
  const delivery = document.createElement("p");
  delivery.className = "archive-delivery";
  const refreshDelivery = () => {
  const statuses = [];
  const channels = [["drive", "drive_status"], ["gmail", "mail_status"], ["telegram", "telegram_status"]];
  if (meeting.report?.twenty_status) channels.push(["twenty", "twenty_status"]);
  for (const [channel, field] of channels) {
    const raw = meeting.report?.[field] || "not_configured";
    const state = raw === "uploaded" || raw === "sent" ? "sent"
      : meeting.report?.delivery_on_request && ["pending", "not_configured"].includes(raw) ? "on_request"
      : raw === "auth_required" || raw === "needs_choice" ? "action_required" : raw === "waiting_for_end" ? "waiting"
        : raw === "pending" ? "pending" : raw === "not_configured" ? "not_configured" : "failed";
    statuses.push(`${deliveryChannelNames[channel]}: ${t(`delivery.state.${state}`, { count: 1 })}`);
  }
  delivery.textContent = statuses.join(" · ");
  };
  refreshDelivery();
  report.addEventListener("delivery-complete", refreshDelivery);
  report.append(delivery);
  if (window.deliveryControls) report.append(window.deliveryControls(meeting));
  root.append(report);

  if (meeting.call_plan) {
    const map = document.createElement("div");
    map.className = "archive-call-plan";
    map.append(...memoNodes(meeting.call_plan));
    for (const link of meeting.call_plan.links || []) {
      const anchor = document.createElement("a");
      anchor.href = link.url;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      anchor.textContent = link.label;
      map.append(anchor);
    }
    for (const item of meeting.call_plan.items || []) {
      const row = document.createElement("div");
      row.className = `call-plan-item ${item.status}`;
      row.append(
        textNode("span", "call-plan-marker", item.status === "resolved" ? "✓" : item.status === "clarify" ? "?" : "○"),
        textNode("span", "call-plan-item-text", item.text),
        textNode("strong", "call-plan-archive-status", t(`plan.${item.kind}.${item.status}`)),
      );
      if (item.evidence) row.append(textNode("small", "call-plan-evidence", t("plan.evidence", { quote: item.evidence })));
      map.append(row);
    }
    root.append(archiveSection(t("plan.tab"), meeting.call_plan.items.length, map, true));
  }
  const script = meeting.call_plan?.script;
  if (script?.steps?.length) {
    const list = document.createElement("div");
    list.className = "archive-call-plan";
    list.append(textNode("p", "call-plan-intro", t("script.progress", { said: script.said ?? 0, total: script.steps.length })));
    for (const step of script.steps) {
      const row = document.createElement("div");
      row.className = `call-plan-item script-step ${step.status || "open"}`;
      const body = document.createElement("div");
      const state = t(`script.${step.status && step.status !== "open" ? step.status : "unsaid"}`);
      body.append(textNode("small", "script-step-title", [step.title, state].filter(Boolean).join(" · ")));
      body.append(textNode("p", "call-plan-item-text", step.say));
      row.append(textNode("span", "call-plan-marker", { said: "✓", partly: "◐", skipped: "–" }[step.status] || "○"), body);
      list.append(row);
    }
    root.append(archiveSection(t("script.tab"), script.steps.length, list, true));
  }

  const journal = document.createElement("div");
  journal.className = "archive-journal";
  for (const item of meeting.journal || []) {
    const card = document.createElement("article");
    card.className = `journal-card ${(item.category || "").toLowerCase()}`;
    const kind = document.createElement("div");
    kind.className = "journal-kind-wrap";
    const signal = trafficSignal(item.category);
    if (signal) kind.append(trafficLight(signal));
    kind.append(textNode(
      "strong",
      "journal-kind",
      journalLabels[uiLanguage][item.category] || item.category,
    ));
    card.append(
      kind,
      textNode("span", "journal-timing", item.timecode || localTime(item.created_at)),
      textNode("p", "journal-text", readableAnswer(item.text)),
      journalLinks(item),
    );
    journal.append(card);
  }
  root.append(archiveSection(t("archive.summary"), meeting.journal?.length || 0, journal, true));
  if (meeting.fact_checks?.length) {
    const facts = document.createElement("ul");
    facts.className = "fact-list";
    facts.append(...[...meeting.fact_checks].reverse().map(factRow));
    root.append(archiveSection(t("fact.title"), meeting.fact_checks.length, facts, true));
  }

  const frameGrid = document.createElement("div");
  frameGrid.className = "archive-frame-grid";
  for (const frame of meeting.frames || []) {
    const link = document.createElement("a");
    link.href = frame.url;
    link.target = "_blank";
    link.rel = "noopener";
    const image = document.createElement("img");
    image.loading = "lazy";
    image.src = frame.url;
    image.alt = frame.speaker || t("frames.alt");
    link.append(image, textNode("span", "", `${frame.speaker || t("frames.speaker_unknown")} · ${localTime(frame.captured_at)}`));
    frameGrid.append(link);
  }
  root.append(archiveSection(t("archive.screenshots"), meeting.frames?.length || 0, frameGrid));

  const meetingChat = document.createElement("div");
  meetingChat.className = "archive-chat";
  for (const item of meeting.meeting_chat || []) {
    const card = document.createElement("article");
    card.append(
      textNode("strong", "", item.sender || t("meeting_chat.participant")),
      textNode("time", "", item.displayed_at || localTime(item.captured_at)),
      textNode("p", "", item.text),
    );
    if (item.boundary_unassigned) card.append(textNode("small", "boundary-provenance", t("meeting.unassigned")));
    if (item.time_inferred) card.append(textNode("small", "boundary-provenance", t("meeting.inferred_time")));
    meetingChat.append(card);
  }
  root.append(archiveSection(t("archive.meeting_chat"), meeting.meeting_chat?.length || 0, meetingChat));

  const transcript = document.createElement("div");
  transcript.className = "archive-transcript";
  if (!meeting.transcript?.length) {
    transcript.append(textNode("p", "archive-empty", t("archive.no_transcript")));
  }
  for (const item of meeting.transcript || []) {
    const row = document.createElement("article");
    const speaker = speakerLabel(item);
    row.append(
      textNode("strong", "", speaker),
      textNode("time", "", localTime(item.timestamp)),
      textNode("p", "", item.text),
    );
    if (item.spans_boundary) row.append(textNode("small", "boundary-provenance", t("meeting.crossing")));
    if (item.boundary_unassigned) row.append(textNode("small", "boundary-provenance", t("meeting.unassigned")));
    transcript.append(row);
  }
  root.append(archiveSection(t("archive.transcript"), meeting.transcript?.length || 0, transcript));
  elements.archiveDetail.replaceChildren(root);
}

async function loadArchiveMeeting(meetingId) {
  const request = ++archiveDetailRequest;
  selectedArchiveMeeting = meetingId;
  renderArchiveList();
  elements.archiveDetail.replaceChildren(textNode("div", "archive-loading", "…"));
  try {
    const data = await getJSON(`/api/archive/${encodeURIComponent(meetingId)}`);
    if (request !== archiveDetailRequest || elements.archiveDialog.hidden) return;
    renderArchiveDetail(data.meeting);
  } catch (error) {
    if (request === archiveDetailRequest && !elements.archiveDialog.hidden) elements.archiveDetail.replaceChildren(textNode("div", "archive-error", plainError(error)));
  }
}

async function generateArchiveReport(meetingId, button) {
  button.disabled = true;
  button.textContent = t("archive.generating");
  try {
    await post("/api/archive/report", { meeting_id: meetingId });
    await refreshArchive();
  } catch (error) {
    button.textContent = plainError(error);
  } finally {
    button.disabled = false;
  }
}

Object.assign(translations.ru, {
  "fact.title": "Проверка фактов", "fact.empty": "Проверяемые утверждения из разговора появятся здесь.",
  "fact.confirmed": "Подтверждено", "fact.refuted": "Опровергнуто",
  "fact.unclear": "Нет ни подтверждения, ни опровержения", "fact.checking": "Проверяется",
  "fact.actual": "На самом деле: {fact}", "fact.source": "Источник", "fact.kb": "База знаний: {location}",
  "fact.note.no_source": "Источник не открылся или не содержит цитату, поэтому без вывода.",
  "fact.note.unreadable": "ИИ ответил не по формату, поэтому без вывода.",
  "fact.show_all": "Показать все ({count})", "fact.show_less": "Свернуть", "fact.or": "или",
  "fact.count": "{confirmed} подтверждено · {unclear} неясно · {refuted} опровергнуто",
  "fact.web_none": "Проверка в интернете недоступна с {provider}. Чтобы ее включить, выберите ИИ с поиском в интернете в разделе «Начать работу». Проверка по базе знаний работает.",
  "fact.web_off": "Проверка в интернете недоступна с {provider}. Чтобы ее включить, выберите {options} в разделе «Начать работу». Проверка по базе знаний работает.",
});
Object.assign(translations.en, {
  "fact.title": "Fact check", "fact.empty": "Checkable statements from the conversation appear here.",
  "fact.confirmed": "Confirmed", "fact.refuted": "Refuted",
  "fact.unclear": "Neither confirmed nor refuted", "fact.checking": "Checking",
  "fact.actual": "Actually: {fact}", "fact.source": "Source", "fact.kb": "Knowledge base: {location}",
  "fact.note.no_source": "The source did not open or lacks the quote, so no verdict.",
  "fact.note.unreadable": "The AI answered in the wrong format, so no verdict.",
  "fact.show_all": "Show all ({count})", "fact.show_less": "Show fewer", "fact.or": "or",
  "fact.count": "{confirmed} confirmed · {unclear} unclear · {refuted} refuted",
  "fact.web_none": "Web checking is unavailable with {provider}. To turn it on, choose an AI with web search in Getting started. Knowledge base checks still run.",
  "fact.web_off": "Web checking is unavailable with {provider}. To turn it on, choose {options} in Getting started. Knowledge base checks still run.",
});

const FACT_ICONS = { confirmed: "✓", unclear: "?", refuted: "✕", checking: "…" };
let factSignature = "";
let factsExpanded = false;

// One fact-check row: status icon, speaker and claim; red adds the actual fact, green and red the
// verified source. Errors pass through plainError; a yellow row never shows a source.
function factRow(item) {
  const status = FACT_ICONS[item.status] ? item.status : "unclear";
  const row = document.createElement("li");
  row.className = `fact-row ${status}`;
  const icon = textNode("span", "fact-icon", FACT_ICONS[status]);
  icon.setAttribute("role", "img");
  icon.setAttribute("aria-label", t(`fact.${status}`));
  icon.title = t(`fact.${status}`);
  const body = document.createElement("div");
  body.className = "fact-body";
  const line = document.createElement("p");
  const segment = item.segment || {};
  const assigned = segment.speaker_identity === "manual" || segment.speaker_id === "unassigned";
  line.append(textNode("span", "fact-speaker", segment.source === "microphone" && !assigned ? t("message.you") : speakerLabel(segment)),
    document.createTextNode(item.claim || ""));
  body.append(line);
  if (status === "refuted" && item.fact) body.append(textNode("p", "fact-actual", t("fact.actual", { fact: item.fact })));
  if (status === "confirmed" || status === "refuted") {
    for (const source of item.sources || []) {
      const small = document.createElement("small");
      const url = source.url || (/^https:\/\//.test(source.location || "") ? source.location : "");
      if (url) {
        const link = textNode("a", "", source.kind === "kb" ? t("fact.kb", { location: source.title || url }) : url);
        link.href = url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        small.append(`${t("fact.source")}: `, link);
      } else {
        small.textContent = t("fact.kb", { location: source.location || source.title || "" });
      }
      body.append(small);
    }
  }
  if (status === "unclear" && item.error) body.append(textNode("small", "", plainError(item.error)));
  else if (status === "unclear" && t(`fact.note.${item.note}`) !== `fact.note.${item.note}`) body.append(textNode("small", "", t(`fact.note.${item.note}`)));
  row.append(icon, body);
  return row;
}

// The fact-check column of Call overview: same frame as the other three columns.
const factColumn = document.createElement("section");
factColumn.className = "board-column facts";

function renderFactChecks(state) {
  const items = state?.items || [];
  const call = document.body.dataset.view === "call";
  const signature = `${call}:${uiLanguage}:${factsExpanded}:${activeTranscript?.meeting_id || ""}:${JSON.stringify(state || {})}`;
  if (signature === factSignature) return;
  factSignature = signature;
  const header = document.createElement("header");
  header.className = "board-column-header";
  const count = (status) => items.filter((item) => item.status === status).length;
  const counts = t("fact.count", { confirmed: count("confirmed"), unclear: count("unclear"), refuted: count("refuted") });
  header.append(textNode("h3", "", t("fact.title")));
  header.append(textNode("p", "", call ? nonZero(counts) : counts));
  const list = document.createElement("div");
  list.className = "board-list";
  list.dataset.boardList = "facts";
  list.setAttribute("aria-live", "polite");
  if (state && !state.web && state.provider) {
    const options = state.web_providers || [];  // only providers installed and signed in here
    list.append(textNode("p", "fact-notice", t(options.length ? "fact.web_off" : "fact.web_none", {
      provider: state.provider, options: options.join(` ${t("fact.or")} `),
    })));
  }
  if (!items.length) list.append(textNode("p", "board-empty", t("fact.empty")));
  const rows = document.createElement("ul");
  rows.className = "fact-list";
  rows.append(...(factsExpanded ? items : items.slice(0, 3)).map(factRow));
  if (items.length) list.append(rows);
  if (items.length > 3) {
    const toggle = textNode("button", "quiet-button fact-more", factsExpanded ? t("fact.show_less") : t("fact.show_all", { count: items.length }));
    toggle.type = "button";
    toggle.addEventListener("click", () => {
      factsExpanded = !factsExpanded;
      renderFactChecks(state);
      factColumn.querySelector(".fact-more")?.focus();
    });
    list.append(toggle);
  }
  const scroll = factColumn.querySelector(".board-list")?.scrollTop || 0;  // a verdict landing keeps the reader's place
  factColumn.replaceChildren(header, list);
  list.scrollTop = scroll;
}

async function state() {
  if (stateRequestInFlight) return;
  stateRequestInFlight = true;
  try {
    const epoch = preferenceEpoch;
    const response = await fetch("/api/state", { cache: "no-store", signal: AbortSignal.timeout(8000) });
    if (!response.ok) throw apiError({}, response);
    const data = await response.json();
    stateFailures = 0;
    const serverVersion = (data.updates || {}).version || "";
    if (pageVersion && serverVersion && serverVersion !== pageVersion && !pageEdited) return location.reload();
    pageVersion ||= serverVersion;
    // A change made here while this request ran wins over the older snapshot.
    if (epoch === preferenceEpoch && !preferenceSaves) applyPreferences(data.preferences || {});
    showOwnerNames(data.owner_names);
    window.appState = data;
    const project = data.project || {};
    window.renderReleaseUpdates(data.updates || {});
    renderDeliveryHealth(data.delivery || {});
    const scopedRepositories = project.repositories || [];
    const projectKind = project.kind || "all";
    const hint = projectKind === "all" ? "project.all_hint"
      : project.confidence === "manual" ? "project.manual_hint" : "project.auto_hint";
    const repositoryList = scopedRepositories
      .map((repo) => `${repo.name}: ${repo.path}`)
      .join("\n");
    elements.repoStatus.title = `${t(hint)}\n${repositoryList}`;
    stateConnectionFailed = false;
    renderTranscript(data.transcript);
    renderRecordingHealth(data.recording_health || {});
    window.renderShell?.();
    window.renderGettingStartedStatus?.(data); // after the shell: the banner depends on the view (getting-started.js)
    updateLibraryMode(data);
    renderFrames(data.frames || []);
    renderFrameStatus(data.frame_capture || {});
    renderMessages(data.copilot, data.journal || []);
    renderCallPlan(data.call_plan || null);
    renderJournal(data.journal || []);
    renderFactChecks(data.fact_checks);
    renderCallBoard(data.call_plan || null, data.journal || []);
    elements.send.disabled = requestBusy || data.copilot.busy;
    if (stateConnectionFailed && !requestBusy) {
      elements.help.textContent = t("help.ai");
      elements.help.classList.remove("error");
    }
    stateConnectionFailed = false;

    const finishedWithoutAnalysis = data.transcript.status === "finished"
      && data.transcript.segments.length > 0
      && data.copilot.messages.length === 0
      && data.copilot.analysis?.state === "idle";
    // A link or calendar guests can arrive after a short-recording skip without another line of speech.
    const analysisKey = [data.transcript.meeting_id, data.transcript.status, data.transcript.latest_at,
      data.transcript.meeting_link, Boolean(data.transcript.remote_attendees?.length),
      data.meeting_chat?.length, data.meeting_chat?.at(-1)?.id].join(":");
    const urgentRetryDue = Boolean(data.heard_question) && urgentRetryAt > 0 && Date.now() >= urgentRetryAt;
    // A question offered as heard for the first time asks at once, also when the transcript key did not change
    // (a provisional line turned final with the same start time, B4).
    const heard = data.heard_question;
    const heardKey = heard ? `${heard.at}|${heard.text}` : "";
    if (
      (data.transcript.live || finishedWithoutAnalysis) &&
      (data.transcript.latest_at || data.meeting_chat?.length) &&
      (analysisKey !== autoAnalysisPrimed || urgentRetryDue || (heardKey && heardKey !== heardPrimed)) &&
      !requestBusy &&
      !data.copilot.busy
    ) {
      autoAnalysisPrimed = analysisKey;
      heardPrimed = heardKey;
      void analyze(finishedWithoutAnalysis, Boolean(data.heard_question));
    }
  } catch (error) {
    // The poll runs every 2.5 s, so one missed answer fixes itself. Say something only when it keeps failing.
    if (++stateFailures < 3) return;
    stateConnectionFailed = true;
    elements.liveStatus.classList.add("error");
    elements.liveStatus.lastChild.textContent = t("ui.disconnected");
    renderRecordingHealth(recordingHealth);
    if (!elements.captureStatus.hidden) {
      elements.captureStatus.classList.remove("live");
      elements.captureStatus.classList.add("error");
      elements.captureStatus.lastChild.textContent = t("capture.disconnected");
    }
    window.renderShell?.();
    elements.help.textContent = plainError(error);
    elements.help.classList.add("error");
  } finally {
    stateRequestInFlight = false;
  }
}

async function post(path, payload) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    ...(path === "/api/recognition/resume" ? { signal: AbortSignal.timeout(10000) }
      : path.startsWith("/api/google-context/") ? {signal: AbortSignal.timeout(25000)} : {}),
  });
  const data = await response.json();
  if (!response.ok || !data.ok) throw apiError(data, response);
  return data;
}

// True when the question went out; false when it did not (empty, or another request holds the line):
// the Call view's ask field keeps its text then (F4).
// meeting: the call a queued Call question was asked in; the server refuses it for another one (M4).
function ask(question, meeting) {
  const clean = question.trim();
  if (!clean || requestBusy) return false;
  requestBusy = true;
  // Asked from the Call view's own field: a note being written in the composer stays.
  if (elements.question.value.trim() === clean) elements.question.value = "";
  elements.help.textContent = t("help.ai");
  elements.help.classList.remove("error");
  const pending = document.createElement("article");
  pending.className = "message user";
  pending.append(
    textNode("div", "message-label", t("message.you")),
    textNode("p", "message-text", clean),
  );
  elements.chat.append(pending);
  elements.chat.scrollTop = elements.chat.scrollHeight;
  chatPinnedToLatest = true;
  updateChatLatestButton();
  void sendQuestion(clean, meeting);
  return true;
}
window.callAsk = ask;

async function sendQuestion(clean, meeting) {
  try {
    await post("/api/chat", { question: clean, ...(meeting ? { meeting_id: meeting } : {}) });
  } catch (error) {
    const changed = error?.message === "meeting_changed";
    elements.help.textContent = changed ? t("call.ask_changed") : plainError(error);
    elements.help.classList.add("error");
    window.callAskFailed?.(clean, plainError(error), changed);
  } finally {
    requestBusy = false;
    await state();
  }
}

async function saveNote() {
  const clean = elements.question.value.trim();
  if (!clean || noteBusy) return;
  noteBusy = true;
  elements.note.disabled = true;
  elements.help.textContent = t("note.saving");
  elements.help.classList.remove("error");
  try {
    const data = await post("/api/note", { text: clean });
    elements.question.value = "";
    const timecode = data.note?.timecode?.replace(/^00:/, "") || t("note.current");
    elements.help.textContent = t("note.saved", { time: timecode });
    journalSignature = "";
    await state();
  } catch (error) {
    elements.help.textContent = plainError(error);
    elements.help.classList.add("error");
  } finally {
    noteBusy = false;
    elements.note.disabled = false;
  }
}

async function analyze(force, urgent = false) {
  if (requestBusy) return;
  requestBusy = true;
  urgentRetryAt = 0;
  elements.help.textContent = force ? t("analysis.searching") : t("analysis.checking");
  elements.help.classList.remove("error");
  try {
    const result = await post("/api/analyze", { force, urgent });
    // A short automatic recording without call evidence may be dictation (B5).
    analysisSkipped = result.reason === "short_automatic_recording" ? window.appState?.transcript?.meeting_id || "" : null;
    if (urgent && result.skipped && (!result.reason || analysisSkipped !== null)) urgentRetryAt = Date.now() + URGENT_GAP_MS;
  } catch (error) {
    elements.help.textContent = plainError(error);
    elements.help.classList.add("error");
  } finally {
    requestBusy = false;
    await state();
  }
}

document.querySelectorAll("[data-transcript-view]").forEach((button) => {
  button.addEventListener("click", () => {
    transcriptView = button.dataset.transcriptView;
    const framesOpen = transcriptView === "frames";
    document.querySelectorAll("[data-transcript-view]").forEach((item) => {
      item.classList.toggle("active", item === button);
    });
    elements.transcript.hidden = framesOpen;
    elements.frames.hidden = !framesOpen;
  });
});

document.querySelectorAll(".suggestions button").forEach((button) => {
  button.addEventListener("click", () => {
    elements.question.value = button.textContent;
    elements.question.focus();
  });
});

document.querySelectorAll("[data-content-view]").forEach((button) => {
  button.addEventListener("click", () => {
    const view = button.dataset.contentView;
    document.querySelectorAll("[data-content-view]").forEach((item) => {
      item.classList.toggle("active", item === button);
      item.setAttribute("aria-selected", String(item === button));
    });
    const journalView = Object.hasOwn(journalGroups, view);
    if (journalView) {
      journalFilter = view;
      journalSignature = "";
      void state();
    }
    elements.chat.hidden = view !== "chat";
    elements.callBoard.hidden = view !== "board";
    elements.callPlan.hidden = view !== "plan";
    document.getElementById("call-memo").hidden = view !== "memo";
    elements.callScript.hidden = view !== "script";
    elements.journal.hidden = !journalView;
    elements.chatLatest.hidden = view !== "chat" || chatPinnedToLatest;
  });
});

function updateChatLatestButton() {
  const distance = elements.chat.scrollHeight
    - elements.chat.scrollTop
    - elements.chat.clientHeight;
  chatPinnedToLatest = distance < 72;
  elements.chatLatest.hidden = elements.chat.hidden || chatPinnedToLatest;
}

elements.chat.addEventListener("scroll", updateChatLatestButton, { passive: true });
elements.chatLatest.addEventListener("click", () => {
  chatPinnedToLatest = true;
  elements.chat.scrollTo({ top: elements.chat.scrollHeight, behavior: "smooth" });
  updateChatLatestButton();
});

elements.form.addEventListener("submit", (event) => {
  event.preventDefault();
  void ask(elements.question.value);
});

elements.question.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
    event.preventDefault();
    void saveNote();
    return;
  }
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    void ask(elements.question.value);
  }
});

elements.note.addEventListener("click", () => void saveNote());
elements.copyDialog.addEventListener("click", () => void copyDialogue());
elements.deliveryAlert.addEventListener("click", () => {
  if (elements.deliveryAlert.dataset.action === "settings") openDeliverySettings();
  else void openArchive();
});
elements.deliveryNoticeDetails.addEventListener("click", () => void openArchive());
elements.deliveryNoticeDismiss.addEventListener("click", () => void acknowledgeDeliveryNotices());
elements.translationJump.addEventListener("click", () => {
  const latest = activeTranscript?.segments.filter((segment) => segment.translation_en).at(-1);
  if (latest) jumpToTranscript(latest.timestamp);
  else document.querySelector("#getting-started-open")?.click();
});

elements.captureFrame.addEventListener("click", async () => {
  elements.captureFrame.disabled = true;
  elements.captureFrame.textContent = t("frames.capturing");
  try {
    await post("/api/capture-frame", {});
    frameSignature = "";
    await state();
  } catch (error) {
    elements.captureFrame.textContent = plainError(error);
    setTimeout(() => { elements.captureFrame.textContent = t("frames.capture"); }, 3000);
  } finally {
    elements.captureFrame.disabled = false;
    if (elements.captureFrame.textContent === t("frames.capturing")) {
      elements.captureFrame.textContent = t("frames.capture");
    }
  }
});
elements.repoStatus.addEventListener("click", () => void openProjectDialog());
elements.projectClose.addEventListener("click", () => elements.projectDialog.close());
elements.projectDialog.addEventListener("click", (event) => {
  if (event.target === elements.projectDialog) elements.projectDialog.close();
});
elements.projectEditRepos.addEventListener("click", () => {
  elements.projectDialog.close();
  void openRepositoryDialog();
});
elements.archiveButton.addEventListener("click", () => {
  if (!elements.archiveDialog.hidden) closeArchive(); else void openArchive();
});
elements.archiveClose.addEventListener("click", () => { closeArchive(); returnFocus(elements.archiveButton); });
// Ask across meetings (MEETONTRACK-215): every [n] in the answer opens the meeting it came from.
const libraryAsk = {
  form: document.querySelector("#library-ask-form"),
  input: document.querySelector("#library-ask"),
  submit: document.querySelector("#library-ask-submit"),
  result: document.querySelector("#library-ask-result"),
};
function librarySourceMoment(source) {
  if (source.kind !== "transcript") return t(source.kind === "summary" ? "library.ask_summary" : "library.ask_notes");
  const seconds = Math.max(0, Number(source.offset_seconds) || 0);
  return `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
}
function renderLibraryAnswer(data) {
  if (data.empty) { libraryAsk.result.replaceChildren(textNode("p", "archive-empty", t("library.ask_empty"))); return; }
  const byNumber = new Map((data.sources || []).map(source => [String(source.n), source]));
  const answer = document.createElement("p");
  answer.className = "library-ask-answer";
  for (const piece of String(data.answer || "").split(/(\[\d{1,3}\])/)) {
    const source = byNumber.get(piece.slice(1, -1));
    if (!source) { answer.append(piece.replace(/\*\*/g, "")); continue; }
    const link = document.createElement("button");
    link.type = "button";
    link.className = "library-ask-cite";
    link.textContent = piece;
    link.title = `${source.title} · ${librarySourceMoment(source)}`;
    link.addEventListener("click", () => { void loadArchiveMeeting(source.meeting_id); });
    answer.append(link);
  }
  const list = document.createElement("ol");
  list.className = "library-ask-sources";
  list.setAttribute("aria-label", t("library.ask_sources"));
  for (const source of data.sources || []) {
    const item = document.createElement("li");
    const open = document.createElement("button");
    open.type = "button";
    open.textContent = `[${source.n}] ${source.title} · ${archiveDate(source.started_at)} · ${librarySourceMoment(source)}`;
    open.addEventListener("click", () => { void loadArchiveMeeting(source.meeting_id); });
    item.append(open);
    list.append(item);
  }
  libraryAsk.result.replaceChildren(answer, list);
}
libraryAsk.form?.addEventListener("submit", async event => {
  event.preventDefault();
  const question = libraryAsk.input.value.trim();
  if (!question || libraryAsk.submit.disabled) return;
  libraryAsk.submit.disabled = true;
  libraryAsk.result.replaceChildren(textNode("div", "archive-loading", "…"));
  try {
    renderLibraryAnswer(await post("/api/library/ask", { question }));
  } catch (error) {
    libraryAsk.result.replaceChildren(textNode("div", "archive-error", plainError(error)));
  } finally {
    libraryAsk.submit.disabled = false;
  }
});

elements.archiveSearch.addEventListener("input", () => {
  clearTimeout(archiveSearchTimer);
  archiveSearchTimer = setTimeout(() => { void refreshArchive(); }, 250);
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !elements.archiveDialog.hidden
    && !document.querySelector("dialog[open], #settings-panel:not([hidden]), #getting-started:not([hidden])")) {
    closeArchive(); returnFocus(elements.archiveButton);
  }
});
window.addEventListener("resize", setArchiveMode);
elements.repoSearch.addEventListener("input", renderRepositoryCatalog);
elements.repoSave.addEventListener("click", () => void saveRepositorySelection());

function switchUiLanguage(language) {
  localStorage.setItem("meeting-copilot-language", language);
  if (language === uiLanguage) return;
  uiLanguage = language;
  applyLanguage();
  transcriptSignature = "";
  frameSignature = "";
  renderedMessages = "";
  journalSignature = "";
  setArchiveMode();
  if (!elements.archiveDialog.hidden) void refreshArchive();
  if (elements.projectDialog.open) {
    renderProjectOptions();
    const count = projectChoices.find((choice) => choice.kind === "all")?.repositories.length || 0;
    elements.projectHelp.textContent = t("project.choose_help", {
      count: repositoryCountLabel(count),
    });
  }
}

function applyTranscriptHidden(hidden) {
  transcriptHidden = hidden;
  document.querySelector(".workspace").classList.toggle("transcript-hidden", hidden);
  elements.transcriptShow.hidden = !hidden;
}

// Interface preferences live in the shared config.json; the saved value is authoritative.
// Local MCP server switch (MEETONTRACK-214). The command comes from the running service, so it names
// this install's own Python and file.
const aiApps = {
  read: document.querySelector("#ai-apps-read"),
  setup: document.querySelector("#ai-apps-setup"),
  command: document.querySelector("#ai-apps-command"),
  copy: document.querySelector("#ai-apps-copy"),
  status: document.querySelector("#ai-apps-status"),
};
// A Windows path (backslashes) is quoted for cmd and PowerShell; anything else for a POSIX shell.
function shellQuote(value) {
  if (/^[\w@%+=:,./-]+$/.test(value)) return value;
  return value.includes("\\") ? `"${value}"` : `'${value.replace(/'/g, "'\\''")}'`;
}
async function refreshAiApps() {
  try {
    const data = await getJSON("/api/mcp");
    aiApps.read.checked = Boolean(data.enabled);
    aiApps.command.textContent = `claude mcp add meetontrack -- ${(data.command || []).map(shellQuote).join(" ")}`;
    aiApps.setup.hidden = !data.enabled;
  } catch (error) {
    aiApps.status.textContent = plainError(error);
  }
}
aiApps.read?.addEventListener("change", async () => {
  aiApps.setup.hidden = !aiApps.read.checked;
  await savePreference({ ai_apps_read: aiApps.read.checked }, aiApps.status);
  await refreshAiApps();
});
aiApps.copy?.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(aiApps.command.textContent);
    aiApps.status.textContent = t("ai_apps.copied");
  } catch (error) {
    aiApps.status.textContent = plainError(error);
  }
});
document.querySelector("#settings-open")?.addEventListener("click", () => { void refreshAiApps(); });

// Markdown copy folder (MEETONTRACK-219): the native chooser picks it, the saved value shows on the next state.
const markdown = {
  folder: document.querySelector("#markdown-folder"),
  choose: document.querySelector("#markdown-choose"),
  off: document.querySelector("#markdown-off"),
  status: document.querySelector("#markdown-status"),
};
function showMarkdownFolder(folder) {
  if (!markdown.folder) return;
  markdown.folder.textContent = folder || t("markdown.none");
  markdown.off.hidden = !folder;
}
async function saveMarkdownFolder(folder) {
  await savePreference({ markdown_folder: folder }, markdown.status);
  if (!markdown.status.textContent) {
    showMarkdownFolder(folder);
    markdown.status.textContent = folder ? t("markdown.saved") : "";
  }
}
markdown.choose?.addEventListener("click", async () => {
  markdown.status.textContent = "";
  try {
    const data = await post("/api/context-folders/choose", {});
    if (data.path) await saveMarkdownFolder(data.path);
  } catch (error) {
    markdown.status.textContent = plainError(error);
  }
});
markdown.off?.addEventListener("click", () => { void saveMarkdownFolder(""); });
const ownerName = document.querySelector("#owner-name");  // MEETONTRACK-246
ownerName?.addEventListener("change", () => {
  void savePreference({ user_name: ownerName.value.trim() }, document.querySelector("#owner-name-status"));
});
function showOwnerNames(names) {
  const list = document.querySelector("#owner-name-options");
  if (!list || !Array.isArray(names) || list.dataset.names === names.join("\n")) return;
  list.dataset.names = names.join("\n");
  list.replaceChildren(...names.map((name) => Object.assign(document.createElement("option"), { value: name })));
}
const kbPush = document.querySelector("#kb-push");
kbPush?.addEventListener("change", () => {  // MEETONTRACK-256
  void savePreference({ kb_push: kbPush.checked }, document.querySelector("#kb-status"));
});

const CLOUD_LAUNCHED = false;
const cloudUrl = document.querySelector("#cloud-url");
const cloudSync = document.querySelector("#cloud-sync");
const cloudUsage = document.querySelector("#cloud-usage");
const cloudStatus = document.querySelector("#cloud-status");
const cloudCode = document.querySelector("#cloud-code");
const cloudToken = document.querySelector("#cloud-token");
const cloudCancel = document.querySelector("#cloud-cancel");
const cloudLogin = document.querySelector("#cloud-login");
const cloudLogout = document.querySelector("#cloud-sign-out");
const cloudOwn = document.querySelector("#cloud-own");
let cloudAttempt = null;
let cloudTimer;
let cloudConnected = false;

function endSignIn(message = "") {
  clearTimeout(cloudTimer);
  cloudAttempt = null;
  cloudCode.hidden = cloudCancel.hidden = true;
  cloudCode.removeAttribute("href");
  cloudLogin.hidden = false;
  cloudSync.disabled = false;
  cloudOwn.hidden = cloudConnected;
  cloudStatus.textContent = message;
}

function cancelCloud() {
  cloudToken.value = "";
  if (cloudAttempt) {
    void fetch("/api/cloud/cancel", {method: "POST", keepalive: true,
      headers: {"Content-Type": "application/json"}, body: JSON.stringify({id: cloudAttempt})}).catch(() => {});
    endSignIn();
  }
  if (!cloudConnected) cloudSync.checked = false;
}

async function signIn(pasted) {
  if (cloudAttempt) return;
  const url = cloudUrl.value.trim() || cloudUrl.placeholder;
  try {
    const server = new URL(url);
    if (server.origin !== url.replace(/\/+$/, "") || (server.protocol !== "https:" &&
        !(server.protocol === "http:" && ["localhost", "127.0.0.1"].includes(server.hostname)))) throw new Error();
  } catch {
    cloudStatus.textContent = t("cloud.invalid");
    return;
  }
  const id = cloudAttempt = crypto.getRandomValues(new Uint32Array(4)).join(".");
  const payload = {id, url, sync: cloudSync.checked};
  if (pasted) payload.token = cloudToken.value;
  cloudToken.value = "";
  cloudLogin.hidden = cloudOwn.hidden = cloudSync.disabled = true;
  cloudCancel.hidden = false;
  cloudStatus.textContent = "";
  const check = async (path, body) => {
    try {
      const result = await post("/api/cloud/" + path, body);
      if (cloudAttempt !== id) return;
      if (result.state === "pending") {
        if (result.verify_url) {
          cloudCode.href = result.verify_url;
          cloudCode.textContent = t("cloud.code", {code: result.user_code});
          cloudCode.hidden = false;
          window.open(result.verify_url, "_blank", "noopener,noreferrer");
          interval = result.interval * 1000;
        }
        cloudTimer = setTimeout(() => void check("poll", {id}), interval);
      } else if (result.state === "connected") {
        endSignIn();
        cloudOwn.open = false;
        preferenceEpoch++;
        await state();
      } else {
        endSignIn(t(result.state === "denied" ? "cloud.denied" : result.state === "expired" ? "cloud.timeout" : "cloud.retry"));
      }
    } catch (error) {
      if (cloudAttempt !== id) return;
      cancelCloud();
      cloudStatus.textContent = plainError(error);
    }
  };
  let interval;
  await check(pasted ? "connect" : "device", payload);
}

cloudLogin.addEventListener("click", () => void signIn(false));
document.querySelector("#cloud-connect").addEventListener("click", () => void signIn(true));
cloudCancel.addEventListener("click", cancelCloud);
document.querySelector("#settings-close").addEventListener("click", cancelCloud);
window.addEventListener("pagehide", cancelCloud);
document.querySelector("#settings-open").addEventListener("click", () => {
  if (window.appState?.preferences?.cloud_account) void post("/api/cloud/refresh", {}).catch(() => {});
});
cloudLogout.addEventListener("click", async () => {
  cloudLogout.disabled = true;
  try {
    cancelCloud();
    await post("/api/cloud/sign-out", {});
    cloudUrl.value = "";
    cloudStatus.textContent = "";
    preferenceEpoch++;
    await state();
  } catch (error) {
    cloudStatus.textContent = plainError(error);
  } finally { cloudLogout.disabled = false; }
});
cloudSync.addEventListener("change", () => {
  if (cloudConnected) void savePreference({cloud_sync: cloudSync.checked}, cloudStatus);
});
cloudUsage.addEventListener("change", () => void savePreference({usage_analytics: cloudUsage.checked}, cloudStatus));

function showCloud(preferences) {
  const account = preferences.cloud_account;
  const status = preferences.cloud_status;
  const expired = status?.reason === "expired";
  document.querySelector("#cloud-settings").hidden = !CLOUD_LAUNCHED && !account && location.hash !== "#cloud";
  document.querySelector("#cloud-connected").hidden = !account;
  if (cloudConnected && (!account || expired)) cloudSync.checked = false;
  cloudConnected = Boolean(account && !expired);
  document.querySelector("#cloud-sign-in").hidden = cloudConnected;
  cloudOwn.hidden = cloudConnected || Boolean(cloudAttempt);
  cloudUsage.checked = preferences.usage_analytics !== false;
  if (cloudConnected) cloudSync.checked = preferences.cloud_sync === true;
  if (!account) return;
  const link = document.querySelector("#cloud-account");
  link.textContent = `${account.email} · ${account.url}`;
  if (/^https?:\/\//.test(account.url)) link.href = account.url;
  if (!cloudUrl.value && document.activeElement !== cloudUrl) cloudUrl.value = account.url;
  const plan = status?.plan;
  const info = [];
  if (plan) info.push(t("cloud." + plan.name));
  if (plan?.until) info.push(t("cloud.until", {date: new Date(plan.until * 1000).toLocaleDateString(uiLanguage)}));
  if (expired) info.push(t("cloud.expired"));
  else if (preferences.cloud_sync && !status?.features.sync) info.push(t("cloud.waiting"));
  document.querySelector("#cloud-plan").textContent = info.join(" · ");
  const amount = n => n.toLocaleString(uiLanguage, {maximumSignificantDigits: 4});
  document.querySelector("#cloud-used").textContent = status?.usage ? t("cloud.used", {
    hours: amount(status.usage.transcription_seconds / 3600), storage: amount(status.usage.storage_bytes / 1e9),
  }) : "";
}

// MEETONTRACK-318. A line holds one literal, including spaces and punctuation.
const glossary = document.querySelector("#glossary");
const glossaryRows = document.querySelector("#glossary-rows");
const glossaryAdd = document.querySelector("#glossary-add");
const glossarySave = glossary.querySelector('[type="submit"]');
const glossaryStatus = document.querySelector("#glossary-status");
let glossaryVersion = "";
let glossaryDirty = false;

function editGlossary() {
  glossaryDirty = true;
  glossaryStatus.textContent = "";
}
function glossaryRow(entry) {
  const row = document.querySelector("#glossary-row").content.firstElementChild.cloneNode(true);
  for (const label of row.querySelectorAll("[data-i18n]")) label.textContent = t(label.dataset.i18n);
  row.querySelector("input").value = entry.name;
  row.querySelector("textarea").value = (entry.mishearings || []).join("\n");
  row.querySelector("button").onclick = () => {
    const next = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    editGlossary();
    (next?.querySelector("input") || glossaryAdd).focus();
  };
  return row;
}
function showGlossary(entries) {
  if (glossaryDirty) return;
  const version = JSON.stringify(entries, ["name", "mishearings"]);
  if (glossaryVersion === version) return;
  glossaryVersion = version;
  glossaryRows.replaceChildren(...entries.map(glossaryRow));
  glossaryAdd.disabled = glossarySave.disabled = false;
  glossaryStatus.textContent = "";
}
glossary.addEventListener("input", editGlossary);
glossaryAdd.onclick = () => {
  const row = glossaryRow({ name: "" });
  glossaryRows.append(row);
  editGlossary();
  row.querySelector("input").focus();
};
glossary.onsubmit = async event => {
  event.preventDefault();
  const entries = [];
  for (const row of glossaryRows.children) {
    const input = row.querySelector("input");
    const variants = row.querySelector("textarea");
    const name = input.value.trim();
    const mishearings = variants.value.split("\n").map(line => line.trim()).filter(Boolean);
    const invalidName = !name || [...name].length > 80;
    if (invalidName || mishearings.some(term => [...term].length > 80)) {
      (invalidName ? input : variants).focus();
      glossaryStatus.textContent = t("delivery.dismiss_failed");
      return;
    }
    entries.push(mishearings.length ? { name, mishearings } : { name });
  }
  glossarySave.disabled = true;
  glossaryDirty = false;
  await savePreference({ glossary: entries }, glossaryStatus);
  glossarySave.disabled = false;
  if (glossaryStatus.textContent) glossaryDirty = true;
  else if (!glossaryDirty) {
    glossaryVersion = JSON.stringify(entries);
    glossaryStatus.textContent = t("common.saved");
  }
};

function applyPreferences(preferences) {
  // No en/ru saved (absent or the native "auto"): keep this browser's language, as before.
  const language = preferences.interface_language;
  if (["en", "ru"].includes(language)) switchUiLanguage(language);
  showCloud(preferences);
  showGlossary(preferences.glossary || []);
  if (typeof preferences.transcript_hidden === "boolean" && preferences.transcript_hidden !== transcriptHidden) {
    applyTranscriptHidden(preferences.transcript_hidden);
  }
  showMarkdownFolder(preferences.markdown_folder || "");
  if (kbPush) kbPush.checked = preferences.kb_push !== false;
  if (ownerName && document.activeElement !== ownerName) ownerName.value = preferences.user_name || "";
  const statuses = preferences.call_overview_statuses;
  if (Array.isArray(statuses) && statuses.join() !== BOARD_STATUSES.filter((item) => boardStatuses.has(item)).join()) {
    boardStatuses = new Set(BOARD_STATUSES.filter((item) => statuses.includes(item)));
    renderCallBoard(currentCallPlan, currentJournal);
  }
}

// A failed save of a board filter shows in the help line; a successful one says nothing.
const helpStatus = {
  set textContent(text) {
    if (!text) return;
    elements.help.textContent = text;
    elements.help.classList.add("error");
  },
};

// Saves run one at a time in click order, so an older request never lands after a newer one.
// The epoch moves at the start and the end of each save: a state snapshot that overlapped
// any save is ignored, the next poll brings the saved value.
function savePreference(change, status) {
  preferenceEpoch++;
  preferenceSaves++;
  status.textContent = "";
  preferenceQueue = preferenceQueue.then(async () => {
    try {
      await post("/api/preferences", change);
    } catch (error) {
      status.textContent = change.glossary && error.status === 400 ? t("delivery.dismiss_failed") : plainError(error);
    } finally {
      preferenceSaves--;
      preferenceEpoch++;
    }
  });
  return preferenceQueue;
}

document.querySelector("#interface-language").addEventListener("change", (event) => {
  const language = event.target.value === "en" ? "en" : "ru";
  switchUiLanguage(language);
  void savePreference({ interface_language: language }, document.querySelector("#interface-language-status"));
  void state();
});

// Hiding only folds the panel away: recording and live transcription keep running.
elements.transcriptHide.addEventListener("click", () => {
  applyTranscriptHidden(true);
  returnFocus(elements.transcriptShow);
  void savePreference({ transcript_hidden: true }, elements.newMeetingStatus);
});
elements.transcriptShow.addEventListener("click", () => {
  applyTranscriptHidden(false);
  elements.transcriptHide.focus();
  void savePreference({ transcript_hidden: false }, elements.newMeetingStatus);
});

Object.assign(translations.ru, {
  "settings.open": "Настройки", "google.heading": "Google: почта, календарь, файлы", "google.sources": "Где искать",
  "google.calendar": "Календарь", "google.gmail": "Почта (Gmail)", "google.drive": "Google Диск",
  "google.manual": "Проверить поиск вручную (необязательно)",
  "google.connect": "Подключить Google", "google.disconnect": "Отключить Google от MeetOnTrack", "google.check": "Проверить подключение",
  "google.automatic": "После подключения MeetOnTrack сам ищет в выбранных источниках по теме звонка и его участникам.",
  "google.disconnected": "Поиск в Google отключен. Подключение аккаунта для доставки отчетов сохранено; оно управляется отдельно ниже.",
  "google.pending": "Завершите вход в открывшемся браузере, затем нажмите «Проверить подключение».",
  "google.calendar_note": "Если календарь включен, MeetOnTrack сверяет подготовку со звонками этого дня.",
  "google.privacy": "Выключен по умолчанию. Только чтение. Найденные фрагменты используются в текущем звонке выбранной моделью анализа; при облачной модели покидают компьютер.",
  "google.save": "Сохранить источники", "google.query": "Участник, компания или тема встречи",
  "google.search": "Найти для текущего звонка", "google.loading": "Подключаю источники…",
  "google.searching": "Ищу контекст…", "google.saved": "Источники сохранены; предыдущие результаты очищены.",
  "google.limits": "Календарь: 90 дней назад и 30 вперед. Почта: до 3 писем за год, только заголовки и короткий отрывок письма. Google Диск: до 5 файлов, у первых двух берутся подходящие отрывки документа или начало таблицы. Найденное хранится 10 минут и стирается при смене источников. Отправка отчетов настраивается отдельно.",
  "google.account": "Подключен Google: {account}", "google.auth": "Сначала подключите свой Google-аккаунт в разделе «Хранение и доставка отчетов», разрешив чтение контекста. Затем подключите поиск здесь и выберите источники.",
  "google.setup": "Чтобы войти в Google, сначала один раз настройте программу gws от Google, это около 5 минут.", "google.setup_link": "Как настроить",
  "google.empty": "Ничего не найдено", "google.partial": "Показана часть результатов",
  "google.failed": "Источник недоступен: {source} ({state}). Проверьте подключение аккаунта и разрешения доступа в настройках.",
  "google.no_meeting": "Для поиска начните или откройте текущую запись.",
  "google.result": "Найдено {count}. MeetOnTrack может использовать эти фрагменты в текущей встрече в течение 10 минут.",
});
Object.assign(translations.en, {
  "settings.open": "Settings", "google.heading": "Google: mail, calendar, files", "google.sources": "Where to look",
  "google.calendar": "Calendar", "google.gmail": "Mail (Gmail)", "google.drive": "Google Drive",
  "google.manual": "Test search manually (optional)",
  "google.connect": "Connect Google", "google.disconnect": "Disconnect Google from MeetOnTrack", "google.check": "Check connection",
  "google.automatic": "Once connected, MeetOnTrack searches the chosen sources by the topic of the call and its people.",
  "google.disconnected": "Google search is disconnected. The account connection for report delivery is preserved and managed separately below.",
  "google.pending": "Complete sign-in in the opened browser, then choose Check connection.",
  "google.calendar_note": "With the calendar on, MeetOnTrack matches preparation to that day's calls.",
  "google.privacy": "Off by default. Read-only. Results are used for this call by your selected analysis model; a cloud model receives them outside your computer.",
  "google.save": "Save sources", "google.query": "Participant, company or meeting topic",
  "google.search": "Search for this call", "google.loading": "Loading connections…",
  "google.searching": "Searching context…", "google.saved": "Sources saved; previous results cleared.",
  "google.limits": "Calendar: 90 days back and 30 ahead. Mail: up to 3 messages from the past year, headers and snippets only. Google Drive: up to 5 files; for the first two, relevant excerpts of a document or the start of a spreadsheet. Results are kept for 10 minutes and cleared when the sources change. Report delivery is set up separately.",
  "google.account": "Connected Google: {account}", "google.auth": "First connect your Google account under Report storage and delivery, granting context-read permission. Then connect search here and choose sources.",
  "google.setup": "Signing in to Google needs a one-time setup of gws, a program from Google, about 5 minutes.", "google.setup_link": "How to set it up",
  "google.empty": "No results", "google.partial": "Some results are omitted",
  "google.failed": "Source unavailable: {source} ({state}). Check the account connection and access permissions in Settings.",
  "google.no_meeting": "Start a current recording before searching.",
  "google.result": "Found {count}. MeetOnTrack can use these excerpts in this meeting for 10 minutes.",
});
let googleBusy = false;
let googleConnected = false;
const googleMessage = document.querySelector("#google-message");
const googleResults = document.querySelector("#google-results");
function googleControls(busy) {
  googleBusy = busy;
  document.querySelectorAll("#google-sources input, #google-save, #google-search, #google-query").forEach(node => { node.disabled = busy || !googleConnected; });
  document.querySelectorAll("#google-connect, #google-check").forEach(node => { node.disabled = busy; });
  document.querySelector("#google-disconnect").disabled = busy || !googleConnected;
  document.querySelector("#google-search-form").setAttribute("aria-busy", String(busy));
}
// Connected: the account. Not yet: Connect Google's sign-in; with no profile or the own client, the native OAuth setup
// under Report storage and delivery (docs/DELIVERY.md); with a named gws profile not signed in, its setup and guide.
function googleAccountLine(account, pending) {
  if (account.dataset.auth === "connected") account.textContent = t("google.account", {account: account.dataset.account || "gws"});
  else if (pending) account.textContent = t("google.pending");
  else if (account.dataset.client === "true" || !["personal", "work"].includes(account.dataset.profile)) account.textContent = t("google.auth");
  else account.replaceChildren(`${t("google.setup")} `, externalLink(t("google.setup_link"), homeToolHelp()));
}
async function loadGoogleContext() {
  if (googleBusy) return;
  googleControls(true);
  const account = document.querySelector("#google-account");
  account.textContent = t("google.loading");
  try {
    const data = await getJSON("/api/google-context", {timeout: 10000});
    document.querySelectorAll("#google-sources input").forEach(input => { input.checked = data.sources?.[input.value] === true; });
    googleConnected = data.connected === true;
    account.dataset.auth = googleConnected ? "connected" : "not_connected";
    account.dataset.account = data.account || "";
    account.dataset.client = String(data.client_configured === true);
    account.dataset.profile = data.profile || "";
    googleAccountLine(account, data.login_pending);
  } catch (error) { account.textContent = plainError(error); }
  finally { googleControls(false); }
}
const googleSettings = document.querySelector("#google-context-settings");
document.querySelector("#settings-content").append(googleSettings);
googleSettings.open = true;
// Home's Connect mail waits for this load to know whether the Mail box is usable yet.
window.googleLoad = Promise.resolve();
document.querySelector("#settings-open").addEventListener("click", () => {
  document.querySelector("#settings-panel").hidden = false;
  document.querySelector("#settings-open").setAttribute("aria-expanded", "true");
  window.googleLoad = loadGoogleContext();
});
document.querySelector("#settings-close").addEventListener("click", () => {
  document.querySelector("#settings-panel").hidden = true;
  document.querySelector("#settings-open").setAttribute("aria-expanded", "false");
});
document.querySelector("#google-check").addEventListener("click", () => void loadGoogleContext());
for (const action of ["connect", "disconnect"]) document.querySelector(`#google-${action}`).addEventListener("click", async () => {
  if (googleBusy) return;
  googleControls(true);
  try {
    const data = await post(`/api/google-context/${action}`, {});
    googleConnected = data.connected === true;
    googleResults.replaceChildren();
    googleMessage.textContent = data.login_pending ? t("google.pending") : action === "disconnect" ? t("google.disconnected") : "";
    if (data.authorization_url && new URL(data.authorization_url).origin === "https://accounts.google.com") window.open(data.authorization_url, "_blank", "noopener,noreferrer");
  } catch (error) { googleMessage.textContent = plainError(error); }
  finally { googleControls(false); await loadGoogleContext(); }
});
document.querySelector("#google-save").addEventListener("click", async () => {
  if (googleBusy) return;
  const sources = Object.fromEntries([...document.querySelectorAll("#google-sources input")].map(input => [input.value, input.checked]));
  googleControls(true);
  try {
    await post("/api/google-context/settings", {sources});
    googleResults.replaceChildren();
    googleMessage.textContent = t("google.saved");
  } catch (error) { googleMessage.textContent = plainError(error); }
  finally { googleControls(false); }
});
document.querySelector("#google-search-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (googleBusy) return;
  const query = document.querySelector("#google-query").value.trim();
  googleControls(true);
  googleResults.replaceChildren();
  googleMessage.textContent = t("google.searching");
  try {
    const snapshot = await getJSON("/api/projects");
    if (!snapshot.meeting_id) throw new Error(t("google.no_meeting"));
    const data = await post("/api/google-context/search", {meeting_id: snapshot.meeting_id, query});
    let count = 0;
    for (const [source, result] of Object.entries(data.sources || {})) {
      const section = document.createElement("section");
      section.append(textNode("h3", "", source === "gmail" ? "Gmail" : source === "drive" ? "Google Drive" : "Google Calendar"));
      if (result.state !== "ok") section.append(textNode("p", "", t("google.failed", {source, state: result.state})));
      else if (!result.items.length) section.append(textNode("p", "", t("google.empty")));
      if (result.limited) section.append(textNode("p", "", t("google.partial")));
      for (const item of result.items || []) {
        count++;
        const row = document.createElement("article");
        const link = document.createElement(item.url ? "a" : "strong");
        link.textContent = item.title || item.url || source;
        if (item.url) {
          const url = new URL(item.url);
          if (url.protocol === "https:" && url.hostname.endsWith(".google.com")) {
            link.href = url.href; link.target = "_blank"; link.rel = "noopener noreferrer";
          }
        }
        row.append(link, textNode("small", "", item.date || ""), textNode("p", "", item.excerpt || ""));
        if (item.content_state) row.append(textNode("small", "", {
          document_excerpt: document.documentElement.lang === "en" ? "Document excerpt" : "Фрагмент документа",
          first_sheet_A1_Z80: document.documentElement.lang === "en" ? "First sheet · A1:Z80" : "Первый лист · A1:Z80",
          metadata_only: document.documentElement.lang === "en" ? "Metadata only" : "Только метаданные",
          metadata_only_unsupported_format: document.documentElement.lang === "en" ? "Metadata only · format not supported" : "Только метаданные · формат не поддерживается",
          metadata_only_content_unavailable: document.documentElement.lang === "en" ? "Metadata only · content access failed" : "Только метаданные · не удалось прочитать содержимое"
        }[item.content_state] || item.content_state));
        section.append(row);
      }
      googleResults.append(section);
    }
    googleMessage.textContent = t("google.result", {count});
  } catch (error) { googleMessage.textContent = plainError(error); }
  finally { googleControls(false); }
});

// The menu bar's "report waits for you" opens here (MEETONTRACK-211): /?meeting=<id>&reason=<reason>,
// or the app calls openFromLink(search) on an open page, so nothing typed is lost to a reload.
// A sign-in waits in the delivery settings; a CRM choice waits in that meeting's report.
async function openFromLink(search = location.search) {
  const params = new URLSearchParams(search);
  const meetingId = params.get("meeting");
  if (!meetingId) return;
  if (location.search) history.replaceState(null, "", location.pathname);  // A reload must not open it again.
  if (params.get("reason") === "auth_required") return openDeliverySettings();
  return openMeetingReport(meetingId);
}

async function openMeetingReport(meetingId) {
  // The report comes forward; closing only hides Settings, its unsaved fields stay as they are.
  if (!document.querySelector("#settings-panel").hidden) document.querySelector("#settings-close").click();
  selectedArchiveMeeting = meetingId;
  // Each report load bumps archiveDetailRequest; one more than ours means the person
  // picked another report, and the link (only the first choice) leaves them there.
  const before = archiveDetailRequest;
  if (elements.archiveDialog.hidden) await openArchive(); else await refreshArchive();
  if (archiveDetailRequest !== before + 1) return;
  // Not in the list (a search hides it, or the list is empty): load it by its id all the same.
  if (selectedArchiveMeeting !== meetingId || !archiveMeetings.some(item => item.meeting_id === meetingId)) {
    await loadArchiveMeeting(meetingId);
    if (archiveDetailRequest !== before + 2) return;
  }
  const choice = elements.archiveDetail.querySelector(".twenty-controls input[type=search]");
  (choice?.parentElement || elements.archiveDetail.querySelector(".delivery-retry-controls"))?.scrollIntoView({ block: "center" });
  choice?.focus({ preventScroll: true });
}

applyLanguage();
void state();
void openFromLink();
void refreshAgenda();
setInterval(() => void refreshAgenda(), 60000);
// Freshness must expire even when a request never returns. An old response
// cannot keep either a recording claim or a recovery action alive indefinitely.
setInterval(() => {
  if (recordingHealth.checked_at && Date.now() / 1000 - recordingHealth.checked_at >= 20) {
    renderRecordingHealth(recordingHealth);
    window.renderShell?.();
  }
}, 1000);
// A hidden window polls every 15 s, not 2.5 s: the server still sees the poll it binds work to,
// and a 670 KB snapshot no longer costs the Mac a core while nobody looks (MEETONTRACK-236).
let lastStatePoll = 0;
setInterval(() => {
  if (document.hidden && Date.now() - lastStatePoll < 15000) return;
  lastStatePoll = Date.now();
  void state();
}, 2500);
document.addEventListener("visibilitychange", () => document.hidden || void state());
window.addEventListener("online", () => void state());
window.matchMedia("(max-width: 600px)").addEventListener("change", () => {
  deliverySignature = "";
  renderDeliveryHealth(deliveryHealth);
});
// Back from System Settings: the permissions may have changed.
// Coming back to the window reads the state and the permissions fresh. A window covered by System Settings
// may never turn hidden, so focus counts as coming back too; both on one return give one read.
let welcoming = null;
function welcomeBack() {
  if (welcoming) return;
  void state();
  welcoming = refreshPermissions(true).then(() => window.renderShell?.()).finally(() => { welcoming = null; });
}
document.addEventListener("visibilitychange", () => document.hidden || welcomeBack());
addEventListener("focus", welcomeBack);
