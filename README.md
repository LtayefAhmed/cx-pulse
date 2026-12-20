# CX PULSE

**One screen to see where customers suffer, who is about to leave, and what to do first.**

Built in 22 hours by team **Borntowin** at the **Orange AI Hackathon, TSYP 2026**.

## Demo

**[Watch the story and demo video (Google Drive)](https://drive.google.com/file/d/1lb6m6FDKjp4NeIkOwgco-WZK1u1FHKuA/view?usp=sharing)**

## The problem

Orange Tunisia sees its customers through separate windows: billing, complaints, network KPIs, session quality.
Customer service, network, marketing and management each look at one of them. Nobody sees in one place which
customers have a bad experience, whether the network is the cause, who is likely to leave, and which action would
help most.

## The solution

CX PULSE joins the three hackathon tasks into one product:

| Task | What we built | Public leaderboard |
|---|---|---|
| T1 Churn | LightGBM + three neural networks on the monthly billing history, no data after the cut-off date | PR-AUC 0.5663 |
| T2 Complaint typology | Gradient boosting on billing, network and contact history | Weighted F1 0.4056 |
| T3 QoE score | A fixed, explained formula per usage (voice, mobile data, home box) | Pearson 0.6818 |

and puts them in a web app for four teams, with an AI assistant that only answers with numbers it computed.

## Features

- **3D map of Tunisia**: governorate, delegation, site, then customer, with network score and customer alerts
- **Executive view**: scores by usage, trend with measured forecast error, action plan to approve
- **Customer card**: score broken down point by point, churn risk with its reasons, next best action
- **Priorities**: who to call first, which sites to fix first, with the rule shown on screen
- **AI agents room**: one assistant, four roles, each lit only when its tool is really called, with the full trace
- **Honest by design**: every forecast shows its error; when the naive baseline wins, we keep it and say so;
  any number in an AI answer that no tool returned is removed

## Architecture

```mermaid
flowchart LR
  S3[(Competition data<br/>S3, never leaves AWS)] --> B[build/*.py<br/>DuckDB, pandas, LightGBM]
  B --> P[(Derived tables<br/>Parquet)]
  P --> API[FastAPI + DuckDB<br/>service.py]
  API --> AG[AI agent<br/>Amazon Nova Lite on Bedrock<br/>+ tool calls]
  API --> W[React, Three.js, MapLibre, deck.gl]
```

More detail on the design and the model choices: [`ARCHITECTURE.md`](ARCHITECTURE.md) and [`app-v3/README.md`](app-v3/README.md) (in French).

## Tech stack

| Part | Tools |
|---|---|
| Data and models | Python 3.12, DuckDB, pandas, LightGBM, scikit-learn |
| API and agent | FastAPI, Amazon Bedrock (Nova Lite) with tool calling |
| Web | React 19, TypeScript, Vite, Three.js, react-three-fiber, MapLibre GL, deck.gl, zustand |

## Run it on fictional data

The competition data is confidential and is **not** in this repository. The app ships with a generator of fictional
data so you can run everything locally.

```bash
cd app-v3
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
(cd web && npm ci && npm run build)                 # Node 22+
export CXP_DATA_ROOT=$PWD/.cx-data
PYTHON=python ./start.sh mock                       # generates fictional data, then serves http://127.0.0.1:8000
```

The AI assistant needs AWS credentials with access to Amazon Bedrock (`amazon.nova-lite-v1:0`, eu-north-1).
Without them the rest of the app works.

## Reproducing the submissions

`work/ahmed/release/` (T1, T3) and `work/ahmed/t2/release/` (T2) hold the final model code, each with a README and a
`run_all.sh`. They read the competition data from the organizers' bucket, given as `CXP_S3_ROOT`
(for example `s3://<bucket>/Data`), and only run inside the hackathon environment.

## Repository layout

```
app-v3/
  api/        FastAPI service, metrics, AI agent
  build/      data pipeline and fictional data generator
  models/t3/  QoE score formula and its check
  web/        React front end
  geo/        Tunisia boundaries (geoBoundaries)
work/ahmed/release/      T1 and T3 final code
work/ahmed/t2/release/   T2 final code
ARCHITECTURE.md          design and model choices
```

## Team

Built in 22 hours at the Orange AI Hackathon, TSYP 2026 (team Borntowin). Not affiliated with or endorsed by Orange.

## Credits

Boundaries: geoBoundaries gbOpen (OpenStreetMap, ODbL). French delegation names: HDX COD-AB Tunisia, INS (CC BY-IGO).
Base map: OpenFreeMap, © OpenStreetMap contributors. Font: Archivo (SIL OFL). Icons: Lucide (ISC).
Thanks to the Orange AI Hackathon and TSYP 2026 organizers.

## License

Code under the [MIT License](LICENSE). The competition data, the brief and the organizers' documents are not
included and are not covered by this licence.
