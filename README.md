# Record Matching System

---

## How to Run

```bash
pip3 install -r requirements.txt
python3 main.py
```

On startup:
- Prints all predicted matches + evaluation report (Precision / Recall / F1) to terminal
- Starts API server at **http://localhost:8000**

```bash
# Run tests
python3 -m pytest tests/ -v
```

---

## API Endpoints

| URL | Description |
|-----|-------------|
| `http://localhost:8000` | Interactive dashboard |
| `http://localhost:8000/matches` | All predicted matches (JSON) |
| `http://localhost:8000/matches/{crm_id}` | Best match for one CRM record |
| `http://localhost:8000/evaluate` | Live Precision / Recall / F1 |
| `http://localhost:8000/duplicates` | Detected calendar duplicates |
| `http://localhost:8000/docs` | Swagger UI |

---

## Results

| Metric | Score |
|--------|-------|
| Precision | **1.0** |
| Recall | **1.0** |
| F1 | **1.0** |
| Predicted matches | 19 |
| Tests | 109 passed, 0 failed |

---

## Project Structure

```
├── data/                  # CRM + Calendar JSON + evaluation labels
├── src/
│   ├── ingest.py          # Data loading and normalization
│   ├── features.py        # 7 similarity signals
│   ├── matcher.py         # Scoring, thresholding, duplicate detection
│   ├── evaluate.py        # Precision / Recall / F1
│   ├── api.py             # FastAPI routes
│   └── ui.py              # HTML dashboard
├── tests/                 # 109 unit + integration tests
│   └── fixtures/          # Isolated test data
├── main.py                # Single entry point
└── requirements.txt
```

---

## Full Documentation

All detailed documentation — approach, decisions, bad data handling, evidence, failures, AI tool usage — is in **[about.md](./about.md)**.

