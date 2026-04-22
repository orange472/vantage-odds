import os

import httpx
from fastapi import Header, HTTPException

from utils.logger import get_logger

logger = get_logger("auth")

SUPABASE_URL = os.getenv("EXPO_PUBLIC_SUPABASE_URL")
SUPABASE_KEY = os.getenv("EXPO_PUBLIC_SUPABASE_KEY")

if not SUPABASE_URL:
    logger.error("Config Error: SUPABASE_URL is missing. Check .env file.")
if not SUPABASE_KEY:
    logger.error("Config Error: SUPABASE_KEY is missing. Check .env file.")
else:
    masked = SUPABASE_KEY[:5] + "..." if len(SUPABASE_KEY) > 5 else "***"
    logger.info(f"Config Loaded. Supabase URL: {SUPABASE_URL}, Key: {masked}")


async def get_current_user(authorization: str = Header(...)) -> str:
    """Verify JWT token with Supabase and return the user ID.

    Args:
        authorization: Bearer token from Authorization header.

    Returns:
        User ID string from Supabase.

    Raises:
        HTTPException: 401 if invalid token, 503 if auth service unavailable.
    """
    if not authorization or not authorization.startswith("Bearer "):
        logger.warning("Auth failed: Missing or invalid Authorization header")
        raise HTTPException(status_code=401, detail="Invalid authorization header")

    token = authorization.split(" ")[1]

    if not SUPABASE_URL or not SUPABASE_KEY:
        logger.error("Server Error: Missing Supabase credentials")
        raise HTTPException(status_code=500, detail="Server Configuration Error")

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(
                f"{SUPABASE_URL}/auth/v1/user",
                headers={
                    "Authorization": f"Bearer {token}",
                    "apikey": SUPABASE_KEY,
                },
            )
        except httpx.RequestError as e:
            logger.error(f"Supabase Auth Request Failed: {e}")
            raise HTTPException(
                status_code=503, detail="Auth Service Unavailable"
            ) from e

    status_code = response.status_code
    if status_code != 200:
        logger.warning(
            f"Auth failed: Supabase returned {status_code} - {response.text}"
        )
        raise HTTPException(status_code=401, detail="Invalid token")

    return response.json().get("id")
