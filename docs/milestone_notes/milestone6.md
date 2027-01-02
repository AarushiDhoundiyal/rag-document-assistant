# M6 — Local single-turn RAG

[Configuration and API](../../README.md#local-question-answering)

`app/main.py` initializes the client and handles HTTP errors. `app/schemas.py`
defines request and evidence contracts. `app/services/storage.py` supports
strict chat selection while preserving standalone search. `rag.py` selects
bounded evidence and validates citations. `ollama.py` handles CPU generation
through /api/chat and validates the structured response.

## Verification

```bash
RUN_REAL_CHAT=1 RUN_REAL_MODEL=1 HF_HUB_OFFLINE=1 .venv/bin/python -m pytest -q
```

115 passed, 0 failed, 0 skipped in 35.98 seconds. Two preexisting dependency
warnings remain. Tests in test_chat.py mock generation and cover service faults,
selection, abstention, context limits, citation integrity and prompt construction.
The separate test_real_chat.py uploads a two-page synthetic PDF and uses real
MiniLM, FAISS and Ollama 0.40.26 with qwen2.5:1.5b. The first plain-text
generation failed citation validation. Structured output resolved that case.
One successful run answered “The Orion research station has exactly 17
telescopes. [S1]” with S1 on page 2. The unrelated page was uncited.

No conversation memory or database. Prompt isolation mitigates instruction
injection but cannot guarantee resistance. Label checks do not prove entailment.
Timeouts and generation limits may need adjustment for other CPUs and models.
