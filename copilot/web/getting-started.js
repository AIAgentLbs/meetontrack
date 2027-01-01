/* First-run guidance uses real controls and checks, never simulated readiness. */
(() => {
  const $ = id => document.getElementById(id);
  const en = () => document.documentElement.lang === "en";
  const word = (english, russian) => en() ? english : russian;
  const windowsRecorder = window.location?.hash === "#windows-ai";
  let current = {}, recording = false, starting = false;
  const labels = {
    "getting-started-heading": ["Start using MeetOnTrack", "Начать работу с MeetOnTrack"],
    "getting-started-close": ["Close", "Закрыть"],
    "getting-started-intro": ["Start a call, see both sides in the transcript, then ask a question. Recording and local speech recognition need no paid API key. AI answers use the AI tool you choose below and its account limits.", "Начните звонок, увидьте обе стороны в стенограмме и задайте вопрос. Для записи и локальной расшифровки платный ключ не нужен. Ответы ИИ используют выбранный ниже инструмент ИИ и лимиты его аккаунта."],
    "startup-audio-heading": ["1. Prepare recording", "1. Подготовьте запись"],
    "startup-recorder": ["Open recorder / finish setup", "Открыть запись / закончить настройку"],
    "startup-ai-heading": ["2. Check AI answers", "2. Проверьте ответы ИИ"],
    "startup-ai-help": ["Choose the AI tool, model, effort and speed once. Every AI task uses this choice. The lists come from the tools installed on this computer and your plan. Check AI then sends a short test for each task, without meeting data, using a small part of your allowance.", "Выберите инструмент ИИ, модель, уровень рассуждений и скорость один раз. Все задачи ИИ используют этот выбор. Списки берутся из установленных на компьютере инструментов и вашего тарифа. Проверка ИИ отправит короткий тест для каждой задачи, без встреч и документов, и использует небольшую часть лимита."],
    "startup-ai-check": ["Check AI", "Проверить ИИ"],
    "ai-refresh": ["Refresh lists", "Обновить списки"],
    "startup-ai-login": ["Tool missing? Install it, then press Refresh lists. A tool that needs a sign-in shows a sign-in button.", "Инструмента нет? Установите его и нажмите «Обновить списки». Если в инструмент нужно войти, появится кнопка входа."],
    "startup-context-heading": ["3. Add your context", "3. Добавьте свой контекст"],
    "startup-context-help": ["Connect a folder on your computer (Git is optional), or Google Drive. Files stay at the source; search uses current data when you ask. Calendar and Gmail can be enabled separately.", "Подключите папку на компьютере (Git не нужен) или Google Drive. Файлы остаются у источника; поиск читает актуальные данные при запросе. Календарь и почта включаются отдельно."],
    "startup-context": ["Connect context sources", "Подключить источники контекста"],
    "startup-google": ["Connect Google", "Подключить Google"],
    "startup-example-title": ["Example: a question with project context", "Пример: вопрос с контекстом проекта"],
    "startup-example-source": ["Example source, project.md: “The pilot supports CSV export.”", "Пример источника, project.md: «Пилот поддерживает экспорт CSV»."],
    "startup-example-question": ["During the call you ask: Can we promise PDF export?", "Во время звонка вы спрашиваете: Можем обещать экспорт PDF?"],
    "startup-example-answer": ["An answer grounded in that document: Only CSV is confirmed in project.md. PDF support needs checking. This is an illustrative example; connect your own sources for real answers.", "Ответ на основании документа: В project.md подтвержден только CSV. Поддержку PDF нужно уточнить. Это учебный пример; для реальных ответов подключите свои источники."],
    "context-folders-title": ["Folders on this computer", "Папки на этом компьютере"],
    "context-folders-help": ["Connect a project/documents folder, not the whole disk. Only its path is saved; files are read in place when AI searches, not uploaded or copied into this app. Up to 10 folders, active across meetings until disconnected. Matching excerpts go to your AI. Current search supports UTF-8 text, Markdown, CSV and source code; PDF/Office files are not read. Hidden files, credential filenames and symlinks are skipped. Search is bounded, not exhaustive.", "Подключите папку проекта или документов, не весь диск. Сохраняется только путь: при поиске ИИ файлы читаются на месте, не загружаются и не копируются в приложение. До 10 папок, действуют во всех встречах до отключения. Найденные фрагменты передаются вашему ИИ. Пока поиск читает UTF-8 текст, Markdown, CSV и исходный код; PDF/Office не читаются. Скрытые файлы, файлы с именами ключей/паролей и символические ссылки пропускаются. Поиск ограничен, не исчерпывающий."],
    "context-folder-add": ["Connect folder (read-only)", "Подключить папку (только чтение)"],
    "context-folder-choose": ["Choose folder…", "Выбрать папку…"],
    "context-folder-path-label": ["Or enter its absolute path", "Или укажите полный путь"],
    "context-google-open": ["Google Drive · connect / manage", "Google Drive · подключить / настроить"]
  };
  async function api(path, data) {
    const response = await fetch(path, data === undefined ? {cache:"no-store"} : {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
    const result = await response.json();
    if (!response.ok || !result.ok) throw apiError(result, response);
    return result;
  }
  function show() {
    $("getting-started").hidden = false;
    $("getting-started-open").setAttribute("aria-expanded", "true");
    void load();
  }
  function render() {
    for (const [id, texts] of Object.entries(labels)) $(id).textContent = texts[en() ? 0 : 1];
    $("startup-record").textContent = recording ? word("Recording is active", "Запись идет") : starting ? word("Waiting for recording…", "Жду начала записи…") : word("Start recording now", "Начать запись сейчас");
    $("startup-record").disabled = recording || starting || current.capture_installed === false;
    // Without the microphone a recording cannot start: the guide does not offer it (shell.js callStatus).
    $("startup-audio-status").textContent = !current.capture_installed
      ? word("Recorder not found. Install MeetOnTrack from meetontrack.com.", "Приложение для записи не найдено. Запустите установщик с meetontrack.com.")
      : current.live_enabled
        ? word("Live transcription is enabled. Open the recorder to check permissions and model downloads. Start a call or use Start recording now.", "Расшифровка включена. В окне записи проверьте разрешения и загрузку моделей. Начните звонок или нажмите «Начать запись сейчас».")
        : word("Live transcription is off. Open the recorder, finish setup and enable it to get help during calls.", "Расшифровка во время звонка выключена. Откройте запись, закончите настройку и включите ее для помощи во время разговора.");
    const ai = current.ai || {};
    $("startup-ai-status").textContent = ai.state === "ready" ? word("AI answered successfully for every task. Account limits still apply.", "ИИ успешно ответил для всех задач. Лимиты аккаунта продолжают действовать.")
      : ai.state === "checking" ? word("Checking account and model access…", "Проверяю аккаунт и доступ к модели…")
      : ai.state === "partial" ? word("AI answered. Some tasks are unavailable with this choice; see the list below.", "ИИ ответил. Некоторые задачи недоступны с этим выбором, см. список ниже.")
      : ai.state === "needs_choice" ? word("Choose the AI tool and model, then check again.", "Выберите инструмент и модель ИИ и повторите проверку.")
      : ai.state === "error" ? plainError(ai.message) : word("Access has not been checked yet.", "Доступ еще не проверен.");
    renderAI();
    $("context-folder-list").replaceChildren(...(current.folders || []).map(doc => {
      const li = document.createElement("li"), remove = document.createElement("button");
      li.append(document.createTextNode(`${doc.name} — ${doc.path} `));
      remove.type = "button"; remove.className = "quiet-button"; remove.textContent = word("Disconnect", "Отключить");
      remove.addEventListener("click", async () => {
        remove.disabled = true;
        try {current.folders = (await api("/api/context-folders/remove", {id:doc.id})).folders; render();}
        catch(error) {$("context-folder-message").textContent = plainError(error); remove.disabled = false;}
      }); li.append(remove); return li;
    }));
  }
  /* The one AI choice, used by every task. Every option comes from the provider; nothing is preselected. */
  const purposes = {
    live_analysis: ["Live analysis and chat", "Анализ и чат во время звонка"],
    live_translation: ["Live translation", "Перевод во время звонка"],
    frame_relevance: ["Screenshot relevance", "Отбор снимков экрана"],
    summary_rewrite: ["Summary rewrite", "Переписывание итога"],
    summary: ["Meeting summary", "Итог встречи"],
    speaker_names: ["Speaker names", "Имена спикеров"],
    fact_check: ["Fact checking", "Проверка фактов"],
    memo: ["Pre-call memo", "Мемо перед звонком"],
    memo_check: ["Memo check", "Сверка с мемо"],
    teleprompter: ["Teleprompter", "Телесуфлер"]
  };
  let aiState = {providers: [], purposes: {}}, draft = null, edited = false;  // edited: the person changed the draft
  const options = {};
  const node = (tag, text) => {const item = document.createElement(tag); if (text) item.textContent = text; return item;};
  function picker(label, choices, value, change) {
    const wrap = node("label", label), list = node("select");
    for (const [id, name, disabled] of choices) {const option = node("option", name); option.value = id; option.disabled = Boolean(disabled); list.append(option);}
    list.value = value; list.addEventListener("change", () => change(list.value)); wrap.append(list); return wrap;
  }
  async function providerOptions(provider, refresh = false) {
    if (refresh || !options[provider]) {
      options[provider] = {state: "loading"};
      try {options[provider] = (await api(`/api/ai/options?provider=${encodeURIComponent(provider)}${refresh ? "&refresh=1" : ""}`)).options;}
      catch (error) {options[provider] = {state: "unavailable", reason: plainError(error)};}
    }
    return options[provider];
  }
  function aiCard() {
    const status = aiState.choice || {};
    if (!edited) draft = {provider: "", model: "", effort: "", speed: "", ...(status.choice || {})};
    const box = node("fieldset"); box.className = "ai-purpose"; box.append(node("legend", word("AI for every task", "ИИ для всех задач")));
    const redraw = () => renderAI(), edit = () => {edited = true; renderAI();};
    box.append(picker(word("AI tool", "Инструмент ИИ"), [["", word("Choose…", "Выберите…")], ...aiState.providers.map(item => [item.provider, item.label])],
      draft.provider, value => {Object.assign(draft, {provider: value, model: "", effort: "", speed: ""}); edit();}));
    const found = draft.provider ? options[draft.provider] : null;
    if (draft.provider && !found) void providerOptions(draft.provider).then(redraw);
    let ready = false;
    if (found?.state === "loading" || (draft.provider && !found)) box.append(node("p", word("Reading what this tool offers…", "Читаю, что предлагает инструмент…")));
    else if (found?.state === "unavailable") {
      box.append(node("p", word("Unavailable: ", "Недоступно: ") + plainError(found.reason)));
      if (found.needs_sign_in) box.append(signInButton(draft.provider, found.label));
      if (found.needs_base_url || (draft.provider === "custom" && found.needs_key)) box.append(customForm(draft.provider));
      else if (found.needs_key) box.append(keyForm(draft.provider, found.label));
    }
    else if (found) {
      const model = found.models.find(item => item.id === draft.model && !item.problem);
      const name = item => item.problem ? `${item.label} (${item.problem})` : item.image === true ? item.label : `${item.label} (${word("no screenshots", "без снимков экрана")})`;
      box.append(picker(word("Model", "Модель"), [["", word("Choose…", "Выберите…")], ...found.models.map(item => [item.id, name(item), item.problem])],
        model ? draft.model : "", value => {Object.assign(draft, {model: value, effort: "", speed: ""}); edit();}));
      if (model?.efforts.length) box.append(picker(word("Effort", "Уровень рассуждений"), [["", word("Choose…", "Выберите…")], ...model.efforts.map(item => [item, item])],
        draft.effort, value => {draft.effort = value; edit();}));
      if (model?.speeds.length) box.append(picker(word("Speed", "Скорость"), [["", word("Choose…", "Выберите…")], ["standard", word("Standard", "Обычная")], ...model.speeds.map(item => [item.id, item.label])],
        draft.speed, value => {draft.speed = value; edit();}));
      if (model && !model.efforts.length) box.append(node("p", word("This model has no effort levels.", "У этой модели нет уровней рассуждений.")));
      if (model && !model.speeds.length) box.append(node("p", word("Speed: ", "Скорость: ") + model.speed_reason));
      if (found.plan) box.append(node("p", word("Plan: ", "Тариф: ") + found.plan));
      if (draft.provider === "custom") box.append(customForm(draft.provider, true));
      else if (found.plan === "API key") box.append(keyForm(draft.provider, found.label, true));
      ready = Boolean(model) && (!model.efforts.length || draft.effort) && (!model.speeds.length || draft.speed);
    }
    const save = node("button", word("Save", "Сохранить")); save.type = "button"; save.className = "quiet-button"; save.disabled = !ready;
    save.addEventListener("click", async () => {
      save.disabled = true;
      const payload = {choice: draft};
      if (windowsRecorder) payload.windows_recorder = true;
      try {await api("/api/ai/choice", payload); await loadAI(true); $("ai-choice-message").textContent = word("Saved.", "Сохранено.");}
      catch (error) {$("ai-choice-message").textContent = plainError(error); redraw();}
    });
    box.append(save);
    const speedName = speed => speed === "standard" ? word("standard speed", "обычная скорость") : speed;
    const state = status.state === "ready" ? word("Saved: ", "Сохранено: ") + [status.choice.model, status.choice.effort, speedName(status.choice.speed)].filter(Boolean).join(", ")
      : status.state === "unavailable" ? word("Saved choice is unavailable: ", "Сохраненный выбор недоступен: ") + status.reason
      : status.choice ? word("Choice is not complete: ", "Выбор не закончен: ") + status.reason
      : word("Not chosen yet. AI does not run until you choose.", "Еще не выбрано. ИИ не работает, пока вы не выберете.");
    const line = node("p", state); line.setAttribute("role", "status"); box.append(line);
    // Live tasks run the same model at their own effort: low by default, for speed (MEETONTRACK-234).
    const saved = status.state === "ready" ? options[status.choice.provider]?.models?.find(item => item.id === status.choice.model) : null;
    if (saved?.efforts.length) box.append(picker(word("Effort for live prompts during a call", "Уровень рассуждений для подсказок во время звонка"),
      [["", word("low (default, fastest)", "low (по умолчанию, быстрее всего)")], ...saved.efforts.filter(item => item !== "low").map(item => [item, item])],
      aiState.live_effort === "low" ? "" : aiState.live_effort || "", async value => {
        try {await api("/api/ai/live_effort", {effort: value}); await loadAI(false);}
        catch (error) {$("ai-choice-message").textContent = plainError(error);}
      }));
    // Only tasks that cannot work or work with a limit, with the reason; the rest say nothing.
    const tasks = node("ul");
    for (const [purpose, names] of Object.entries(purposes)) {
      const task = aiState.purposes[purpose] || {}, checked = (aiState.check?.purposes || {})[purpose];
      const text = task.state && task.state !== "ready" ? (task.state === "unavailable" ? word("unavailable: ", "недоступно: ") + task.reason : task.reason)
        : !checked || checked.state === "unchecked" ? ""
        : checked.state !== "ready" ? plainError(checked.message)
        : checked.message && !checked.message.startsWith("AI answered successfully") ? checked.message : "";  // a limit it found
      if (text) tasks.append(node("li", `${word(...names)}: ${text}`));
    }
    if (tasks.childElementCount) box.append(tasks);
    return box;
  }
  /* API-key providers (MEETONTRACK-7): the key goes to the Keychain (Windows: DPAPI), then the models are read with it. */
  function keyForm(provider, label, replace = false) {
    const wrap = node("div"), field = node("input"), save = node("button", replace ? word("Replace API key", "Заменить API-ключ") : word("Save key", "Сохранить ключ"));
    field.type = "password"; field.autocomplete = "off"; field.placeholder = word(`${label} API key`, `API-ключ ${label}`);
    field.setAttribute("aria-label", field.placeholder);
    save.type = "button"; save.className = "quiet-button";
    save.addEventListener("click", async () => {
      if (!field.value.trim()) return;
      save.disabled = true;
      try {options[provider] = (await api("/api/ai/key", {provider, key: field.value})).options; field.value = ""; renderAI();}
      catch (error) {$("ai-choice-message").textContent = plainError(error); save.disabled = false;}
    });
    wrap.append(field, save);
    if (!replace) wrap.append(node("p", word(`Your text goes to ${label} with this key; the key stays on this computer.`,
      `Текст уходит в ${label} с этим ключом; сам ключ хранится только на этом компьютере.`)));
    return wrap;
  }
  /* Your own OpenAI-compatible server (MEETONTRACK-255): its base URL, and a key only if it asks for one. */
  function customForm(provider, replace = false) {
    const wrap = node("div"), url = node("input"), key = node("input"), save = node("button", replace ? word("Change server", "Сменить сервер") : word("Connect", "Подключить"));
    url.type = "url"; url.placeholder = "http://localhost:4000/v1"; url.setAttribute("aria-label", word("Base URL", "Базовый адрес (base URL)"));
    key.type = "password"; key.autocomplete = "off"; key.placeholder = word("API key, if the server needs one", "API-ключ, если сервер его требует");
    key.setAttribute("aria-label", key.placeholder);
    save.type = "button"; save.className = "quiet-button";
    save.addEventListener("click", async () => {
      if (!url.value.trim()) return;
      save.disabled = true;
      try {options[provider] = (await api("/api/ai/key", {provider, key: key.value, base_url: url.value})).options; renderAI();}
      catch (error) {$("ai-choice-message").textContent = plainError(error); save.disabled = false;}
    });
    wrap.append(url, key, save, node("p", word("Any server with the OpenAI chat API: LiteLLM, vLLM, a company gateway. Your text goes to that server; the key stays on this computer.",
      "Любой сервер с чат-API OpenAI: LiteLLM, vLLM, шлюз компании. Текст уходит на этот сервер; ключ хранится только на этом компьютере.")));
    return wrap;
  }
  function renderAI() {$("ai-card").replaceChildren(aiCard());}
  /* Sign-in: the app starts the tool's own sign-in (it opens the browser, or a Terminal window for
     Antigravity), then polls until it ends and reads the tool again. No command to type. */
  let signInTimer = 0;
  const signingIn = provider => (blockerState.setup?.sign_in?.running || aiState.sign_in?.running || []).includes(provider);
  function signInButton(provider, label) {
    const busy = signingIn(provider), button = node("button", busy ? word("Finish signing in in the window that opened…", "Завершите вход в открывшемся окне…") : word(`Sign in to ${label}`, `Войти в ${label}`));
    button.type = "button"; button.className = "quiet-button"; button.disabled = busy; button.onclick = () => signIn(provider);
    return button;
  }
  async function signIn(provider) {
    try {blockerState.setup = {...blockerState.setup, sign_in: (await api("/api/ai/sign-in", {provider})).sign_in};}
    catch (error) {$("ai-choice-message").textContent = plainError(error);}
    renderBlockers(); renderAI();
    clearInterval(signInTimer);
    signInTimer = setInterval(async () => {
      await refreshBlockers();
      if (signingIn(provider) && blockerState.setup && !blockerState.setup.sign_in?.failed?.[provider]) return;  // ends with done or failed
      clearInterval(signInTimer);
      delete options[provider]; await providerOptions(provider); await loadAI(true); renderBlockers();  // the server already read the tool again
    }, 3000);
  }
  async function loadAI(saved) {try {aiState = await api("/api/ai"); if (aiState.check) current.ai = aiState.check; if (saved) edited = false; renderAI(); render();} catch (error) {$("ai-choice-message").textContent = plainError(error);}}
  $("ai-refresh").onclick = async () => {
    $("ai-refresh").disabled = true;
    try {await Promise.all(Object.keys(options).map(provider => providerOptions(provider, true))); await loadAI(true);}
    finally {$("ai-refresh").disabled = false;}
  };
  async function load() {try {current = await api("/api/getting-started"); render(); void loadAI();} catch(error) {$("startup-message").textContent = plainError(error);}}
  $("getting-started-open").onclick = show;
  // Settings promises AI and speech recognition: both are chosen in Getting started, so Settings links there first.
  const settingsLabels = {
    "ai-settings-heading": ["AI model and speech recognition", "Модель ИИ и распознавание речи"],
    "ai-settings-help": ["Which AI writes hints and reports, its reasoning level, and the speech engine.", "Какой ИИ пишет подсказки и отчеты, уровень рассуждений и движок распознавания речи."],
    "ai-settings-model": ["Choose AI model", "Выбрать модель ИИ"],
    "ai-settings-speech": ["Speech recognition", "Распознавание речи"]
  };
  const aiSettings = node("section");
  aiSettings.id = "ai-settings";
  for (const [id, tag, step] of [["ai-settings-heading", "h3"], ["ai-settings-help", "p"],
    ["ai-settings-model", "button", "startup-ai-heading"], ["ai-settings-speech", "button", "speech-step"]]) {
    const item = node(tag); item.id = id;
    if (step) {item.type = "button"; item.className = "quiet-button"; item.onclick = () => {$("settings-close").click(); openStep(step);};}
    aiSettings.append(item, " ");
  }
  $("settings-content").prepend(aiSettings);
  // Both entry points share one draft, even when the guide opens behind Settings.
  $("settings-open").addEventListener("click", () => $("settings-content").prepend(aiSettings, $("glossary")));
  $("settings-close").addEventListener("click", () => $("speech-step").append($("glossary")));
  $("speech-step").append($("glossary"));
  const settingsText = () => {for (const [id, texts] of Object.entries(settingsLabels)) $(id).textContent = texts[en() ? 0 : 1];};
  settingsText();
  $("getting-started-close").onclick = () => {$("getting-started").hidden = true; $("getting-started-open").setAttribute("aria-expanded","false"); localStorage.setItem("meetontrack-started", "1");};
  $("startup-context").onclick = () => $("repo-button").click();
  $("startup-google").onclick = () => {$("settings-open").click(); $("google-context-settings").open = true; $("google-context-settings").scrollIntoView({block:"nearest"});};
  $("startup-recorder").onclick = async () => {try {await api("/api/getting-started/open-recorder",{}); $("startup-message").textContent = word("Recorder opened. Finish setup there, then return here.", "Окно записи открыто. Завершите настройку там и вернитесь сюда.");} catch(error) {$("startup-message").textContent = plainError(error);}};
  $("startup-record").onclick = async () => {
    starting = true; render();
    try {await api("/api/getting-started/start-recording",{}); $("startup-message").textContent = word("Start requested. Waiting for audio confirmation…", "Начало запрошено. Жду подтверждения записи звука…");}
    catch(error) {starting = false; $("startup-message").textContent = plainError(error); render();}
    setTimeout(() => {if(starting && !recording) {starting=false; $("startup-message").textContent=word("Recording has not been confirmed. Open the recorder and check permissions.","Начало записи не подтверждено. Откройте окно записи и проверьте разрешения."); render();}},15000);
  };
  $("startup-ai-check").onclick = async () => {
    $("startup-ai-check").disabled = true; current.ai={state:"checking"}; render();
    try {current.ai=(await api("/api/getting-started/check-ai",{})).ai;}
    catch(error) {current.ai={state:"error",message:plainError(error)};}
    finally {$("startup-ai-check").disabled=false; render(); void loadAI();}
  };
  $("context-google-open").onclick = () => { $("project-dialog").close(); $("startup-google").click(); };
  $("context-folder-choose").onclick = async () => {
    $("context-folder-choose").disabled = true;
    try {
      const result = await api("/api/context-folders/choose", {});
      if(result.path) { $("context-folder-path").value = result.path; $("context-folder-add").focus(); }
    } catch(error) { $("context-folder-message").textContent = plainError(error); }
    finally { $("context-folder-choose").disabled = false; }
  };
  $("context-folder-add").onclick = async () => {
    $("context-folder-add").disabled = true;
    try {
      current.folders = (await api("/api/context-folders/add", {path:$("context-folder-path").value})).folders;
      $("context-folder-path").value = "";
      $("context-folder-message").textContent = word("Connected. The next AI search will read current files in this folder.", "Подключено. Следующий поиск ИИ прочитает актуальные файлы в этой папке."); render();
    } catch(error) { $("context-folder-message").textContent = plainError(error); }
    finally { $("context-folder-add").disabled = false; }
  };
  // Anything that stops the app from doing its job gets a red banner above everything, with the one
  // button that fixes it, also during a recording (owner decision 2026-10-21: a call was recorded with
  // no speech recognition chosen and only a small grey label said so).
  const blockerState = {setup: null, speech: null, health: null, live: null, aiFailure: ""};
  let blockerSignature = "";
  function openStep(id) {show(); $(id).scrollIntoView({block: "start"});}
  async function openRecorder() {try {await api("/api/getting-started/open-recorder", {});} catch (error) {openStep("startup-audio-heading");}}
  function blockers() {
    const {setup, speech, health, live, aiFailure} = blockerState, found = [];
    if (setup?.capture_installed === false) found.push([word("The recorder is not installed. Calls are not recorded.", "Приложение для записи не установлено. Звонки не записываются."), word("How to install", "Как установить"), () => openStep("startup-audio-heading")]);
    else if (setup?.capture_running === false) found.push([word("The recorder is not running. Calls are not recorded.", "Приложение для записи не запущено. Звонки не записываются."), word("Start the recorder", "Запустить запись"), openRecorder]);
    if (health?.state === "action_required" && health.reason === "audio_track_stalled") found.push([word("Sound is not being recorded. Check the microphone and system audio permissions in the recorder.", "Звук не записывается. Проверьте разрешения на микрофон и системный звук в окне записи."), word("Open the recorder", "Открыть окно записи"), openRecorder]);
    if (health?.state === "action_required" && ["recognition_retries_exhausted", "recognition_resume_failed"].includes(health.reason) || live?.status === "error" && health?.capture?.audio_recording && health?.state !== "recovering") found.push([word("Live transcription stopped and did not restart. There is no AI help during the call.", "Расшифровка во время звонка остановилась и не восстановилась. Подсказок ИИ во время звонка не будет."), word("Resume transcription", "Возобновить расшифровку"), () => $("recognition-resume").click()]);
    if (speech?.state === "needs_choice") found.push([word("Speech recognition is not set up. Calls are recorded, but there is no transcript and no AI help.", "Распознавание речи не настроено. Звонок записывается, но стенограммы и подсказок ИИ не будет."), word("Set up speech recognition", "Настроить распознавание"), () => openStep("speech-step")]);
    else if (speech?.state === "unavailable") found.push([word("Speech recognition does not work: ", "Распознавание речи не работает: ") + speech.reason + word(". There is no transcript and no AI help.", ". Стенограммы и подсказок ИИ не будет."), word("Fix speech recognition", "Исправить распознавание"), () => openStep("speech-step")]);
    // A choice that transcribes after the call can still be one the live recognizer cannot run.
    else if (live?.status === "unavailable") found.push([word("Live transcript is off: ", "Расшифровка во время звонка выключена: ") + (live.status_reason || "?") + word(". There is no AI help during the call.", ". Подсказок ИИ во время звонка не будет."), word("Fix speech recognition", "Исправить распознавание"), () => openStep("speech-step")]);
    const ai = setup?.ai || {}, login = ai.sign_in;
    if (login) found.push([word(`You are not signed in to ${login.label}. There is no AI help until you sign in.`, `Вы не вошли в ${login.label}. Пока вы не войдете, подсказок ИИ не будет.`) + (setup.sign_in?.failed?.[login.provider] ? word(" The last sign-in did not finish.", " Прошлый вход не завершен.") : ""), signInButton(login.provider, login.label)]);
    else if (ai.state === "needs_choice") found.push([word("AI is not chosen. There is no AI help during calls.", "ИИ не выбран. Подсказок ИИ во время звонка не будет."), word("Choose AI", "Выбрать ИИ"), () => openStep("startup-ai-heading")]);
    else if (ai.state === "error") found.push([word("AI check failed: ", "Проверка ИИ не прошла: ") + plainError(ai.message || ""), word("Fix AI", "Исправить ИИ"), () => openStep("startup-ai-heading")]);
    // In the Call view a failed analysis is the feed's calm paused note (call.js), not a banner.
    else if (aiFailure && !(aiFailure.analysis && document.body.dataset.view === "call")) found.push([word("AI help failed: ", "Подсказки ИИ не работают: ") + plainError(aiFailure.text), word("Fix AI", "Исправить ИИ"), () => openStep("startup-ai-heading")]);
    return found;
  }
  function renderBlockers() {
    const found = blockers(), signature = JSON.stringify(found.map(([text, label]) => [text, typeof label === "string" ? label : label.textContent]));
    if (signature === blockerSignature) return;  // keeps the button under the pointer between polls
    blockerSignature = signature;
    $("blocker-banner").replaceChildren(...found.map(([text, label, fix]) => {
      const row = document.createElement("div"), strong = document.createElement("strong");
      const button = typeof label === "string" ? document.createElement("button") : label;  // or a ready sign-in button
      row.className = "blocker"; strong.textContent = text;
      if (button !== label) {button.type = "button"; button.textContent = label; button.onclick = fix;} else button.className = "";
      row.append(strong, button);
      return row;
    }));
    $("blocker-banner").hidden = !found.length;
  }
  async function refreshBlockers() {
    const [setup, speech] = await Promise.allSettled([api("/api/getting-started"), api("/api/stt")]);
    blockerState.setup = setup.status === "fulfilled" ? setup.value : null;
    blockerState.speech = speech.status === "fulfilled" ? speech.value.choice : null;
    renderBlockers();
  }
  window.renderGettingStartedStatus = data => {
    blockerState.health = data.recording_health || null;
    blockerState.live = data.transcript || null;
    const analysisError = data.copilot?.analysis?.state === "error" ? data.copilot.analysis.message || "" : "";
    // A failed analysis also sets copilot.error (CodexSession.ask): the analysis wins, so in Call it shows once,
    // as the feed's pause (D3). A failed Ask shows in the Call feed too (call.js callAskFailed).
    blockerState.aiFailure = analysisError ? { text: analysisError, analysis: true }
      : data.copilot?.error ? { text: data.copilot.error, analysis: false } : null;
    renderBlockers();
    const wasRecording = recording;
    recording = Boolean(data.recording_health?.audio_recording);
    if(recording && starting) {starting=false; $("startup-message").textContent=word("Audio recording confirmed.","Запись звука подтверждена.");}
    if(wasRecording!==recording) render();
  };
  new MutationObserver(() => {settingsText(); render(); renderBlockers();}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});  // the server sets lang without a change event
  window.addEventListener("focus", () => {if(!$("getting-started").hidden) void load(); void refreshBlockers();});
  void refreshBlockers();
  setInterval(refreshBlockers, 15000);
  $("repo-button").addEventListener("click", load);
  render();
  if (windowsRecorder) openStep("startup-ai-heading");
  else if(!localStorage.getItem("meetontrack-started")) show(); else void load();
})();
