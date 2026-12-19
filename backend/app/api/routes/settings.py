from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models.settings import AIProviderConfiguration
from app.schemas.settings import ProviderConfigOut, ProviderConfigUpdate
from app.services.ai.provider_registry import get_active_provider_config, get_local_runtime_status

router = APIRouter(prefix="/settings", tags=["Local AI Provider Settings"])


@router.get("/providers", response_model=ProviderConfigOut)
def get_provider_settings(db: Session = Depends(get_db)):
    cfg = get_active_provider_config(db)
    return ProviderConfigOut(
        **cfg,
        local_runtime=get_local_runtime_status(),
    )


@router.put("/providers", response_model=ProviderConfigOut)
def update_provider_settings(payload: ProviderConfigUpdate, db: Session = Depends(get_db)):
    row = db.query(AIProviderConfiguration).filter(AIProviderConfiguration.is_active == True).first()
    if not row:
        row = AIProviderConfiguration(name="default", is_active=True)
        db.add(row)

    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        if k == "processing_params" and isinstance(v, dict):
            merged = dict(row.processing_params or {})
            merged.update(v)
            row.processing_params = merged
        else:
            setattr(row, k, v)

    db.commit()
    db.refresh(row)
    cfg = get_active_provider_config(db)
    return ProviderConfigOut(
        **cfg,
        local_runtime=get_local_runtime_status(),
    )
