# Ship FieldVoice in one evening

Everything runs in **Google Cloud Shell** in your browser: nothing to install on your laptop, already signed in.
Tonight after 10 PM (about 45 to 60 min): get it live and make one call. Tomorrow, 6 Dec (full day): tune, add the
real manuals, rehearse, record, submit by 6 PM IST.

## Tonight, part 1: Google Cloud (15 min)

1. **Create the project.** <https://console.cloud.google.com/projectcreate> → name `fieldvoice-phoenix` → Create.
   Copy the **Project ID** (shown under the name).
2. **Link the credits.** <https://console.cloud.google.com/billing/linkedaccount> → pick the project →
   link billing account **BuildWGoogleGemini**.
3. **Open Cloud Shell.** Click the `>_` icon at the top right of the console. A terminal opens at the bottom.
4. **Paste these lines** (put your Project ID in the last one):
   ```bash
   git clone https://github.com/Anudeepsyamprasad/phoenix-enterprise-conversational-ai.git
   cd phoenix-enterprise-conversational-ai/fieldvoice
   ./setup_gcp.sh YOUR_PROJECT_ID
   ```
   If it asks to authorize Cloud Shell, click **Authorize**.

## Tonight, part 2: deploy and first call (15 to 30 min)

5. ```bash
   ./deploy.sh
   ```
   The first deploy takes about 5 minutes. Answer **Y** if asked to create an Artifact Registry repository.
   It prints two links: the **technician phone** link and the **supervisor desk** link.
6. Open the phone link in **Chrome on your phone**, allow the microphone, tap the mic.
   Open the supervisor link on your laptop.
7. Say: *"Hello, JOB 1042 details cheppu."* You should hear Telugu back and see the job card.
   The phone shows which Live model connected; it tries `gemini-3.8-live` and then
   `gemini-live-2.5-flash-native-audio` automatically.

**If the phone shows an error,** take a screenshot and send it to me in the project chat. Common ones:
- `Permission denied` / `403`: wait 2 minutes (new permissions take a moment) and tap the mic again.
- `None of the Live models ... are available`: send me the screenshot; I'll give you one line to change.
- `API not enabled`: run `./setup_gcp.sh YOUR_PROJECT_ID` again.

Stop here tonight. Send me screenshots of the phone and the supervisor desk after your first call, plus any Telugu
lines it got wrong. I'll have fixes ready in the morning.

## 6 Dec, full day (submit by 6 PM IST)

| Time (IST) | What |
|---|---|
| 9:00 to 11:00 | Pull my overnight fixes (`git pull` then `./deploy.sh` in Cloud Shell). Test 20 Telugu-English lines quiet, then 20 with noise. Send me what fails. |
| 11:00 to 12:30 | Real manuals: GCP_SETUP.md step 6 (upload 3 to 5 PDFs, create the Vertex AI Search data store, paste its id in `.env`, `./deploy.sh`). If it fights you, skip it; the sample notes still work. |
| 12:30 to 13:30 | Lunch, and record 30 s of real compressor noise on your phone. |
| 13:30 to 14:30 | Two full rehearsals of the script below. Press **Reset demo data** before each. |
| 14:30 to 16:00 | Record. Near a running outdoor unit if you can; otherwise use the Noise test panel and say so. Screen-record phone (Android Quick Settings → Screen record) and laptop (Win + Alt + R or OBS), put side by side, keep under 2 min. |
| 16:00 to 17:00 | Upload to YouTube as **Unlisted**. Fill README placeholders (video link, Cloud Run link, p50 latency, % under 1 s, barge-ins); send me the numbers and I'll do the PR. |
| 17:00 to 18:00 | Submit on hack2skill. Post on LinkedIn with #BuildwithGemini, tagging Google Cloud, YourStory and Hack2skill. |
| 18:00 to 23:59 | Buffer. Nothing new after 6 PM. |

---

## Demo video script (about 100 seconds)

| Time | Screen | You say / do |
|---|---|---|
| 0:00–0:10 | Your face or the AC unit | "Hi, I'm Anudeep from team Phoenix. FieldVoice lets AC technicians close jobs by voice, in Telugu, on Gemini Live." |
| 0:10–0:30 | Phone + desk | **Tech:** *"JOB 1042 close cheyyali. Gas 1.5 kg fill chesanu, oka 35 capacitor marchanu, customer UPI lo pay chesaru."* Agent reads it back in Telugu. |
| 0:30–0:40 | Phone | While it is still talking, **interrupt:** *"Kaadu kaadu, discount 300 ivvali, repeat customer."* It stops at once and re-drafts. Point at the barge-in counter. |
| 0:40–0:55 | Desk | Agent: needs supervisor. On the desk, a ₹300 request appears. Click **Approve**. Agent tells the technician immediately. |
| 0:55–1:05 | Phone | **Tech:** *"Avunu, close cheyyi."* Job closed card, receipt link. Desk: stock drops, action log updates. Open the receipt. |
| 1:05–1:15 | Phone | **Tech:** *"Undo cheyyi, wrong job."* Job reopens, stock comes back. (Then close it again off camera.) |
| 1:15–1:30 | Phone, noise on | Turn on the noise or stand by the compressor. **Tech:** *"LG AC lo CH38 error vasthundi, em cheyyali?"* Answer in Telugu, naming the manual and page. |
| 1:30–1:40 | Desk | Point at **p50 latency**, **% under 1 s**, **barge-ins**, **₹ per closure**. "Running on Gemini Enterprise Agent Platform and Cloud Run. Thank you." |

Say the Telugu lines naturally; if the agent misunderstands, just correct it by voice. That is part of the demo.
