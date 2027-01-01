from fastapi import FastAPI

from app.documents import router as documents_router

app = FastAPI(
    title="Chat with Your Documents",
    description="Manage temporary document metadata and check service health.",
    version="0.1.0",
)
app.include_router(documents_router)


@app.get("/")
def welcome() -> dict[str, str]:
    return {"message": "Welcome to Chat with Your Documents!"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}
