from enum import Enum
from pathlib import Path
import shutil
import uuid

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends

from app.audio_processing import extract_audio_features
from app.model_service import predict_from_features
from app.database import get_connection, get_current_datetime
from app.routers.auth import get_current_user

router = APIRouter(
    prefix="/diagnosis",
    tags=["Diagnosis"]
)

UPLOAD_DIR = Path("uploaded_audio")
UPLOAD_DIR.mkdir(exist_ok=True)


class AudioSource(str, Enum):
    upload = "upload"
    record = "record"


@router.post("")
async def analyze_audio(
    patient_id: int = Form(...),
    source: AudioSource = Form(...),
    audio: UploadFile = File(...),
    current_user: dict = Depends(get_current_user)
):
    if not audio.filename:
        raise HTTPException(status_code=400, detail="Audio file is required")

    user_id = current_user["user_id"]

    conn = get_connection()
    cursor = conn.cursor()

    patient = cursor.execute(
        """
        SELECT *
        FROM patients
        WHERE user_id = ? AND patient_id = ?
        """,
        (user_id, patient_id)
    ).fetchone()

    if not patient:
        conn.close()
        raise HTTPException(status_code=404, detail="Patient not found")

    saved_file_name = f"{uuid.uuid4()}"
    saved_path = UPLOAD_DIR / saved_file_name

    with open(saved_path, "wb") as buffer:
        shutil.copyfileobj(audio.file, buffer)

    try:
        features = extract_audio_features(str(saved_path))
        prediction = predict_from_features(features)
    except Exception as e:
        conn.close()
        raise HTTPException(
            status_code=500,
            detail=f"Error while processing audio: {str(e)}"
        )

    raw_result = prediction["result"]
    result = "Healthy" if raw_result.lower() == "healthy" else "Parkinson"

    confidence = round(prediction["confidence"], 4)
    prob_healthy = round(prediction["prob_healthy"], 4)
    prob_parkinson = round(prediction["prob_parkinson"], 4)
    date_time = get_current_datetime()

    cursor.execute(
        """
        INSERT INTO diagnosis_results (
            user_id,
            patient_id,
            result,
            confidence,
            date_time
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            user_id,
            patient_id,
            result,
            confidence,
            date_time
        )
    )

    conn.commit()
    conn.close()

    return {
        "user": current_user,
        "patient_id": patient_id,
        "source": source.value,
        "file_name": audio.filename,
        "result": result,
        "confidence": confidence,
        "confidence_percent": round(confidence * 100, 2),
        "prob_healthy": prob_healthy,
        "prob_healthy_percent": round(prob_healthy * 100, 2),
        "prob_parkinson": prob_parkinson,
        "prob_parkinson_percent": round(prob_parkinson * 100, 2),
        "date_time": date_time
    }
