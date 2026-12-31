# # # =======================
# # # Project : BeeScout Repository
# # # Author  : Alamanda Team
# # # File    : app/model/users.py
# # # Function: BaseModel Data Contract - User creation
# # # =======================

from pydantic import BaseModel, EmailStr, Field, StrictStr
from typing import List, Optional, Union
import datetime
from email_validator import validate_email, EmailNotValidError

# # # ----------------------- Model Hierarchy
# # # CreateUser
# # # ----------------------- Model Hierarchy

# Model untuk data user lengkap
class UserCreate(BaseModel):
    username: str
    name: str
    password: str
    group_access: str
    data_domain: str
    is_active: bool
    import_sample_contracts: bool = False
    import_catalog_rules: bool = False


# Bootstrap request untuk /setup — root selalu di domain 'root' & role 'root',
# jadi field group_access/data_domain/is_active sengaja tidak diekspos (#84).
class SetupRequest(BaseModel):
    username: str
    name: str
    password: str
    import_sample_contracts: bool = False
    import_catalog_rules: bool = False


# Payload login — tipe salah, kosong, atau field hilang ditolak 422.
class LoginRequest(BaseModel):
    username: StrictStr = Field(..., min_length=1, max_length=128)
    password: StrictStr = Field(..., min_length=1, max_length=1024)


class SakeyLoginRequest(BaseModel):
    client_id: StrictStr = Field(..., min_length=1, max_length=128)
    private_key: StrictStr = Field(..., min_length=1, max_length=4096)


# Payload verifikasi token user untuk aplikasi luar (#146).
class TokenVerifyRequest(BaseModel):
    token: StrictStr = Field(..., min_length=1, max_length=8192)
