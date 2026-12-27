# Nevermore for WhatsApp

Connects the Nevermore agent to a personal WhatsApp account, as a linked device (the way WhatsApp Web does), and serves a dashboard to control it.

This uses [neonize](https://github.com/krypton-byte/neonize), an unofficial client. WhatsApp may restrict accounts that use one, so treat this as a proof of concept.

## Run

From the repository root:

```sh
cp .env.example .env
ant auth login   # or set ANTHROPIC_API_KEY in .env, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
uv sync --all-packages
docker compose up -d   # optional: answer cache, see below
(cd frontend && npm install && npm run build)
uv run --package bachataa-whatsapp bachataa-whatsapp set-password NAME   # creates a dashboard user
uv run --package bachataa-whatsapp bachataa-whatsapp
```

Open <http://localhost:8000>, sign in and press Start. The first time, scan the QR code from your phone: WhatsApp > Linked devices > Link a device. Then write to yourself in the "Message yourself" chat.

After that, the bot reconnects by itself whenever the server starts, unless you pressed Stop or unlinked the device. Messages sent while it was offline are not answered.

The Conversations page shows every chat the bot handles: the contacts on the left and the chosen one on the right, or one after the other on a phone. A conversation is loaded, and recorded in the audit trail, only when you open it. It includes the bot's replies from the version that added the page onwards; earlier replies were not kept there.

The pages are in the menu on the left, which can be reduced to its icons. On phones and small windows, the button at the top left opens it.

The dashboard updates by itself: the server tells it when something changed (server-sent events), and only then does it load data. A hidden browser tab disconnects and catches up when you return to it.

## Keywords

The Keywords page shows a word cloud of up to 60 words from the questions people send, over all chats. The words are counted on this computer. Nothing is sent anywhere for it.

- Every incoming message counts as a question, also without a question mark. The bot's replies never count.
- The English translation is counted, so that languages add up. Messages that could not be translated are left out.
- Of an image only the caption counts, not the text read from it.
- A word counts once per message. Common English words, greetings, numbers, phone numbers, links and e-mail addresses are left out. A plural counts with its singular when both were used.
- Names that people write can appear in the cloud.

## Searches

The Searches page ranks the terms people ask about and shows on a map where the questions come from, over the last 7 or 30 days or all time. Choose a country or a Brazilian state to see only its terms. A message counts as one search when it contains at least one term, so greetings do not count. Words that often stand together, such as "vitamin D", count as one term.

The place comes from the phone number: the country code (DDI), and in Brazil also the area code (DDD). It tells where the number was issued, not where the person is. The page shows counts per place, never numbers, but with few contacts a place can stand for one person. Everything is counted on this computer.

The map is made from [Natural Earth](https://www.naturalearthdata.com/) data, which is in the public domain. `frontend/scripts/make-map.mjs` tells how to make it again.

## Cache and queue

The Cache page counts hits, misses and messages that must not be answered from the cache, per day. Counting began with the version that added the page. `data/stats.sqlite3` holds only the counts, nothing about the questions.

The Queue page shows what is waiting and being answered now, how many messages were finished in the last 24 hours, and how long that took on average. In each chat the first message is answered first. Different chats are answered at the same time, up to `QUEUE_CONCURRENCY`.

## Disputes

On the Disputes page you can ask jurors of [Kleros](https://kleros.io) whether the cited sources support a verdict. They judge the check, not medicine. You write the text yourself, because evidence at Kleros is public and permanent; nothing real is taken from a chat. A ruling does not change any answer of the bot.

`KLEROS_MOCK=true` simulates the [Kleros Dispute Service](https://docs.kleros.io/ai-tools/dispute-service/overview.md) on this computer. It follows the documented protocol, but nothing is sent, no juror decides, and the ruling comes from `KLEROS_MOCK_RULING`. A dispute takes 75 seconds. The page marks all of this as simulated.

Before a dispute is stored or sent, `redaction.py` replaces personal data in its text with a note such as `[social security number removed]`: numbers of documents (SSN, CPF and others), cards and phones, email and street addresses, dates, and names introduced as such ("my name is ..."). A link that holds such data is refused. It works with patterns on this computer, so it cannot recognize a bare name: read the text before filing with the real service. It covers disputes only. Messages are still stored here and answered by Claude as they were sent.

The wording is checked too, by Claude (`toxicity.py`). A text with swear words, insults, hate or threats is not filed, and the page says why. If the check fails, nothing is filed. On WhatsApp, a rude message still gets its answer, with a note that asks to reword it, but no dispute.

With the simulation on, claims that people send on WhatsApp are reviewed too:

1. The person gets the answer at once, marked as provisional, with its sources.
2. The answer goes into the answer cache, so this needs `REDIS_URL`.
3. The first time a question is asked, a simulated dispute opens. Later ones join it.
4. Everybody who asked gets the ruling as a new message. Whoever asks after that gets it with the answer.

This covers general claims that get a verdict and a source, not personal messages or images. The messages say that the jurors are simulated, in Portuguese or else in English. With a real key none of this happens, because it would publish people's questions for good and cost money.

The real service needs `KLEROS_API_KEY` and has not been tried yet. Its key fixes the court, the question and the answers, which must match `QUESTION` and `RULINGS` in `disputes.py`. `data/disputes.sqlite3` holds the disputes.

## What the page remembers

The dashboard keeps its state as JSON in the browser's `localStorage`, per user and without an end date: the open page and conversation, whether the menu is reduced to icons, scroll positions, settings that were typed but not saved, and the columns and sorting of tables. It holds phone numbers of contacts and unsaved instructions, but no messages, passwords or codes. Signing out does not delete it, so on a shared computer clear the site data in the browser.

## Who gets an answer

Only your "Message yourself" chat, unless you allow more numbers in the dashboard. Groups are always ignored.

Messages from those chats are also translated to English and shown on the dashboard, even when replies are off.

Text of those chats is sent to Anthropic and stored in the local database.

For health questions the agent looks things up in US government services: [PubMed](https://pubmed.ncbi.nlm.nih.gov/) (articles), [NCCIH](https://www.nccih.nih.gov/) (supplement and herb fact sheets) and [openFDA](https://open.fda.gov) (medicine labels and recalls). They receive the search words it writes. It is told to send only the topic, never names or numbers, but nothing enforces that fully. For most vitamins and minerals it has only the link to the NIH sheet, because the ODS site blocks automated access. Answers are information, not a diagnosis.

The categories for assessing health claims come from [health-misinfo-detection](https://github.com/sarabehnamian/health-misinfo-detection) (MIT License). Verdicts are written by an AI model and can be wrong.

Data provided by the U.S. Food and Drug Administration (https://open.fda.gov).

## Voice messages

Voice messages of up to 5 minutes are turned into text on this computer with Whisper, because Claude does not accept audio. The recording is not sent anywhere, but it is stored on this computer so that the dashboard can play it. Its text is handled like a typed message.

## Answer cache

A general question that was already asked, in any chat, gets the stored answer in about 1 second. This needs Redis, which `docker compose up -d` starts on port 6380 of this computer, and `REDIS_URL` in `.env`. `docker compose stop` stops it. If Redis is not running, the bot looks everything up as usual.

- Claude (`TRANSLATE_MODEL`) works out what is asked. Another dose, product, negation, claim or reply language is another question, and so are changed instructions or another `BRAIN_MODEL`.
- Follow-ups, images and messages with personal details are never answered from the cache or stored in it. Once somebody says something personal, such as their age or a medicine they take, that chat no longer uses the cache.
- Only complete answers based on sources that could be reached are stored. Answers that looked up recalls are not.
- Redis holds a hash of the question and the answer, not the question or the number. To delete all answers: `docker exec bachataa-redis redis-cli FLUSHDB`.

## Message queue

With RabbitMQ, a message waits in a queue until it is answered. If the bot crashes or is stopped meanwhile, it answers after the next start, unless the message has then waited for more than 10 minutes. Without RabbitMQ, messages are answered as they come, and those in progress during a crash are lost.

Set `RABBITMQ_PASSWORD` and `RABBITMQ_URL` in `.env` as in `.env.example`, run `docker compose up -d rabbitmq`, then restart the bot. `docker compose stop rabbitmq` stops it. The management page is <http://localhost:15672>, user `bachataa`.

- Only messages from chats that get an answer are queued, never the files of images and recordings. Until answered or expired, their text is stored in the Docker volume.
- `data/queue.sqlite3` notes which messages were handled, without their text.
- A message that fails 3 times is dropped.
- After a crash while a reply is being sent, that reply can be missing. The bot does not send it a second time.
- To change the password later: `docker exec bachataa-rabbitmq rabbitmqctl change_password bachataa NEW_PASSWORD`, then edit `.env`.

## Typing signal

While the bot works on a reply to someone else, they see "typing..." and the account shows as online. Your "Message yourself" chat shows no signal.

## Images

Screenshots and photos are sent to Anthropic, where Claude turns them into text. That text, with the caption, is then handled like a typed message, so it is also stored and shown on the dashboard. The image itself is not stored. JPEG, PNG, WebP and GIF images of up to 3.75 MB work; images sent as documents are ignored.

Claude can misread a value, so the bot is told to repeat the numbers it relies on. Check them against the image.

## Environment variables

Read from the environment or from `.env` in the repository root.

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRANSLATE_MODEL` | `claude-haiku-5-5` | Claude model that translates incoming messages to English |
| `IMAGE_MODEL` | `claude-haiku-5-5` | Claude model that turns images into text |
| `TRANSCRIBE_MODEL` | `large-v3-turbo` | Whisper model for voice messages, downloaded from Hugging Face on first use (about 1.6 GB) |
| `TRANSCRIBE_DEVICE` | `auto` | `auto`, `cpu` or `mps`. `auto` uses the graphics chip on Apple Silicon |
| `LOG_LEVEL` | `INFO` | `TRACE`, `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | empty | OpenTelemetry collector (OTLP over HTTP) that receives the logs, such as `http://localhost:4318` |
| `OTEL_EXPORTER_OTLP_HEADERS` | empty | JSON object with headers for the collector |
| `OTEL_SERVICE_NAME` | `bachataa` | `service.name` of the logs |
| `OPENFDA_API_KEY` | empty | Optional openFDA key, which raises the limit from 1,000 to 120,000 requests per day |
| `REDIS_URL` | empty | Redis for the answer cache, such as `redis://127.0.0.1:6380/0`. Empty turns the cache off |
| `CACHE_TTL` | `86400` | How long an answer is kept, in seconds. The default is 24 hours |
| `CLAIM_FIELDS`, `VERDICTS`, `RISK_TIERS` | empty | JSON lists for assessing health claims. Set all three, or none to turn assessments off |
| `SUPPLEMENTS` | all | JSON list of the supplements it may look up in NIH fact sheets |
| `BACHATAA_PORT` | `8000` | Dashboard port |
| `BACHATAA_TLS_CERT`, `BACHATAA_TLS_KEY` | empty | Certificate and private key files (PEM) for HTTPS. Set both, or neither for plain HTTP |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | empty | OAuth client for signing in with Google |
| `ADMIN_EMAILS` | empty | JSON list of the Google accounts that may sign in. Set all three, or none |
| `SERVER_WHATSAPP` | empty | Number of the account you link. The dashboard warns if another one is linked |
| `USER_WHATSAPP` | empty | JSON list of numbers it may answer, added to the dashboard list at every start |
| `BRAIN_MODEL` | `claude-opus-5-6` | Claude model that writes the replies |
| `BRAIN_EFFORT` | `medium` | How hard it thinks: `low`, `medium`, `high`, `xhigh` or `max` |
| `NCBI_API_KEY` | empty | Optional NCBI key, which raises the PubMed limit from 3 to 10 requests per second |
| `RABBITMQ_URL` | empty | RabbitMQ for the message queue. Empty turns the queue off |
| `RABBITMQ_PASSWORD` | empty | Password that Docker gives to RabbitMQ on its first start |
| `QUEUE_TTL` | `600` | Seconds a message may wait in the queue. Older ones are not answered |
| `QUEUE_CONCURRENCY` | `4` | How many chats the queue handles at the same time |
| `KLEROS_MOCK` | `false` | Simulates Kleros on this computer. Wins over the key |
| `KLEROS_MOCK_RULING` | `1` | Simulated ruling: `1` the verdict stands, `2` it should change, `0` refused |
| `KLEROS_API_KEY` | empty | Key for the real Dispute Service, issued by Kleros |
| `KLEROS_URL` | the service's address | Address of the Dispute Service |
| `KLEROS_CHAIN` | `arbitrum-sepolia-testnet` | Where disputes are read. `arbitrum-one` is the real network, with real costs |
| `SHOW_SEARCHES` | `true` | `false` hides the Searches page and turns off its API. Nothing is deleted |
| `SHOW_KEYWORDS` | `true` | The same for the Keywords page |
| `BACHATAA_DATA_DIR` | `data` | Folder for the SQLite files and the log |

`data/whatsapp.sqlite3` holds the WhatsApp session: anyone with it can use the account. `data/agent.sqlite3` holds conversation memory. `data/settings.sqlite3` holds the dashboard settings, and `data/messages.sqlite3` incoming messages with their translations and recordings, and the bot's replies. Nothing is deleted from it automatically.

Logs go to the terminal and to `data/bachataa.log`. At 10 MB a new file is started, and the last 5 old ones are kept.

The server only listens on this computer. It controls one WhatsApp account.

## HTTPS

Optional. [mkcert](https://github.com/FiloSottile/mkcert) creates a certificate that the browsers on this computer trust. From the repository root:

```sh
brew install mkcert
mkcert -install   # trusts mkcert's certificate authority on this computer; asks for your password
mkdir -p -m 700 data/tls
mkcert -cert-file data/tls/localhost.pem -key-file data/tls/localhost-key.pem localhost 127.0.0.1
```

Set `BACHATAA_TLS_CERT=data/tls/localhost.pem` and `BACHATAA_TLS_KEY=data/tls/localhost-key.pem` in `.env`, restart the server and open <https://localhost:8000>. The `http://` address then no longer works. With Google login, change the redirect URI too, see below. The certificate lasts a little over two years; run the last command again to renew it.

Never share `rootCA-key.pem` in the folder that `mkcert -CAROOT` prints: with it, anyone can fake websites to this computer.

## Login

Sign in with your user name, or the e-mail address in your profile, and your password. `set-password NAME` creates a user, or changes a password and ends that user's sessions. Passwords need at least 12 characters. A session lasts 12 hours. After 5 wrong passwords in a row, nobody can sign in for a minute. `data/accounts.sqlite3` holds the users, with hashed passwords. Every user can do everything.

Your name in the menu opens your profile, where you can enter your name, e-mail address, phone and a photo, and change your password. The bot does not see any of it. The page cuts photos to 512 pixels before sending them, which also removes the place where they were taken.

### Code by WhatsApp

In your profile you can turn on a second step: after the password or Google, you also enter a 6-digit code that the linked account sends to your WhatsApp. It is off until you confirm a number, and each user turns it on for themselves. A Google account and a user with a password are two users, even with the same address.

- A code works for 10 minutes and 5 attempts. At most 5 codes are sent per user and hour.
- If your number is the linked account itself, the code arrives in the "Message yourself" chat, where the phone may not notify you.
- If WhatsApp is not connected, no code can be sent. Sign in until the page asks for the code, then get one in the terminal: `uv run --package bachataa-whatsapp bachataa-whatsapp login-code NAME`

### With Google

1. In the [Google Cloud console](https://console.cloud.google.com/auth/clients), create an OAuth client of the type "Web application". If it asks for an app first, choose "External" and add the admins as test users.
2. As authorized redirect URI, enter `http://localhost:8000/auth/google/callback`, with `https://` if you turned on HTTPS, and your own `BACHATAA_PORT` if you changed it. A client of the type "Desktop app" works too, without this step, but only while the dashboard runs on `localhost`.
3. Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `ADMIN_EMAILS` in `.env`, and restart the server.

Only the accounts in `ADMIN_EMAILS` get in. After removing one, restart the server, which also ends its sessions. If that person also has a password, it keeps working. Open the dashboard as `localhost`, not `127.0.0.1`, or Google cannot send you back.

Google learns that you sign in, and nothing about the chats. The server asks only for the address and does not keep Google's tokens.

## Audit trail

`data/audit.sqlite3` records logins, login codes (not the code itself), password and profile changes, views of messages, conversations, keywords, searches, recordings and settings, changed settings, starting and stopping the bot, and every request to Claude, PubMed, NCCIH and openFDA. An entry holds the time, user, action and outcome, never message text or instructions. Phone numbers appear as codes that only `data/audit.key` can link to a number, so keep that file.

- Repeated views of the same thing in one session are recorded once in 15 minutes, because the page refreshes by itself. A recording counts as viewed when the page loads it, even if nobody presses play.
- Requests (`data.send`) are recorded with the receiver, purpose and contact, and for Claude also the model and how many messages of the chat went along. The text and search words are not recorded. The outcome is `attempt`, because the entry is written before sending: what cannot be recorded is not sent.
- Not recorded: replies sent through WhatsApp, which are in `data/messages.sqlite3`, and anyone opening the files directly.
- Nothing is deleted from it automatically.

Each entry contains the hash of the one before it, like a blockchain. To check that nothing was changed:

```sh
uv run --package bachataa-whatsapp bachataa-whatsapp verify-audit
```

This cannot tell if someone removed the newest entries or rebuilt the whole file. Each hash is therefore also written to the log: compare them with a copy of the log on another computer, such as one exported with `OTEL_EXPORTER_OTLP_ENDPOINT`.
