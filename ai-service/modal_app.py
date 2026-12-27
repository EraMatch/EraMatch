"""
Modal deployment of the AI service:  modal deploy modal_app.py  (run from ai-service/).

Settings come from the Modal secret "eramatch-ai-service". No .env file is copied.
"""
import os
import sys
from pathlib import Path

import modal

APP_NAME = "eramatch-ai-service"
SECRET_NAME = "eramatch-ai-service"
REMOTE_DIR = "/root/app"

# only what the web app imports; the livekit worker and dev tools stay out
TORCH = ["torch==2.2.2", "torchvision==0.17.2"]
PACKAGES = [
    "fastapi==0.136.0",
    "starlette==1.0.0",
    "uvicorn==0.44.0",
    "python-multipart==0.0.26",
    "pydantic==2.13.2",
    "pydantic-settings==2.13.1",
    "python-dotenv==1.2.2",
    "PyJWT==2.12.1",
    "httpx==0.28.1",
    "aiofiles==25.1.0",
    "ollama==0.6.1",
    "celery[redis]==5.6.3",
    "redis==6.4.0",
    "numpy==1.26.4",
    "scipy==1.17.1",
    "Pillow==12.2.0",
    "faster-whisper==1.2.1",
    "opencv-contrib-python==4.11.0.86",
    "mediapipe==0.10.35",
    "ultralytics==8.4.60",
    "ai-edge-litert==2.1.5",
]

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("ffmpeg", "libgl1", "libglib2.0-0", "libegl1", "libgles2", "libportaudio2")
    .pip_install(*TORCH, index_url="https://download.pytorch.org/whl/cpu")
    .pip_install(*PACKAGES)
)

# copy named sources only, so local env files and credentials can never end up in the image
if modal.is_local():
    here = Path(__file__).parent
    for name in ("main.py", "config.py", "service_auth.py"):
        image = image.add_local_file(here / name, f"{REMOTE_DIR}/{name}")
    for name in ("routers", "services", "worker", "prompts", "models"):
        image = image.add_local_dir(
            here / name, f"{REMOTE_DIR}/{name}", ignore=["**/__pycache__", "**/.env*"]
        )

app = modal.App(APP_NAME)


@app.function(
    image=image,
    secrets=[modal.Secret.from_name(SECRET_NAME)],
    cpu=2.0,
    memory=4096,
    timeout=900,
    min_containers=0,
    # proctoring sessions live in memory, so keep to one container
    max_containers=1,
    # long enough for work that continues after the response, such as cv parsing
    scaledown_window=600,
)
@modal.concurrent(max_inputs=50)
@modal.asgi_app()
def web():
    os.chdir(REMOTE_DIR)
    sys.path.insert(0, REMOTE_DIR)
    from main import app as fastapi_app

    return fastapi_app
