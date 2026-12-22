from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.exceptions import LocalOnlyPolicyError
from app.models.settings import AIProviderConfiguration
from app.schemas.settings import ProviderConfigOut, ProviderConfigUpdate
from app.services.ai.local_llm_manager import assert_local_only_provider, assert_local_only_url
from app.services.ai.provider_registry import get_active_provider_config, get_local_runtime_status

router = APIRouter(prefix="/settings", tags=["Local AI Settings"])


def _build_config_out(db: Session) -> ProviderConfigOut:
    cfg = get_active_provider_config(db)
    return ProviderConfigOut(
        **cfg,
        local_runtime=get_local_runtime_status(
            lm_studio_url=cfg["lm_studio_base_url"],
            llama_cpp_url=cfg["llama_cpp_base_url"],
            llama_cpp_model_path=cfg["llama_cpp_model_path"],
        ),
    )


@router.get("/providers", response_model=ProviderConfigOut)
def get_provider_settings(db: Session = Depends(get_db)):
    return _build_config_out(db)


@router.put("/providers", response_model=ProviderConfigOut)
def update_provider_settings(payload: ProviderConfigUpdate, db: Session = Depends(get_db)):
    updates = payload.model_dump(exclude_unset=True)

    try:
        if "llm_provider" in updates and updates["llm_provider"]:
            assert_local_only_provider(updates["llm_provider"])
        if "local_provider_priority" in updates and updates["local_provider_priority"]:
            for p in updates["local_provider_priority"]:
                assert_local_only_provider(p)
        if "lm_studio_base_url" in updates and updates["lm_studio_base_url"]:
            updates["lm_studio_base_url"] = assert_local_only_url(updates["lm_studio_base_url"])
        if "llama_cpp_base_url" in updates and updates["llama_cpp_base_url"]:
            updates["llama_cpp_base_url"] = assert_local_only_url(updates["llama_cpp_base_url"])
        if "transcription_provider" in updates and updates["transcription_provider"] not in ("faster-whisper", "whisperx"):
            raise LocalOnlyPolicyError("Only local transcription providers ('faster-whisper' or 'whisperx') are allowed.")
    except LocalOnlyPolicyError as exc:
        raise HTTPException(status_code=400, detail=exc.message)

    row = db.query(AIProviderConfiguration).filter(AIProviderConfiguration.is_active == True).first()
    if not row:
        row = AIProviderConfiguration(name="default", is_active=True)
        db.add(row)

    for k, v in updates.items():
        if k == "processing_params" and isinstance(v, dict):
            merged = dict(row.processing_params or {})
            merged.update(v)
            row.processing_params = merged
        else:
            setattr(row, k, v)

    db.commit()
    db.refresh(row)
    return _build_config_out(db)
