/**
 * LinkedIn comment watcher (Google Apps Script, runs inside the Gmail that gets LinkedIn notifications).
 * Every minute: finds new "commented on your post" emails from LinkedIn, sends each to the bot, labels it.
 * Setup: script.google.com -> New project -> paste this -> set BOT_URL and SECRET below ->
 *        run setup() once (allow Gmail access) -> done. It then runs by itself every minute.
 */
const BOT_URL = 'https://telegram-bot-webhook-6bge.onrender.com/?comment=1';
const SECRET  = 'PASTE_THE_SECRET_HERE';
const LABEL   = 'bot-seen';

function setup() {
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('checkComments').timeBased().everyMinutes(1).create();
  GmailApp.getUserLabelByName(LABEL) || GmailApp.createLabel(LABEL);
  checkComments();
}

// 28 Dec: a second clock outside GitHub. Every 30 minutes (07:30-23:00 IST) it wakes Render and runs
// the bot's schedule there: it starts any job that is due and sends a Telegram alarm if GitHub
// refuses to run the bot or today's post is late. Free, and it also keeps Render awake.
function botTick() {
  const props = PropertiesService.getScriptProperties();
  const last = Number(props.getProperty('lastTick') || 0);
  if (Date.now() - last < 29 * 60 * 1000) return;
  const h = Number(Utilities.formatDate(new Date(), 'Asia/Kolkata', 'H'));
  const m = Number(Utilities.formatDate(new Date(), 'Asia/Kolkata', 'm'));
  if (h < 7 || (h === 7 && m < 30) || h >= 23) return;
  props.setProperty('lastTick', String(Date.now()));
  for (let attempt = 0; attempt < 2; attempt++) {           // first call may only wake Render
    try {
      const r = UrlFetchApp.fetch(BOT_URL.split('?')[0] + '?tick=1', {muteHttpExceptions: true});
      if (r.getResponseCode() === 200) { console.log(r.getContentText().slice(0, 200)); return; }
    } catch (e) { console.log(e); }
    Utilities.sleep(20000);
  }
}

function checkComments() {
  try { botTick(); } catch (e) { console.log(e); }
  // 21 Dec: the old version labelled an email as done even when the bot was asleep (Render free tier
  // takes ~1 minute to wake), so the comment was lost. Now an email is labelled only after the bot
  // answers 200; otherwise it is retried next minute. The bot ignores comments it already handled.
  const label = GmailApp.getUserLabelByName(LABEL) || GmailApp.createLabel(LABEL);
  const q = 'from:(linkedin.com) newer_than:2d -label:' + LABEL +
            ' (subject:commented OR subject:replied OR subject:comment OR subject:mentioned)';
  const threads = GmailApp.search(q, 0, 20);
  if (!threads.length) return;
  try { UrlFetchApp.fetch(BOT_URL.split('?')[0], {muteHttpExceptions: true}); } catch (e) {}  // wake the bot
  threads.forEach(thread => {
    let ok = true;
    thread.getMessages().forEach(msg => {
      let code = 0;
      for (let attempt = 0; attempt < 3 && code !== 200; attempt++) {
        try {
          code = UrlFetchApp.fetch(BOT_URL, {
            method: 'post', contentType: 'application/json', muteHttpExceptions: true,
            headers: {'X-Comment-Secret': SECRET},
            payload: JSON.stringify({subject: msg.getSubject(), body: msg.getPlainBody(),
                                     html: msg.getBody().slice(0, 200000)})
          }).getResponseCode();
        } catch (e) { console.log(e); }
        if (code !== 200) Utilities.sleep(15000);
      }
      if (code !== 200) { ok = false; console.log('bot not ready (' + code + '), will retry: ' + msg.getSubject()); }
    });
    if (ok) thread.addLabel(label);
  });
}
