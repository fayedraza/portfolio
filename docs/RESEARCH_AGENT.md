# Research Paper Ingest Agent Setup

The **Research paper ingest** workflow (`.github/workflows/research-ingest.yml`) checks a Google Drive folder for new Google Docs containing research paper links and your review notes, formats each into `content/research/<key>.md` using Google Gemini, validates the repo, opens one combined PR, and notifies you by email through GitHub's native PR review/mention notifications.

- **Weekly schedule:** Saturdays at 14:17 UTC (9:17–10:17 AM US Eastern, offset from `:00` to avoid top-of-the-hour GitHub Actions cron drops).
- **Ad-hoc anytime:** **Actions → Research paper ingest → Run workflow** (with optional `doc_id` or `dry_run`).
- **No new docs:** exits cleanly without opening a PR or sending an email.

---

## ☐ 1. Create a Google Cloud Service Account (read-only Drive access)

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create (or select) a project.
2. Go to **APIs & Services → Library**, search for **Google Drive API**, and click **Enable**.
3. Go to **IAM & Admin → Service Accounts → Create Service Account** (e.g. `portfolio-research-reader`). No project-wide IAM roles are needed.
4. Open the created service account → **Keys → Add Key → Create new key → JSON**. Download the JSON file.
5. Copy the service account's email address (looks like `portfolio-research-reader@<project>.iam.gserviceaccount.com`).
6. In **Google Drive**, open the folder where you place your research review Google Docs:
   - Click **Share**, paste the service account email, and give it **Viewer** access.
   - Copy the folder ID from the URL (`https://drive.google.com/drive/folders/<FOLDER_ID>`).

## ☐ 2. Create a Gemini API key

1. Open [Google AI Studio](https://aistudio.google.com/apikey) and create an API key.
2. Keep the key for step 3 (do not commit it).

## ☐ 3. Add GitHub secrets and variables

In this repository's **Settings → Secrets and variables → Actions**:

| Kind | Name | Value |
|---|---|---|
| Secret | `GOOGLE_SERVICE_ACCOUNT_JSON` | Full contents of the downloaded service account JSON file |
| Secret | `GEMINI_API_KEY` | Your Gemini API key |
| Variable | `GOOGLE_DRIVE_FOLDER_ID` | The Google Drive folder ID from step 1 |
| Variable *(optional)* | `GEMINI_MODEL` | Defaults to `gemini-3.5-flash-lite` (auto-falls back to `gemini-3.5-flash` and `gemini-3.6-flash` on 503/429 spikes) |
| Variable *(optional)* | `RESEARCH_REVIEWER` | GitHub username to assign & request review from (defaults to repo owner) |

## ☐ 4. Allow GitHub Actions to open PRs and check email notifications

1. Go to **Settings → Actions → General → Workflow permissions** and tick **Allow GitHub Actions to create and approve pull requests**.
2. In your GitHub account **Settings → Notifications**, verify **Email** is enabled under **Participating, @mentions and custom** (on by default). Because the workflow opens the PR as `github-actions[bot]`, requests you as a reviewer, and `@mentions` you in the body, GitHub emails you automatically with the PR link — no extra email service or SMTP password is needed.

## ☐ 5. Test with a dry run

1. Drop a Google Doc into your Drive folder with a link to a paper (e.g. an arXiv link) and your main takeaways.
2. Go to **Actions → Research paper ingest → Run workflow**, tick **dry_run**, and run it.
3. Check the workflow summary to see the detected paper and generated path.
4. Run it again with **dry_run** unticked — it will open a PR, mark **Validate content** green, and email you via GitHub!

---

## How duplicates are prevented

- Every ingested Google Doc ID is recorded in `content/research/.ingested.json` inside the PR.
- On weekly runs, the workflow skips any doc ID already in `content/research/.ingested.json` on `main` **and** any doc ID already waiting in an open `research-review` PR.
- If you want to re-run a specific doc manually, pass its Drive ID in the **doc_id** input of **Run workflow** (or locally with `portfolio-sync ingest-research --doc-id <ID>`).
