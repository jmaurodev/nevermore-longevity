"""A stand-in for the Kleros Dispute Service, for demonstrations without a key.

It runs inside this process and follows the documented protocol: JSON-RPC over POST, answers
framed as server-sent events, and the same tool names, states and error style. Nothing leaves
the computer, no juror looks at the case, and the ruling is fixed in the settings.
https://docs.kleros.io/ai-tools/dispute-service/overview.md
"""

import base64
import binascii
import hashlib
import json
import time
from collections import Counter
from typing import Any, Literal

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

URL = "http://kleros.mock/mcp"
KEY = "mock"
CHAIN = "arbitrum-sepolia-testnet"
# Seconds that each period lasts. The real ones take from minutes to days.
PERIODS = {"Evidence": 15, "Commit": 15, "Vote": 15, "Appeal": 30}
# A dispute's ID is its time of creation counted from here, so nothing has to be stored.
EPOCH = 1_767_225_600
JURORS = 3


class ToolError(Exception):
    """Reported as the real service does: as text that starts with a code."""


def _transaction(*parts: object) -> str:
    return "0x" + hashlib.sha256(json.dumps(parts).encode()).hexdigest()


class Juror(BaseModel):
    address: str
    state: Literal["waiting", "drawn", "committed", "revealed"]
    # Secret until it is revealed.
    vote: int | None
    # Whether the vote matches the final ruling. None until the dispute is executed.
    coherent: bool | None


def simulated_jurors(dispute_id: str, ruling: int) -> list[Juror]:
    """Return where each juror stands now: two vote for the ruling, and the last one against it.

    The real service does not report single votes this way. This is for the demonstration.
    """
    elapsed = time.time() - EPOCH - int(dispute_id)
    commit = PERIODS["Evidence"]
    reveal = commit + PERIODS["Commit"]
    executed = elapsed >= sum(PERIODS.values())
    jurors = []
    for number in range(JURORS):
        # They act one after another, spread over each period.
        share = (number + 1) / (JURORS + 1)
        state: Literal["waiting", "drawn", "committed", "revealed"] = "waiting"
        if elapsed >= reveal + share * PERIODS["Vote"]:
            state = "revealed"
        elif elapsed >= commit + share * PERIODS["Commit"]:
            state = "committed"
        elif elapsed >= share * PERIODS["Evidence"]:
            state = "drawn"
        vote = ruling if number < JURORS - 1 else (2 if ruling == 1 else 1)
        jurors.append(
            Juror(
                address="0x" + hashlib.sha256(f"{dispute_id}/{number}".encode()).hexdigest()[:40],
                state=state,
                vote=vote if state == "revealed" else None,
                coherent=vote == ruling if executed else None,
            )
        )
    return jurors


def create_mock(ruling: int, options: dict[int, str]) -> FastAPI:
    app = FastAPI(openapi_url=None)
    last_id = 0

    def dispute_create(arguments: dict[str, Any]) -> dict[str, Any]:
        nonlocal last_id
        if not isinstance(arguments.get("aliases"), dict):
            raise ToolError('ALIASES_REQUIRED: send {"aliases": {}} for a dispute without parties.')
        if arguments["aliases"]:
            raise ToolError("UNKNOWN_ALIAS_SLOT: this template names no parties.")
        last_id = max(last_id + 1, int(time.time()) - EPOCH)
        return {
            "status": "mined",
            "coreDisputeID": str(last_id),
            "localDisputeID": str(last_id),
            "txHash": _transaction("create", last_id),
        }

    def evidence_pin(arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            content = base64.b64decode(arguments.get("attachment", ""), validate=True)
        except (binascii.Error, TypeError, ValueError):
            content = b""
        if not content:
            raise ToolError("ATTACHMENT_INVALID: expected a file as padded base64.")
        # Shaped like a CID, but it does not exist on IPFS.
        cid = "mock" + hashlib.sha256(content).hexdigest()[:42]
        return {"status": "published", "fileURI": f"/ipfs/{cid}", "cid": cid, "verified": True}

    def started(dispute: object) -> int:
        if not isinstance(dispute, str) or not dispute.isdecimal():
            raise ToolError("DISPUTE_INVALID: expected the dispute ID in digits.")
        if int(dispute) > max(last_id, int(time.time()) - EPOCH):
            raise ToolError("DISPUTE_NOT_FOUND: there is no such dispute.")
        return EPOCH + int(dispute)

    def evidence_submit(arguments: dict[str, Any]) -> dict[str, Any]:
        started(arguments.get("dispute"))
        for field, limit in (("name", 1024), ("description", 64 * 1024)):
            value = arguments.get(field)
            if not isinstance(value, str) or not 0 < len(value.encode()) <= limit:
                raise ToolError(f"{field.upper()}_INVALID: expected 1 to {limit} bytes.")
        return {"status": "mined", "txHash": _transaction("evidence", arguments)}

    def dispute_get(arguments: dict[str, Any]) -> dict[str, Any]:
        begin = started(arguments.get("id"))
        status, deadline = "Executed", None
        end = float(begin)
        for period, seconds in PERIODS.items():
            end += seconds
            if time.time() < end:
                status, deadline = period, end
                break
        jurors = simulated_jurors(arguments["id"], ruling)
        votes = Counter(j.vote for j in jurors if j.vote is not None).most_common(2)
        # The option with the most votes leads, already while votes are being revealed.
        leads = bool(votes) and (len(votes) == 1 or votes[0][1] > votes[1][1])
        current = votes[0][0] if leads else 0
        item = {
            "id": arguments["id"],
            "chain": CHAIN,
            "status": status,
            "ruling": str(current),
            "tied": not leads,
            "ruled": status == "Executed",
            "ruledSemantics": "onchain",
            "rulingLabel": options[current],
            "rulingOptions": [{"value": v, "label": label} for v, label in options.items()],
            "roundCount": 1,
            "deadline": deadline,
            "evidenceCount": None,
            "unresolvedFields": [],
        }
        return {
            "items": [item],
            "nextCursor": None,
            "hasMore": False,
            "chainStatus": [{"chain": CHAIN, "ok": True}],
        }

    tools = {
        "dispute_create": dispute_create,
        "evidence_pin": evidence_pin,
        "evidence_submit": evidence_submit,
        "dispute_get": dispute_get,
    }

    @app.post("/mcp")
    async def mcp(request: Request) -> Response:
        if request.headers.get("authorization") != f"Bearer {KEY}":
            return JSONResponse({"error": "unauthorized"}, 401)
        accepted = request.headers.get("accept", "")
        if "application/json" not in accepted or "text/event-stream" not in accepted:
            return JSONResponse({"error": "not acceptable"}, 406)
        call = await request.json()
        if not isinstance(call, dict):
            error = {"code": -32600, "message": "Batches are not supported"}
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": error}, 400)
        answer: dict[str, Any] = {"jsonrpc": "2.0", "id": call.get("id")}
        params = call.get("params") or {}
        tool = tools.get(params.get("name"))
        if call.get("method") != "tools/call" or tool is None:
            answer["error"] = {"code": -32601, "message": "Method not found"}
        else:
            try:
                text, failed = json.dumps(tool(params.get("arguments") or {})), False
            except ToolError as error:
                text, failed = str(error), True
            answer["result"] = {"content": [{"type": "text", "text": text}], "isError": failed}
        return Response(
            f"event: message\ndata: {json.dumps(answer)}\n\n", media_type="text/event-stream"
        )

    return app
