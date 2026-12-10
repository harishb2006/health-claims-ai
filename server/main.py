from fastapi import FastAPI

app = FastAPI(title="Aarogya AI")


@app.get("/")
def root():
    return {"status": "ok"}
