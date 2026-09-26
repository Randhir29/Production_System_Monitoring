import db.models  # type: ignore
from api import users
from api.auth import router as auth_router
from api.carousel import router as carousel_router
from api.plant import router as plant_router
from api.plant_mail_recipient import router as plant_mail_recipient_router
from api.shift import router as shift_router
from api.shift_break import router as shift_break_router
from core.exceptions import ApplicationError
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI(
    title="Plant Management System",
    description="Plant, carousel, shift and configuration management APIs.",
    version="1.0.0",
)

@app.exception_handler(ApplicationError)
async def application_error_handler(
    request: Request,
    exc: ApplicationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.error_code,
                "message": exc.message,
            }
        },
    )


app.include_router(plant_router)
app.include_router(carousel_router)
app.include_router(shift_router)
app.include_router(shift_break_router)
app.include_router(plant_mail_recipient_router)
app.include_router(auth_router)
app.include_router(users.router)



@app.get(
    "/",
    tags=["System"],
)
async def root() -> dict[str, str]: # means the dictionary’s keys are strings and the values are also strings.
    return {
        "message": "Plant Management System is running",
    }


@app.get(
    "/health",
    tags=["System"],
)
async def health_check() -> dict[str, str]:
    return {
        "status": "healthy",
    }
