from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class UserOut(BaseModel):
    id: str
    email: EmailStr
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ResultFile(BaseModel):
    name: str
    size: int


class BatchOut(BaseModel):
    id: str
    name: str
    status: str
    image_count: int
    result_files: list[ResultFile] = []
    error: str | None = None
    created_at: datetime
    updated_at: datetime
