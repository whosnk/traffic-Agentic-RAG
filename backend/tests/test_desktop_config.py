from pathlib import Path

from app.core.config import Settings


def test_desktop_runtime_paths_use_app_data(tmp_path):
    settings = Settings(
        TRAFFIC_AGENT_DESKTOP=True,
        TRAFFIC_AGENT_APP_DATA_DIR=str(tmp_path),
        _env_file=None
    )

    assert settings.RUNTIME_DIR == str(tmp_path)
    assert settings.UPLOAD_DIR == str(tmp_path / "data" / "uploads")
    assert settings.AVATAR_DIR == str(tmp_path / "data" / "uploads" / "avatars")
    assert settings.FAISS_INDEX_DIR_ABS == str(tmp_path / "data" / "faiss_index")


def test_desktop_defaults_to_sqlite_inside_app_data(tmp_path):
    settings = Settings(
        TRAFFIC_AGENT_DESKTOP=True,
        TRAFFIC_AGENT_APP_DATA_DIR=str(tmp_path),
        SQLITE_URL="",
        MYSQL_USER="",
        MYSQL_PASSWORD="",
        MYSQL_DB="",
        _env_file=None
    )

    expected = (Path(tmp_path) / "traffic_agent.db").as_posix()
    assert settings.SQLALCHEMY_DATABASE_URI == f"sqlite:///{expected}"
