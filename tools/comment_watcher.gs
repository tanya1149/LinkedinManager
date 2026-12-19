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

function checkComments() {
  const label = GmailApp.getUserLabelByName(LABEL) || GmailApp.createLabel(LABEL);
  const q = 'from:(linkedin.com) newer_than:2d -label:' + LABEL +
            ' (subject:commented OR subject:replied OR subject:comment)';
  GmailApp.search(q, 0, 20).forEach(thread => {
    thread.getMessages().forEach(msg => {
      try {
        UrlFetchApp.fetch(BOT_URL, {
          method: 'post', contentType: 'application/json', muteHttpExceptions: true,
          headers: {'X-Comment-Secret': SECRET},
          payload: JSON.stringify({subject: msg.getSubject(), body: msg.getPlainBody(),
                                   html: msg.getBody().slice(0, 200000)})
        });
      } catch (e) { console.log(e); }
    });
    thread.addLabel(label);
  });
}
