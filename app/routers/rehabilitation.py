from pathlib import Path
import shutil
import uuid
import mimetypes

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends
from fastapi.responses import FileResponse

from app.database import get_connection, get_current_datetime
from app.audio_processing import extract_audio_features
from app.model_service import predict_from_features
from app.routers.auth import get_current_user

router = APIRouter(
    prefix="/rehabilitation",
    tags=["Rehabilitation"]
)

REFERENCE_DIR = Path("uploaded_audio/reference")
RECORDED_DIR = Path("uploaded_audio/rehabilitation")

REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
RECORDED_DIR.mkdir(parents=True, exist_ok=True)


def save_uploaded_file(upload_file: UploadFile, folder: Path):
    saved_file_name = f"{uuid.uuid4()}"
    saved_path = folder / saved_file_name

    with open(saved_path, "wb") as buffer:
        shutil.copyfileobj(upload_file.file, buffer)

    return saved_path


@router.post("/reference/upload")
async def upload_reference_audio(
    reference_name: str = Form(...),
    reference_audio: UploadFile = File(...),
    current_user: dict = Depends(get_current_user)
):
    if not reference_audio.filename:
        raise HTTPException(status_code=400, detail="Reference audio is required")

    conn = get_connection()
    cursor = conn.cursor()

    existing_reference = cursor.execute(
        "SELECT * FROM reference_audio WHERE reference_name = ?",
        (reference_name,)
    ).fetchone()

    if existing_reference:
        conn.close()
        raise HTTPException(
            status_code=400,
            detail="Reference name already exists"
        )

    saved_reference_path = save_uploaded_file(reference_audio, REFERENCE_DIR)
    created_at = get_current_datetime()

    cursor.execute(
        """
        INSERT INTO reference_audio (
            reference_name,
            file_name,
            file_path,
            created_at
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            reference_name,
            reference_audio.filename,
            str(saved_reference_path),
            created_at
        )
    )

    conn.commit()
    reference_id = cursor.lastrowid
    conn.close()

    return {
        "message": "Reference audio uploaded successfully",
        "user": current_user,
        "reference": {
            "id": reference_id,
            "reference_name": reference_name,
            "file_name": reference_audio.filename,
            "file_path": str(saved_reference_path),
            "created_at": created_at
        }
    }


@router.get("/reference")
def get_all_reference_audio(
    current_user: dict = Depends(get_current_user)
):
    conn = get_connection()
    cursor = conn.cursor()

    rows = cursor.execute(
        "SELECT * FROM reference_audio ORDER BY id DESC"
    ).fetchall()

    conn.close()

    references = []

    for row in rows:
        references.append({
            "id": row["id"],
            "reference_name": row["reference_name"],
            "file_name": row["file_name"],
            "file_path": row["file_path"],
            "created_at": row["created_at"]
        })

    return {
        "user": current_user,
        "references": references
    }


@router.get("/reference/{reference_id}/audio")
def play_reference_audio(
    reference_id: int,
    current_user: dict = Depends(get_current_user)
):
    conn = get_connection()
    cursor = conn.cursor()

    reference = cursor.execute(
        "SELECT * FROM reference_audio WHERE id = ?",
        (reference_id,)
    ).fetchone()

    conn.close()

    if not reference:
        raise HTTPException(status_code=404, detail="Reference audio not found")

    file_path = Path(reference["file_path"])

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Reference audio file not found")

    media_type, _ = mimetypes.guess_type(reference["file_name"])

    return FileResponse(
        path=str(file_path),
        media_type=media_type or "application/octet-stream",
        filename=reference["file_name"]
    )


@router.post("/attempt")
async def rehab_attempt(
    patient_id: int = Form(...),
    reference_name: str = Form(...),
    recorded_audio: UploadFile = File(...),
    current_user: dict = Depends(get_current_user)
):
    if not recorded_audio.filename:
        raise HTTPException(status_code=400, detail="Recorded audio is required")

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

    reference = cursor.execute(
        "SELECT * FROM reference_audio WHERE reference_name = ?",
        (reference_name,)
    ).fetchone()

    if not reference:
        conn.close()
        raise HTTPException(status_code=404, detail="Reference audio not found")

    saved_recorded_path = save_uploaded_file(recorded_audio, RECORDED_DIR)

    try:
        features = extract_audio_features(str(saved_recorded_path))
        prediction = predict_from_features(features)

        healthy_score = round(prediction["prob_healthy"], 4)
        prob_parkinson = round(prediction["prob_parkinson"], 4)
        raw_result = prediction["result"]
        result = "Healthy" if raw_result.lower() == "healthy" else "Parkinson"

    except Exception as e:
        conn.close()
        raise HTTPException(
            status_code=500,
            detail=f"Error while processing rehabilitation audio: {str(e)}"
        )

    last_attempt = cursor.execute(
        """
        SELECT *
        FROM rehab_history
        WHERE user_id = ? AND patient_id = ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (user_id, patient_id)
    ).fetchone()

    if last_attempt:
        improvement = round(healthy_score - last_attempt["similarity"], 4)
        attempt_number = last_attempt["attempt_number"] + 1
    else:
        improvement = 0
        attempt_number = 1

    created_at = get_current_datetime()

    cursor.execute(
        """
        INSERT INTO rehab_history (
            user_id,
            patient_id,
            reference_name,
            reference_file,
            recorded_file,
            similarity,
            improvement,
            attempt_number,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            patient_id,
            reference_name,
            reference["file_path"],
            str(saved_recorded_path),
            healthy_score,
            improvement,
            attempt_number,
            created_at
        )
    )

    conn.commit()
    conn.close()

    return {
        "user": current_user,
        "patient_id": patient_id,
        "reference_name": reference_name,
        "reference_file": reference["file_path"],
        "recorded_file": str(saved_recorded_path),
        "result": result,
        "healthy_score": healthy_score,
        "healthy_score_percent": round(healthy_score * 100, 2),
        "prob_parkinson": prob_parkinson,
        "prob_parkinson_percent": round(prob_parkinson * 100, 2),
        "improvement": improvement,
        "improvement_percent": round(improvement * 100, 2),
        "attempt_number": attempt_number,
        "created_at": created_at
    }
