from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from app.core.config import settings
from app.core.database import engine
from app.core.platform_migrations import initialize_platform
from app.api.v1 import (
    auth,
    availability,
    clients,
    staff as staff_router,
    services,
    schedule,
    appointments,
    payments,
    reports,
    health,
    dashboard,
    booking_requests,
    public_booking,
    subscriptions,
)

if engine.dialect.name != "postgresql":
    raise RuntimeError("The scheduling API requires PostgreSQL for workspace schemas")

with engine.begin() as connection:
    initialize_platform(connection)

app = FastAPI(
    title="SAAS Scheduling API",
    description="Appointment Booking, Client Management, Staff Scheduling and Payments",
    version="0.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://192.168.68.117:3000",
        "https://saas-scheduling.vercel.app",
        *[
            origin.strip()
            for origin in settings.ADDITIONAL_FRONTEND_ORIGINS.split(",")
            if origin.strip()
        ],
    ],
    allow_origin_regex=r"https://saas-scheduling[a-z0-9-]*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api/v1", tags=["Health"])
app.include_router(auth.router, prefix="/api/v1/auth", tags=["Auth"])
app.add_api_route("/api/auth/me", auth.read_current_user, methods=["GET"], include_in_schema=False)
app.include_router(availability.router, prefix="/api/v1", tags=["Availability"])
app.include_router(services.router, prefix="/api/v1", tags=["Services"])
app.include_router(clients.router, prefix="/api/v1", tags=["Clients"])
app.include_router(staff_router.router, prefix="/api/v1", tags=["Staff"])
app.include_router(schedule.router, prefix="/api/v1", tags=["Schedule"])
app.include_router(appointments.router, prefix="/api/v1", tags=["Appointments"])
app.include_router(payments.router, prefix="/api/v1", tags=["Payments"])
app.include_router(reports.router, prefix="/api/v1", tags=["Reports"])
app.include_router(dashboard.router, prefix="/api/v1", tags=["Dashboard"])
app.include_router(booking_requests.router, prefix="/api/v1", tags=["Booking Requests"])
app.include_router(public_booking.router, prefix="/api/v1", tags=["Public Booking"])
app.include_router(subscriptions.router, prefix="/api/v1", tags=["Subscription Billing"])
app.include_router(subscriptions.admin, prefix="/api/v1", tags=["Platform Admin"])


@app.get("/")
def root(request: Request):
    if (
        request.url.hostname in {"127.0.0.1", "localhost"}
        and request.url.port == 8001
        and "text/html" in request.headers.get("accept", "")
    ):
        return RedirectResponse(
            "http://127.0.0.1:3000/",
            status_code=302,
            headers={"Cache-Control": "no-store"},
        )
    return {
        "message": "Scheduling SAAS API is running"
    }
