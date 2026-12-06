# Google Cloud setup for FieldVoice (step by step)

This puts FieldVoice fully on Google Cloud, billed to the **BuildWGoogleGemini** billing account and its credits:

| Piece | Google Cloud service |
|---|---|
| Real-time Telugu voice agent | Gemini Live on **Gemini Enterprise Agent Platform** (the new name for Vertex AI) |
| Fault-code answers cited from real manuals | **Vertex AI Search** data store over your manual PDFs, used as grounding |
| Manual PDFs | Cloud Storage bucket |
| Hosting (https link for the phone) | **Cloud Run**, Mumbai region (`asia-south1`) |
| Sign-in | Your Google account locally, a service account on Cloud Run. No API key anywhere. |

Total time: about 45 minutes the first time. Copy each command exactly. Lines starting with `#` are notes.

---

## 1. Create the project and link the credits (5 min, in the browser)

1. Open <https://console.cloud.google.com/projectcreate>.
2. Project name: `fieldvoice-phoenix`. Note the **Project ID** shown under the name (it may have numbers added).
3. Open <https://console.cloud.google.com/billing/linkedaccount>, pick the new project, and link billing account **BuildWGoogleGemini**.
4. Protect the credits: open <https://console.cloud.google.com/billing/budgets>, create a budget of ₹3,000 on this project with alerts at 50%, 90% and 100%.

## 2. Install the gcloud tool and sign in (10 min)

Install from <https://cloud.google.com/sdk/docs/install> (Windows: run the installer, then open "Google Cloud SDK Shell").

```bash
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
# lets your Python code on this laptop use your Google sign-in:
gcloud auth application-default login
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
```

## 3. Turn on the services (2 min)

```bash
gcloud services enable aiplatform.googleapis.com discoveryengine.googleapis.com \
  storage.googleapis.com run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
```

## 4. Point FieldVoice at your project and run it on your laptop (5 min)

In the `fieldvoice/` folder:

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # Windows: copy .env.example .env
```

Open `.env` and set `GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID`. Leave `GOOGLE_GENAI_USE_ENTERPRISE=true` and `GOOGLE_CLOUD_LOCATION=asia-south1` (Mumbai; Gemini 3.8 Live is available there).

```bash
uvicorn app.main:app --reload
```

Open <http://localhost:8000> and <http://localhost:8000/supervisor>. The supervisor header should say
**Gemini Enterprise Agent Platform · project YOUR_PROJECT_ID**. Tap the mic and talk.

If the phone shows an error:
- `model not found` / `404`: set `GEMINI_MODEL=gemini-live-2.5-flash-native-audio` in `.env` and restart. Tell me which one worked.
- `permission denied` / `403`: repeat the two `application-default` commands in step 2.
- `API not enabled`: repeat step 3 and wait two minutes.

## 5. Service account for Cloud Run (3 min)

Cloud Run signs in to Gemini as this account, so no key is stored anywhere.

```bash
PROJECT=$(gcloud config get-value project)
gcloud iam service-accounts create fieldvoice-run --display-name "FieldVoice on Cloud Run"
for ROLE in roles/aiplatform.user roles/discoveryengine.viewer; do
  gcloud projects add-iam-policy-binding $PROJECT \
    --member "serviceAccount:fieldvoice-run@$PROJECT.iam.gserviceaccount.com" --role $ROLE
done
```

## 6. Ground fault codes in your real manuals with Vertex AI Search (15 min)

1. Collect 3 to 5 service manual PDFs for the brands in the demo (LG, Voltas, Samsung). Manufacturer service manuals
   or ones your technician contacts use.
2. Upload them:
   ```bash
   gcloud storage buckets create gs://$PROJECT-manuals --location asia-south1
   gcloud storage cp *.pdf gs://$PROJECT-manuals/
   ```
3. In the console search bar type **AI Applications** (this is where Vertex AI Search lives) and open it.
   Go to **Data stores → Create data store → Cloud Storage**, pick the folder `gs://YOUR_PROJECT_ID-manuals`,
   choose **Unstructured documents**, location **global**, and in parsing pick **Layout parser** (keeps page numbers).
   Name it `appliance-manuals`. Importing takes 5 to 15 minutes.
4. Copy the data store ID from the list, then put this in `.env` (one line):
   ```
   FAULT_CODE_DATASTORE=projects/YOUR_PROJECT_ID/locations/global/collections/default_collection/dataStores/YOUR_DATA_STORE_ID
   ```
5. Restart the server and ask: "LG AC lo CH38 error vasthundi, em cheyyali?" The answer card should say
   **From the manuals (Vertex AI Search)** with the manual name and page. The supervisor header says `manuals: Vertex AI Search`.

If you skip this step, fault codes use the sample notes in `app/data/fault_codes.json`, which is fine for testing but
not for the final video.

## 7. Deploy to Cloud Run (5 min)

```bash
./deploy.sh
```

On Windows, run the `gcloud run deploy` command inside `deploy.sh` by hand.
It prints two links. Open the first on your phone (Chrome), the second on your laptop. That is your demo setup.

`--max-instances 1` is on purpose: the demo keeps jobs and approvals in one small database inside the container.

## What this costs

Gemini Live audio is billed per minute; a 2-minute closure is a few rupees (the supervisor desk shows the live number).
Vertex AI Search is billed per query; a demo uses a few hundred at most. Cloud Run with one instance that sleeps when
unused stays well inside the credits. Check <https://console.cloud.google.com/billing> once a day this week.
