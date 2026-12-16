"""Keycloak broker for a single local workspace. Tokens never reach console JS."""

from base64 import urlsafe_b64encode
from hashlib import sha256
import re
from secrets import compare_digest,token_urlsafe
from time import time
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import Request
from fastapi.responses import JSONResponse,RedirectResponse


ISSUER = "http://localhost:18080/realms/aiops"
CLIENT = "aiops-console"
OIDC = "/protocol/openid-connect"
INGRESS = re.compile(r"/api/apps/([a-z][a-z0-9_-]{0,39})/(events|forward|prometheus|v1/(?:logs|metrics|traces))")


def deny(status,message):
    return JSONResponse({"detail":message},status_code=status,headers={"Cache-Control":"no-store"})


def equal(value,expected):
    return isinstance(value,str) and value.isascii() and compare_digest(value,expected)


class Keycloak:
    def __init__(self,port,container=False):
        self.origin = f"http://127.0.0.1:{port}"
        self.callback = self.origin+"/auth/callback"
        self.backend = ("http://keycloak:8080/realms/aiops" if container else ISSUER)+OIDC
        self.pending = {}
        self.sessions = {}
        self.keys = None
        self.refresh_at = 0
        self.cookie = f"aiops_{port}"

    def prune(self):
        now = time()
        for store in (self.pending,self.sessions):
            for key in list(store):
                if store[key]["expires"]<=now:
                    del store[key]

    def login(self):
        if len(self.pending)>=256:
            return deny(429,"Trop de demandes de connexion.")
        state,nonce,binding,verifier = (token_urlsafe(32) for _ in range(4))
        self.pending[state] = dict(nonce=nonce,binding=binding,verifier=verifier,expires=time()+180)
        challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        query = urlencode(dict(client_id=CLIENT,response_type="code",scope="openid",state=state,
                               nonce=nonce,code_challenge=challenge,code_challenge_method="S256",
                               redirect_uri=self.callback,prompt="login"))
        reply = RedirectResponse(ISSUER+OIDC+"/auth?"+query,303)
        reply.set_cookie(self.cookie+"_login",binding,max_age=180,httponly=True,samesite="lax",path="/auth")
        return reply

    async def decode(self,token):
        header = jwt.get_unverified_header(token)
        if header["alg"]!="RS256" or not isinstance(header["kid"],str):
            raise ValueError("signature")
        if time()>=self.refresh_at:
            async with httpx.AsyncClient(trust_env=False,timeout=5) as client:
                resp = await client.get(self.backend+"/certs")
                self.keys = jwt.PyJWKSet.from_dict(resp.raise_for_status().json())
                self.refresh_at = time()+60
        key = self.keys[header["kid"]]
        if key.key_type!="RSA" or key.public_key_use not in (None,"sig"):
            raise ValueError("signing key")
        return jwt.decode(token,key.key,algorithms=["RS256"],issuer=ISSUER,audience=CLIENT,
                          options={"require":["exp","iat","sub","iss","aud","azp"]})

    async def finish(self,request):
        state = request.query_params.get("state")
        pending = self.pending.get(state)
        if not pending or not equal(request.cookies.get(self.cookie+"_login"),pending["binding"]):
            return deny(401,"Connexion expirée ou invalide. Revenez à l’accueil.")
        del self.pending[state]
        code = request.query_params.get("code")
        if not code or len(code)>2048:
            return deny(401,"Connexion annulée. Revenez à l’accueil.")
        async with httpx.AsyncClient(trust_env=False,timeout=6) as client:
            response = await client.post(self.backend+"/token",data=dict(grant_type="authorization_code",
                client_id=CLIENT,code=code,redirect_uri=self.callback,code_verifier=pending["verifier"]))
            tokens = response.raise_for_status().json()
        claims = await self.decode(tokens["id_token"])
        if claims["azp"]!=CLIENT or not equal(claims.get("nonce"),pending["nonce"]):
            return deny(401,"Identité non vérifiée.")
        roles = claims.get("aiops_roles",[])
        if not isinstance(roles,list) or not ("aiops-operator" in roles or "aiops-viewer" in roles):
            return deny(403,"Aucun rôle AiOps attribué. Contactez l’administrateur.")
        if len(self.sessions)>=256:
            return deny(429,"Nombre maximal de sessions atteint.")
        self.sessions.pop(request.cookies.get(self.cookie),None)
        token = token_urlsafe(32)
        expires = min(time()+900,int(claims["exp"]))
        self.sessions[token] = dict(expires=expires,role="operator" if "aiops-operator" in roles else "viewer",
                                    refresh=tokens.get("refresh_token"))
        reply = RedirectResponse(self.origin+"/",303)
        reply.delete_cookie(self.cookie+"_login",path="/auth")
        reply.set_cookie(self.cookie,token,max_age=max(1,int(expires-time())),httponly=True,samesite="lax")
        return reply

    async def logout(self,request):
        session = self.sessions.pop(request.cookies.get(self.cookie),None)
        reply = JSONResponse(dict(signed_out=True))
        reply.delete_cookie(self.cookie)
        if session and session["refresh"]:
            try:
                async with httpx.AsyncClient(trust_env=False,timeout=4) as client:
                    await client.post(self.backend+"/logout",data=dict(client_id=CLIENT,
                                      refresh_token=session["refresh"]))
            except httpx.HTTPError:
                pass  # Local session is already invalid; new login always prompts.
        return reply

    async def authorize(self,request: Request):
        self.prune()
        path = request.url.path
        if path in ("/health/live","/health/ready") or path.startswith("/static/"):
            return None
        if "http://"+request.headers["host"]!=self.origin:
            if request.method=="GET" and path=="/":
                return RedirectResponse(self.origin+"/",303)
            return deny(403,"Utilisez l’adresse 127.0.0.1 de la console.")
        if path=="/auth/callback" and request.method=="GET":
            return await self.finish(request)
        if path=="/api/logout" and request.method=="POST":
            return await self.logout(request)
        if path=="/" and request.method=="GET" and request.cookies.get(self.cookie) not in self.sessions:
            return self.login()
        auth = request.headers.get("authorization","")
        match = INGRESS.fullmatch(path)
        if auth.startswith("Bearer ") and match and request.method=="POST":
            claims = await self.decode(auth[7:])
            if claims.get("typ")!="Bearer" or claims["azp"]!="aiops-ingest-"+match[1]:
                return deny(403,"Émetteur non autorisé.")
            return None
        session = self.sessions.get(request.cookies.get(self.cookie))
        if not session:
            return deny(401,"Connexion Keycloak requise.")
        request.state.account = dict(role=session["role"],expires=session["expires"])
        if request.method!="GET" and session["role"]!="operator":
            return deny(403,"Accès en lecture seule.")
        return None

    async def guard(self,request):
        try:
            return await self.authorize(request)
        except httpx.HTTPError:
            return deny(503,"Keycloak indisponible. Revenez à l’accueil pour réessayer.")
        except (jwt.PyJWTError,ValueError,TypeError,KeyError,OverflowError):
            return deny(401,"Identité non vérifiée. Revenez à l’accueil.")
