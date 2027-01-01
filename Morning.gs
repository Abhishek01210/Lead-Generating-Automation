// Set script properties DASHBOARD_URL and CRON_KEY, then run installMorning once.
function installMorning() {
  const p = PropertiesService.getScriptProperties();
  const url = p.getProperty('DASHBOARD_URL') || '';
  if (!/^https:\/\/[a-zA-Z0-9.-]+\/?$/.test(url) || !p.getProperty('CRON_KEY')) {
    throw new Error('Set DASHBOARD_URL to the HTTPS origin and CRON_KEY in Script Properties.');
  }
  ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === 'fieldworkMorning')
    .forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('fieldworkMorning').timeBased().everyMinutes(1).create();
  fieldworkMorning();
}

function fieldworkMorning() {
  // Check the clock locally. Only seven slots can request Render.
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
