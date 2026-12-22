# FinGuard AI – Intelligent Subscription & Bill Assistant

An AI-powered financial assistant designed to help users track monthly utility bills, understand recurring expenses, and manage subscription-related queries.

FinGuard AI combines **Agentic AI, Retrieval-Augmented Generation (RAG), and deterministic Python tools** to make financial tracking more conversational, accurate, and transparent.

## Why I Built This

Keeping track of monthly bills and recurring subscriptions can be difficult. People often forget previous bill amounts, overlook unexpected increases, or struggle to find the correct process for managing subscriptions.

I built FinGuard AI to address these problems through a conversational AI application that retrieves historical financial records, calculates bill variations, and assists users with subscription-related questions.

## Key Features

### 1. Intelligent Bill Tracking
- Track monthly utility bills such as electricity, water, gas, and broadband.
- Retrieve previous bill records using semantic search.
- Compare current and previous bill amounts.
- Calculate differences and percentage variations using Python.
- Save updated bill records for future comparisons.

### 2. AI-Powered Subscription Assistant
- Answer subscription-related questions.
- Explain cancellation and auto-renewal processes.
- Assist with refund and unexpected-charge queries.
- Generate cancellation email drafts.
- Provide verified official support resources when available.

### 3. Retrieval-Augmented Generation (RAG)
- Generate embeddings using Google's `gemini-embedding-001`.
- Store and retrieve historical records using FAISS.
- Retrieve relevant bill information before generating responses.
- Apply category-based filtering for relevant bill retrieval.

### 4. Agentic AI and Tool Calling
- Uses Gemini 2.5 Flash to understand user requests.
- Routes queries through dedicated bill and subscription agents.
- Selects appropriate Python tools based on user intent.
- Separates AI-based reasoning from deterministic financial calculations.

### 5. Execution Transparency
- Streams backend execution events to the frontend.
- Displays agent execution, retrieval, tool calls, and data persistence.
- Shows running, completed, and failed execution states.

## How It Works

FinGuard AI uses an agent-based architecture where different components handle specific responsibilities.

**Bill Tracking Workflow**

1. The user enters a bill amount.
2. The supervisor agent identifies the request.
3. The bill agent retrieves relevant historical records using FAISS.
4. Python tools calculate the bill difference and percentage variation.
5. Updated records are saved for future retrieval.
6. The frontend displays the financial summary and execution trace.

**Subscription Workflow**

1. The user submits a subscription-related question.
2. Gemini identifies the intent and relevant service.
3. The assistant selects the appropriate tool.
4. Verified guidance or an email draft is generated.
5. Execution events are displayed in the interface.

## Tech Stack

| Category | Technologies |
|---|---|
| Programming Language | Python, JavaScript |
| AI Model | Google Gemini 2.5 Flash |
| Embedding Model | Gemini Embedding 001 |
| Vector Database | FAISS |
| AI Architecture | Agentic AI, RAG, Function Calling |
| Backend | Flask |
| Frontend | React.js, Vite |
| Styling | CSS |
| Data Storage | JSON, FAISS |
| Communication | REST API, Server-Sent Events |

## Getting Started

### Prerequisites
- Python 3.10 or later
- Node.js 18 or later
- Google Gemini API key

### 1. Clone the Repository

```bash
git clone https://github.com/theebikasri/Fintech.git
cd Fintech
```

### 2. Backend Setup

```bash
cd backend
python -m venv venv
```

Activate the virtual environment:

**Windows**
```bash
venv\Scripts\activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Configure your Gemini API key using the environment variable expected by the backend.

Start the backend:

```bash
python app.py
```

The backend runs on `http://localhost:5000`.

### 3. Frontend Setup

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the local frontend URL displayed by Vite.

### 4. Run Backend Tests

```bash
cd backend
python -m unittest discover -s tests -v
```

## Design Decisions

- **INR-focused:** Designed exclusively for Indian Rupee transactions with Indian number formatting.
- **Accurate calculations:** Python handles bill differences and percentage calculations instead of relying on LLM-generated arithmetic.
- **Contextual retrieval:** FAISS retrieves relevant historical records to support bill comparisons.
- **Separation of responsibilities:** Dedicated agents handle bill analysis and subscription assistance.
- **Execution visibility:** Streaming events make backend processing visible through the user interface.
- **Safe subscription assistance:** Provides guidance and email drafts without directly accessing accounts, cancelling subscriptions, or sending emails.

## Future Improvements

- Integration with secure financial data sources.
- More advanced expense analytics and monthly spending insights.
- Improved historical financial reporting.
- Automated reminders for recurring bills and subscriptions.

---

**Built as an AI/ML project exploring Agentic AI, RAG, LLM tool calling and practical financial automation.**
