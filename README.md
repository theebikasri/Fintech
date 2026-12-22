# FinGuard AI - Intelligent Subscription & Bill Assistant

An Agentic AI application tailored exclusively for Indian users and Indian Rupees (₹/INR). FinGuard AI uses Google Gemini (`gemini-2.5-flash`), `gemini-embedding-001`, a FAISS vector database for Simple RAG retrieval, and deterministic Python tools to track recurring subscriptions and utility bill variances.

---

## 🌟 Key Features

1. **Strict INR (₹) Enforcement**:
   - Built exclusively for Indian Rupee amounts formatted using standard Indian numbering systems (e.g. `₹1,25,000`, `₹1,850`, `₹649/month`). Zero foreign currency references.

2. **Simple RAG Architecture**:
   - Uses `gemini-embedding-001` for vector embedding generation.
   - Uses `FAISS` to store and retrieve historical bill and subscription records semantically.

3. **Deterministic Python Tools**:
   - `get_previous_bill(bill_name)`: Retrieves stored bill records from memory (`data/bills.json`).
   - `calculate_bill_change(previous_amount, current_amount)`: Accurately computes bill differences and percentage variances using Python math engine.
   - `save_bill(bill_name, current_amount, month)`: Persists updated bill amounts into memory.

4. **Agentic Tool Execution Trace**:
   - Streams actual backend agent, RAG, deterministic Python tool, and persistence events to the UI with running, completed, and failed states.

5. **Conversational Subscription Assistant**:
   - Uses Gemini 2.5 Flash function calling for cancellation, auto-renewal, refund, unexpected-charge, dispute, status, email-draft, and general subscription questions.
   - Maintains conversation context in the cancellation card and routes to verified official help pages when available. Unknown services never receive invented instructions or URLs.
   - Does not access accounts, perform cancellations, or send emails.

---

## 🏗️ System Architecture

```text
User Input ("My electricity bill this month is ₹2430")
    │
    ▼
FinGuard Agent (`agent.py`)
    │
    ▼
Supervisor (`supervisor_agent.py`) ──► Gemini intent extraction (`gemini-2.5-flash`)
    │
    ▼
Bill Agent (`bill_agent.py`) ──► Category-filtered FAISS history (`gemini-embedding-001`)
    │
    ▼
Deterministic Python tools (`get_previous_bill`, `calculate_bill_change`, `save_bill`)
    │
    ▼
FAISS and JSON memory update
    │
    ▼
Final response + execution events streamed over `/api/analyze/stream`
    │
    ▼
React execution trace and financial summary
```

Subscription questions use the same Gemini model through `/api/subscription-assistant/stream`. Gemini selects Python tools for intent classification, service identification, verified guidance, and cancellation email drafts; each selection and execution is streamed to the existing execution trace.

The configured `GEMINI_MODEL` is used when available. If Google explicitly reports that the model is no longer available to the API key, FinGuard retries with `gemini-3.5-flash-lite` and records that fallback in the execution trace.

---

## 🚀 Quick Start Guide

### 1. Prerequisites
- Python 3.10+
- Node.js 18+

### 2. Backend Setup
```bash
cd backend
python -m pip install -r requirements.txt
python app.py
```
*The backend server runs on `http://localhost:5000`.*

### 3. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
*The frontend application runs on `http://localhost:3000`.*

### 4. Backend Tests
```bash
cd backend
python -m unittest discover -s tests -v
```

---

## 📁 Project Structure

```text
finguard-ai/
├── backend/
│   ├── app.py                # Flask REST and streaming API endpoints
│   ├── agent.py              # FinGuard Agent orchestrator with RAG & Tool Calling
│   ├── gemini_service.py     # Gemini API integration & Tool Declarations
│   ├── tools.py              # Python tools (get_previous_bill, calculate_bill_change, save_bill)
│   ├── rag.py                # RAG module using FAISS & gemini-embedding-001
│   ├── calculations.py       # Indian numbering formatting & financial math
│   ├── prompts.py            # Gemini system prompts
│   ├── requirements.txt      # Backend Python dependencies
│   ├── .env                  # API Key configuration
│   └── data/
│       ├── bills.json        # Stored utility bill records
│       └── faiss_index/      # FAISS vector store database files
├── frontend/
│   ├── src/
│   │   ├── App.jsx           # Main React component
│   │   ├── index.css         # Fintech design system & tokens
│   │   ├── components/       # UI components (Header, Snapshot, Trace Log, etc.)
│   │   └── services/api.js   # API service client
│   └── package.json
└── README.md
```

---

## 🎓 College Presentation Key Talking Points

1. **RAG Module**: [`backend/rag.py`](file:///e:/Aivar%20Innovations/TASK1/Ai%20Agents/finguard-ai/backend/rag.py)
   - Embeddings created via `get_embedding()` using **`gemini-embedding-001`**.
   - Vector search performed using FAISS: `self.index.search()`.

2. **Tool Calling**: [`backend/tools.py`](file:///e:/Aivar%20Innovations/TASK1/Ai%20Agents/finguard-ai/backend/tools.py)
   - Exact mathematical calculations handled by Python, avoiding LLM hallucinations.

3. **Live Execution Events**: `/api/analyze/stream` sends request-scoped server-sent events to the React client. The existing JSON endpoints remain available.

4. **Data Integrity**:
   - Utility bills (Electricity, Water, Gas) are handled separately from recurring subscriptions (Netflix, Spotify).
