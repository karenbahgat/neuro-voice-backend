from fastapi import APIRouter, Depends, HTTPException

from app.database import get_connection
from app.routers.auth import get_current_user

router = APIRouter(
    prefix="",
    tags=["History"]
)


def get_patient_for_user(cursor, user_id: int, patient_id: int):
    return cursor.execute(
        """
        SELECT *
        FROM patients
        WHERE user_id = ? AND patient_id = ?
        """,
        (user_id, patient_id)
    ).fetchone()


def split_datetime_parts(date_time_value: str):
    if not date_time_value:
        return "", ""

    parts = date_time_value.split(" ", 1)
    if len(parts) == 2:
        return parts[0], parts[1]

    return date_time_value, ""


@router.get("/history/diagnosis/{patient_id}")
def get_diagnosis_history(
    patient_id: int,
    current_user: dict = Depends(get_current_user)
):
    user_id = current_user["user_id"]

    conn = get_connection()
    cursor = conn.cursor()

    patient = get_patient_for_user(cursor, user_id, patient_id)

    if not patient:
        conn.close()
        raise HTTPException(status_code=404, detail="Patient not found")

    rows = cursor.execute(
        """
        SELECT *
        FROM diagnosis_results
        WHERE user_id = ? AND patient_id = ?
        ORDER BY id DESC
        """,
        (user_id, patient_id)
    ).fetchall()

    conn.close()

    diagnosis_results = []

    for row in rows:
        diagnosis_results.append({
            "id": row["id"],
            "user_id": row["user_id"],
            "patient_id": row["patient_id"],
            "result": row["result"],
            "confidence": row["confidence"],
            "confidence_percent": round(row["confidence"] * 100, 2),
            "date_time": row["date_time"]
        })

    return {
        "user": current_user,
        "patient_id": patient_id,
        "diagnosis_history": diagnosis_results
    }


@router.get("/history/rehabilitation/{patient_id}")
def get_rehab_history(
    patient_id: int,
    current_user: dict = Depends(get_current_user)
):
    user_id = current_user["user_id"]

    conn = get_connection()
    cursor = conn.cursor()

    patient = get_patient_for_user(cursor, user_id, patient_id)

    if not patient:
        conn.close()
        raise HTTPException(status_code=404, detail="Patient not found")

    rows = cursor.execute(
        """
        SELECT *
        FROM rehab_history
        WHERE user_id = ? AND patient_id = ?
        ORDER BY id DESC
        """,
        (user_id, patient_id)
    ).fetchall()

    conn.close()

    rehab_results = []

    for row in rows:
        rehab_results.append({
            "id": row["id"],
            "user_id": row["user_id"],
            "patient_id": row["patient_id"],
            "reference_name": row["reference_name"],
            "reference_file": row["reference_file"],
            "recorded_file": row["recorded_file"],
            "similarity": row["similarity"],
            "similarity_percent": round(row["similarity"] * 100, 2),
            "improvement": row["improvement"],
            "improvement_percent": round(row["improvement"] * 100, 2),
            "attempt_number": row["attempt_number"],
            "created_at": row["created_at"]
        })

    return {
        "user": current_user,
        "patient_id": patient_id,
        "rehab_history": rehab_results
    }


@router.get("/history/all/{patient_id}")
def get_all_history(
    patient_id: int,
    current_user: dict = Depends(get_current_user)
):
    user_id = current_user["user_id"]

    conn = get_connection()
    cursor = conn.cursor()

    patient = get_patient_for_user(cursor, user_id, patient_id)

    if not patient:
        conn.close()
        raise HTTPException(status_code=404, detail="Patient not found")

    diagnosis_rows = cursor.execute(
        """
        SELECT *
        FROM diagnosis_results
        WHERE user_id = ? AND patient_id = ?
        ORDER BY id DESC
        """,
        (user_id, patient_id)
    ).fetchall()

    rehab_rows = cursor.execute(
        """
        SELECT *
        FROM rehab_history
        WHERE user_id = ? AND patient_id = ?
        ORDER BY id DESC
        """,
        (user_id, patient_id)
    ).fetchall()

    conn.close()

    diagnosis_results = []
    for row in diagnosis_rows:
        diagnosis_results.append({
            "id": row["id"],
            "user_id": row["user_id"],
            "patient_id": row["patient_id"],
            "result": row["result"],
            "confidence": row["confidence"],
            "confidence_percent": round(row["confidence"] * 100, 2),
            "date_time": row["date_time"]
        })

    rehab_results = []
    for row in rehab_rows:
        rehab_results.append({
            "id": row["id"],
            "user_id": row["user_id"],
            "patient_id": row["patient_id"],
            "reference_name": row["reference_name"],
            "reference_file": row["reference_file"],
            "recorded_file": row["recorded_file"],
            "similarity": row["similarity"],
            "similarity_percent": round(row["similarity"] * 100, 2),
            "improvement": row["improvement"],
            "improvement_percent": round(row["improvement"] * 100, 2),
            "attempt_number": row["attempt_number"],
            "created_at": row["created_at"]
        })

    return {
        "user": current_user,
        "patient_id": patient_id,
        "diagnosis_history": diagnosis_results,
        "rehab_history": rehab_results
    }


@router.get("/diagnosis-summary")
def get_diagnosis_summary(
    current_user: dict = Depends(get_current_user)
):
    user_id = current_user["user_id"]

    conn = get_connection()
    cursor = conn.cursor()

    total_patients_row = cursor.execute(
        """
        SELECT COUNT(DISTINCT patient_id) AS total_patients
        FROM diagnosis_results
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()

    rows = cursor.execute(
        """
        SELECT
            d.patient_id,
            p.name,
            d.result,
            d.confidence,
            d.date_time
        FROM diagnosis_results d
        JOIN patients p
            ON d.user_id = p.user_id
           AND d.patient_id = p.patient_id
        WHERE d.user_id = ?
        ORDER BY d.date_time DESC
        """,
        (user_id,)
    ).fetchall()

    conn.close()

    summary_list = []

    for row in rows:
        date_part, time_part = split_datetime_parts(row["date_time"])

        summary_list.append({
            "patient_id": row["patient_id"],
            "name": row["name"],
            "result": row["result"],
            "confidence": row["confidence"],
            "confidence_percent": round(row["confidence"] * 100, 2),
            "date": date_part,
            "time": time_part,
            "date_time": row["date_time"]
        })

    return {
        "user": current_user,
        "total_patients": total_patients_row["total_patients"] if total_patients_row else 0,
        "diagnosis_summary": summary_list
    }
