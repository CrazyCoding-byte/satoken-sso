from pydantic import BaseModel, Field

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    thread_id: str | None = None

class ConfirmRequest(BaseModel):
    thread_id: str
    decision: str = "reject"