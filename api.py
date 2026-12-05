"""HTTP boundary for the local ride-hailing MVP."""
import os
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from ride_store import DomainError, RideStore, fare_for


class RideRequest(BaseModel):
    pickup: str = Field(min_length=1,max_length=200)
    destination: str = Field(min_length=1,max_length=200)
    distance_m: int = Field(ge=100,le=200000,strict=True)


def create_app(path):
    store=RideStore(path)
    store.initialize()
    app=FastAPI(title="Ride Platform Lab",version="0.1.0",
                description="Local educational ride-hailing API. Simulated fares and wallet only.")
    bearer=HTTPBearer(auto_error=False)
    web_dir=Path(__file__).resolve().parent/"web"
    app.mount("/assets",StaticFiles(directory=web_dir),name="assets")

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response=await call_next(request)
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["X-Frame-Options"]="DENY"
        if request.url.path == "/" or request.url.path.startswith("/assets/"):
            response.headers["Content-Security-Policy"]="default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        else:
            response.headers["Cache-Control"]="no-store"
        return response

    @app.get("/",include_in_schema=False)
    def web_app():
        return FileResponse(web_dir/"index.html",headers={"Cache-Control":"no-cache"})

    @app.exception_handler(DomainError)
    def domain_error(request: Request, error: DomainError):
        headers={"WWW-Authenticate":"Bearer"} if error.status==401 else None
        return JSONResponse(status_code=error.status,content={"detail":str(error)},headers=headers)

    def current(credentials: HTTPAuthorizationCredentials | None=Depends(bearer)):
        return store.authenticate(credentials.credentials if credentials else "")

    @app.get("/health")
    def health():
        return {"status":"ok","mode":"local-demo"}

    @app.get("/me")
    def me(user=Depends(current)):
        return user

    @app.get("/fare")
    def fare(distance_m: int, user=Depends(current)):
        return {"currency":"IRR","fare":fare_for(distance_m),"demo":True}

    @app.post("/rides",status_code=201)
    def request_ride(body: RideRequest,user=Depends(current)):
        return store.request(user["id"],body.pickup,body.destination,body.distance_m)

    @app.get("/rides")
    def history(user=Depends(current)):
        return store.history(user["id"])

    @app.get("/rides/available")
    def available(user=Depends(current)):
        return store.available(user["id"])

    @app.get("/rides/{ride_id}")
    def detail(ride_id:int,user=Depends(current)):
        return store.get(user["id"],ride_id)

    @app.get("/rides/{ride_id}/events")
    def events(ride_id:int,user=Depends(current)):
        return store.events(user["id"],ride_id)

    @app.post("/rides/{ride_id}/accept")
    def accept(ride_id:int,user=Depends(current)):
        return store.accept(user["id"],ride_id)

    @app.post("/rides/{ride_id}/start")
    def start(ride_id:int,user=Depends(current)):
        return store.advance(user["id"],ride_id,"start")

    @app.post("/rides/{ride_id}/complete")
    def complete(ride_id:int,user=Depends(current)):
        return store.advance(user["id"],ride_id,"complete")

    @app.post("/rides/{ride_id}/cancel")
    def cancel(ride_id:int,user=Depends(current)):
        return store.advance(user["id"],ride_id,"cancel")

    @app.get("/wallet")
    def wallet(user=Depends(current)):
        return store.wallet(user["id"])

    return app


def app_factory():
    return create_app(os.environ.get("RIDE_DB",str(Path(__file__).resolve().parent/"data"/"rides.db")))
