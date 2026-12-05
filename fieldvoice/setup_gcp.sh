#!/usr/bin/env bash
# One-time Google Cloud setup for FieldVoice. Run in Cloud Shell (or anywhere gcloud is signed in):
#   ./setup_gcp.sh YOUR_PROJECT_ID
set -euo pipefail
PROJECT="${1:?Usage: ./setup_gcp.sh YOUR_PROJECT_ID}"
gcloud config set project "$PROJECT"

echo "1/3 Turning on the services (1-2 min)..."
gcloud services enable aiplatform.googleapis.com discoveryengine.googleapis.com storage.googleapis.com \
  run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com

echo "2/3 Service account for Cloud Run..."
SA="fieldvoice-run@${PROJECT}.iam.gserviceaccount.com"
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 || \
  gcloud iam service-accounts create fieldvoice-run --display-name "FieldVoice on Cloud Run"
for ROLE in roles/aiplatform.user roles/discoveryengine.viewer; do
  gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:${SA}" --role "$ROLE" \
    --condition=None --quiet >/dev/null
done

echo "3/3 Writing .env..."
[ -f .env ] || cp .env.example .env
sed -i "s|^GOOGLE_CLOUD_PROJECT=.*|GOOGLE_CLOUD_PROJECT=${PROJECT}|" .env

echo "Done. Next: ./deploy.sh"
