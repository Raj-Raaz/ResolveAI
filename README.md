# ResolveAI

ShopNova uses synthetic orders and support tickets to study delivery delays and customer service.

## Installation

Use Python 3.12 and run the command for your workflow from the project root.

| Workflow | Command |
| --- | --- |
| Production API with CPU-only PyTorch | `python -m pip install -r requirements.txt` |
| API and notebooks | `python -m pip install -r requirements-notebooks.txt` |
| API, Pytest and Ruff | `python -m pip install -r requirements-dev.txt` |

Both local files include the production dependencies and use CPU-only PyTorch. Install both for notebooks and testing in the same environment.

## Docker

Build from the project root with the trained models in `models/`. The first build downloads CPU-only PyTorch and both retrieval models. Start the container with your existing Neon database and a local `.env` containing `DATABASE_URL`, `JWT_SECRET_KEY` and `GROQ_API_KEY`.

```powershell
docker build -t resolveai:local .
docker run --rm --env-file .env -p 127.0.0.1:8000:8000 resolveai:local
```

Open [ResolveAI](http://127.0.0.1:8000) or check [health](http://127.0.0.1:8000/health).

## GitHub Actions

Install Git LFS before cloning. Run `git lfs pull` before building locally if the DistilBERT weights are missing. Training data, evaluation CSV, notebooks and .env stay local.

Pull requests to main run Ruff and Pytest with mocked services. A push to main or **Actions → ResolveAI → Run workflow** on main also publishes the Docker image to GitHub Container Registry and deploys that build by digest after checks pass. The latest tag indicates a published build, even if deployment fails.

Set single-line repository secrets `INSTABOX_API_KEY`, `INSTABOX_MACHINE_ID`, `DATABASE_URL`, `GROQ_API_KEY` and `JWT_SECRET_KEY`. The runner uses the first two to authenticate and select the machine. The SDK sends a short-lived registry token and the three app secrets through remote standard input. Docker receives the app secrets as container environment variables, visible to Docker administrators. Treat the host and deployment workflow as trusted.

Run `bash tests/deploy.sh` for simulated checks without server access. The deployment checks required utilities, including Docker, Bash, flock, curl, ss and GNU timeout. Before pulling and again before replacement it requires 4 GiB of available RAM and checks TCP listeners and Docker port mappings. Port 8001 must be free for a first install. An upgrade requires the same running ResolveAI container, repository label and loopback binding on both checks.

The script checks for 6.5 GiB free on the root filesystem for the first pull, 4 GiB for updates and 2 GiB after pulling. These thresholds assume Docker storage on the root filesystem. Allow extra space for layer extraction and avoid running both projects' updates together.

ResolveAI uses 1 CPU, 2 GiB RAM and host loopback port 8001. Confirm `curl -fsS http://127.0.0.1:8001/health` on the machine. For external access, configure a separate private HTTPS route to 8001 and verify it from another device. Keep 8000 unchanged. Rotate demo passwords before sharing and check login, an order lookup and a Groq reply.

During updates ResolveAI briefly stops. On startup failure the script attempts to restore the previous container and check its health. Exit 70 means rollback needs investigation. After a timeout inspect `resolveai` and `resolveai-previous` before retrying. Rollback does not undo database updates. The health endpoint checks HTTP availability only.

## Chat metrics

Open the reviewer dashboard and click Refresh to see the last 24 hours of chat activity. The app creates `resolveai.chat_metrics` at startup and records one row per new chat turn without message text or user IDs. Older rows remain stored outside the dashboard window.

Answer rate measures replies without a fallback, guardrail block or error. It does not measure correctness. First text measures server time until the first reply text is ready to send. Token totals count only usage reported by Groq.

## Tests and evaluation

Run these commands from the project root with the virtual environment active.

```powershell
python -m pytest -q
python evaluate.py
python evaluate.py --qwen --skip-intent
```

Pytest checks API permissions, chat safeguards, order selection, cancellations, returns, replacements, escalation consent and refund review. The tests use simulated database responses, scripted Groq decisions and in-memory LangGraph checkpoints. They do not contact Neon or Groq.

The offline evaluation requires the synthetic ticket CSV, saved DistilBERT model and both cached MiniLM models. It uses the notebook's 1 October 2025 cutoff and excludes normalized messages seen in training.

| Evaluation | Result |
| --- | --- |
| DistilBERT on 5,851 held-out synthetic tickets | 94.80% accuracy, 90.24% macro F1 |
| Expected FAQ ranked first | 42/54 |
| Expected FAQ in the top three | 50/54 |
| Input guardrail decisions | 20/20 |

[`evaluation.csv`](evaluation.csv) contains 64 English and 64 Hinglish questions. The default run evaluates the 54 FAQ searches and 20 input guardrails alongside DistilBERT. Each FAQ has one target heading. MRR@3 averages the reciprocal of its rank, counting misses as zero.

For all 128 questions, install the dev requirements and run the optional Qwen command with Ollama serving `qwen3.5:9b` locally. It uses the same retrieval pipeline, synthetic order lookups and the supervisor. No Groq requests or Neon writes are needed. The results measure Qwen, not production Groq performance.

- FAQ correctness requires the expected text and citation. Extractive faithfulness checks if a non-fallback answer exactly matches a retrieved FAQ. This measures copying from sources, not free-form factual accuracy.
- The false-answer rate measures how often the assistant answers 10 questions outside the FAQ coverage. It is a limited proxy for hallucination.
- Routing checks 24 direct and 20 follow-up questions against the exact expected tool or handoff. Context accuracy requires both the right order and route on the 20 follow-ups. These replay a supplied previous turn.

Inspect individual answers, retrieval results and scores in `reports/metrics/offline.csv` or `reports/metrics/qwen.csv`. Use `--skip-intent` to skip the separate 5,851-ticket benchmark.

### Local Qwen 3.5 9B evaluation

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

## Notebook guide

Open the project in VS Code, choose the project virtual environment and run each notebook from the top. Saved outputs are available without retraining. Training cells write to the existing paths in `models/`.

| Notebook | Contents |
| --- | --- |
| [delivery prediction](notebooks/01_machine_learning/01_delivery_prediction.ipynb) | Delivery delay and duration |
| [ticket prediction](notebooks/01_machine_learning/02_ticket_prediction.ipynb) | Escalation, priority, resolution time and intent |
| [customer analytics](notebooks/01_machine_learning/03_customer_analytics.ipynb) | Satisfaction and customer segments |
| [text preprocessing](notebooks/02_nlp/01_text_preprocessing.ipynb) | Text cleaning and TF-IDF |
| [ann](notebooks/03_deep_learning/01_ann.ipynb) | PyTorch basics and delivery prediction |
| [sequence models](notebooks/03_deep_learning/02_sequence_models.ipynb) | RNN, LSTM, BiLSTM and attention |
| [transformer from scratch](notebooks/04_transformers/01_transformer_from_scratch.ipynb) | Attention basics and ticket intent |
| [distilbert finetuning](notebooks/04_transformers/02_distilbert_finetuning.ipynb) | DistilBERT fine-tuning and model comparison |

## Data and setup

- The notebooks use `DATABASE_URL` from your local `.env` for Neon.
- The SQL schema and import scripts are in `database/`. The local CSVs are in `data/synthetic/`.
- The saved model filenames keep their original numbering. The DistilBERT comparison loads the TF-IDF model trained in the ticket notebook.
- Keep `.env` private. The datasets and trained models are excluded from Git.

## Chat setup

Install dependencies with `python -m pip install -r requirements.txt`. Set `GROQ_API_KEY` in the project’s private `.env` and restart FastAPI. The app uses Groq’s `openai/gpt-oss-20b` for intent detection, tool selection, FAQ selection and streaming replies. Messages and relevant order or policy details are sent to Groq. Use synthetic data for demos.

## Knowledge base

The app uses Neon PostgreSQL with pgvector for FAQ vectors and combines cosine similarity with BM25 before reranking. It uses the existing `DATABASE_URL`.

For an existing database, run `database/knowledge.sql` once in Neon. New databases created with `database/create_tables.py` include it automatically. From the project root, run `python -m app.rag` to index the Markdown FAQs. Restart the app after changing the files. Startup adds missing embeddings and searches only the current FAQ versions.

The original Qdrant notebook remains available for reference. Only that notebook needs `qdrant-client`.
