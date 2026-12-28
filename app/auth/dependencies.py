from fastapi import Request, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.auth.security import decode_access_session
from app.db.models import User, RefreshToken
from app.services.curator_access import can_curate
from app.db.session import get_db

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    try:
        user_id, session_id = decode_access_session(token)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    request.state.session_bound = session_id is not None
    if session_id is not None and not db.query(RefreshToken.id).filter_by(
        id=session_id, user_id=user_id, revoked_at=None
    ).first():
        raise HTTPException(401, "Session expired")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    if user.status == "blocked":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is blocked")
    return user


def require_bound_session(request: Request, current_user: User = Depends(get_current_user)) -> User:
    # Old clients rotate their JWT once through the existing 401 refresh interceptor.
    if not request.state.session_bound:
        raise HTTPException(401, "Session refresh required")
    return current_user


def require_admin(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.status == "blocked":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is blocked")
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return require_bound_session(request, current_user)


def require_curator(
    current_user: User = Depends(require_bound_session), db: Session = Depends(get_db),
) -> User:
    if not can_curate(db, current_user.id):
        raise HTTPException(403, "Curator access required")
    return current_user
