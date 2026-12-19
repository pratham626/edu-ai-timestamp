import json
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.schemas.evaluation import EvaluationRequest
from app.services.evaluation.evaluator import evaluate_predictions

router = APIRouter(prefix="/evaluation", tags=["Accuracy Evaluation"])


@router.post("/run")
def run_accuracy_evaluation(payload: EvaluationRequest, db: Session = Depends(get_db)):
    return evaluate_predictions(
        db=db,
        ground_truth=payload.ground_truth,
        tolerance_seconds=payload.tolerance_seconds,
        use_database_predictions=payload.use_database_predictions,
        predictions=payload.predictions,
    )


@router.get("/sample-dataset")
def get_sample_ground_truth_dataset():
    sample_path = Path(__file__).resolve().parents[4] / "samples" / "sample_ground_truth_50.json"
    if not sample_path.exists():
        raise HTTPException(status_code=404, detail="Sample 50-video ground truth file not found.")
    return json.loads(sample_path.read_text(encoding="utf-8"))
