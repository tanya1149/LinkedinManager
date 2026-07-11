import requests, config

r = requests.post(
    f"https://api.telegram.org/bot{config.get('TELEGRAM_BOT_TOKEN')}/setMyCommands",
    json={"commands": [
        {"command": "new",     "description": "Reject current, propose a new topic"},
        {"command": "retry",   "description": "Resume the step that failed"},
        {"command": "restart", "description": "Clean re-draft of the same topic"},
    ]})
print(r.json())   # expect: {'ok': True, 'result': True}