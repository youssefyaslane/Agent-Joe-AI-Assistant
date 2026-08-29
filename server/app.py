"""Flask server for voice-cv-realtime.

Serves the static widget (client/) and the WebRTC signaling endpoint the
widget talks to. The actual bot pipeline (STT -> LangGraph agent -> TTS)
lives in bot.py and is unchanged — this file only replaces Pipecat's own
FastAPI dev runner with a plain Flask app.

Flask itself is sync/WSGI, but the bot pipeline and the WebRTC connection it
rides on are asyncio-native and must all run on the *same* event loop for the
whole lifetime of a call. So instead of using Flask's per-request async
support (which would tear the loop down right after the response), every
WebRTC-related coroutine — including the bot pipeline itself — is scheduled
onto one persistent background event loop via run_coroutine_threadsafe.

Run with::

    uv run app.py
"""

import asyncio
import threading
import uuid
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from loguru import logger
from pipecat.runner.types import SmallWebRTCRunnerArguments
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.request_handler import (
    IceCandidate,
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)

from bot import bot as run_bot

load_dotenv(override=True)

CLIENT_DIR = Path(__file__).resolve().parent.parent / "client"

app = Flask(__name__, static_folder=str(CLIENT_DIR), static_url_path="")

# One event loop for the whole process lifetime. The WebRTC connection and
# the bot pipeline it drives both need to stay on this same loop for as long
# as the call lasts, well after the HTTP request that started them returns.
_loop = asyncio.new_event_loop()
threading.Thread(target=_loop.run_forever, daemon=True, name="bot-loop").start()

_webrtc_handler = SmallWebRTCRequestHandler()


def _run_on_bot_loop(coro):
    return asyncio.run_coroutine_threadsafe(coro, _loop).result()


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "widget.html")


@app.post("/api/offer")
def offer():
    payload = request.get_json(force=True, silent=True)
    if payload is None:
        raw = request.get_data()
        logger.error(
            f"/api/offer: invalid JSON body (content-type={request.content_type}, "
            f"{len(raw)} bytes): {raw[:500]!r}"
        )
        return jsonify({"error": "invalid JSON body"}), 400

    try:
        webrtc_request = SmallWebRTCRequest.from_dict(payload)
    except TypeError as e:
        logger.error(f"/api/offer: unexpected payload shape {payload!r}: {e}")
        return jsonify({"error": str(e)}), 400

    session_id = str(uuid.uuid4())

    async def on_connection(connection: SmallWebRTCConnection):
        # Runs on _loop already (see below), so scheduling the bot pipeline
        # with create_task keeps it on that same loop for the whole call.
        runner_args = SmallWebRTCRunnerArguments(
            webrtc_connection=connection,
            body=payload.get("request_data"),
            session_id=session_id,
        )
        asyncio.get_running_loop().create_task(run_bot(runner_args))

    try:
        answer = _run_on_bot_loop(
            _webrtc_handler.handle_web_request(webrtc_request, on_connection)
        )
    except Exception as e:
        logger.error(f"WebRTC offer failed: {e}")
        return jsonify({"error": str(e)}), 400

    return jsonify(answer)


@app.patch("/api/offer")
def ice_candidate():
    payload = request.get_json(force=True)
    patch_request = SmallWebRTCPatchRequest(
        pc_id=payload["pc_id"],
        candidates=[IceCandidate(**c) for c in payload.get("candidates", [])],
    )

    try:
        _run_on_bot_loop(_webrtc_handler.handle_patch_request(patch_request))
    except Exception as e:
        logger.error(f"WebRTC ICE candidate failed: {e}")
        return jsonify({"error": str(e)}), 400

    return jsonify({"status": "success"})


if __name__ == "__main__":
    # Flask's own dev server (werkzeug) chokes on some real-world WebRTC offer
    # requests (large body, Expect: 100-continue) with an opaque 400 before the
    # request even reaches a route. waitress doesn't have that problem, on
    # Windows or elsewhere, so use it even for local dev.
    from waitress import serve

    serve(app, host="0.0.0.0", port=7860, threads=8)
