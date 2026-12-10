from fastapi import FastAPI

from backend.auth.routes import router as auth_router
from backend.api.patients import router as patient_router
from backend.api.clinicians import router as clinician_router
from backend.api.vitals import (
    catalog_router,
    router as vitals_router,
)
from backend.api.monitoring import router as monitoring_router
from backend.api.devices import router as devices_router
from backend.api.clinical_workflows import router as clinical_workflows_router
from backend.api.dashboard import router as dashboard_router
from backend.services.patient_reading_evaluation import lifespan

app = FastAPI(title="VitaNex API", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


app.include_router(auth_router)
app.include_router(patient_router)
app.include_router(dashboard_router)
app.include_router(clinician_router)
app.include_router(vitals_router)
app.include_router(catalog_router)
app.include_router(monitoring_router)
app.include_router(devices_router)
app.include_router(clinical_workflows_router)
