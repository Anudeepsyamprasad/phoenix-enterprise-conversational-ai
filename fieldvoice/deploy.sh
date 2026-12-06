#!/usr/bin/env bash
# Deploy FieldVoice to Cloud Run in Mumbai. Run from the fieldvoice/ folder after GCP_SETUP.md steps 1-5.
set -euo pipefail
PROJECT=$(gcloud config get-value project)
SA="fieldvoice-run@${PROJECT}.iam.gserviceaccount.com"
BSA="fieldvoice-build@${PROJECT}.iam.gserviceaccount.com"
DATASTORE=$(grep -E '^FAULT_CODE_DATASTORE=' .env 2>/dev/null | cut -d= -f2- || true)
MODEL=$(grep -E '^GEMINI_MODEL=' .env 2>/dev/null | cut -d= -f2- || true)
MODEL=${MODEL:-gemini-3.8-live,gemini-live-2.5-flash-native-audio}
LOCATION=$(grep -E '^GOOGLE_CLOUD_LOCATION=' .env 2>/dev/null | cut -d= -f2- || true)
LOCATION=${LOCATION:-asia-south1}

gcloud run deploy fieldvoice \
  --source . \
  --region asia-south1 \
  --service-account "$SA" \
  --build-service-account "projects/${PROJECT}/serviceAccounts/${BSA}" \
  --allow-unauthenticated \
  --timeout 3600 \
  --session-affinity \
  --max-instances 1 \
  --set-env-vars "^@^GOOGLE_GENAI_USE_ENTERPRISE=true@GOOGLE_CLOUD_PROJECT=${PROJECT}@GOOGLE_CLOUD_LOCATION=${LOCATION}@GEMINI_MODEL=${MODEL}@FAULT_CODE_DATASTORE=${DATASTORE}"

URL=$(gcloud run services describe fieldvoice --region asia-south1 --format 'value(status.url)')
gcloud run services update fieldvoice --region asia-south1 --update-env-vars "PUBLIC_BASE_URL=${URL}" >/dev/null
echo "Technician phone: ${URL}"
echo "Supervisor desk:  ${URL}/supervisor"
