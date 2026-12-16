const byId = (id) => document.getElementById(id);
const form = byId('review-form');
const sampleSelect = byId('samples');
const sampleRun = byId('sample-run');
const status = byId('status');
const steps = byId('steps');
const findingList = byId('finding-list');
const download = byId('download');
const rank = ['high', 'medium', 'low'];
let findings = [];

function element(tag, text, cssClass) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cssClass) node.className = cssClass;
  return node;
}

function renderFindings() {
  findingList.replaceChildren();
  byId('count').textContent = findings.length;
  byId('finding-empty').hidden = findings.length > 0;
  for (const finding of findings) {
    const card = element('article', '', 'card');
    const meta = element('div', '', 'card-meta');
    meta.append(element('span', finding.severity, `severity ${finding.severity}`),
      element('code', `${finding.file}:${finding.line}`, 'location'));
    const fix = element('p', '', 'fix');
    fix.append(element('strong', 'Suggested fix '), document.createTextNode(finding.fix));
    const copy = element('button', 'Copy finding');
    copy.type = 'button';
    copy.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(`[${finding.severity.toUpperCase()}] ${finding.file}:${finding.line}\n${finding.message}\nSuggested fix: ${finding.fix}`);
        copy.textContent = 'Copied';
        byId('copy-status').textContent = 'Finding copied.';
      } catch {
        byId('copy-status').textContent = 'Clipboard unavailable. Select the finding text to copy it.';
        copy.textContent = 'Clipboard unavailable';
      }
    });
    card.append(meta, element('p', finding.message), fix, copy);
    findingList.append(card);
  }
}

function handle(event) {
  if (event.type === 'start') {
    status.textContent = `${event.mode} · Reviewing`;
  } else if (event.type === 'step') {
    byId('trace-empty').hidden = true;
    const row = element('li', '');
    row.id = `step-${event.step}`;
    row.append(element('code', event.tool), element('p', 'Running…'));
    steps.append(row);
  } else if (event.type === 'step_result') {
    byId(`step-${event.step}`).querySelector('p').textContent = event.summary;
    if (event.finding && !findings.some((item) => JSON.stringify(item) === JSON.stringify(event.finding))) {
      findings.push(event.finding);
      findings.sort((a, b) => rank.indexOf(a.severity) - rank.indexOf(b.severity));
      renderFindings();
    }
  } else if (event.type === 'done') {
    const result = event.reason === 'step_limit' ? 'Step limit reached' : 'Review complete';
    status.textContent = `${result} · ${event.steps}/${event.limit} steps`;
    findings = event.findings;
    byId('finding-empty').textContent = event.reason === 'step_limit'
      ? 'No findings were recorded before the step limit.' : 'No findings were recorded.';
    renderFindings();
    download.hidden = false;
    return true;
  } else if (event.type === 'error') {
    throw new Error(event.message);
  }
  return false;
}

async function run(sample) {
  const fieldset = form.querySelector('fieldset');
  const fields = new FormData(form);
  const payload = {focus: fields.get('focus'), limit: Number(fields.get('limit'))};
  if (sample) payload.sample = sample;
  else payload.url = fields.get('url').trim();
  const accessCode = byId('code').value;
  const controls = [fieldset, byId('limit'), byId('url'), form.querySelector('.primary'), sampleSelect, sampleRun];
  const previous = controls.map((control) => control.disabled);
  controls.forEach((control) => { control.disabled = true; });
  status.removeAttribute('data-error');
  status.textContent = 'Starting review…';
  steps.replaceChildren();
  findings = [];
  byId('trace-empty').hidden = false;
  byId('finding-empty').textContent = 'Findings appear here as the review runs.';
  download.hidden = true;
  renderFindings();
  let completed = false;
  try {
    const headers = {'Content-Type': 'application/json'};
    if (accessCode && !sample) headers['X-Review-Access'] = accessCode;
    const response = await fetch('/api/review', {method: 'POST', headers, body: JSON.stringify(payload)});
    if (!response.ok) throw new Error((await response.json()).message || 'The review failed.');
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = '';
    try {
      while (true) {
        const {done, value} = await reader.read();
        if (done) break;
        buffer += value;
        const lines = buffer.split('\n');
        buffer = lines.pop();
        for (const line of lines) if (line.trim()) completed = handle(JSON.parse(line)) || completed;
      }
    } finally {
      await reader.cancel().catch(() => {});
    }
    if (!completed) throw new Error('The review stream ended early.');
  } catch (error) {
    status.setAttribute('data-error', '');
    status.textContent = error.message;
    byId('finding-empty').textContent = 'This review ended before producing findings.';
  } finally {
    controls.forEach((control, index) => { control.disabled = previous[index]; });
  }
}

form.addEventListener('submit', (event) => { event.preventDefault(); run(null); });
sampleRun.addEventListener('click', () => run(sampleSelect.value));
download.addEventListener('click', () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(findings, null, 2)], {type: 'application/json'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'pr-findings.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

fetch('/api/config').then((response) => {
  if (!response.ok) throw new Error('Could not load review settings.');
  return response.json();
}).then((config) => {
  for (const sample of config.samples) sampleSelect.add(new Option(sample.title, sample.id));
  sampleSelect.disabled = sampleRun.disabled = !config.samples.length;
  byId('access').hidden = !config.protected;
  if (!config.live) {
    byId('config-status').textContent = 'Offline demo available. Live GitHub reviews require a model API key on the server.';
    byId('config-status').hidden = false;
  }
}).catch((error) => {
  byId('config-status').textContent = error.message;
  byId('config-status').hidden = false;
});
