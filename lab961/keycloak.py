"""Disposable Keycloak integration. Test identities exist only in the temporary realm."""

import json
import os
from pathlib import Path
from secrets import token_urlsafe
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic,sleep,time

import httpx
from playwright.sync_api import sync_playwright,expect


ROOT = Path(__file__).resolve().parents[1]
SITE = "http://127.0.0.1:18960"
ISSUER = "http://localhost:18080/realms/aiops"


def exercise(password,secret):
    with httpx.Client(trust_env=False,timeout=8) as c:
        deadline = monotonic()+120
        while monotonic()<deadline:
            try:
                r = c.get(ISSUER+"/.well-known/openid-configuration")
                if r.status_code==200 and r.json()["issuer"]==ISSUER:
                    break
            except httpx.TransportError:
                pass
            sleep(1)
        else:
            raise RuntimeError("Keycloak startup failed")
        assert c.get(SITE+"/api/live",headers={"X-AiOps":"live"}).status_code==401
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome",headless=True)
        for role in ("none","viewer","operator"):
            context = chrome.new_context()
            page = context.new_page()
            page.goto(SITE)
            page.locator("#username").fill("test-"+role,timeout=12000)
            page.locator("#password").fill(password)
            page.locator("#kc-login").click()
            if role=="none":
                expect(page.locator("body")).to_contain_text("Aucun rôle",timeout=12000)
                context.close()
                continue
            account = page.locator("#account")
            expect(account).to_have_text("Opérateur" if role=="operator" else "Lecture seule",timeout=15000)
            headers = {"X-AiOps":"live"}
            assert context.request.get(SITE+"/api/live",headers=headers).json()["account"]["role"]==role
            payload = dict(name="Essai",key="trial",namespace="lab/web/demo/trial",
                           documents={"test.md":"U2VydmljZSBhcGkgdjEKUmVxdWVzdCB0aW1lb3V0OiA1MDAgbXMK"})
            response = context.request.post(SITE+"/api/apps",headers=headers,data=payload)
            assert response.status==(200 if role=="operator" else 403),response.status
            account.click()
            page.get_by_role("button",name="Se déconnecter").click()
            expect(page.locator("#username")).to_be_visible(timeout=15000)
            assert context.request.get(SITE+"/api/live",headers=headers).status==401
            context.close()
        chrome.close()
    with httpx.Client(trust_env=False,timeout=10) as c:
        token = c.post(ISSUER+"/protocol/openid-connect/token",data=dict(grant_type="client_credentials",
            client_id="aiops-ingest-trial",client_secret=secret)).raise_for_status().json()["access_token"]
        headers = {"X-AiOps":"live","Authorization":"Bearer "+token}
        event = dict(namespace="lab/web/demo/trial",service="api",version="v1",at=time(),id="1",duration_ms=10)
        assert c.post(SITE+"/api/apps/trial/events",headers=headers,json=event).status_code==200
        assert c.post(SITE+"/api/apps/other/events",headers=headers,json=event).status_code==403
        assert c.get(SITE+"/api/live",headers=headers).status_code==401
    print("Keycloak: anonymous, unassigned, viewer, operator, logout and scoped delivery verified")


def run():
    password,secret = token_urlsafe(32),token_urlsafe(32)
    realm = json.loads((ROOT/"infra/aiops-realm.json").read_bytes())
    realm["users"] = [dict(username="test-"+role,enabled=True,emailVerified=True,
        email=f"{role}@example.invalid",firstName="Test",lastName=role,
        realmRoles=[] if role=="none" else ["aiops-"+role],
        credentials=[dict(type="password",value=password,temporary=False)]) for role in ("none","viewer","operator")]
    realm["clients"].append(dict(clientId="aiops-ingest-trial",secret=secret,serviceAccountsEnabled=True,
        standardFlowEnabled=False,directAccessGrantsEnabled=False,protocol="openid-connect",
        protocolMappers=[dict(name="console",protocol="openid-connect",protocolMapper="oidc-audience-mapper",
            config={"included.client.audience":"aiops-console","access.token.claim":"true"})]))
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"aiops-realm.json"
        path.write_text(json.dumps(realm),encoding="utf8")
        path.chmod(0o644)
        override = Path(tmp)/"fixture.json"
        override.write_text(json.dumps({"services":{"keycloak":{"volumes":[dict(type="bind",source=str(path),
            target="/opt/keycloak/data/import/aiops-realm.json",read_only=True)]}}}),encoding="utf8")
        args = ["docker","compose","-p","identity961-"+os.urandom(6).hex(),"-f",
                str(ROOT/"infra/compose.v961.yml"),"-f",str(override)]
        def compose(*cmd):
            return subprocess.run([*args,*cmd],env=dict(os.environ,KC_BOOTSTRAP_ADMIN_PASSWORD=token_urlsafe(),
                AIOPS_PORT="18960",AIOPS_SLOT="primary"),check=True,timeout=180,capture_output=True)
        if compose("ps","-aq").stdout.strip():
            raise RuntimeError("Nonempty project")
        try:
            compose("up","-d","--no-build")
            exercise(password,secret)
        finally:
            compose("down","--volumes","--timeout","10")


if __name__=="__main__":
    run()
