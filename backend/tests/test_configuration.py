from pathlib import Path

from app.config import Settings, read_env_file
from app.gemini import build_setup
from app.openai_realtime import build_session
from app.prompts import QUESTIONS, build_instructions


def test_env_file_reads_the_names_already_used(tmp_path: Path):
    path = tmp_path / ".env"
    path.write_text(
        "API URL=https://example.test/api/v1/\n"
        "TOKEN=sangam-token\n"
        "GeminiApiKey=gemini-key\n"
        "ChatgptApiKey=openai-key\n",
        encoding="utf-8",
    )
    values = read_env_file(path)
    settings = Settings.load(path)
    assert values["API URL"] == "https://example.test/api/v1/"
    assert settings.sangam_api_url == "https://example.test/api/v1/"
    assert settings.sangam_token == "sangam-token"
    assert settings.gemini_api_key == "gemini-key"
    assert settings.openai_api_key == "openai-key"


def test_instructions_identify_the_assistant_and_keep_the_working_questions():
    text = build_instructions("the hologram company", "hi-IN")
    assert "AI assistant" in text
    assert "Do not claim to be human." in text
    assert "AI assistant" in text
    assert "Hindi" in text
    for question in QUESTIONS:
        assert question["id"] in text
        assert question["ask"] in text
    assert "Rs" not in text
    assert not any(character.isdigit() for character in text)


def test_gemini_setup_uses_native_audio_without_removed_controls():
    settings = Settings(company_name="the hologram company", gemini_model="gemini-3.8-live")
    setup = build_setup(settings, "Sulafat", "en-IN")
    generation = setup["generationConfig"]
    assert setup["model"] == "models/gemini-3.8-live"
    assert generation["responseModalities"] == ["AUDIO"]
    assert generation["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Sulafat"
    assert "thinkingConfig" not in generation
    assert "enableAffectiveDialog" not in generation
    assert setup["tools"][0]["functionDeclarations"][0]["name"] == "get_current_question"


def test_openai_session_uses_the_realtime_model_and_selected_voice():
    settings = Settings(company_name="the hologram company", openai_model="gpt-realtime-2.1")
    session = build_session(settings, "marin", "en-IN")
    assert session["type"] == "realtime"
    assert session["model"] == "gpt-realtime-2.1"
    assert session["output_modalities"] == ["audio"]
    assert session["audio"]["output"]["voice"] == "marin"
    assert session["audio"]["input"]["turn_detection"]["type"] == "semantic_vad"
    assert session["audio"]["input"]["turn_detection"]["eagerness"] == "low"
