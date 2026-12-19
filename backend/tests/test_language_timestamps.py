from io import BytesIO
import openpyxl
from app.models import AnalysisReport, Topic, Transcript, Video
from app.services.ai.language_utils import (
    DEVANAGARI_RE,
    contains_urdu_script,
    detect_spoken_language,
    get_localized_section_labels,
    roman_hindi_to_devanagari,
    sanitize_no_urdu_script,
)
from app.services.ai.llm_classifier import generate_topics_from_segments


def test_language_detection_hindi_english_hinglish_and_no_urdu():
    hi_segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 5.0, "text": "warg nikatta se sambandhit guno ke samoha jiske guno mein nishchit samanta hoti hai"},
        {"segment_index": 1, "start_time": 5.0, "end_time": 12.0, "text": "udaharan ke liye jeev vigyan mein sangha ka sthan"},
    ]
    assert detect_spoken_language(hi_segs, whisper_lang="ur") == "Hindi"

    en_segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 10.0, "text": "Welcome to today's lesson on photosynthesis. Plants convert light energy into food."},
    ]
    assert detect_spoken_language(en_segs, whisper_lang="en") == "English"

    hinglish_segs = [
        {"segment_index": 0, "start_time": 0.0, "end_time": 10.0, "text": "Hello students, aaj hum dekhenge ki Newton's law of motion kya hota hai and how force works."},
    ]
    assert detect_spoken_language(hinglish_segs, whisper_lang="en") == "Hinglish"

    # Zero Urdu script guarantee
    urdu_sample = "نکتتا سے سمبندھت گنوں کے سموھ"
    assert contains_urdu_script(urdu_sample) is True
    cleaned = sanitize_no_urdu_script(urdu_sample)
    assert contains_urdu_script(cleaned) is False

    # Devanagari output for Hindi topics
    deva = roman_hindi_to_devanagari("warg nikatta se sambandhit guno ke samoha")
    assert DEVANAGARI_RE.search(deva)
    assert contains_urdu_script(deva) is False


def test_hindi_and_english_topic_and_section_labels():
    hi_labels = get_localized_section_labels("Hindi")
    assert hi_labels["intro"] == "परिचय"
    assert hi_labels["main_content"] == "मुख्य विषय"
    assert hi_labels["outro"] == "निष्कर्ष"

    en_labels = get_localized_section_labels("English")
    assert en_labels["intro"] == "Introduction"
    assert en_labels["main_content"] == "Main Content"
    assert en_labels["outro"] == "Conclusion"

    hi_topics = generate_topics_from_segments(
        main_segments=[
            {"segment_index": 0, "start_time": 0.0, "end_time": 30.0, "text": "warg nikatta se sambandhit guno ke samoha", "classification_label": "main_explanation"},
        ],
        main_start=0.0,
        main_end=30.0,
        video_metadata={"title": "Biology", "detected_language": "Hindi"},
        provider="rule_based",
    )
    assert len(hi_topics) == 1
    assert hi_topics[0]["title"].startswith("विषय 1:")
    assert DEVANAGARI_RE.search(hi_topics[0]["title"])
    assert contains_urdu_script(hi_topics[0]["title"]) is False


def test_excel_marks_not_present_when_no_intro_or_outro(client, test_db):
    v = Video(
        video_uid="VID-NO-INTRO",
        filename="direct_hindi.mp4",
        title="सीधा शिक्षण वीडियो",
        storage_path="/tmp/direct_hindi.mp4",
        language="Hindi",
        duration_seconds=120.0,
        processing_status="completed",
        review_status="requires_review",
        requires_review=True,
    )
    test_db.add(v)
    test_db.flush()
    test_db.add(Transcript(video_id=v.id, provider="faster-whisper (cpu)", model_name="base", detected_language="Hindi", full_text="वर्ग की परिभाषा", word_count=3))
    test_db.add(AnalysisReport(
        video_id=v.id,
        intro_start=None, intro_end=None, intro_duration=0.0,
        main_content_start=0.0, main_content_end=120.0, main_content_duration=120.0,
        outro_start=None, outro_end=None, outro_duration=0.0,
        effective_intro_start=None, effective_intro_end=None, effective_intro_duration=0.0,
        effective_main_start=0.0, effective_main_end=120.0, effective_main_duration=120.0,
        effective_outro_start=None, effective_outro_end=None, effective_outro_duration=0.0,
        overall_confidence=0.75,
        requires_manual_review=True,
    ))
    test_db.add(Topic(video_id=v.id, topic_number=1, title="विषय 1: वर्ग की परिभाषा", start_time=0.0, end_time=120.0, duration=120.0, description="वर्ग का विवरण"))
    test_db.commit()

    rx = client.get("/api/v1/exports/excel?mode=completed")
    assert rx.status_code == 200
    wb = openpyxl.load_workbook(BytesIO(rx.content))
    ws1 = wb["Video Summary"]
    headers = {c.value: idx + 1 for idx, c in enumerate(ws1[1])}
    assert ws1.cell(row=2, column=headers["Detected Language"]).value == "Hindi"
    assert ws1.cell(row=2, column=headers["Intro Start"]).value == "Not Present"
    assert ws1.cell(row=2, column=headers["Intro End"]).value == "Not Present"
    assert ws1.cell(row=2, column=headers["Intro Duration"]).value == "Not Present"
    assert ws1.cell(row=2, column=headers["Outro Start"]).value == "Not Present"
    assert ws1.cell(row=2, column=headers["Outro End"]).value == "Not Present"
    assert ws1.cell(row=2, column=headers["Outro Duration"]).value == "Not Present"

    ryt = client.get(f"/api/v1/exports/videos/{v.id}/youtube")
    assert ryt.status_code == 200
    assert "विषय 1: वर्ग की परिभाषा" in ryt.text
    assert "परिचय" not in ryt.text
