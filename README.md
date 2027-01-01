# ResolveAI

**[Open the live demo](https://8001-agrkmrtlgbcr5jwyhvjmtfpn4m.instabox.tech/)** · [Architecture](#architecture) · [Evaluation](#evaluation) · [Run locally](#run-locally)

Explore both sides of ShopNova, a fictional online store. Ask the assistant about an order in English or Hinglish, then switch to the reviewer dashboard to see how a support case is handled.

## Demo logins

Use the [same login page](https://8001-agrkmrtlgbcr5jwyhvjmtfpn4m.instabox.tech/) for both roles. Enter the ID in **Customer ID** and click **Login**. No registration is required.

| Role | Customer ID | Password | Start here |
| --- | --- | --- | --- |
| Customer | `CUST910001` | `ShopNovaDemo7` | Select `ORD910001` and click **Chat with AI**. |
| Reviewer | `RESOLVEAI1` | `resolveai1` | Explore tickets, escalations, refund reviews and 24-hour chat metrics. |

> **Shared live demo.** Use fictional details only. Anyone with the reviewer login can see and change all support cases. Decisions persist for other visitors. Please act only on tickets you create. Refunds are simulated and never transfer money.

## Five customer scenarios

All five customer accounts use **`ShopNovaDemo7`**. Start a new chat and paste a question from the table. Ask the follow-up in the same chat to test conversation memory.

| Customer ID | First question | Follow-up | Second order to try |
| --- | --- | --- | --- |
| `CUST910001` | What did I order in ORD910001? | Can I still cancel it? | `ORD910002` · Bluetooth speaker discount |
| `CUST910002` | When was ORD910003 delivered? | Iska return period kitna hai? | `ORD910004` · Pencil kit payment breakdown |
| `CUST910003` | Can I replace the shirt in ORD910005? | What is the deadline? | `ORD910006` · Board game cancellation reason |
| `CUST910004` | Track my parcel for ORD910007. | Kaunsa courier hai? | `ORD910008` · USB-C cable warranty |
| `CUST910005` | Was the refund for ORD910009 completed? | How much was refunded? | `ORD910010` · Bedsheet return eligibility |

To test topic switching, ask about the second order by ID. For a policy question, try **“Can I cancel after dispatch?”** Order statuses may change as other visitors use the demo. Return and replacement windows depend on delivery dates.

## Try the reviewer workflow

1. **Customer** — Sign in as `CUST910002`, select `ORD910003`, choose **New ticket** and enter a fictional concern. Click **Create ticket** and copy the ticket ID.
2. **Reviewer** — Log out and sign in as `RESOLVEAI1`. Search for the ticket ID, select the case and inspect its priority and available predictions. Enter a resolution and click **Resolve ticket**.
3. **Customer** — Sign back in as `CUST910002`. Open **Chat with AI** and ask **“What did the reviewer decide for ticket [paste ticket ID]?”**

The first visit may take a moment while the server wakes. If the reviewer list is empty, click **Refresh** and wait for the queue to load.

## Architecture

```mermaid
flowchart TD
    UI[Customer chat and reviewer dashboard] --> API[FastAPI]
    API --> Agent[LangGraph support workflow]
    Agent <--> LLM[Groq GPT-OSS 20B]
    Agent --> Tools[Order, payment, shipment and ticket tools]
    Agent --> RAG[ShopNova policy search]
    Tools --> DB[(Neon PostgreSQL)]
    RAG --> DB
    API --> ML[Prediction models]
    Agent --> Review[Pending human decisions]
    Review --> DB
```

| Component | What it does |
| --- | --- |
| Conversation | Groq interprets the message and selects tools. LangGraph keeps conversation checkpoints in PostgreSQL so follow-ups can use the selected order. FastAPI streams the response. |
| Policy search | Sentence Transformers embeds the [ShopNova FAQs](knowledge_base). BM25 and pgvector retrieve candidates. A cross-encoder reranks them for cited answers. |
| Customer actions | The app checks order ownership and eligibility. Customers confirm cancellations, returns, replacements and human handoffs before the workflow acts. |
| Human review | Eligible refunds up to ₹1,000 can receive automatic simulated approval. Higher amounts require a reviewer. The reviewer can also resolve tickets and escalations. |
| Predictions | Scikit-learn models estimate delivery delays, duration, priority, escalation risk, resolution time and dissatisfaction, and group customers into segments. Fine-tuned DistilBERT classifies ticket intent through `/predict/intent`. |
| Monitoring | The reviewer dashboard shows 24-hour answer and fallback rates, escalations, latency percentiles and reported token usage. Answer rate measures whether a reply was produced without an error, block or fallback. |

## Evaluation

The original synthetic dataset spans 15 tables, including 10,000 customers, 50,000 orders and 20,000 tickets. The ticket benchmark uses an October 2025 time split and excludes normalized messages seen in training.

| Offline benchmark | Recorded result |
| --- | ---: |
| DistilBERT intent accuracy on 5,851 held-out tickets | 94.80% |
| DistilBERT macro F1 | 90.24% |
| Expected FAQ ranked first | 42/54 |
| Expected FAQ in the top three | 50/54 |
| Input guardrail decisions | 20/20 |

### Local Qwen 3.5 9B evaluation

The separate 128-question suite contains 64 English and 64 Hinglish prompts. These results measure local Qwen with scripted order data. The deployed assistant uses Groq, so its accuracy and latency need separate measurement.

| Check | English | Hinglish | Overall |
| --- | ---: | ---: | ---: |
| FAQ Recall@3 | 26/27 | 24/27 | 50/54 |
| FAQ MRR@3 | 0.889 | 0.809 | 0.849 |
| Correct FAQ and citation | 25/27 | 24/27 | 49/54 |
| Declined unsupported questions | 5/5 | 5/5 | 10/10 |
| Correct routing | 20/22 | 20/22 | 40/44 |
| Correct follow-up route and order | 9/10 | 9/10 | 18/20 |
| Input guardrails | 10/10 | 10/10 | 20/20 |

The supervisor missed both human handoff requests and routed two eligibility questions to products. Both latest-order follow-ups kept the previous order. All 53 non-fallback FAQ replies matched retrieved text, including four that cited the wrong FAQ for the question.

## Run locally

Use Python 3.12, Git LFS and a PostgreSQL database with pgvector. The repository includes the saved runtime models. The training notebooks, synthetic CSVs, evaluation prompts and secrets stay local.

```powershell
git lfs install
git clone https://github.com/Raj-Raaz/ResolveAI.git
cd ResolveAI
git lfs pull
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

Create a local `.env` using your own credentials. Generate an independent random JWT signing key. Keep the file out of Git.

```dotenv
DATABASE_URL=<PostgreSQL connection string with SSL>
GROQ_API_KEY=<Groq API key>
JWT_SECRET_KEY=<random signing key>
```

For a **new, empty database**, run `python -m database.create_tables`. If you have the 15 source CSVs in `data/synthetic/`, run `python -m database.import_data` once. A fresh database has no demo accounts or order history. For an existing ResolveAI schema missing its vector table, apply [knowledge.sql](database/knowledge.sql) once.

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open the [dashboard](http://127.0.0.1:8000), [API docs](http://127.0.0.1:8000/docs) or [health check](http://127.0.0.1:8000/health). Startup indexes missing FAQ embeddings. Restart after editing the Markdown policies. The chat workflow sends messages and relevant order or policy details to Groq.

### Docker

The image uses CPU-only PyTorch and downloads the retrieval models during the build. Use the same database setup and environment file as above.

```powershell
docker build -t resolveai:local .
docker run --rm --env-file .env -p 127.0.0.1:8000:8000 resolveai:local
```

### Tests and experiments

```powershell
ruff check .
ruff format --check .
python -m pytest -q
```

[Tests](tests) use simulated database responses, scripted Groq decisions and in-memory checkpoints. Run `bash tests/deploy.sh` for simulated deployment checks.

[Evaluation script](evaluate.py) commands require the local `evaluation.csv`, cached MiniLM models and the synthetic ticket CSV for the intent benchmark. The optional Qwen run uses Ollama with `qwen3.5:9b`. Reports are written under `reports/metrics/`.

```powershell
python evaluate.py
python evaluate.py --qwen --skip-intent
```

The local notebooks cover EDA, TF-IDF, sequence models, attention, a transformer built from scratch and DistilBERT fine-tuning. Their dependencies are listed in [requirements-notebooks.txt](requirements-notebooks.txt).

## Deployment

[GitHub Actions](.github/workflows/ci.yml) checks pull requests. A push or manual run on `main` also publishes the image to GitHub Container Registry and deploys it by digest to InstaBox after checks pass.

Set `INSTABOX_API_KEY`, `INSTABOX_MACHINE_ID`, `DATABASE_URL`, `GROQ_API_KEY` and `JWT_SECRET_KEY` as single-line repository secrets. The runner authenticates with InstaBox and passes the registry token and app credentials through remote standard input. Docker administrators can read the container environment.

The [deployment script](.github/deploy.sh) runs ResolveAI on host loopback port 8001 with 1 CPU and 2 GiB RAM. It checks host utilities, 4 GiB available RAM, port ownership and disk space before replacing the previous container. Allow 6.5 GiB free for the first pull, 4 GiB for updates and 2 GiB after pulling. External access requires a separate HTTPS route.

Updates briefly interrupt ResolveAI. A failed startup triggers a container rollback attempt. Exit 70 means rollback needs investigation. Check `resolveai` and `resolveai-previous` after a timeout. Rollback does not reverse database writes. Check login, order lookup and a Groq reply separately from `/health`.
