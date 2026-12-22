import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.models.feedback import FineTuningDatasetRecord, UserCorrection, generate_dataset_uid
from app.services.ai.feedback_learning_engine import (
    detect_contradictions,
    normalize_text,
)
from app.services.ai.provider_registry import get_active_provider_config


def _get_system_memory_gb() -> tuple[float, float]:
    """Read physical total and available RAM in GB without extra pip dependencies."""
    try:
        if os.name == "nt":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                gb = 1024 ** 3
                return round(stat.ullTotalPhys / gb, 2), round(stat.ullAvailPhys / gb, 2)
        elif Path("/proc/meminfo").exists():
            info = {}
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                parts = line.split(":")
                if len(parts) == 2:
                    num = int(parts[1].strip().split()[0])
                    info[parts[0].strip()] = num / (1024 ** 2)
            return round(info.get("MemTotal", 0.0), 2), round(info.get("MemAvailable", 0.0), 2)
    except Exception:
        pass
    return 0.0, 0.0


def check_hardware_compatibility() -> Dict[str, Any]:
    """
    Inspect real local CPU, RAM, disk, CUDA GPU, and ML training libraries before attempting
    any LoRA fine-tuning of Qwen3 4B. Ensures low-RAM CPU machines fail safely without OOM.
    """
    cfg = get_settings()
    total_ram_gb, avail_ram_gb = _get_system_memory_gb()
    free_disk_gb = round(shutil.disk_usage(cfg.storage_root).free / (1024 ** 3), 2)
    cpu_cores = os.cpu_count() or 1
    cpu_name = platform.processor() or platform.machine()

    cuda_available = False
    cuda_device_count = 0
    try:
        import ctranslate2
        cuda_device_count = int(ctranslate2.get_cuda_device_count())
        cuda_available = cuda_device_count > 0
    except Exception:
        pass

    installed_libs = {
        pkg: bool(importlib.util.find_spec(pkg))
        for pkg in ("torch", "transformers", "peft", "datasets", "accelerate", "bitsandbytes")
    }
    if installed_libs.get("torch"):
        try:
            import torch
            if torch.cuda.is_available():
                cuda_available = True
                cuda_device_count = max(cuda_device_count, torch.cuda.device_count())
        except Exception:
            pass

    blockers: List[str] = []
    if not cuda_available:
        blockers.append(
            "No NVIDIA CUDA GPU detected. Running Qwen3 4B LoRA backpropagation on CPU/integrated graphics is impractically slow and risks thermal/memory instability."
        )
    if total_ram_gb > 0 and total_ram_gb < 16.0:
        blockers.append(
            f"System RAM is {total_ram_gb:.1f} GB (< 16 GB minimum recommended for safe Qwen3 4B LoRA fine-tuning). Feedback retrieval & JSONL dataset export stay fast within 12 GB RAM."
        )
    if free_disk_gb < 10.0:
        blockers.append(
            f"Low free disk space ({free_disk_gb:.1f} GB < 10 GB needed for base weights and LoRA checkpoints)."
        )
    missing_pkgs = [k for k in ("torch", "transformers", "peft", "datasets") if not installed_libs.get(k)]
    if missing_pkgs:
        blockers.append(
            f"Optional offline training libraries not installed ({', '.join(missing_pkgs)})."
        )

    can_train = len(blockers) == 0
    return {
        "can_train_locally": can_train,
        "cpu_processor": cpu_name,
        "cpu_logical_cores": cpu_cores,
        "total_ram_gb": total_ram_gb,
        "available_ram_gb": avail_ram_gb,
        "free_disk_gb": free_disk_gb,
        "cuda_available": cuda_available,
        "cuda_device_count": cuda_device_count,
        "gpu_summary": f"{cuda_device_count} NVIDIA CUDA GPU(s)" if cuda_available else "No NVIDIA CUDA GPU (Integrated / CPU-only)",
        "installed_training_libraries": installed_libs,
        "blockers": blockers,
        "recommendation": (
            "Hardware supports local LoRA adapter training (original base weights remain preserved)."
            if can_train
            else "Use built-in JSONL dataset preparation & export now, keep Feedback Learning active with LM Studio Qwen3 (zero weight changes), and copy exported JSONL files to a CUDA GPU machine if actual LoRA fine-tuning is needed later."
        ),
    }


def _to_chatml_sample(corr: UserCorrection) -> Dict[str, Any]:
    """Format a validated UserCorrection row into clean Qwen3 ChatML JSONL training format."""
    user_payload = {
        "video_name": corr.video_name,
        "class": corr.corrected_class or corr.original_class,
        "subject": corr.corrected_subject or corr.original_subject,
        "topic": corr.corrected_topic or corr.topic_name or corr.original_topic,
        "language": corr.language,
        "medium": corr.medium,
        "field": corr.field_name,
        "correction_type": corr.correction_type,
        "transcript_excerpt": (corr.transcript_excerpt or corr.related_transcript or "").strip(),
    }
    assistant_payload = {
        "corrected_value": corr.corrected_value,
        "correction_type": corr.correction_type,
        "start_time": corr.corrected_start_time,
        "end_time": corr.corrected_end_time,
        "reason": corr.correction_reason or "Validated reviewer ground truth",
    }
    return {
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are EduStamp AI's educational video analyzer. Produce accurate structure, "
                    "category classification, and topic alignment anchored strictly to transcript evidence."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(user_payload, ensure_ascii=False),
            },
            {
                "role": "assistant",
                "content": json.dumps(assistant_payload, ensure_ascii=False),
            },
        ],
        "metadata": {
            "correction_id": corr.correction_id,
            "video_id": corr.video_id,
            "field_name": corr.field_name,
            "language": corr.language,
            "dataset_split": corr.dataset_split,
        },
    }


def prepare_lora_dataset_preview(
    db: Session,
    *,
    include_pending: bool = False,
    max_preview: int = 12,
) -> Dict[str, Any]:
    """
    Build a deduplicated, conflict-checked, complete JSONL training & validation preview
    from UserCorrection rows without touching Qwen3 model weights.
    """
    detect_contradictions(db, commit=True)

    all_rows = db.query(UserCorrection).order_by(UserCorrection.created_at.asc(), UserCorrection.id.asc()).all()
    train_samples: List[Dict[str, Any]] = []
    val_samples: List[Dict[str, Any]] = []
    seen_hashes: Dict[str, str] = {}

    duplicates_removed = 0
    conflicts_excluded = 0
    incomplete_excluded = 0
    rejected_or_unverified = 0
    excluded_reasons: List[Dict[str, str]] = []

    for row in all_rows:
        if row.validation_status == "rejected":
            rejected_or_unverified += 1
            continue
        if not include_pending and row.validation_status != "validated":
            rejected_or_unverified += 1
            continue
        if row.is_contradictory:
            conflicts_excluded += 1
            excluded_reasons.append({
                "correction_id": row.correction_id,
                "reason": row.conflict_details or "Conflicting label/boundary",
            })
            continue

        excerpt = (row.transcript_excerpt or row.related_transcript or "").strip()
        if not excerpt or row.corrected_value is None:
            incomplete_excluded += 1
            excluded_reasons.append({
                "correction_id": row.correction_id,
                "reason": "Incomplete record (missing transcript excerpt or corrected value)",
            })
            continue

        input_key = hashlib.sha256(
            f"{row.field_name}|{normalize_text(row.language)}|{normalize_text(row.corrected_subject)}|{normalize_text(excerpt[:220])}".encode("utf-8")
        ).hexdigest()
        output_sig = json.dumps(row.corrected_value, sort_keys=True, ensure_ascii=False)

        if input_key in seen_hashes:
            if seen_hashes[input_key] == output_sig:
                duplicates_removed += 1
                continue
            else:
                conflicts_excluded += 1
                excluded_reasons.append({
                    "correction_id": row.correction_id,
                    "reason": "Duplicate normalized input with conflicting corrected value",
                })
                continue
        seen_hashes[input_key] = output_sig

        sample = _to_chatml_sample(row)
        if row.dataset_split == "holdout_validation":
            val_samples.append(sample)
        else:
            train_samples.append(sample)

    # Keep a dedicated validation split if holdout_validation has 0 rows and train has >= 5
    if not val_samples and len(train_samples) >= 5:
        split_at = max(1, int(len(train_samples) * 0.2))
        val_samples = train_samples[-split_at:]
        train_samples = train_samples[:-split_at]

    return {
        "total_corrections_scanned": len(all_rows),
        "train_sample_count": len(train_samples),
        "validation_sample_count": len(val_samples),
        "duplicates_removed": duplicates_removed,
        "conflicts_excluded": conflicts_excluded,
        "incomplete_excluded": incomplete_excluded,
        "rejected_or_unverified_skipped": rejected_or_unverified,
        "ready_for_approval": len(train_samples) > 0,
        "train_samples": train_samples,
        "validation_samples": val_samples,
        "train_preview": train_samples[:max_preview],
        "validation_preview": val_samples[:max(5, max_preview // 2)],
        "excluded_details": excluded_reasons[:25],
        "hardware_check": check_hardware_compatibility(),
    }


def export_approved_lora_dataset(
    db: Session,
    *,
    dataset_name: str,
    approved_by_user: bool,
    include_pending: bool = False,
    notes: str = "",
) -> FineTuningDatasetRecord:
    """
    Export validated JSONL training + holdout validation splits locally after explicit manual approval.
    Never modifies active Qwen3 model weights.
    """
    if not approved_by_user:
        raise ValueError("Manual user approval is required before exporting the fine-tuning dataset.")

    prep = prepare_lora_dataset_preview(db, include_pending=include_pending)
    if prep["train_sample_count"] == 0:
        raise ValueError("No eligible validated, complete, conflict-free training examples available to export.")

    cfg = get_settings()
    prov_cfg = get_active_provider_config(db)
    model_name = prov_cfg.get("llm_model") or "qwen3-4b"
    model_version = prov_cfg.get("processing_params", {}).get("model_version", "qwen3-4b-local-v1")

    ds_uid = generate_dataset_uid()
    out_dir = cfg.training_datasets_dir / ds_uid
    out_dir.mkdir(parents=True, exist_ok=True)

    train_path = out_dir / "train.jsonl"
    val_path = out_dir / "validation.jsonl"
    manifest_path = out_dir / "manifest.json"

    train_lines = [json.dumps(s, ensure_ascii=False) for s in prep["train_samples"]]
    val_lines = [json.dumps(s, ensure_ascii=False) for s in prep["validation_samples"]]
    train_path.write_text("\n".join(train_lines) + "\n", encoding="utf-8")
    val_path.write_text(("\n".join(val_lines) + "\n") if val_lines else "", encoding="utf-8")

    manifest = {
        "dataset_uid": ds_uid,
        "name": dataset_name,
        "base_model_name": model_name,
        "base_model_version": model_version,
        "base_weights_preserved": True,
        "actual_fine_tuning_completed": False,
        "model_weights_modified": False,
        "train_sample_count": prep["train_sample_count"],
        "validation_sample_count": prep["validation_sample_count"],
        "duplicates_removed": prep["duplicates_removed"],
        "conflicts_excluded": prep["conflicts_excluded"],
        "incomplete_excluded": prep["incomplete_excluded"],
        "hardware_check": prep["hardware_check"],
        "notes": notes,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    rec = FineTuningDatasetRecord(
        dataset_uid=ds_uid,
        name=dataset_name or f"EduStamp LoRA Dataset {ds_uid}",
        status="exported",
        approved_by_user=True,
        base_model_name=model_name,
        base_model_version=model_version,
        output_model_version=None,
        actual_fine_tuning_completed=False,
        model_weights_modified=False,
        train_sample_count=prep["train_sample_count"],
        validation_sample_count=prep["validation_sample_count"],
        duplicates_removed=prep["duplicates_removed"],
        conflicts_excluded=prep["conflicts_excluded"],
        incomplete_excluded=prep["incomplete_excluded"],
        train_file_path=str(train_path),
        validation_file_path=str(val_path),
        manifest_path=str(manifest_path),
        hardware_check=prep["hardware_check"],
        notes=notes,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


def trigger_optional_lora_training(db: Session, dataset_id: Optional[int] = None) -> Dict[str, Any]:
    """
    Safety-gated optional offline LoRA launcher. Refuses to run unless hardware check passes
    AND auto_lora_training_enabled / required libraries are present; never replaces active Qwen3 weights.
    """
    hw = check_hardware_compatibility()
    if not hw["can_train_locally"]:
        return {
            "started": False,
            "actual_fine_tuning_completed": False,
            "model_weights_modified": False,
            "status": "blocked_hardware_incompatible",
            "reason": " ; ".join(hw["blockers"]),
            "hardware_check": hw,
            "message": (
                "Local LoRA training did NOT run because this computer does not meet safe Qwen3 4B fine-tuning requirements. "
                "Your active Qwen3 weights remain completely unchanged. Export the approved JSONL dataset for future training on suitable CUDA GPU hardware."
            ),
        }

    # Even on capable hardware, keep base weights preserved and require explicit offline training runner configuration
    return {
        "started": False,
        "actual_fine_tuning_completed": False,
        "model_weights_modified": False,
        "status": "ready_for_offline_runner",
        "hardware_check": hw,
        "message": (
            "Hardware passed checks. Exported JSONL dataset and base model version are ready for an external offline PEFT/LoRA adapter script "
            "(adapter output will be saved to a new versioned directory without modifying the active LM Studio Qwen3 model)."
        ),
    }
