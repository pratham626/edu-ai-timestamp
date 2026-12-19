"""Generate sample CSV import, Excel import, 50-video ground-truth dataset, and sample 3-sheet Excel output."""
import json
from pathlib import Path
import sys
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.database import Base
from app.models import AnalysisReport, ProcessingJob, Topic, Video
from app.services.exports.exporter import export_excel_workbook

SAMPLES_DIR = ROOT / "samples"
SAMPLES_DIR.mkdir(parents=True, exist_ok=True)


def main():
    # 1. Sample CSV & Excel import files
    import_rows = [
        {
            "Video ID": "EDU-1001",
            "Video Filename": "Class8_Science_Photosynthesis.mp4",
            "Class": "Class 8",
            "Subject": "Science",
            "Chapter": "Crop Production & Photosynthesis",
            "Language": "en",
            "Video Duration": "10:15",
        },
        {
            "Video ID": "EDU-1002",
            "Video Filename": "Class10_Math_QuadraticEquations_HI.mp4",
            "Class": "Class 10",
            "Subject": "Mathematics",
            "Chapter": "Quadratic Equations",
            "Language": "hi",
            "Video Duration": "12:04",
        },
        {
            "Video ID": "EDU-1003",
            "Video Filename": "Class9_Physics_LawsOfMotion_Hinglish.mkv",
            "Class": "Class 9",
            "Subject": "Physics",
            "Chapter": "Force and Laws of Motion",
            "Language": "hi-en",
            "Video Duration": "08:42",
        },
        {
            "Video ID": "EDU-1004",
            "Video Filename": "Class7_Biology_NutritionInPlants.mov",
            "Class": "Class 7",
            "Subject": "Biology",
            "Chapter": "Nutrition in Plants",
            "Language": "en",
            "Video Duration": "05:30",
        },
    ]
    df_import = pd.DataFrame(import_rows)
    df_import.to_csv(SAMPLES_DIR / "sample_videos_import.csv", index=False)
    df_import.to_excel(SAMPLES_DIR / "sample_videos_import.xlsx", index=False)

    # 2. Sample 50-video ground-truth manifest covering all edge cases
    scenarios = ["no_intro", "long_intro", "animated_intro", "direct_teaching", "no_spoken_outro"]
    languages = ["en", "hi", "hi-en"]
    subjects = ["Science", "Mathematics", "Physics", "Chemistry", "Biology", "History"]
    gt_items = []
    for i in range(1, 51):
        scen = scenarios[(i - 1) % len(scenarios)]
        dur = 300.0 + ((i * 37) % 420)
        if scen in ("no_intro", "direct_teaching"):
            intro_s, intro_e = None, None
            main_s = 0.0
        elif scen == "long_intro":
            intro_s, intro_e = 0.0, 58.0
            main_s = 58.0
        else:
            intro_s, intro_e = 0.0, 19.0
            main_s = 19.0

        if scen == "no_spoken_outro":
            outro_s, outro_e = None, None
            main_e = float(dur)
        else:
            outro_s, outro_e = float(dur - 28.0), float(dur)
            main_e = outro_s

        mid = round((main_s + main_e) / 2.0, 1)
        gt_items.append({
            "external_id": f"EVAL-{i:03d}",
            "filename": f"eval_video_{i:03d}.mp4",
            "language": languages[(i - 1) % len(languages)],
            "subject": subjects[(i - 1) % len(subjects)],
            "duration_seconds": float(dur),
            "scenario": scen,
            "intro_start": intro_s,
            "intro_end": intro_e,
            "main_content_start": main_s,
            "main_content_end": main_e,
            "outro_start": outro_s,
            "outro_end": outro_e,
            "topics": [
                {"title": "Core Concept & Definition", "start_time": main_s, "end_time": mid},
                {"title": "Worked Examples & Applications", "start_time": mid, "end_time": main_e},
            ],
        })

    (SAMPLES_DIR / "sample_ground_truth_50.json").write_text(
        json.dumps(gt_items, indent=2),
        encoding="utf-8",
    )

    # 3. Generate sample 3-sheet Excel output using our real exporter on an in-memory SQLite DB
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        v1 = Video(
            video_uid="VID-SAMPLE001",
            external_id="EDU-1001",
            filename="Class8_Science_Photosynthesis.mp4",
            title="Class 8 Science - Photosynthesis",
            storage_path="/storage/videos/Class8_Science_Photosynthesis.mp4",
            class_name="Class 8",
            subject="Science",
            chapter="Photosynthesis",
            language="en",
            duration_seconds=615.0,
            processing_status="completed",
            review_status="approved",
            requires_review=False,
        )
        db.add(v1)
        db.flush()
        db.add(AnalysisReport(
            video_id=v1.id,
            intro_start=0.0,
            intro_end=42.0,
            intro_duration=42.0,
            main_content_start=42.0,
            main_content_end=580.0,
            main_content_duration=538.0,
            outro_start=580.0,
            outro_end=615.0,
            outro_duration=35.0,
            effective_intro_start=0.0,
            effective_intro_end=42.0,
            effective_intro_duration=42.0,
            effective_main_start=42.0,
            effective_main_end=580.0,
            effective_main_duration=538.0,
            effective_outro_start=580.0,
            effective_outro_end=615.0,
            effective_outro_duration=35.0,
            overall_confidence=0.91,
            requires_manual_review=False,
        ))
        for idx, (title, s, e, desc) in enumerate([
            ("Definition of Photosynthesis", 42.0, 135.0, "Explanation of how autotrophs convert light energy."),
            ("Requirements for Photosynthesis", 135.0, 270.0, "Sunlight, water, carbon dioxide, and chlorophyll."),
            ("Role of Chlorophyll", 270.0, 440.0, "Chloroplast structure and light absorption."),
            ("Process of Photosynthesis", 440.0, 580.0, "Light-dependent and Calvin cycle overview."),
        ], start=1):
            db.add(Topic(video_id=v1.id, topic_number=idx, title=title, start_time=s, end_time=e, duration=e - s, description=desc))
        db.add(ProcessingJob(video_id=v1.id, status="completed", current_stage="completed", progress_percent=100.0, processing_time_seconds=18.4))
        db.commit()

        buf = export_excel_workbook(db, mode="completed")
        (SAMPLES_DIR / "sample_export_output.xlsx").write_bytes(buf.read())
    finally:
        db.close()

    print("Sample datasets generated in", SAMPLES_DIR)


if __name__ == "__main__":
    main()
