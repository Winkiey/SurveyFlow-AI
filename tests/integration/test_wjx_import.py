"""WJX (问卷星) link import: parser structure + structured failures.

Fixture is a desensitised miniature of the real WJX page structure
(fieldset wrapper, .field containers, div.label options, OtherText
companion boxes, page-chrome inputs) — no real questionnaire content.
"""
from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

import backend.app.main as main_mod
from backend.app.main import create_app
from surveyflow.parsers.core import parse_html
from surveyflow.schemas.models import QuestionType

WJX_HTML = """
<html><head><title>示例问卷</title></head><body>
<fieldset class="fieldset" id="fieldset1">
 <div class="field ui-field-contain" id="div1" req="1" topic="1" type="3">
  <div class="field-label"><span class="req">*</span>
   <div class="topicnumber">1.</div><div class="topichtml">你的性别？</div></div>
  <div class="ui-radio"><input id="q1_1" name="q1" type="radio" value="1"/>
   <div class="label" for="q1_1">A. 男</div></div>
  <div class="ui-radio"><input id="q1_2" name="q1" type="radio" value="2"/>
   <div class="label" for="q1_2">B. 女</div></div>
 </div>
 <div class="field ui-field-contain" id="div2" req="1" topic="2" type="4">
  <div class="field-label"><div class="topicnumber">2.</div>
   <div class="topichtml">你用过哪些平台？</div></div>
  <div class="ui-checkbox"><input id="q2_1" name="q2" type="checkbox" value="1"/>
   <div class="label" for="q2_1">A. 甲</div></div>
  <div class="ui-checkbox"><input id="q2_2" name="q2" type="checkbox" value="2"
   rel="tqq2_2"/><div class="label" for="q2_2">B. 其他</div>
   <input class="OtherText" id="tqq2_2" rel="q2_2" type="text"/></div>
 </div>
 <div class="field ui-field-contain" id="div3" req="1" topic="3" type="3">
  <div class="field-label"><div class="topicnumber">3.</div>
   <div class="topichtml">我对现状感到满意。</div></div>
  <div class="ui-radio"><input id="q3_1" name="q3" type="radio" value="1"/>
   <div class="label" for="q3_1">A. 1（完全不符合）</div></div>
  <div class="ui-radio"><input id="q3_2" name="q3" type="radio" value="2"/>
   <div class="label" for="q3_2">B. 2</div></div>
  <div class="ui-radio"><input id="q3_3" name="q3" type="radio" value="3"/>
   <div class="label" for="q3_3">C. 3</div></div>
  <div class="ui-radio"><input id="q3_4" name="q3" type="radio" value="4"/>
   <div class="label" for="q3_4">D. 4</div></div>
  <div class="ui-radio"><input id="q3_5" name="q3" type="radio" value="5"/>
   <div class="label" for="q3_5">E. 5（完全符合）</div></div>
 </div>
</fieldset>
<input id="matrixinput" type="text"/><input id="clipVoteCode" type="text"/>
</body></html>
"""


def test_parse_wjx_structure_dedupes_and_types():
    survey = parse_html(WJX_HTML.encode(), source="url_snapshot")
    assert survey.title == "示例问卷"
    assert [q.id for q in survey.questions] == ["q1", "q2", "q3"]
    q1, q2, q3 = survey.questions
    assert q1.type == QuestionType.single_choice
    assert [o.text for o in q1.options] == ["男", "女"]
    assert q2.type == QuestionType.multiple_choice
    assert [o.text for o in q2.options] == ["甲", "其他"]
    assert q3.type == QuestionType.likert
    assert (q3.scale_min, q3.scale_max) == (1, 5)


def _client(tmp_path):
    app = create_app(database_url=f"sqlite:///{tmp_path}/t.db",
                     data_dir=tmp_path / "data")
    return TestClient(app, raise_server_exceptions=False)


class _FakeResp:
    def __init__(self, status_code=200, content=b"", headers=None):
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}


def _fake_client(resp=None, exc=None, seen=None):
    class Fake:
        def __init__(self, **kw):
            if seen is not None:
                seen.update(kw)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            if exc:
                raise exc
            return resp
    return Fake


def _import(c):
    return c.post("/api/v1/surveys/import-url", json={
        "url": "https://v.wjx.cn/vm/EXAMPLE.aspx", "explicit_fetch": True})


def test_import_url_success_with_browser_headers(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(main_mod, "validate_public_url", lambda u: u)
    monkeypatch.setattr(main_mod.httpx, "AsyncClient",
                        _fake_client(_FakeResp(200, WJX_HTML.encode()), seen=seen))
    with _client(tmp_path) as c:
        r = _import(c)
    assert r.status_code == 201, r.text
    assert len(r.json()["data"]["survey"]["questions"]) == 3
    assert "Mozilla" in seen["headers"]["User-Agent"]


def test_import_url_fetch_error_is_structured_502(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "validate_public_url", lambda u: u)
    monkeypatch.setattr(
        main_mod.httpx, "AsyncClient",
        _fake_client(exc=httpx.ConnectError("blocked")))
    with _client(tmp_path) as c:
        r = _import(c)
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "fetch_failed"
    assert "ConnectError" in r.json()["error"]["message"]


def test_import_url_no_questions_is_structured_422(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "validate_public_url", lambda u: u)
    monkeypatch.setattr(
        main_mod.httpx, "AsyncClient",
        _fake_client(_FakeResp(200, b"<html><title>x</title>login</html>")))
    with _client(tmp_path) as c:
        r = _import(c)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "parse_failed"
