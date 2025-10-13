from __future__ import annotations

import hashlib
import os
import re
import secrets
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse

from form_selector.core.config import get_settings


router = APIRouter(prefix="/api/attachments")


def _get_env_int(name: str, default: int) -> int:
    try:
        v = int(os.getenv(name, str(default)).strip())
        return v if v > 0 else default
    except Exception:
        return default


def _get_allowed_exts() -> List[str]:
    raw = os.getenv(
        "ATTACH_ALLOWED_EXTS",
        "pdf,jpg,jpeg,png,xlsx,xls,doc,docx,hwp,ppt,pptx,txt,csv",
    )
    return [e.strip().lower() for e in raw.split(",") if e.strip()]


def _normalize_filename(filename: str) -> str:
    base = os.path.basename(filename)
    # 허용 문자만 유지: 한글, 영문, 숫자, 일부 구분자
    base = re.sub(r"[^\w\u3131-\u318E\uAC00-\uD7A3\.-]+", "_", base)
    return base[:180] if len(base) > 180 else base


def _ensure_storage_dir() -> Path:
    root = os.getenv("ATTACH_STORAGE_DIR", os.path.abspath("./var/uploads"))
    dt = datetime.utcnow()
    sub = Path(root) / f"{dt.year:04d}" / f"{dt.month:02d}"
    sub.mkdir(parents=True, exist_ok=True)
    return sub


def _public_base(request: Request) -> str:
    configured = (os.getenv("ATTACH_PUBLIC_BASE") or "").strip()
    if configured:
        return configured.rstrip("/")
    # 기본: 현재 오리진 + /uploads
    origin = str(request.base_url).rstrip("/")
    return f"{origin}/uploads"


@router.get("/config")
async def get_config(settings=Depends(get_settings)):
    return {
        "max_mb": _get_env_int("ATTACH_MAX_MB", 20),
        "max_count": _get_env_int("ATTACH_MAX_COUNT", 10),
        "allowed_exts": _get_allowed_exts(),
    }


@router.post("/upload")
async def upload_file(
    request: Request, file: UploadFile = File(None), files: UploadFile = File(None)
):
    max_mb = _get_env_int("ATTACH_MAX_MB", 20)
    allowed_exts = _get_allowed_exts()

    # 단일 필드명 호환: 우선순위 files > file
    incoming: UploadFile | None = files or file
    if not incoming:
        raise HTTPException(status_code=400, detail={"error": "MISSING_FILE"})

    # 확장자/이름 검증
    filename = _normalize_filename(incoming.filename or "blob")
    _, dot, ext = filename.rpartition(".")
    ext_lower = ext.lower() if dot else ""
    if ext_lower not in allowed_exts:
        raise HTTPException(
            status_code=400, detail={"error": "EXT_NOT_ALLOWED", "ext": ext_lower}
        )

    # 사이즈 측정: 스트림 전체를 읽되 상한 초과 시 차단
    size_limit = max_mb * 1024 * 1024
    sha256 = hashlib.sha256()
    total = 0
    chunks: List[bytes] = []
    try:
        while True:
            chunk = await incoming.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > size_limit:
                raise HTTPException(
                    status_code=400, detail={"error": "SIZE_EXCEEDED", "max_mb": max_mb}
                )
            sha256.update(chunk)
            chunks.append(chunk)
    finally:
        try:
            await incoming.close()
        except Exception:
            pass

    storage_dir = _ensure_storage_dir()
    rand = secrets.token_urlsafe(8)
    safe_name = (
        f"{Path(filename).stem}_{rand}.{ext_lower}"
        if ext_lower
        else f"{filename}_{rand}"
    )
    abs_path = storage_dir / safe_name
    with open(abs_path, "wb") as f:
        for c in chunks:
            f.write(c)

    public_url = f"{_public_base(request)}/{storage_dir.name}/{safe_name}"
    # storage_dir = root/YYYY/MM, we need YYYY/MM in URL. Derive from parents
    try:
        yyyy = storage_dir.parent.name
        mm = storage_dir.name
        public_url = f"{_public_base(request)}/{yyyy}/{mm}/{safe_name}"
    except Exception:
        pass

    return {
        "id": secrets.token_hex(8),
        "name": filename,
        "size": total,
        "mime": incoming.content_type or "application/octet-stream",
        "url": public_url,
        "sha256": sha256.hexdigest(),
    }
