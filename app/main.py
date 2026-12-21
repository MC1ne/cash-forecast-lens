"""FastAPI web app: HTML dashboard plus a small JSON REST API.

Endpoints
---------
GET  /                     dashboard (HTML)
GET  /api/forecast         13-week forecast, history, key figures (scenario as query parameters)
GET  /api/report.xlsx      the same forecast as an Excel report
POST /api/upload           upload payments as .csv or .xlsx (replaces the current data)
POST /api/reset            go back to the sample data
GET  /api/sample.csv       the sample data, as a template for your own file
"""

from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from app import database
from app.config import (
    BASE_DIR,
    DEFAULT_CREDIT_LINE,
    DEFAULT_MIN_CASH,
    DEFAULT_OPENING_BALANCE,
    REQUIRED_COLUMNS,
    SAMPLE_PATH,
)
from app.forecast import Scenario, actual_history, build_forecast
from app.importer import UploadError, read_file
from app.kpis import liquidity, receivables_aging, working_capital
from app.report import build_report

MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def load_sample() -> int:
    return database.replace_payments(read_file(SAMPLE_PATH.name, SAMPLE_PATH.read_bytes()))


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not database.has_data():
        load_sample()
    yield


app = FastAPI(title="Cash Forecast Lens", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "app" / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "app" / "templates")


class Settings(BaseModel):
    """Inputs of the dashboard. FastAPI reads them from the query string and checks the limits."""

    opening_balance: float = DEFAULT_OPENING_BALANCE
    credit_line: float = Field(DEFAULT_CREDIT_LINE, ge=0)
    min_cash: float = Field(DEFAULT_MIN_CASH, ge=0)
    fx_shock_pct: float = Field(0.0, ge=-50, le=50)
    commodity_shock_pct: float = Field(0.0, ge=-50, le=100)
    delay_days: int = Field(0, ge=0, le=60)

    def scenario(self) -> Scenario:
        return Scenario(self.fx_shock_pct, self.commodity_shock_pct, self.delay_days)


def _dates(index) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in index]


def _numbers(series) -> list[float]:
    return [round(float(v), 2) for v in series]


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    defaults = Settings()
    return templates.TemplateResponse(request, "index.html", {"defaults": defaults, "columns": REQUIRED_COLUMNS})


@app.get("/api/forecast")
def get_forecast(settings: Annotated[Settings, Query()]):
    data = database.load_payments()
    if data.empty:
        raise HTTPException(404, "No data. Upload a file or reset to the sample data.")
    result = build_forecast(data, settings.opening_balance, settings.scenario())
    baseline = build_forecast(data, settings.opening_balance, Scenario(), result.as_of)
    history = actual_history(data, result.as_of, settings.opening_balance)
    aging = receivables_aging(data, result.as_of)
    return {
        "as_of": result.as_of.strftime("%Y-%m-%d"),
        "weeks": _dates(result.week_starts),
        "categories": [{"category": c, "values": _numbers(v)} for c, v in result.table.iterrows()],
        "balances": {column: _numbers(result.balances[column]) for column in result.balances.columns},
        "baseline_closing": _numbers(baseline.balances["closing"]),
        "history": {"weeks": _dates(history.index), "closing": _numbers(history["closing"])},
        "liquidity": liquidity(result.balances, settings.credit_line, settings.min_cash),
        "working_capital": working_capital(data, result.as_of),
        "aging": {
            "columns": list(aging.columns),
            "rows": [{"counterparty": name, "values": _numbers(v)} for name, v in aging.iterrows()],
        },
        "rows_in_data": len(data),
    }


@app.get("/api/report.xlsx")
def report(settings: Annotated[Settings, Query()]):
    data = database.load_payments()
    if data.empty:
        raise HTTPException(404, "No data. Upload a file or reset to the sample data.")
    result = build_forecast(data, settings.opening_balance, settings.scenario())
    content = build_report(data, result, settings.opening_balance, settings.credit_line, settings.min_cash,
                           settings.scenario())
    filename = f"cash_forecast_{result.as_of:%Y-%m-%d}.xlsx"
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.post("/api/upload")
async def upload(file: UploadFile):
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is larger than 5 MB.")
    try:
        data = read_file(file.filename or "", content)
    except UploadError as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:  # unreadable file, e.g. a renamed PDF
        raise HTTPException(422, f"Could not read the file: {error}") from error
    return {"rows_saved": database.replace_payments(data), "open_items": int(data["paid_date"].isna().sum())}


@app.post("/api/reset")
def reset():
    return {"rows_saved": load_sample()}


@app.get("/api/sample.csv")
def sample():
    return FileResponse(SAMPLE_PATH, media_type="text/csv", filename="sample_payments.csv")
