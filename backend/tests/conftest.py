import io
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.core.config import Settings
from app.main import create_app
from app.schemas.models import Evidence


def line(text, x=20, y=20, width=250, confidence=0.98, id=None):
    return Evidence(
        id=id or f"line-{x}-{y}",
        text=text,
        confidence=confidence,
        bbox=[[x, y], [x + width, y], [x + width, y + 24], [x, y + 24]],
    )


@pytest.fixture
def synthetic_evidence():
    return [
        line("California", y=10, id="state"),
        line("DRIVER LICENSE", y=40, id="title"),
        line("DL 00012345", y=90, id="dl"),
        line("FN SAMPLE", y=130, id="fn"),
        line("LN PERSON", y=170, id="ln"),
        line("DOB 06/15/1995", y=210, id="dob"),
        line("ISS 01/01/2024", y=250, id="iss"),
        line("EXP 01/01/2030", y=290, id="exp"),
        line("123 EXAMPLE ST", y=330, id="street"),
        line("EXAMPLE CITY, CA 90210", y=360, id="address"),
    ]


@pytest.fixture
def image_bytes():
    output = io.BytesIO()
    image = Image.new("RGB", (900, 600), "#eee5d8")
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 30, 870, 570), outline="black", width=3)
    draw.text((100, 100), "SYNTHETIC TEST IMAGE - NOT A VALID ID", fill="black")
    image.save(output, format="PNG")
    return output.getvalue()


class FixtureEngine:
    name = "test-fixture-only"
    model_version = "synthetic-fixture-v1"

    def __init__(self, evidence):
        self.evidence = evidence

    def recognize(self, pixels):
        return [e.model_copy(deep=True) for e in self.evidence]

    def ready(self):
        return {"ready": True, "engine": self.name, "model_version": self.model_version}


@pytest.fixture
def settings():
    return replace(Settings(), api_key="test-private-service-key", requests_per_minute=1000, robust_retry_enabled=False)


@pytest.fixture
def client(settings, synthetic_evidence):
    with TestClient(create_app(settings, FixtureEngine(synthetic_evidence)), raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def auth():
    return {"X-API-Key": "test-private-service-key"}
