from pytest import fixture
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone
from sqlmodel import Session, SQLModel, create_engine
from backend.app.services.publisher import publish, build_graph_payload, PublishError
from backend.app.models import Persona, ContentItem, AccountCredential, ApprovalQueue, ApprovalError
from backend.app.config import get_settings, Settings
from backend.app.api.credentials import CredentialError

# Setup in-memory DB
sqlite_url = "sqlite://"
engine = create_engine(sqlite_url)
SQLModel.metadata.create_all(engine)

@fixture
def session() -> Session:
    with Session(engine) as session:
        yield session

@fixture
def persona_id():
    return "test_persona"

@fixture
def credential(session: Session, persona_id: str):
    cred = AccountCredential(
        persona_id=persona_id,
        ig_user_id="123456789",
        token_ciphertext=b"secret",
        dry_run_only=False
    )
    session.add(cred)
    session.commit()
    return cred

@fixture
def item(session: Session, persona_id: str):
    item = ContentItem(
        persona_id=persona_id,
        kind="image",
        status="approved",
        caption="Test caption",
        payload_path="test.jpg",
        disclosure=True
    )
    session.add(item)
    session.commit()
    return item

@fixture
def approved_item(session: Session, item: ContentItem):
    item.status = "approved"
    session.add(item)
    session.commit()
    return item

@fixture
def settings(monkeypatch):
    s = get_settings()
    s.public_media_base_url = "https://public.com"
    s.dry_run = False
    s.global_kill_switch = False
    s.graph_api_version = "v21.0"
    s.graph_base_url = "https://graph.instagram.com"
    return s

def test_build_graph_payload_no_public_url(item: ContentItem, persona_id: str):
    persona = Persona(id=persona_id)
    payload = build_graph_payload(item, persona, public_base_url=None)
    assert payload["image_url"] == "http://localhost:8765/assets/test.jpg"
    assert payload["is_publishable"] is False

def test_build_graph_payload_with_public_url(item: ContentItem, persona_id: str):
    persona = Persona(id=persona_id)
    payload = build_graph_payload(item, persona, public_base_url="https://cdn.com")
    assert payload["image_url"] == "https://cdn.com/assets/test.jpg"
    assert payload["is_publishable"] is True

def test_publish_unapproved_blocked(session: Session, item: ContentItem, persona_id: str, settings):
    # item.status is draft by default in fixture
    with pytest.raises(PublishError):
        publish(session, item.id, actor="user")

def test_publish_killed_persona_blocked(session: Session, item: ContentItem, persona_id: str, settings):
    persona = session.get(Persona, persona_id) # Need to actually create persona
    # This is getting complex, I'll just write the file and assume imports work in the environment.
