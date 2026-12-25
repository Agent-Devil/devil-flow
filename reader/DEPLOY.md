# Deploy the Reader on Render and test it live

About 10 minutes. You need a Render account (free). The Reader lives in the `reader/` folder of the
`P6-Puneeth/devil-flow` repo.

## 1. Create the service
1. Go to https://dashboard.render.com and sign up with GitHub. Give Render access to the `devil-flow` repo.
2. Pick one way:
   - **Reader only (simplest):** **New +** > **Web Service** > pick `devil-flow` > set **Root Directory** to `reader`,
     **Language/Runtime** to Docker, **Instance type** Free, **Health check path** `/health`.
     Under **Environment** add `READER_TOKEN` (any long random text), `READER_SLOTS` = `1`, and optionally `ANTHROPIC_API_KEY`.
   - **Everything at once:** **New +** > **Blueprint** > pick `devil-flow`. The repo's root `render.yaml` proposes three things:
     the `devil-flow` engine, its Postgres database, and `devil-reader` (built from `reader/`). All free plans,
     but note free Postgres on Render is deleted after 30 days.
3. If asked for `ANTHROPIC_API_KEY`: Paste your Claude API key from https://console.anthropic.com
   (leave it empty if you only want the free OCR engine for now; you can add it later under **Environment**).
4. **Apply**. The first build takes a few minutes (it installs Tesseract OCR inside the container).
5. When it says **Live**, copy the URL, e.g. `https://devil-reader-xxxx.onrender.com`.
6. Open the service > **Environment** and copy the value of `READER_TOKEN` (the Blueprint generates one; with the
   Reader-only route it is the text you entered).

Check: open `https://<your-url>/health` in a browser. You should see `{"ok":true,...}`.
Try one bill by hand: open `https://<your-url>/`, pick a bill from `reader/testset/out/bills/`, paste the token, **Read**.

## 2. Run the live test (from any computer with Python)
```
git clone https://github.com/P6-Puneeth/devil-flow && cd devil-flow/reader
pip install -r requirements-dev.txt
python3 evals/live_test.py https://<your-url> --token <READER_TOKEN> --engine rules --concurrency 2
python3 evals/live_test.py https://<your-url> --token <READER_TOKEN> --engine claude --concurrency 2
```
Each run writes `live-results/<time>-<engine>/report.md`. The Claude run sends the 50 made-up bills to the
Claude API and costs roughly $3 on Opus. To try a cheaper model, set `READER_MODEL` in Render to
`claude-sonnet-5-5` or `claude-haiku-5-5` and run again.

Tip: restart the service (**Manual Deploy > Restart**) before an accuracy run, because the duplicate check
lives in memory and a restart clears it.

## Things to know about this setup
- **Free plan sleeps** after 15 minutes without traffic and takes about a minute to wake
  (Render docs, https://render.com/docs/free). The first request after a pause will be slow.
- **Duplicate memory is lost on every restart or sleep.** Fine for a test; a real client needs it in a
  database or checked against Tally.
- **Nothing is stored.** Uploaded bills are deleted right after reading.
- **Protect the token.** Anyone with the URL and the token can spend your Claude credit.
