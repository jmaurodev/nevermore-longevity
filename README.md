# Nevermore

<img src="frontend/public/mascot.svg" alt="Two ravens looking at the rod of Asclepius, perched on a capsule" width="280">

*Check before you take it.*

Nevermore helps people check health claims and avoid the risks of self-medication, with answers grounded in real medical sources.

Made for the ETHChiangmai & Longevity Hackathon 2026.

## How it works

1. Someone sends a health claim on WhatsApp, such as "Does ivermectin cure COVID?", as text, a voice message or a screenshot.
2. An AI agent looks it up in PubMed, NCCIH fact sheets and openFDA, and answers with a verdict and its sources. The answer is marked as provisional.
3. Jurors review whether the sources support the verdict. This follows the process of [Kleros](https://kleros.io), a decentralized court, but **the jurors are simulated for now**.
4. Everybody who asked gets the result as a new message. Later askers get the stored answer at once.

Only general claims sent as text or voice go to the jurors, never personal messages or images. Personal data is removed from the text before a dispute opens, and rude messages do not open one.

## What is real and what is simulated

| Part | Status |
| --- | --- |
| WhatsApp connection, AI answers and verdicts | Real. It uses an unofficial WhatsApp client, so it is a proof of concept |
| Medical sources | Real, looked up when a question is asked |
| Kleros jurors, votes and rulings | **Simulated on this computer.** No real juror decides, and the ruling is set beforehand in `KLEROS_MOCK_RULING` |
| One dispute on the Kleros test network | Real: [case 281](https://v2-testnet.kleros.builders/#/cases/281), about the agent's verdict on ivermectin and COVID-19 ([transaction](https://sepolia.arbiscan.io/tx/0x6186cfb6ca7d5f4968038d1d5767060267a39de3639c701092767f41c41c2765)). Filed by hand on December 27, 2026, not by the app. It had no ruling yet at that point |
| Connection to the real Kleros Dispute Service | Written from its public documentation, but not tried yet, because it needs a key from Kleros |

Verdicts are written by an AI model and can be wrong. Answers are information, not a diagnosis or medical advice.

## Try it

You need [uv](https://docs.astral.sh/uv/), Node.js, Docker, an Anthropic API key and a WhatsApp account to link.

```sh
cp .env.example .env   # then set ANTHROPIC_API_KEY, and KLEROS_MOCK=true for the simulated jurors
uv sync --all-packages
docker compose up -d redis   # keeps answers, which the review by jurors needs
(cd frontend && npm install && npm run build)
uv run --package bachataa-whatsapp bachataa-whatsapp set-password NAME   # creates a dashboard user
uv run --package bachataa-whatsapp bachataa-whatsapp
```

Open <http://localhost:8000>, sign in, press Start and scan the QR code with WhatsApp. Then send a health claim to yourself in the "Message yourself" chat. The simulated ruling arrives about 75 seconds after the answer. The Disputes page shows the jurors and an animation of the process.

More details are in the [app's README](apps/whatsapp/README.md).

## Code

Monorepo for a chatbot application built with [LangChain](https://docs.langchain.com/) and LangGraph, managed as a [uv](https://docs.astral.sh/uv/) workspace.

The code keeps the original working name, `bachataa`, in package names, environment variables and containers.

## Layout

- `packages/agent`: the LangGraph agent (`bachataa_agent`)
- `frontend`: the control dashboard
- `apps/whatsapp`: connects the agent to WhatsApp and serves the dashboard ([how to run it](apps/whatsapp/README.md))
- `apps/mcp`: lets other assistants check claims, over MCP ([how to run it](apps/mcp/README.md)). Runs online on AWS Lightsail; callers need a key
- `landing`: the public page, <https://nevermore-health.pages.dev>

## License

GPL-3.0, see [LICENSE](LICENSE).
