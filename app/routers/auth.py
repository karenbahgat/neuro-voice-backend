from fastapi import APIRouter, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr
import secrets
import hashlib

from app.database import get_connection, get_current_datetime

router = APIRouter(
    tags=["Authentication"]
)

security = HTTPBearer()


class SignUpRequest(BaseModel):
    email: EmailStr
    password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


def hash_password(password: str):
    salt = secrets.token_hex(16)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100000
    ).hex()

    return f"{salt}${password_hash}"


def verify_password(password: str, stored_password: str):
    try:
        salt, saved_hash = stored_password.split("$")

        password_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            100000
        ).hex()

        return password_hash == saved_hash

    except Exception:
        return False


def save_token(user_id: int):
    token = secrets.token_hex(32)

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        INSERT INTO tokens (user_id, token, created_at)
        VALUES (?, ?, ?)
        """,
        (user_id, token, get_current_datetime())
    )

    conn.commit()
    conn.close()

    return token


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    token = credentials.credentials

    conn = get_connection()
    cursor = conn.cursor()

    token_row = cursor.execute(
        "SELECT * FROM tokens WHERE token = ?",
        (token,)
    ).fetchone()

    if not token_row:
        conn.close()
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    user = cursor.execute(
        "SELECT user_id, email, created_at FROM users WHERE user_id = ?",
        (token_row["user_id"],)
    ).fetchone()

    conn.close()

    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    return {
        "user_id": user["user_id"],
        "email": user["email"],
        "created_at": user["created_at"]
    }


@router.post("/signup")
def signup(user: SignUpRequest):
    email = user.email.lower().strip()

    if len(user.password) < 8:
        raise HTTPException(
            status_code=400,
            detail="Password must be at least 8 characters."
        )

    conn = get_connection()
    cursor = conn.cursor()

    existing_user = cursor.execute(
        "SELECT * FROM users WHERE email = ?",
        (email,)
    ).fetchone()

    if existing_user:
        conn.close()
        raise HTTPException(status_code=400, detail="Email already exists")

    password_hash = hash_password(user.password)

    cursor.execute(
        """
        INSERT INTO users (email, password_hash, created_at)
        VALUES (?, ?, ?)
        """,
        (email, password_hash, get_current_datetime())
    )

    conn.commit()
    user_id = cursor.lastrowid
    conn.close()

    token = save_token(user_id)

    return {
        "message": "User created successfully",
        "user_id": user_id,
        "email": email,
        "access_token": token,
        "token_type": "bearer"
    }


@router.post("/login")
def login(user: LoginRequest):
    email = user.email.lower().strip()

    conn = get_connection()
    cursor = conn.cursor()

    db_user = cursor.execute(
        "SELECT * FROM users WHERE email = ?",
        (email,)
    ).fetchone()

    conn.close()

    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    if not verify_password(user.password, db_user["password_hash"]):
        raise HTTPException(status_code=401, detail="Wrong password")

    token = save_token(db_user["user_id"])

    return {
        "message": "Login successful",
        "user_id": db_user["user_id"],
        "email": email,
        "access_token": token,
        "token_type": "bearer"
    }


@router.get("/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return current_user
