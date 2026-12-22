from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class ProviderConfigOut(BaseModel):
    local_provider_priority: List[str]
    lm_studio_base_url: str
    llama_cpp_base_url: str
    llama_cpp_model: str
    llama_cpp_model_path: str
    transcription_provider: str
    transcription_model: str
    llm_provider: str
    llm_model: str
    vision_provider: str
    vision_model: str
    default_language: str
    supported_languages: List[str]
    processing_params: Dict[str, Any]
    local_runtime: Dict[str, Any] = {}


class ProviderConfigUpdate(BaseModel):
    local_provider_priority: Optional[List[str]] = None
    lm_studio_base_url: Optional[str] = None
    llama_cpp_base_url: Optional[str] = None
    llama_cpp_model: Optional[str] = None
    llama_cpp_model_path: Optional[str] = None
    transcription_provider: Optional[str] = None
    transcription_model: Optional[str] = None
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    default_language: Optional[str] = None
    supported_languages: Optional[List[str]] = None
    processing_params: Optional[Dict[str, Any]] = None
