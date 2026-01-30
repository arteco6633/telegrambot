"""Веб-админка: материалы, тексты, прогревы, статистика подписок."""
import os
import uuid
from pathlib import Path

from fastapi import FastAPI, Request, Depends, HTTPException, Form, File, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from config import ADMIN_PANEL_SECRET, UPLOADS_DIR, WARMUP_DAYS
from database import get_session_maker, User, Material, DailyWarmup, BotText

app = FastAPI(title="Админ-панель бота")
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")


@app.exception_handler(401)
async def unauthorized_redirect(request: Request, exc):
    return RedirectResponse("/admin/login", status_code=302)


templates = Jinja2Templates(directory=str(Path(__file__).parent / "admin_templates"))


async def get_db():
    sm = get_session_maker()
    async with sm() as session:
        yield session


def check_auth(request: Request) -> bool:
    secret = request.cookies.get("admin_secret") or request.query_params.get("secret")
    return secret == ADMIN_PANEL_SECRET


async def require_auth(request: Request):
    if not check_auth(request):
        raise HTTPException(status_code=401, detail="Unauthorized")


@app.get("/admin/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if check_auth(request):
        return RedirectResponse("/admin", status_code=302)
    return templates.TemplateResponse("login.html", {"request": request})


@app.post("/admin/login")
async def login(request: Request, secret: str = Form(None)):
    if secret == ADMIN_PANEL_SECRET:
        r = RedirectResponse("/admin", status_code=302)
        r.set_cookie("admin_secret", secret, max_age=60 * 60 * 24 * 30)
        return r
    raise HTTPException(status_code=400, detail="Неверный пароль")


@app.get("/admin", response_class=HTMLResponse)
async def admin_index(request: Request, _=Depends(require_auth), db: AsyncSession = Depends(get_db)):
    # Статистика
    r = await db.execute(select(func.count(User.id)).where(User.is_active == True))
    subscribed = r.scalar() or 0
    r = await db.execute(select(func.count(User.id)).where(User.unsubscribed_at.isnot(None)))
    unsubscribed = r.scalar() or 0
    r = await db.execute(select(func.count(User.id)))
    total = r.scalar() or 0
    return templates.TemplateResponse(
        "index.html",
        {"request": request, "subscribed": subscribed, "unsubscribed": unsubscribed, "total": total},
    )


@app.get("/admin/users", response_class=HTMLResponse)
async def admin_users(request: Request, _=Depends(require_auth), db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(User).order_by(User.created_at.desc()))
    users = list(r.scalars().all())
    return templates.TemplateResponse("users.html", {"request": request, "users": users})


@app.get("/admin/materials", response_class=HTMLResponse)
async def admin_materials(request: Request, _=Depends(require_auth), db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(Material).order_by(Material.sort_order, Material.id))
    materials = list(r.scalars().all())
    return templates.TemplateResponse("materials.html", {"request": request, "materials": materials})


@app.post("/admin/materials/add")
async def admin_material_add(
    request: Request,
    _=Depends(require_auth),
    db: AsyncSession = Depends(get_db),
    name: str = Form(...),
    description: str = Form(""),
    file_type: str = Form("document"),
    file: UploadFile = File(None),
):
    file_id_val = None
    file_path_val = None
    if file and file.filename:
        ext = Path(file.filename).suffix or ""
        path = UPLOADS_DIR / f"{uuid.uuid4().hex}{ext}"
        path.write_bytes(await file.read())
        file_path_val = path.name
    mat = Material(name=name, description=description or None, file_type=file_type, file_path=file_path_val)
    db.add(mat)
    await db.commit()
    return RedirectResponse("/admin/materials", status_code=302)


@app.post("/admin/materials/{mid}/delete")
async def admin_material_delete(request: Request, mid: int, _=Depends(require_auth), db: AsyncSession = Depends(get_db)):
    mat = await db.get(Material, mid)
    if mat:
        await db.delete(mat)
        await db.commit()
    return RedirectResponse("/admin/materials", status_code=302)


@app.get("/admin/warmup", response_class=HTMLResponse)
async def admin_warmup(request: Request, _=Depends(require_auth), db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(DailyWarmup).order_by(DailyWarmup.day))
    days_rows = list(r.scalars().all())
    by_day = {d.day: d for d in days_rows}
    warmup_list = [by_day.get(i) for i in range(1, WARMUP_DAYS + 1)]
    days = list(range(1, WARMUP_DAYS + 1))
    return templates.TemplateResponse("warmup.html", {"request": request, "warmup_list": warmup_list, "days": days})


@app.post("/admin/warmup/save")
async def admin_warmup_save(
    request: Request,
    _=Depends(require_auth),
    db: AsyncSession = Depends(get_db),
    day: int = Form(...),
    message_text: str = Form(...),
    video_url: str = Form(""),
):
    r = await db.execute(select(DailyWarmup).where(DailyWarmup.day == day))
    w = r.scalar_one_or_none()
    if w:
        w.message_text = message_text
        w.video_url = video_url.strip() or None
    else:
        w = DailyWarmup(day=day, message_text=message_text, video_url=video_url.strip() or None)
        db.add(w)
    await db.commit()
    return RedirectResponse("/admin/warmup", status_code=302)


@app.get("/admin/texts", response_class=HTMLResponse)
async def admin_texts(request: Request, _=Depends(require_auth), db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(BotText))
    texts = {row.key: row.value for row in r.scalars().all()}
    return templates.TemplateResponse("texts.html", {"request": request, "texts": texts})


@app.post("/admin/texts/save")
async def admin_texts_save(
    request: Request,
    _=Depends(require_auth),
    db: AsyncSession = Depends(get_db),
    welcome: str = Form(""),
    before_material: str = Form(""),
    after_material: str = Form(""),
    welcome_photo: UploadFile = File(None),
):
    if welcome_photo and welcome_photo.filename and (not welcome_photo.content_type or welcome_photo.content_type.startswith("image/")):
        content = await welcome_photo.read()
        if content:
            ext = Path(welcome_photo.filename).suffix or ".jpg"
            path = UPLOADS_DIR / f"{uuid.uuid4().hex}{ext}"
            path.write_bytes(content)
            for key, value in [("welcome_photo_path", path.name), ("welcome_photo_file_id", "")]:
                r = await db.execute(select(BotText).where(BotText.key == key))
                t = r.scalar_one_or_none()
                if t:
                    t.value = value
                else:
                    db.add(BotText(key=key, value=value))
    for key, value in [("welcome", welcome), ("before_material", before_material), ("after_material", after_material)]:
        r = await db.execute(select(BotText).where(BotText.key == key))
        t = r.scalar_one_or_none()
        if t:
            t.value = value
        else:
            db.add(BotText(key=key, value=value))
    await db.commit()
    return RedirectResponse("/admin/texts", status_code=302)


def run_admin():
    import uvicorn
    from config import ADMIN_PANEL_PORT
    uvicorn.run(app, host="0.0.0.0", port=ADMIN_PANEL_PORT)


if __name__ == "__main__":
    run_admin()
