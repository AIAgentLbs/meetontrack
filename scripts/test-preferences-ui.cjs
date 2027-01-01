// Real UI, synthetic API only: interface language in Settings, saved in the shared preferences (config.json) and
// restored after a reload. The After view replaced the two panes (MEETONTRACK-163), so the side-by-side transcript and
// its Hide and Show have no screen left; their checks went with them.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

(async () => {
  const browser = await chromium.launch({headless: true});
  const root = path.resolve(__dirname, '../copilot/web');
  const errors = [], saved = [];
  const seeds = [{name: 'Zelmap'}, {name: 'Нуворо'}];
  let failSave = false;
  let preferences = {glossary: seeds, interface_language: 'ru', user_name: 'Иван Петров'};
  const cloud = [];
  const server = 'https://cloud.example.test';
  const verify = server + '/connect?code=ABCD-EFGH';
  try {
    const context = await browser.newContext({viewport: {width: 1440, height: 900}});
    const page = await context.newPage();
    page.on('pageerror', error => errors.push(error.stack));
    await context.route('http://preferences-ui.test/**', async route => {
      const url = new URL(route.request().url());
      if (url.pathname.startsWith('/api/cloud/')) {
        const action = url.pathname.split('/').pop();
        const data = route.request().postDataJSON();
        cloud.push({action, data});
        if (action === 'device') return route.fulfill({json: {ok: true, state: 'pending', interval: data.sync ? 1 : 30,
          user_code: 'ABCD-EFGH', verify_url: verify}});
        if (action === 'poll') {
          preferences.cloud_account = {email: 'ivan@example.test', url: server};
          preferences.cloud_sync = cloud.findLast(c => c.action === 'device').data.sync;
          preferences.cloud_status = {plan: {name: 'personal', until: 1900000000}, features: {sync: true},
            usage: {transcription_seconds: 5400, storage_bytes: 2000000000}};
          return route.fulfill({json: {ok: true, state: 'connected'}});
        }
        if (action === 'sign-out') {
          delete preferences.cloud_account;
          delete preferences.cloud_status;
          preferences.cloud_sync = false;
        }
        return route.fulfill({json: {ok: true}});
      }
      if (url.pathname === '/api/preferences') {
        const change = route.request().postDataJSON();
        if (failSave) return route.fulfill({status: 500, json: {ok: false}});
        saved.push(change);
        preferences = {...preferences, ...change};
        return route.fulfill({json: {ok: true, preferences: change}});
      }
      if (url.pathname === '/api/state') return route.fulfill({json: {preferences, owner_names: ['Ivan P', 'Иван Петров'],
        // A call that just ended: the After view.
        transcript: {meeting_id: 'test', meeting: 'Test call', status: 'finished', live: false, ended_at: new Date().toISOString(),
          segments: [{source: 'system', timestamp: '2026-12-01T10:01:00Z',
            text: preferences.glossary[0]?.mishearings ? 'Zelmap arrived.' : 'Zel map arrived.'}], speakers: []},
        copilot: {messages: [], busy: false, analysis: {state: 'idle'}}, journal: [], frames: [], meeting_chat: [], project: {}}});
      if (url.pathname === '/api/stt/options') return route.fulfill({json: {ok: true, engines: []}});
      if (url.pathname === '/api/ai') return route.fulfill({json: {ok: true, providers: [{provider: 'fake', label: 'Fake'}], purposes: {},
        choice: {state: 'ready', choice: {provider: 'fake', model: 'm', effort: '', speed: ''}}}});
      if (url.pathname.startsWith('/api/')) return route.fulfill({json: {ok: true}});
      const file = url.pathname === '/' ? 'index.html' : url.pathname.slice(1);
      if (!['index.html', 'app.js', 'styles.css', 'screens.css', 'home.js', 'call.js', 'after.js', 'shell.js', 'updates.js', 'getting-started.js', 'speech.js'].includes(file)) return route.abort();
      const type = file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html';
      return route.fulfill({contentType: type, body: await fs.readFile(path.join(root, file))});
    });
    await page.goto('http://preferences-ui.test/');
    await page.waitForFunction(() => document.documentElement.lang === 'ru');

    // Main screen: no language switch, no helper lines the owner removed.
    assert.equal(await page.locator('header select, header [data-language], header .language-switch').count(), 0,
      'the interface language lives in Settings only, not in the header');
    assert.equal(await page.locator('#new-meeting-help, #copilot-meta, #analysis-status').count(), 0,
      'main screen carries no new-meeting help, AI-context subtitle or analysis status line');

    // Language: one labelled control in Settings, saved to the shared preferences.
    await page.locator('#menu-button').click();
    await page.locator('#settings-open').click();
    const language = page.getByRole('combobox', {name: 'Язык интерфейса', exact: true});
    assert.equal(await language.count(), 1, 'Settings has one labelled interface language control');
    assert.equal(await language.inputValue(), 'ru');
    // Your name (MEETONTRACK-246): filled from the mail names, the others offered, any text saved.
    const owner = page.getByRole('combobox', {name: 'Ваше имя', exact: true});
    assert.equal(await owner.inputValue(), 'Иван Петров');
    assert.deepEqual(await page.locator('#owner-name-options option').evaluateAll(o => o.map(x => x.value)), ['Ivan P', 'Иван Петров']);
    await owner.fill('Ваня');
    await owner.press('Tab');
    await page.waitForFunction(() => document.querySelector('#owner-name-status').textContent === '');
    assert.deepEqual(saved.splice(0), [{user_name: 'Ваня'}]);
    const glossary = page.locator('#settings-panel #glossary');
    const save = glossary.locator('[type=submit]');
    const variants = glossary.locator('textarea').first();
    assert.deepEqual(await glossary.locator('input').evaluateAll(nodes => nodes.map(n => n.value)), seeds.map(s => s.name));
    await save.click();
    await glossary.getByText('Сохранено.', {exact: true}).waitFor();
    assert.deepEqual(saved.splice(0), [{glossary: seeds}]);
    await variants.fill('зел мэп\nzel map');
    await glossary.locator('textarea').last().fill('ну воро');
    async function checkGlossary(lang) {
      for (const width of [1440, 390]) {
        await page.setViewportSize({width, height: 900});
        await page.locator('#settings-panel').evaluate(panel => panel.scrollTop = 0);
        assert.ok(await glossary.evaluate(el => el.scrollWidth <= el.clientWidth &&
          [...el.querySelectorAll('input, textarea, button')].every(item => item.offsetHeight >= 44)));
        if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, 'glossary-' + lang + '-' + width + '.png')});
      }
      await page.setViewportSize({width: 1440, height: 900});
    }
    await checkGlossary('ru');
    await language.selectOption('en');
    await page.waitForFunction(() => document.documentElement.lang === 'en');
    for (let i = 0; i < 100 && !saved.length; i++) await page.waitForTimeout(20);  // The page switches before the save arrives.
    assert.deepEqual(saved, [{interface_language: 'en'}]);
    assert.equal(await page.getByRole('combobox', {name: 'Your name', exact: true}).inputValue(), 'Ваня', 'the name stays when the language changes');
    await page.waitForFunction(() => document.querySelector('#ai-settings-heading')?.textContent === 'AI model and speech recognition');
    await page.waitForFunction(() => document.querySelector('#call-status-text').textContent === 'Recording stopped.');
    await checkGlossary('en');
    assert.equal(await glossary.getByRole('textbox', {name: 'Mishearings'}).first().inputValue(), 'зел мэп\nzel map');
    await glossary.getByRole('button', {name: 'Add name'}).click();
    const name = glossary.getByRole('textbox', {name: 'Name', exact: true}).last();
    assert.ok(await name.evaluate(el => el === document.activeElement));
    await name.fill('Luvix');
    await glossary.getByRole('button', {name: 'Remove'}).nth(1).click();
    failSave = true;
    await save.click();
    await page.waitForFunction(() => document.querySelector('#glossary-status').textContent !== '');
    await page.evaluate(() => state());
    assert.equal(await name.inputValue(), 'Luvix');
    failSave = false;
    await save.click();
    await glossary.getByText('Saved.', {exact: true}).waitFor();
    assert.deepEqual(saved.at(-1), {glossary: [{name: 'Zelmap', mishearings: ['зел мэп', 'zel map']}, {name: 'Luvix'}]});
    // Cloud is not open yet: nothing in Settings until this computer is connected (MEETONTRACK-272).
    assert.equal(await page.locator('#cloud-settings').isVisible(), false);
    preferences = {...preferences, cloud_account: {email: 'ivan@example.test', url: 'https://cloud.example.test'}};
    await page.locator('#cloud-settings').waitFor({state: 'visible'});
    await page.evaluate(() => {
      location.hash = 'cloud';
      window.open = url => { window.openedCloud = url; };
    });
    await page.locator('#cloud-sign-out').click();
    await page.locator('#cloud-login').waitFor();
    assert.equal(await page.locator('#cloud-sync').isChecked(), false);
    assert.equal(await page.locator('#cloud-usage').isChecked(), true);
    assert.equal(await page.locator('#cloud-token').isVisible(), false);
    await page.locator('#cloud-usage').uncheck();
    await page.locator('#cloud-own summary').click();
    await page.locator('#cloud-url').fill(server);
    await page.locator('#cloud-login').click();
    await page.locator('#cloud-code').waitFor();
    assert.match(await page.locator('#cloud-code').innerText(), /ABCD-EFGH/);
    assert.equal(await page.evaluate(() => window.openedCloud), verify);
    const canceled = page.waitForRequest(r => r.url().endsWith('/api/cloud/cancel'));
    await page.locator('#settings-close').click();
    await canceled;
    await page.locator('#menu-button').click();
    await page.locator('#settings-open').click();
    await page.locator('#cloud-sync').check();
    await page.locator('#cloud-login').click();
    await page.waitForFunction(() => document.querySelector('#cloud-used').textContent.includes('1.5 h'));
    assert.equal(preferences.cloud_sync, true);
    assert.equal(preferences.usage_analytics, false);
    assert.equal(await page.locator('#cloud-account').getAttribute('href'), server);
    for (const width of [1440, 390]) {
      await page.setViewportSize({width, height: 844});
      const section = page.locator('#cloud-settings');
      await section.scrollIntoViewIfNeeded();
      assert.equal(await section.evaluate(el => el.scrollWidth <= el.clientWidth), true);
      assert.ok((await section.screenshot()).length);
    }
    await page.setViewportSize({width: 1440, height: 900});
    await page.locator('#settings-close').click();

    // After shows its own view; the old panes and their Show transcript are gone from it.
    assert.equal(await page.locator('#after').isVisible(), true);
    assert.equal(await page.locator('.workspace').isVisible(), false);
    await page.locator('#menu-button').click();
    assert.equal(await page.locator('#transcript-show').isVisible(), false, 'Show transcript has nothing to show in After');
    await page.keyboard.press('Escape');

    await page.locator('#after-transcript').click();
    await page.locator('.utterance .text', {hasText: 'Zelmap arrived.'}).waitFor();
    await page.locator('#menu-button').click();
    await page.locator('#settings-open').click();
    await glossary.locator('input').last().fill('Zivora');
    await glossary.locator('.glossary-row button').first().click();
    await save.click();
    await glossary.getByText('Saved.', {exact: true}).waitFor();
    await page.locator('#settings-close').click();
    await page.locator('.utterance .text', {hasText: 'Zel map arrived.'}).waitFor();
    assert.deepEqual(preferences.glossary, [{name: 'Zivora'}]);

    // The choice comes back from config.json, even in a browser with no local copy.
    const fresh = await context.newPage();
    fresh.on('pageerror', error => errors.push(error.stack));
    await page.close();
    await fresh.goto('http://preferences-ui.test/');
    await fresh.evaluate(() => localStorage.clear());
    await fresh.reload();
    await fresh.waitForFunction(() => document.documentElement.lang === 'en');
    assert.equal(await fresh.locator('#interface-language').inputValue(), 'en');

    // Another browser changing config.json wins over this browser's earlier choice.
    preferences = {...preferences, interface_language: 'ru'};
    await fresh.reload();
    await fresh.waitForFunction(() => document.documentElement.lang === 'ru');
    // The server sets the language without a change event: the AI block follows it too.
    await fresh.waitForFunction(() => document.querySelector('#ai-settings-heading')?.textContent === 'Модель ИИ и распознавание речи');

    // Narrow screen: nothing scrolls sideways.
    await fresh.setViewportSize({width: 390, height: 844});
    assert.equal(await fresh.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    await fresh.locator('#menu-button').click();
    await fresh.locator('#settings-open').click();
    await fresh.locator('#ai-settings-speech').click();
    assert.equal(await fresh.locator('#speech-step #glossary input').inputValue(), 'Zivora');
    await fresh.locator('#glossary-rows button').click();
    await fresh.locator('#glossary [type=submit]').click();
    await fresh.locator('#glossary').getByText('Сохранено.', {exact: true}).waitFor();
    assert.deepEqual(preferences.glossary, []);
    assert.deepEqual(errors, []);
    console.log('PASS: glossary seeds, edit, retry, reload, clear, EN/RU layouts and transcript redraw');
    console.log('PASS: no header language switch, no removed helper lines, language in Settings saved and restored, narrow width');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
