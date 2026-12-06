from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request, Response

from ..schemas import MemoCreateRequest, MemoItem, MemoPatchRequest

router = APIRouter(prefix="/api/memos", tags=["memos"])


@router.get("", response_model=list[MemoItem])
async def list_memos(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
):
    ctx = request.app.state.ctx
    return ctx.db.list_memos(limit=limit)


@router.post("", response_model=MemoItem, status_code=201)
async def create_memo(body: MemoCreateRequest, request: Request):
    ctx = request.app.state.ctx
    return ctx.db.create_memo(content=body.content, category=body.category)


@router.patch("/{memo_id}", response_model=MemoItem)
async def patch_memo(memo_id: str, body: MemoPatchRequest, request: Request):
    ctx = request.app.state.ctx
    updated = ctx.db.update_memo(
        memo_id,
        is_pinned=body.isPinned,
        content=body.content,
        category=body.category,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="메모를 찾을 수 없습니다.")
    return updated


@router.delete("/{memo_id}", status_code=204)
async def delete_memo(memo_id: str, request: Request):
    ctx = request.app.state.ctx
    deleted = ctx.db.delete_memo(memo_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="메모를 찾을 수 없습니다.")
    return Response(status_code=204)
