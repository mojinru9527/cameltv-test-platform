"""Real local browser/API identity journeys; no live data or approval mutation."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import pytest

from app.aiqe.security import PolicyDecision, TargetPolicy
from app.schemas.sports_qa import SportsSuiteIn
from app.services import sports_qa_business as business, sports_qa_entity_pages as pages, sports_qa_public as public
from app.services.sports_qa_validation import validate_suite

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture()
def entity_site(monkeypatch):
    options = {"wrong_detail": False, "wrong_heading": False, "empty": False, "gateway": False,
               "foreign": False, "absolute": False}
    requests = []
    entities = {
        "league": {"id": "c1", "name": "A League"},
        "team": {"id": "t1", "name": "A Team"},
        "player": {"playerId": "p1", "name": "A Player"},
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlsplit(self.path)
            requests.append(self.path)
            value = None
            if parsed.path.startswith("/camel-service/"):
                for mode, spec in public.PUBLIC_SPECS.items():
                    if mode == "public_faq":
                        continue
                    kind = {"public_competition": "league", "public_team": "team", "public_player": "player"}[mode]
                    row = entities[kind]
                    if parsed.path == "/camel-service" + spec["list"]:
                        data = [] if options["empty"] else [row]
                        if kind == "league":
                            data = {"records": data, "hotRecords": []}
                        value = {"status": 200, "data": data}
                        if options["gateway"]:
                            value = {"code": 404, "msg": "NOT FOUND"}
                    if parsed.path == "/camel-service" + spec["detail"]:
                        identity = row.get("id", row.get("playerId"))
                        assert parse_qs(parsed.query)[spec["query"]] == [identity]
                        detail = {"id": "wrong" if options["wrong_detail"] else identity, "name": row["name"]}
                        value = {"status": 200, "data": [detail] if spec["detail_list"] else detail}
                if value is None:
                    self.send_error(404)
                    return
                raw, content_type = json.dumps(value).encode(), "application/json"
            else:
                if parsed.path == "/":
                    links = []
                    for kind, row in entities.items():
                        path = f"/{kind}/{quote(row['name'])}"
                        if kind != "league":
                            path += "/" + row.get("id", row.get("playerId"))
                        if options["foreign"]:
                            path = "https://production.invalid" + path
                        elif options["absolute"]:
                            path = f"http://127.0.0.1:{self.server.server_port}" + path
                        links.append(f'<a href="{path}">{row["name"]}</a>')
                    text = "<h1>Football</h1>" + "".join(links)
                else:
                    kind = parsed.path.split("/")[1]
                    title = "Wrong entity" if options["wrong_heading"] else entities[kind]["name"]
                    text = f"<h1>{title}</h1>"
                raw, content_type = text.encode(), "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(pages, "WEB", origin)
    monkeypatch.setattr(public, "PREFIX", origin + "/camel-service")
    policy = TargetPolicy(
        decision=PolicyDecision.ALLOW, project_id=1, allowed_hosts=("127.0.0.1",),
        allowed_ports=(server.server_port,), allowed_methods=("GET",), allow_private_cidrs=("127.0.0.1/32",),
    )
    try:
        yield policy, options, requests, entities
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("mode", list(pages.ENTITY_PAGE_SPECS))
def test_real_api_to_observed_page_uses_round_identity_and_saves_evidence(entity_site, mode):
    policy, _, requests, _ = entity_site
    result = business.execute_business_check({"sports_business_check": mode}, policy)
    assert result.status == "PASSED", result.detail
    assert result.data["json"]["checks"]["entity_page_consistent"]
    proof = result.detail["public_comparison"]
    assert proof["identity"]["expected"] == proof["identity"]["actual"]
    assert result.detail["public_selection"]["page_route"] in requests
    assert sum(e.artifact_type == "screenshot" for e in result.evidence) == 1
    assert sum(e.artifact_type == "trace" for e in result.evidence) == 1
    if mode == "competition_page_identity":
        assert proof["fields"]["page_identity"]["basis"] == "name-only route; page ID not observable"


@pytest.mark.parametrize("option,status,code", [
    ("wrong_detail", "FAILED", "ENTITY_PAGE_DETAIL_MISMATCH"),
    ("wrong_heading", "FAILED", "BROWSER_BUSINESS_CHECK_FAILED"),
    ("empty", "BLOCKED", "ENTITY_PAGE_CATALOG_EMPTY"),
    ("gateway", "BLOCKED", "ENTITY_PAGE_CATALOG_UNAVAILABLE"),
    ("foreign", "FAILED", "ENTITY_PAGE_UNREVIEWED_LINK"),
])
def test_business_failures_and_missing_contract_are_not_passing(entity_site, option, status, code):
    policy, options, _, _ = entity_site
    options[option] = True
    result = business.execute_business_check({"sports_business_check": "team_page_identity"}, policy)
    assert result.status == status, result.detail
    assert result.error_class == code
    assert not result.data["json"]["checks"]["entity_page_consistent"]
    assert any(e.artifact_type == "trace" for e in result.evidence)


def test_same_origin_absolute_observed_link_is_supported(entity_site):
    policy, options, _, _ = entity_site
    options["absolute"] = True
    assert business.execute_business_check({"sports_business_check": "player_page_identity"}, policy).status == "PASSED"


@pytest.mark.parametrize("kind,rows,links,code", [
    ("team", [{"id": "a", "name": "A"}, {"id": "a", "name": "B"}], [], "ENTITY_PAGE_AMBIGUOUS_ID"),
    ("league", [{"id": "a", "name": "A"}, {"id": "b", "name": "A"}],
     [{"href": "/league/A", "visible": True}], "ENTITY_PAGE_AMBIGUOUS_NAME"),
    ("team", [{"id": "a", "name": "A"}], [{"href": "/team/A/b", "visible": True}],
     "ENTITY_PAGE_ENTRY_UNAVAILABLE"),
])
def test_ambiguous_identity_and_unmatched_routes_never_fall_back(kind, rows, links, code):
    check = business.BusinessCheck(None)
    spec = public.PUBLIC_SPECS["public_competition" if kind == "league" else "public_team"]
    with pytest.raises(public.PublicCheckStop) as error:
        pages._choose(check, rows, spec, kind, links, "test")
    assert error.value.code == code


@pytest.mark.parametrize("field,value", [
    ("url", "https://production.invalid/"), ("headers", {"Authorization": "secret"}),
    ("entity_id", "fixed"), ("actions", [{"type": "click"}]),
])
def test_frozen_entity_page_scope_rejects_caller_changes(field, value):
    raw = json.loads((ROOT / "docs/sports-qa/suite.test5-entity-pages.json").read_text(encoding="utf8"))
    raw["cases"][0]["node"]["input"][field] = value
    with pytest.raises(Exception):
        validate_suite(SportsSuiteIn.model_validate(raw))


def test_entity_drafts_validate_and_preserve_all_27_existing_cases():
    docs = ROOT / "docs/sports-qa"
    old = json.loads((docs / "suite.test5-expanded-27-v2.json").read_text(encoding="utf8"))
    new = json.loads((docs / "suite.test5-expanded-30.json").read_text(encoding="utf8"))
    separate = json.loads((docs / "suite.test5-entity-pages.json").read_text(encoding="utf8"))
    assert new["cases"][:27] == old["cases"]
    assert new["cases"][27:] == separate["cases"]
    assert len(validate_suite(SportsSuiteIn.model_validate(new))["nodes"]) == 30
    assert len(validate_suite(SportsSuiteIn.model_validate(separate))["nodes"]) == 3
