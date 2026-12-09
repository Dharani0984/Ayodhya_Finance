from pydantic import BaseModel


class Login(BaseModel):
    identifier: str
    password: str
