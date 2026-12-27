from typing import List, Literal, Optional
from pydantic import BaseModel, EmailStr, Field, field_validator

from backend.app.guardrails.normalizers import normalize_allergens, normalize_city

DietType = Literal["veg", "nonveg", "jain", "eggetarian"]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)
    name: str = Field(default="Foodie", min_length=1, max_length=120)
    address: str = Field(default="", max_length=255)
    city: str = Field(default="Bengaluru", max_length=64)
    diet: DietType = "veg"
    allergens: List[str] = Field(default_factory=list)
    default_budget: int = Field(default=500, ge=50, le=50000)

    @field_validator("allergens")
    @classmethod
    def norm_allergens(cls, v: List[str]) -> List[str]:
        return normalize_allergens(v)

    @field_validator("city")
    @classmethod
    def norm_city(cls, v: str) -> str:
        return normalize_city(v)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ProfileResponse(BaseModel):
    user_id: str
    email: str
    name: str
    address: str
    city: str
    lat: Optional[float] = None
    lng: Optional[float] = None
    diet: DietType
    allergens: List[str]
    default_budget: int
    favorite_cuisines: List[str] = Field(default_factory=list)
    preferred_spice: Optional[int] = None


class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    address: Optional[str] = Field(default=None, max_length=255)
    city: Optional[str] = Field(default=None, max_length=64)
    lat: Optional[float] = None
    lng: Optional[float] = None
    diet: Optional[DietType] = None
    allergens: Optional[List[str]] = None
    default_budget: Optional[int] = Field(default=None, ge=50, le=50000)
    favorite_cuisines: Optional[List[str]] = None
    preferred_spice: Optional[int] = Field(default=None, ge=0, le=5)

    @field_validator("allergens")
    @classmethod
    def norm_allergens(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return None
        return normalize_allergens(v)

    @field_validator("city")
    @classmethod
    def norm_city(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return normalize_city(v)


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    profile: ProfileResponse


class EvalTokenRequest(BaseModel):
    diet: DietType = "veg"
    allergens: List[str] = Field(default_factory=list)
    city: str = Field(default="Chennai", max_length=64)
    budget: int = Field(default=500, ge=1, le=100000)

    @field_validator("allergens")
    @classmethod
    def norm_allergens(cls, v: List[str]) -> List[str]:
        return normalize_allergens(v)

    @field_validator("city")
    @classmethod
    def norm_city(cls, v: str) -> str:
        return normalize_city(v)


class EvalTokenResponse(BaseModel):
    token: str
