import base64
import json
import os
import re
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .inventory import InventoryError

REPOSITORY = re.compile(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+")
SHA = re.compile(r"[0-9a-f]{40}")
WORKFLOW = "live555-validate.yml"
CHECK = "LIVE555 release validation"


class GitHubError(InventoryError):
    def __init__(self, method, path, status, message):
        super().__init__(f"GitHub {method} {path}: {status} {message}")
        self.status = status


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _urlencode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


class GitHub:
    def __init__(self, token):
        self.token = token
        self.opener = build_opener(NoRedirects())

    def request(self, method, path, data=None, *, missing=False):
        if not path.startswith("/") or path.startswith("//"):
            raise InventoryError("invalid GitHub API path")
        request = Request(
            "https://api.github.com" + path,
            method=method, data=json.dumps(data).encode() if data is not None else None,
            headers={
                "Authorization": f"Bearer {self.token()}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "User-Agent": "live555-release-history",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            with self.opener.open(request, timeout=30) as response:
                payload = response.read()
        except HTTPError as exc:
            if missing and exc.code == 404:
                return None
            raise GitHubError(method, path, exc.code, exc.reason) from exc
        except (URLError, TimeoutError) as exc:
            raise GitHubError(method, path, "unknown outcome:", str(exc)) from exc
        return json.loads(payload) if payload else None

    def items(self, path, key=None, **query):
        for page in range(1, 101):
            url = path + "?" + urlencode({"per_page": 100, "page": page, **query})
            payload = self.request("GET", url)
            items = payload[key] if key else payload
            yield from items
            if len(items) < 100:
                return
        raise InventoryError(f"GitHub listing exceeds supported pagination: {path}")


class InstallationToken:
    def __init__(self, app, installation, key):
        self.app = app
        self.installation = installation
        self.key = str(key)
        self.token = None
        self.expires = 0

    def _jwt(self):
        now = int(time.time())
        header = _urlencode(b'{"alg":"RS256","typ":"JWT"}')
        payload = _urlencode(json.dumps({"iat": now - 30, "exp": now + 480, "iss": str(self.app)}).encode())
        raw = header + b"." + payload
        proc = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", self.key],
            input=raw, capture_output=True, check=False, timeout=10,
        )
        if proc.returncode:
            raise InventoryError("OpenSSL could not sign the GitHub App authentication request")
        return (raw + b"." + _urlencode(proc.stdout)).decode()

    def __call__(self):
        if self.token is None or time.time() >= self.expires:
            response = GitHub(self._jwt).request(
                "POST", f"/app/installations/{self.installation}/access_tokens", {},
            )
            self.token = response["token"]
            self.expires = time.time() + 3000
        return self.token


def configured_clients(config):
    if config.keys() - {"control_repository", "release_repository", "workflow_ref", "workflow_sha",
                        "app_id", "installation_id"}:
        raise InventoryError("GitHub configuration contains unsupported keys; keep credentials out of it")
    control = config.get("control_repository")
    release = config.get("release_repository")
    if (
        not isinstance(control, str) or not REPOSITORY.fullmatch(control)
        or not isinstance(release, str) or not REPOSITORY.fullmatch(release)
        or control.lower() == release.lower()
    ):
        raise InventoryError("configure two distinct GitHub repositories as owner/name")
    ref = config.get("workflow_ref")
    sha = config.get("workflow_sha")
    if not isinstance(ref, str) or not re.fullmatch(r"live555-ci-[A-Za-z0-9._-]+", ref):
        raise InventoryError("workflow_ref must name an immutable live555-ci-* Git tag")
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise InventoryError("workflow_sha must be the full trusted workflow commit ID")
    for field in ("app_id", "installation_id"):
        if type(config.get(field)) is not int or config[field] <= 0:
            raise InventoryError(f"configure a positive GitHub {field}")
    control_token = os.environ.get("LIVE555_CONTROL_TOKEN")
    signing_key = os.environ.get("LIVE555_APP_KEY")
    if not control_token or not signing_key:
        raise InventoryError("set LIVE555_CONTROL_TOKEN and the LIVE555_APP_KEY file path securely")
    installation_token = InstallationToken(config["app_id"], config["installation_id"], signing_key)
    return GitHub(lambda: control_token), GitHub(installation_token)
