// The same private review in After and Past calls, with the keyboard and synthetic data only.
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const { open } = require('./after-fixtures.cjs');
const checklists = require('../copilot/web/call_checklists.json');

async function check(browser, lang, width) {
  const page = await open(browser, { fixture: 'sent', lang, data: lang, width });
  const ru = lang === 'ru';
  const action = ru ? 'Разобрать звонок' : 'Review this call';
  const transcript = page.api.fixture.state.transcript;
  const meeting = { meeting_id: 'm1', status: 'finished', title: transcript.meeting, started_at: transcript.started_at,
    transcript: transcript.segments, journal: [], frames: [], participants: [], report: {}, overview: {} };
  const quote = { quote: 'I will call back by Friday.', speaker: 'Anna', at: transcript.segments[1].timestamp };
  const lists = checklists[lang].map((list, i) => ({ ...list, version: String(i), custom: false }));
  const posts = [];
  let review = null, running = false, stale = false;
  await page.route('**/api/archive**', r => r.fulfill({ json: { ok: true, meetings: [meeting], meeting } }));
  await page.route('**/api/call-review**', r => {
    const req = r.request();
    if (req.method() === 'POST') {
      const body = req.postDataJSON();
      posts.push(body);
      if (body.action === 'save') {
        lists.push({ name: body.name, steps: body.steps.split('\n'), custom: true, version: 'custom' });
        return r.fulfill({ json: { ok: true, version: 'custom' } });
      }
      if (body.action === 'run') {
        running = true;
        review = { checklist: lists.find(c => c.version === body.version), start: meeting.started_at,
          rows: [{ score: 2, proof: quote }, { score: 1, proof: null }], revision: 'v1', generated_at: quote.at,
          promises: [{ who: 'Anna', what: 'call back', when: 'Friday', proof: quote }] };
      } else {
        review.rows[body.step - 1].correction = { score: body.score, reason: body.reason, at: quote.at, ai_score: 2 };
        review.revision = 'v2';
      }
      return r.fulfill({ json: { ok: true } });
    }
    const query = new URL(req.url()).searchParams;
    if (query.get('language') !== lang || query.get('meeting_id') !== 'm1') return r.abort();
    const state = running ? 'running' : review ? 'done' : 'idle';
    running = false;
    return r.fulfill({ json: { ok: true, state, stale, weak: true, checklists: lists, review: state === 'done' ? review : null } });
  });

  const dialog = page.locator('#call-review');
  const press = name => dialog.getByRole('button', { name, exact: true }).press('Enter');
  const run = () => press(ru ? 'Начать разбор' : 'Run review');
  const opener = page.locator('#after').getByRole('button', { name: action });
  await opener.waitFor();
  await opener.press('Enter');
  const picker = dialog.getByRole('combobox', { name: ru ? 'Чек-лист' : 'Checklist' });
  await picker.waitFor();
  assert.equal(await picker.locator('option').first().textContent(), lists[0].name);
  await picker.press('ArrowDown');
  await press(ru ? 'Изменить копию' : 'Edit a copy');
  assert.equal(await dialog.locator('textarea').inputValue(), lists[1].steps.join('\n'));
  await dialog.locator('input').fill('Test <b>name</b>');
  await dialog.locator('textarea').fill('First step\nSecond step');
  await press(ru ? 'Сохранить' : 'Save');
  await picker.waitFor();
  assert.equal(await picker.inputValue(), 'custom');
  await run();
  await dialog.getByText(ru ? 'Проверка' : 'Checking', { exact: true }).waitFor();
  await dialog.locator('#correct-1').waitFor();
  assert.match(await dialog.innerText(), /Anna, 00:40/);
  assert.match(await dialog.innerText(), /Anna · call back · Friday/);
  assert.ok((await dialog.innerText()).includes(ru ? 'Нет подтверждения' : 'Not proven'));
  assert.ok((await dialog.innerText()).includes(ru ? 'мог не попасть в запись' : 'may have gone unrecorded'));
  assert.equal(await dialog.locator('h3 b').count(), 0);
  await dialog.locator('#correct-1').press('Enter');
  await page.keyboard.press('Tab');
  await page.keyboard.press('ArrowUp');
  await page.keyboard.press('Tab');
  await page.keyboard.type('Not all details');
  await page.keyboard.press('Enter');
  await dialog.getByText(/Not all details/).waitFor();
  assert.deepEqual(posts.at(-1), { action: 'correct', step: 1, meeting_id: 'm1', language: lang,
    revision: 'v1', score: 1, reason: 'Not all details' });
  assert.match(await dialog.innerText(), ru ? /ИИ · 2 · Выполнено/ : /AI · 2 · Done/);
  assert.match(await dialog.innerText(), ru ? /Вы · 1 · Частично/ : /You · 1 · Partly/);
  assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
  page.once('dialog', d => d.dismiss());
  await run();
  assert.equal(posts.length, 3);
  await page.keyboard.press('Escape');
  await dialog.waitFor({ state: 'detached' });
  assert.ok(await opener.evaluate(el => document.activeElement === el));

  if (await page.locator('#archive-button').isVisible()) await page.locator('#archive-button').press('Enter');
  else {
    await page.locator('#menu-button').press('Enter');
    await page.locator('#menu-past-calls').press('Enter');
  }
  const past = page.locator('#archive-detail').getByRole('button', { name: action });
  await past.press('Enter');
  await dialog.getByText(/Not all details/).waitFor();
  page.once('dialog', d => d.accept());
  await run();
  await dialog.locator('.review-picker select:disabled').waitFor();
  assert.equal(posts.at(-1).confirm, true);
  assert.equal(posts.at(-1).revision, 'v2');
  stale = true;
  await dialog.getByText(ru ? /Расшифровка или чат/ : /transcript or chat changed/).waitFor();
  assert.equal(await dialog.locator('.review-proof').count(), 0);
  assert.deepEqual(page.errors, []);
  await page.context().close();
}

(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    await check(browser, 'en', 1440);
    await check(browser, 'ru', 390);
    console.log('Call review UI: ok');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
