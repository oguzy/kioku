#!/usr/bin/env bash
# Create (or reuse) a Google Cloud project, enable the Calendar API, and create a
# service account with a JSON key for Kioku. Idempotent: safe to run again.
set -euo pipefail

PROJECT="${1:?usage: setup-google.sh <gcp-project-id> [key-file]}"
KEY_FILE="${2:-service-account.json}"
SA_NAME="kioku-bot"
SA_EMAIL="${SA_NAME}@${PROJECT}.iam.gserviceaccount.com"

command -v gcloud >/dev/null || { echo "✗ gcloud not found: https://cloud.google.com/sdk/docs/install"; exit 1; }

if ! gcloud auth list --filter=status:ACTIVE --format="value(account)" | grep -q .; then
  echo "→ Logging in to Google Cloud"
  gcloud auth login
fi

if gcloud projects describe "$PROJECT" >/dev/null 2>&1; then
  echo "✓ project $PROJECT exists"
else
  echo "→ creating project $PROJECT"
  gcloud projects create "$PROJECT" --name="Kioku"
fi

echo "→ enabling Google Calendar API"
gcloud services enable calendar-json.googleapis.com --project "$PROJECT"

if gcloud iam service-accounts describe "$SA_EMAIL" --project "$PROJECT" >/dev/null 2>&1; then
  echo "✓ service account $SA_EMAIL exists"
else
  echo "→ creating service account $SA_EMAIL"
  gcloud iam service-accounts create "$SA_NAME" --display-name="Kioku bot" --project "$PROJECT"
fi

if [[ -s "$KEY_FILE" ]]; then
  echo "✓ $KEY_FILE already exists, not creating a new key"
else
  echo "→ creating key $KEY_FILE"
  # A new service account takes a few seconds to become visible to the IAM API; retry until it is.
  for attempt in 1 2 3 4 5 6; do
    if gcloud iam service-accounts keys create "$KEY_FILE" --iam-account "$SA_EMAIL" --project "$PROJECT"; then
      break
    fi
    rm -f "$KEY_FILE"   # a failed attempt can leave an empty file behind
    if [[ $attempt -eq 6 ]]; then
      echo "✗ could not create the key. Wait a minute and run this again."
      exit 1
    fi
    echo "  service account not ready yet, retrying in 10s ($attempt/5)"
    sleep 10
  done
  chmod 600 "$KEY_FILE"
fi

echo
echo "Done. Service account: $SA_EMAIL"
echo "Next: make calendar-create   (or share an existing calendar with the address above)"
