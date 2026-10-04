# How to switch the LinkedIn account used for posting

This changes which LinkedIn profile the system posts to. It does **not** change the
content, voice, or any other part of the system — only the login credentials.

It takes about 10 minutes. Do the steps in order.

---

### Step 1 — Log into the new LinkedIn account in your browser

The next step opens a LinkedIn login/approval screen in your browser. If you're still
logged in as the *old* account, LinkedIn will authorize that one again by mistake.

Log out of LinkedIn in your normal browser, then log back in as the **new** account you
want posts to come from. (Or just use an incognito/private window for the next step so
your normal login isn't touched.)

### Step 2 — Decide: same app, or a new one?

You almost certainly want **"same app"** — skip to Step 3.

Only create a new LinkedIn Developer app if the new account is a genuinely different
person/organization who should own their own credentials, independent of the current
setup. If that's the case: go to linkedin.com/developers, create a new app under the new
account, add the same two products ("Share on LinkedIn" and "Sign In with LinkedIn using
OpenID Connect"), and use *its* Client ID/Secret in place of the current ones in `.env`
and in GitHub Secrets. Otherwise, the existing app works fine — only the token changes.

### Step 3 — Run the login flow again

In your terminal, in the project folder:
```bash
python src/linkedin_auth.py
```
A browser window opens asking you to approve the app. Since you're logged in as the new
account, approving it issues a token **for the new account**. The script saves this
automatically into your `.env` file (`LINKEDIN_ACCESS_TOKEN`, and
`LINKEDIN_REFRESH_TOKEN` if LinkedIn issues one).

### Step 4 — Get the new account's ID

```bash
python -m src.linkedin_client
```
This prints something like:
```
Person URN: urn:li:person:AbCdEfGhIj
```
This ID will be different from before — it identifies the new account specifically.
Open `.env` and update this line to the new value:
```
LINKEDIN_PERSON_URN=urn:li:person:AbCdEfGhIj
```

### Step 5 — Confirm it's actually posting as the new account

Run this safe test — it posts something, gives you time to check, then can be deleted:
```bash
python -m src.test_post_persist
```
It prints a link. Open it and confirm the post shows up under the **new** account's name,
not the old one. If it's correct, delete the test post from LinkedIn itself (the "⋯" menu
on the post → Delete).

### Step 6 — Update the cloud copies of these values

Your laptop's `.env` file is only used when you run things locally. The automated jobs
that run in the cloud (GitHub Actions) read a **separate** copy of these values, called
GitHub Secrets — updating `.env` alone does not update them.

Go to your GitHub repository → **Settings → Secrets and variables → Actions**, and update:
- `LINKEDIN_ACCESS_TOKEN` → paste the new value from `.env`
- `LINKEDIN_PERSON_URN` → paste the new value from `.env`
- `LINKEDIN_REFRESH_TOKEN` → update if one was issued in Step 3, otherwise leave as-is

(Only touch `LINKEDIN_CLIENT_ID` / `LINKEDIN_CLIENT_SECRET` if you created a new app in
Step 2 — otherwise leave those two alone.)

### Step 7 — Reset the "token is about to expire" reminder

The system has no way to auto-renew the LinkedIn login — it expires roughly every 60 days
and has to be redone manually, same as you just did. Reset the countdown so the reminder
doesn't fire too early:
```bash
python -c "from src.token_expiry import mark_issued; mark_issued()"
```

### Step 8 — Test that the cloud can post as the new account too

```bash
python -c "from src.gh_trigger import trigger; trigger('job1')"
```
Check that this runs successfully in GitHub Actions, and that when a post eventually goes
out (after going through both approval steps), it appears on the new account.

---

## Quick recap

| What changes | Where |
|---|---|
| Who you're logged into LinkedIn as | your browser |
| The access token | `.env` (local) **and** GitHub Secrets (cloud) |
| The person ID (URN) | `.env` (local) **and** GitHub Secrets (cloud) |
| The app's Client ID/Secret | only if you made a new app — `.env` + GitHub Secrets |

If posts stop working after a switch, the most common cause is forgetting Step 6 — the
cloud jobs keep using the *old* account's token until the GitHub Secrets are updated too.
