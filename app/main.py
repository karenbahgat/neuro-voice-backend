from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import auth, patients, diagnosis, history, rehabilitation
from app.database import create_tables

app = FastAPI()

create_tables()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(patients.router)
app.include_router(diagnosis.router)
app.include_router(history.router)
app.include_router(rehabilitation.router)


@app.get("/")
def home():
    return {"message": "Backend is running"}
