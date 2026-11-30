"""Durable generation ownership for unaccepted record-field options."""
from uuid import uuid4

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from app import db

UNAVAILABLE = 'Suggestions are unavailable or still being prepared. You can add your own fields.'


async def options(tenant, question, input_hash, generate):
    """Return a successful result, or claim once before contacting the model.

    A pending or failed claim is never automatically taken over: a process can
    lose its response after paid work. Different inputs have a different claim.
    Neither this store nor its callers accept settings or answer the question.
    """
    args = dict(p_tenant=tenant, p_question=question, p_input_hash=input_hash, p_claim=str(uuid4()))

    async def call(name, **extra):
        return await run_in_threadpool(lambda: db.db().rpc(name, {**args, **extra}).execute().data)

    try:
        saved = await call('claim_setup_field_options')
    except Exception:
        raise HTTPException(503, UNAVAILABLE) from None
    if saved['status'] == 'ready':
        return saved['result']
    if not saved['owned']:
        raise HTTPException(503, UNAVAILABLE)
    try:
        result = await generate()
    except Exception:
        try:
            await call('finish_setup_field_options', p_result=None)
        except Exception:
            pass  # Leave an uncertain claim blocked, never convert it to success.
        raise HTTPException(503, UNAVAILABLE) from None
    try:
        receipt = await call('finish_setup_field_options', p_result=result)
    except Exception:
        # Confirm only this tenant/question/input result. Never rerun generation
        # after a possibly committed result write.
        try:
            receipt = await call('claim_setup_field_options')
        except Exception:
            raise HTTPException(503, UNAVAILABLE) from None
    if (receipt.get('claim_id') != args['p_claim'] or receipt.get('status') != 'ready'
            or receipt.get('result') != result):
        raise HTTPException(503, UNAVAILABLE)
    return result
