#!/bin/bash
# Bulk upload secrets to GitHub
secrets=(
  "LLM_API_KEY=REMOVED_SECRET"
  "GOOGLE_SHEETS_ID=1ocrYO1OwfCJKBVXZPga1Ok_gyUkiREMcAvvlkoBMpr8"
  "GOOGLE_SA_JSON=data/sa.json"
  "TELEGRAM_BOT_TOKEN=REMOVED_SECRET"
  "TELEGRAM_CHAT_ID=736041914"
)

for secret in "${secrets[@]}"; do
  key="${secret%%=*}"
  val="${secret#*=}"
  echo "$val" | gh secret set "$key"
done

# Special handling for JSON files
gh secret set GOOGLE_SA_JSON < data/sa.json