"""Provider switch (memory/llm.py): requests are translated per provider, the key never leaves the request header,
and recorded outputs replay only for the provider that made them. No network: urlopen is replaced."""
import io
import json

import pytest

from memory import llm

SCHEMA = {"type": "object", "properties": {"items": {"type": "array"}}}


class FakeHTTP:
    def __init__(self, reply):
        self.reply, self.requests = reply, []

    def __call__(self, req, timeout):
        self.requests.append(req)
        return io.BytesIO(json.dumps(self.reply).encode())


@pytest.fixture
def openai(monkeypatch):
    monkeypatch.setattr(llm, "PROVIDER", "openai")
    monkeypatch.setattr(llm, "LLM_URL", "https://llm.example/v1/")
    monkeypatch.setattr(llm, "CACHE_DIR", None)
    monkeypatch.setenv("MEMORY_LLM_API_KEY", "sk-test-placeholder")
    return monkeypatch


def test_openai_compatible_request_and_reply(openai):
    http = FakeHTTP({"choices": [{"message": {"content": '{"items": []}'}}],
                     "usage": {"prompt_tokens": 12, "completion_tokens": 3}})
    openai.setattr(llm.urllib.request, "urlopen", http)
    parsed, meta = llm.llm_json("system", "user", SCHEMA, "some-model")
    req = http.requests[0]
    body = json.loads(req.data)
    assert req.full_url == "https://llm.example/v1/chat/completions"
    assert req.get_header("Authorization") == "Bearer sk-test-placeholder"
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA and body["temperature"] == 0
    assert parsed == {"items": []} and meta["input_tokens"] == 12 and meta["output_tokens"] == 3
    assert "sk-test" not in json.dumps(meta) and "sk-test" not in llm.describe()


def test_fenced_json_and_json_object_mode(openai):
    http = FakeHTTP({"choices": [{"message": {"content": '```json\n{"items": [1]}\n```'}}]})
    openai.setattr(llm.urllib.request, "urlopen", http)
    openai.setattr(llm, "RESPONSE_FORMAT", "json_object")
    parsed, _ = llm.llm_json("system", "user", SCHEMA, "m")
    body = json.loads(http.requests[0].data)
    assert parsed == {"items": [1]} and body["response_format"] == {"type": "json_object"}
    assert json.dumps(SCHEMA) in body["messages"][0]["content"]   # the schema moves into the prompt


def test_openai_embeddings(openai):
    http = FakeHTTP({"data": [{"index": 1, "embedding": [0.0, 2.0]}, {"index": 0, "embedding": [3.0, 0.0]}]})
    openai.setattr(llm.urllib.request, "urlopen", http)
    openai.setattr(llm, "EMBED_MODEL", "embed-model")
    a, b = llm.embed(["first", "second"])
    assert http.requests[0].full_url == "https://llm.example/v1/embeddings"
    assert a.tolist() == [1.0, 0.0] and b.tolist() == [0.0, 1.0]   # ordered by index, unit length


def test_missing_url_and_http_failures_are_llm_errors(openai):
    openai.setattr(llm, "LLM_URL", "")
    with pytest.raises(llm.LLMError, match="MEMORY_LLM_URL"):
        llm.llm_json("s", "u", SCHEMA, "m")
    openai.setattr(llm, "LLM_URL", "https://llm.example/v1")

    def refused(req, timeout):
        raise ConnectionRefusedError("refused")
    openai.setattr(llm.urllib.request, "urlopen", refused)
    with pytest.raises(llm.LLMError):
        llm.llm_json("s", "u", SCHEMA, "m")
    openai.setattr(llm, "EMBED_MODEL", "embed-model")
    assert llm.embed(["x"]) is None   # retrieval falls back; the reply is never blocked


def test_ollama_request_shape(monkeypatch):
    monkeypatch.setattr(llm, "PROVIDER", "ollama")
    monkeypatch.setattr(llm, "CACHE_DIR", None)
    http = FakeHTTP({"message": {"content": '{"items": []}'}, "prompt_eval_count": 5, "eval_count": 2})
    monkeypatch.setattr(llm.urllib.request, "urlopen", http)
    parsed, meta = llm.llm_json("s", "u", SCHEMA, "qwen3.5:9b")
    body = json.loads(http.requests[0].data)
    assert http.requests[0].full_url == f"{llm.OLLAMA_URL}/api/chat" and body["format"] == SCHEMA
    assert http.requests[0].get_header("Authorization") is None
    assert parsed == {"items": []} and meta["input_tokens"] == 5


def test_recorded_outputs_replay_only_for_the_provider_that_made_them(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(llm, "PROVIDER", "ollama")
    monkeypatch.setattr(llm, "call", lambda body, timeout: ({"from": "ollama"}, {}))
    assert llm.llm_json("s", "u", SCHEMA, "m")[0] == {"from": "ollama"}
    monkeypatch.setattr(llm, "PROVIDER", "openai")
    monkeypatch.setattr(llm, "call", lambda body, timeout: ({"from": "openai"}, {}))
    assert llm.llm_json("s", "u", SCHEMA, "m")[0] == {"from": "openai"}   # not the Ollama recording
    monkeypatch.setattr(llm, "PROVIDER", "ollama")
    parsed, meta = llm.llm_json("s", "u", SCHEMA, "m")
    assert parsed == {"from": "ollama"} and meta["cached"]

