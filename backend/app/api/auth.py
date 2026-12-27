import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.auth.security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from backend.app.database.session import get_db
from backend.app.guardrails.normalizers import CITY_FALLBACK_COORDS
from backend.app.models.models import Cart, User, UserProfile
from backend.app.schemas.auth import (
    AuthResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    RegisterRequest,
)

router = APIRouter(tags=["auth"])


def _to_profile_response(user: User, profile: UserProfile) -> ProfileResponse:
    return ProfileResponse(
        user_id=user.id,
        email=user.email,
        name=profile.name,
        address=profile.address,
        city=profile.city,
        lat=profile.lat,
        lng=profile.lng,
        diet=profile.diet,
        allergens=list(profile.allergens or []),
        default_budget=profile.default_budget,
        favorite_cuisines=list(profile.favorite_cuisines or []),
        preferred_spice=profile.preferred_spice,
    )


@router.post("/api/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == req.email.lower()).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user_id = str(uuid.uuid4())
    coords = CITY_FALLBACK_COORDS.get(req.city, (12.9716, 77.5946))

    user = User(
        id=user_id,
        email=req.email.lower(),
        password_hash=hash_password(req.password),
        is_active=True,
        is_eval_user=False,
    )
    profile = UserProfile(
        user_id=user_id,
        name=req.name,
        address=req.address,
        city=req.city,
        lat=coords[0],
        lng=coords[1],
        diet=req.diet,
        allergens=req.allergens,
        default_budget=req.default_budget,
    )
    cart = Cart(user_id=user_id, version=1)

    db.add(user)
    db.add(profile)
    db.add(cart)
    db.commit()
    db.refresh(user)
    db.refresh(profile)

    token = create_access_token(user_id)
    return AuthResponse(access_token=token, profile=_to_profile_response(user, profile))


@router.post("/api/auth/login", response_model=AuthResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email.lower(), User.is_active == True).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    profile = db.query(UserProfile).filter(UserProfile.user_id == user.id).first()
    if not profile:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Profile missing.")

    token = create_access_token(user.id)
    return AuthResponse(access_token=token, profile=_to_profile_response(user, profile))


@router.post("/api/auth/logout")
def logout(current_user: User = Depends(get_current_user)):
    # Stateless JWT logout acknowledgment; clients discard bearer token.
    return {"message": "Logged out successfully."}


@router.get("/api/profile", response_model=ProfileResponse)
def get_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(UserProfile).filter(UserProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found.")
    return _to_profile_response(current_user, profile)


@router.patch("/api/profile", response_model=ProfileResponse)
def update_profile(
    req: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(UserProfile).filter(UserProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found.")

    update_data = req.model_dump(exclude_unset=True)
    if "city" in update_data and "lat" not in update_data and "lng" not in update_data:
        coords = CITY_FALLBACK_COORDS.get(update_data["city"])
        if coords:
            profile.lat, profile.lng = coords

    if any(v is None for k,v in update_data.items() if k not in ("lat","lng")):
        raise HTTPException(422, "Profile values cannot be null")
    from backend.app.models.models import Cart
    cart = db.query(Cart).filter_by(user_id=current_user.id).first()
    if cart:
        cart.version += 1
        # Profile edits must not silently clear a stricter per-order cap.
    for field, value in update_data.items():
        setattr(profile, field, value)

    db.commit()
    db.refresh(profile)
    return _to_profile_response(current_user, profile)


@router.post("/api/eval/token", response_model=EvalTokenResponse)
def create_eval_token(req: EvalTokenRequest, db: Session = Depends(get_db)):
    """
    Mandatory automated evaluator token endpoint.
    Creates a NEW isolated user + profile + cart on every call and returns a Bearer token
    usable at /mcp and all authenticated endpoints.
    """
    user_id = str(uuid.uuid4())
    coords = CITY_FALLBACK_COORDS.get(req.city, (13.0827, 80.2707))
    eval_email = f"eval-{user_id}@eval.twiggygenie.local"

    user = User(
        id=user_id,
        email=eval_email,
        password_hash=hash_password(str(uuid.uuid4())),
        is_active=True,
        is_eval_user=True,
    )
    profile = UserProfile(
        user_id=user_id,
        name=f"Eval User {user_id[:8]}",
        address=f"{req.city} Central",
        city=req.city,
        lat=coords[0],
        lng=coords[1],
        diet=req.diet,
        allergens=req.allergens,
        default_budget=req.budget,
    )
    cart = Cart(user_id=user_id, version=1)

    db.add(user)
    db.add(profile)
    db.add(cart)
    db.commit()

    token = create_access_token(user_id)
    return EvalTokenResponse(token=token)
