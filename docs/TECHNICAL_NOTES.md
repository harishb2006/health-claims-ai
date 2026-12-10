# M01 foundation

Verified 10 December 2026 with Python 3.12.3 and Node 22.17.1. The server exposes health and OpenAPI. Claims enter the project as Pydantic contracts in this milestone.

## Contract decisions

The response exposes claimed amount and currency at the top level. Deductible, copay and exclusion amounts share that currency. Monetary values use nonnegative Decimal and serialize as decimal strings. Intake preserves source precision. Payout rounding to currency minor units and calculation order belong to the applicable policy in M06. Service dates are inclusive calendar dates. Missing facts retain null. An unresolved decision requires a null payable amount, rejection requires zero and an approval requires a positive payable amount. Citations identify a policy version and clause with an excerpt or page locator. Source verification and the confidence heuristic belong to M08.

## Provider configuration

Google documents text, images and PDFs as inputs for Gemini 3.8 Flash and supports structured output. Use gemini-3.8-flash for generation and extraction. Select gemini-embedding-2 with 768 dimensions for the future text index. Google lists 768, 1536 and 3072 as recommended dimensions. The model names and vector size are server settings. These checks used public documentation. Credential validity, quota and live responses remain untested. [Generation model](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash) · [Embedding configuration](https://ai.google.dev/gemini-api/docs/embeddings)

The tested direct pins are [FastAPI 0.166.0](https://pypi.org/project/fastapi/0.166.0/), [Pydantic 2.14.4](https://pypi.org/project/pydantic/2.14.4/), [pydantic-settings 2.16.4](https://pypi.org/project/pydantic-settings/2.16.4/), [Uvicorn 0.56.0](https://pypi.org/project/uvicorn/0.56.0/) and [Google Gen AI SDK 3.8.0](https://pypi.org/project/google-genai/3.8.0/). Copy server/.env.example to server/.env for local overrides. Supply the optional provider key only on the server.
