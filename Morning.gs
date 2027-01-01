// Set DASHBOARD_URL and CRON_KEY in Script Properties. Run installMorning once.
const morningHandlers = ['fw0745','fw0755','fw0805','fw0815','fw0825','fw0835','fw0845'];

function installMorning() {
  const p = PropertiesService.getScriptProperties();
  if (!/^https:\/\/[a-zA-Z0-9.-]+\/?$/.test(p.getProperty('DASHBOARD_URL') || '') || !p.getProperty('CRON_KEY')) {
    throw new Error('Set DASHBOARD_URL and CRON_KEY in Script Properties.');
  }
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === 'fieldworkMorning')
      .forEach(t => ScriptApp.deleteTrigger(t));
    morningHandlers.forEach((name,i) => scheduleMorning_(i, new Date()));
  } finally { lock.releaseLock(); }
}

// IST 07:45 is 02:15 UTC. India has no daylight saving change.
function scheduleMorning_(i,now) {
  const name = morningHandlers[i];
  const next = new Date(now);
  next.setUTCHours(2,15+10*i,0,0);
  while (next <= now || next.getUTCDay()<2 || next.getUTCDay()>5) {
    next.setUTCDate(next.getUTCDate()+1);
  }
  const previous = ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === name);
  ScriptApp.newTrigger(name).timeBased().at(next).create();
  previous.forEach(t => ScriptApp.deleteTrigger(t));
}

function fw0745(){ runMorning_(0); }
function fw0755(){ runMorning_(1); }
function fw0805(){ runMorning_(2); }
function fw0815(){ runMorning_(3); }
function fw0825(){ runMorning_(4); }
function fw0835(){ runMorning_(5); }
function fw0845(){ runMorning_(6); }

function runMorning_(i) {
  const guard = LockService.getScriptLock();
  guard.waitLock(30000);
  try {
    // Renew before contacting Render so a failed request cannot break tomorrow.
    scheduleMorning_(i,new Date());
  } finally { guard.releaseLock(); }
  const local = Utilities.formatDate(new Date(), 'Asia/Kolkata', 'yyyy-MM-dd HH:mm');
  const date = local.slice(0, 10);
  const weekday = new Date(date + 'T00:00:00Z').getUTCDay();
  const minute = Number(local.slice(11, 13)) * 60 + Number(local.slice(14));
  if (weekday < 2 || weekday > 5 || minute < 465 || minute > 525) return;
  const slot = date + '-' + Math.floor((minute - 465) / 10);
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return;
  try {
    const p = PropertiesService.getScriptProperties();
    if (p.getProperty('FIELDWORK_LAST') === slot) return;
    const base = p.getProperty('DASHBOARD_URL').replace(/\/$/, '');
    if (!/^https:\/\/[a-zA-Z0-9.-]+$/.test(base)) throw new Error('Invalid origin');
    const r = UrlFetchApp.fetch(base + '/api/run/tick', {
      method: 'post', headers: {Authorization: 'Bearer ' + p.getProperty('CRON_KEY')},
      followRedirects: false, muteHttpExceptions: true
    });
    if (r.getResponseCode() !== 200) throw new Error('Render HTTP ' + r.getResponseCode());
    p.setProperty('FIELDWORK_LAST', slot);
  } finally { lock.releaseLock(); }
}

