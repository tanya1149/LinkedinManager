/**
 * Bot clock (28 Dec 2026). Replaces comment_watcher.gs: the comment auto-replies are switched off.
 * Every 30 minutes (07:30-23:00 IST) it wakes the bot on Render and runs its schedule there:
 * starts any job that is due, publishes a late draft, and sends a Telegram alarm if GitHub refuses
 * to run the bot or today's post is late. It reads no email and needs no secret.
 * Setup: paste this over the old code, Save, then run setup() once.
 */
const BOT_URL = 'https://telegram-bot-webhook-6bge.onrender.com/?tick=1';

function setup() {
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('botTick').timeBased().everyMinutes(30).create();
  botTick();
}

function botTick() {
  const h = Number(Utilities.formatDate(new Date(), 'Asia/Kolkata', 'H'));
  const m = Number(Utilities.formatDate(new Date(), 'Asia/Kolkata', 'm'));
  if (h < 7 || (h === 7 && m < 30) || h >= 23) return;
  for (let attempt = 0; attempt < 2; attempt++) {           // the first call may only wake Render
    try {
      const r = UrlFetchApp.fetch(BOT_URL, {muteHttpExceptions: true});
      if (r.getResponseCode() === 200) { console.log(r.getContentText().slice(0, 200)); return; }
    } catch (e) { console.log(e); }
    Utilities.sleep(20000);
  }
}
