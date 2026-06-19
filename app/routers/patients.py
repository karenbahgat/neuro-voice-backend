from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from app.database import get_connection, get_current_datetime
from app.routers.auth import get_current_user

router = APIRouter(
    tags=["Patients"]
)


class PatientCreate(BaseModel):
    name: str
    age: int
    gender: str
    phone: str
    national_id: str


def is_valid_phone(phone: str) -> bool:
    return (
        len(phone) == 11
        and phone.isdigit()
        and phone.startswith(("010", "011", "012", "015"))
    )


def is_valid_national_id(national_id: str) -> bool:
    return len(national_id) == 14 and national_id.isdigit()


def patient_to_dict(row):
    return {
        "user_id": row["user_id"],
        "patient_id": row["patient_id"],
        "name": row["name"],
        "age": row["age"],
        "gender": row["gender"],
        "phone": row["phone"],
        "national_id": row["national_id"],
        "created_at": row["created_at"]
    }


@router.post("/add-patient")
def add_patient(
    patient: PatientCreate,
    current_user: dict = Depends(get_current_user)
):
    name = patient.name.strip()
    gender = patient.gender.strip().lower()
    phone = patient.phone.strip()
    national_id = patient.national_id.strip()
    user_id = current_user["user_id"]

    if not name:
        raise HTTPException(status_code=400, detail="Patient name is required")

    if patient.age <= 0:
        raise HTTPException(status_code=400, detail="Age must be greater than 0")

    if gender not in ["male", "female"]:
        raise HTTPException(status_code=400, detail="Gender must be male or female")

    if not is_valid_phone(phone):
        raise HTTPException(
            status_code=400,
            detail="Phone number must be 11 digits and start with 010, 011, 012, or 015"
        )

    if not is_valid_national_id(national_id):
        raise HTTPException(
            status_code=400,
            detail="National ID must be exactly 14 digits"
        )

    conn = get_connection()
    cursor = conn.cursor()

    existing_patient = cursor.execute(
        """
        SELECT *
        FROM patients
        WHERE user_id = ? AND national_id = ?
        """,
        (user_id, national_id)
    ).fetchone()

    if existing_patient:
        conn.close()
        raise HTTPException(
            status_code=400,
            detail="Patient already exists with this national ID"
        )

    max_patient_row = cursor.execute(
        """
        SELECT MAX(patient_id) AS max_patient_id
        FROM patients
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()

    next_patient_id = (max_patient_row["max_patient_id"] or 0) + 1

    cursor.execute(
        """
        INSERT INTO patients (
            user_id,
            patient_id,
            name,
            age,
            gender,
            phone,
            national_id,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            next_patient_id,
            name,
            patient.age,
            gender,
            phone,
            national_id,
            get_current_datetime()
        )
    )

    conn.commit()

    new_patient = cursor.execute(
        """
        SELECT *
        FROM patients
        WHERE user_id = ? AND patient_id = ?
        """,
        (user_id, next_patient_id)
    ).fetchone()

    conn.close()

    return {
        "message": "Patient added successfully",
        "user": current_user,
        "patient": patient_to_dict(new_patient)
    }


@router.get("/get-patient/{patient_id}")
def search_patient(
    patient_id: int,
    current_user: dict = Depends(get_current_user)
):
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

    conn.close()

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    return {
        "user": current_user,
        "patient": patient_to_dict(patient)
    }

