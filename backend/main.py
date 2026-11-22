from fastapi import FastAPI

from backend.auth.routes import router as auth_router
from backend.api.patients import router as patient_router

app = FastAPI(title="VitaNex API")


@app.get("/health")
def health():
    return {"status": "ok"}


app.include_router(auth_router)
app.include_router(patient_router)
