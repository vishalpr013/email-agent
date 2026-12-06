# LangGraph Meeting Assistant

A local web app that uses Gemini to write professional meeting emails and
draft replies. It uses Gmail to send emails, Google Calendar to create events
and Google Meet links, and local SQLite to remember meetings.

This guide assumes you are starting from scratch on Windows.

## 1. Get the project files

After the project files have been uploaded to GitHub, install
[Git for Windows](https://git-scm.com/download/win), then open PowerShell or
the VS Code terminal and run:

```powershell
git clone https://github.com/vishalpr013/email-agent.git
Set-Location email-agent
```

If GitHub says you do not have permission, ask the repository owner for access.
You can also use the repository's **Code** button and choose **Download ZIP**,
then extract the ZIP and open the extracted `email-agent` folder in VS Code.
Run the remaining commands in that project folder.

## What the app does

1. You enter a meeting title, optional agenda, attendee email addresses, and
   the meeting's start and end times in the web form.
2. Gemini drafts a professional invitation about connecting to discuss the
   topic, each other's expertise, and share knowledge.
3. Google Calendar creates an event and requests a Google Meet link. Gmail
   sends the invitation email.
4. While the app is running, it checks Gmail every two minutes for replies in
   those invitation threads from the invited attendees.
5. Gemini classifies each reply and drafts a response. The app adds the real
   Meet link only when the reply is classified as a clear acceptance. Declines
   and unclear replies get an automatic response without the link.
6. The app sends all attendees a reminder 10 minutes before the meeting.

The app does **not** check whether a person actually joined the Meet call.
The reminder is scheduled based on the meeting time, not live attendance. The
Calendar event includes the attendee addresses, but this version sends a
custom Gmail email rather than a Google Calendar invitation notification.

## Before you start

You will need:

- A Windows computer with an internet connection.
- Python 3.11 or newer. Install it from
  [python.org](https://www.python.org/downloads/windows/). If the installer
  offers the option, enable **Add Python to PATH**.
- A Google account for the person organizing meetings. This is the account
  whose Gmail and Calendar the app will use. If you do not have one, create
  one at [accounts.google.com/signup](https://accounts.google.com/signup).
- A Gemini API key from Google AI Studio.
- A Google Cloud project with Gmail API and Google Calendar API enabled.

The invited attendees do not need to create API keys or authorize this app.
They receive email from the organizer's account.

### Cost and privacy, before creating keys

The app does not intentionally set up paid hosting or a paid AI service.
Gemini API free quotas, supported models, and account eligibility can change;
check the current [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing)
before using it. If you want to avoid paid usage, do not enable billing or
select a paid usage tier unless you understand the charges. If a Google page
asks you to add billing information and you are unsure, stop and check the
current pricing and account requirements first.

This app sends the meeting details and the attendee's reply text to Gemini so
it can draft emails. Google's [Gemini API terms](https://aistudio.google.com/docs/terms)
explain how content submitted through unpaid services may be used. Do not use
this setup with confidential or sensitive emails unless you have checked the
terms and are comfortable with that data use.

## Part 1: Get a Gemini API key

Gemini writes the invitation and replies. The Gemini key is separate from the
Google OAuth file used for Gmail and Calendar.

1. Sign in to [Google AI Studio](https://aistudio.google.com/) with your Google
   account.
2. Open the [API keys page](https://aistudio.google.com/apikey).
3. Create an API key. If asked to choose a project, select one or let AI Studio
   create one.
4. Copy the key. Treat it like a password: do not send it to anyone, paste it
   into chat, or commit it to source control.
5. Check that the selected model has quota available for your account. The
   app's default model is `gemini-3.8-flash`; you can change it later in `.env`
   if that model is unavailable to your account.

You do not need to enable Gmail or Calendar inside AI Studio. Those APIs are
configured separately in Google Cloud Console.

## Part 2: Configure Gmail and Calendar access

The app uses OAuth because it sends and reads email and creates calendar
events as your Google account. It does not use a Gmail password or a Gmail API
key.

### 2.1 Create a Google Cloud project

1. Open the [Google Cloud Console](https://console.cloud.google.com/) and sign
   in with the account that will organize meetings.
2. Create a new project. Give it a name such as `Meeting Assistant`.
3. Select that project in the project selector at the top of the page.

The AI Studio project and this Cloud project do not have to be the same.
Keeping track of which project owns which key can help if you use separate
projects.

### 2.2 Enable the required APIs

In the selected Cloud project:

1. Open **APIs & Services** → **Library**.
2. Search for **Gmail API**, open it, and select **Enable**.
3. Return to the Library, search for **Google Calendar API**, open it, and
   select **Enable**.

If you see a message that the API is disabled, make sure you selected the
correct project and enabled that API in it.

### 2.3 Configure the OAuth consent screen

Google may label this area **Google Auth Platform**. Menu names can change;
Google's [OAuth consent setup guide](https://developers.google.com/workspace/guides/configure-oauth-consent)
has the current instructions.

1. In Google Cloud Console, open **Google Auth Platform**.
2. Under **Branding**, enter an app name such as `Meeting Assistant` and
   provide the requested support and contact email addresses. Save.
3. Under **Audience**, choose **External** for a personal Gmail account.
   (A Google Workspace organization may have an **Internal** option for
   accounts in that organization.)
4. Keep the app in **Testing** for personal development.
5. Under **Test users**, add the organizer's Google email address—the same
   account whose Gmail and Calendar the app will access. Save.
6. Under **Data Access**, add the following OAuth scopes if the console asks
   you to specify them:

   ```text
   https://www.googleapis.com/auth/calendar.events
   https://www.googleapis.com/auth/gmail.readonly
   https://www.googleapis.com/auth/gmail.send
   ```

   These are the scopes requested by this app: create Calendar events, read
   Gmail messages, and send Gmail messages. `gmail.readonly` gives the OAuth
   token read access to Gmail messages; the app's code only processes replies
   matching its saved meeting threads and invited attendees.

In **Testing** mode, Google may show an unverified-app warning during consent.
Only continue if you recognize the app and the requested scopes. This guide is
for your own local use, not publishing the app to other people. Apps released
to other users may need additional Google verification, especially when
requesting Gmail scopes.

### 2.4 Create a Desktop OAuth client

1. In **Google Auth Platform**, open **Clients** → **Create Client**.
2. For application type, choose **Desktop app**.
3. Name it, for example `Meeting Assistant local`.
4. Create the client and download its JSON file.
5. Rename the downloaded file to exactly `credentials.json` and place it in
   the project root (the same folder as `requirements.txt`).

Do not create a Web application client for this local setup. The app opens a
browser and receives the OAuth response on your computer.

Google's [Gmail Python quickstart](https://developers.google.com/workspace/gmail/api/quickstart/python)
also shows the current Desktop OAuth client flow.

## Part 3: Install the project

Open the project folder in VS Code, then open **Terminal** → **New Terminal**.
The terminal should be at the project root—the folder containing
`requirements.txt`.

Check that Python is installed:

```powershell
py --version
```

Create a separate Python environment for this project and install its
dependencies:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If `py` is not recognized, try `python` instead:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

You do not need to activate the virtual environment when using the
`.venv\Scripts\python.exe` commands shown in this guide.

## Part 4: Add your local settings

Create `.env` from the example if it does not already exist:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

In Notepad, set `GEMINI_API_KEY` to the key you created in AI Studio. For
example:

```text
GEMINI_API_KEY=paste_your_own_key_here
```

Replace the example text with your real key. Do not include quotes or spaces
around the `=`. Leave the other defaults alone unless you want to change them:

| Setting | Default | What it controls |
| --- | --- | --- |
| `GOOGLE_CREDENTIALS_FILE` | `credentials.json` | Desktop OAuth client file downloaded from Google Cloud Console |
| `GOOGLE_TOKEN_FILE` | `token.json` | Local OAuth token created after Google sign-in |
| `GEMINI_API_KEY` | empty | Your private Gemini API key; required for AI-generated messages |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Gemini model used to draft and classify emails |
| `DATABASE_FILE` | `meeting_assistant.sqlite3` | Local SQLite file containing meeting and reply-processing state |
| `REMINDER_MINUTES_BEFORE` | `10` | How many minutes before the meeting to send a reminder |
| `POLL_INTERVAL_MINUTES` | `2` | How often the app checks Gmail for replies |

Save and close Notepad. `.env`, `credentials.json`, `token.json`, and the local
database are excluded from Git by `.gitignore`; keep them private anyway.

## Part 5: Sign in to Google from the app

Run the OAuth setup command from the project root:

```powershell
.\.venv\Scripts\python.exe -m app.auth
```

Your browser should open. Sign in as the organizer account you added as a
Google OAuth test user, review the permissions, and approve them. When setup
finishes, the app saves `token.json` in the project folder.

If the browser does not open, copy the URL printed in the terminal into your
browser. If Google reports `access_denied`, check that you signed in with the
test-user account and that the consent screen is configured.

**Testing-mode token expiry:** Because this app requests Gmail and Calendar
scopes, refresh tokens for an External app left in Testing expire after seven
days. If Google sign-in stops working after a week, run the command above
again and authorize the account again. See
[Google's OAuth documentation](https://developers.google.com/identity/protocols/oauth2)
for details.

## Part 6: Start the app

Start the local web app:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Keep this terminal open. Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in
your browser. The app runs on your computer and is bound to the local machine;
do not expose it to the public internet.

To stop it, focus the terminal and press **Ctrl+C**. The Gmail reply checker
and reminder scheduler stop when the app stops. Start the app again whenever
you want those background jobs to resume.

## Part 7: Create a meeting

In the web page:

1. Enter a meeting title.
2. Enter one or more attendee email addresses, separated by commas.
3. Optionally add an agenda. Gemini uses the title and agenda as context for
   the invitation.
4. Choose a future start and end time. The end must be after the start. The
   browser sends the time with its timezone.
5. Select **Create and email invite**.

The app drafts the email with Gemini, creates the Calendar event, and sends
the email through Gmail. For your first use, send to an address you control
before sending messages to other people.

An attendee's reply must come from an address on the meeting and be in the
original Gmail invitation thread. The app does not use Gemini to respond to
unrelated mailbox messages. Automated vacation replies are ignored.

## Troubleshooting

### `GEMINI_API_KEY is missing`

Open `.env`, add the key after `GEMINI_API_KEY=`, save, and restart the app.
Make sure `.env` is in the project root, not inside `app`.

### Gemini says the model is unavailable or quota is exhausted

Check the spelling of `GEMINI_MODEL` and the model's availability and quota on
the [AI Studio API keys page](https://aistudio.google.com/apikey) and the
[pricing page](https://ai.google.dev/gemini-api/docs/pricing). If needed, set
`GEMINI_MODEL` in `.env` to a model available to your account, then restart.

### Google says an API is disabled

In Google Cloud Console, select the project that owns `credentials.json` and
make sure both Gmail API and Google Calendar API are enabled.

### Google sign-in is blocked or says `access_denied`

Make sure the account you selected in the browser is listed under **Test
users** in the same Cloud project as the OAuth client. Confirm that the OAuth
app's audience and requested scopes are configured.

### No Meet link was created

Check that Google Meet is available for the organizer's Google account and
that Calendar API is enabled. Some accounts or organization policies may not
allow Meet conference creation.

### Replies or reminders are not being sent

Make sure the app's server is still running in its terminal. Reply checks run
every two minutes by default, and reminders run every minute while the app is
running. The reminder is sent to all meeting attendees, even if an attendee
has not replied.

## What this local version does not do

- It does not run when your computer is shut down or the app is stopped.
- It does not detect whether attendees joined or missed a Meet call.
- It does not send an official Calendar invitation notification; it sends a
  custom Gmail message.
- It is for local personal use and has no login screen for multiple users.
- It does not guarantee Gemini API usage will remain free.

## API endpoints

The web page is the easiest way to use the app. These local endpoints are also
available:

- `GET /health` — local health check.
- `GET /meetings` — list meetings saved in SQLite.
- `POST /meetings` — create a meeting.

Example `POST /meetings` JSON body:

```json
{
  "title": "Project sync",
  "description": "Review the launch plan",
  "attendees": ["person@example.com"],
  "start_at": "2027-01-15T10:00:00+05:30",
  "end_at": "2027-01-15T10:30:00+05:30"
}
```

Both timestamps must include a timezone and be in the future.
