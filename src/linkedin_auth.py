import http.server, socketserver, urllib.parse, webbrowser, requests, sys, os, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

REDIRECT = "http://localhost:8000/callback"
SCOPES = "openid profile email w_member_social"
auth_code = {}

def set_env(key, value):
    path = ".env"
    lines = open(path).read().splitlines()
    found = False
    for i, line in enumerate(lines):
        if line.startswith(key + "="):
            lines[i] = f"{key}={value}"; found = True
    if not found:
        lines.append(f"{key}={value}")
    open(path, "w").write("\n".join(lines) + "\n")

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.urlparse(self.path).query
        params = urllib.parse.parse_qs(q)
        if "code" in params:
            auth_code["code"] = params["code"][0]
            self.send_response(200); self.end_headers()
            self.wfile.write(b"Got it. You can close this tab and return to the terminal.")
        else:
            self.send_response(400); self.end_headers()
    def log_message(self, *a): pass

def main():
    cid = config.get("LINKEDIN_CLIENT_ID")
    csecret = config.get("LINKEDIN_CLIENT_SECRET")
    assert cid and csecret, "Set LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET in .env first"

    auth_url = ("https://www.linkedin.com/oauth/v2/authorization?response_type=code"
                f"&client_id={cid}&redirect_uri={urllib.parse.quote(REDIRECT)}"
                f"&scope={urllib.parse.quote(SCOPES)}")
    print("Opening browser to authorize...")
    webbrowser.open(auth_url)
    print("If it didn't open, paste this URL into your browser:\n", auth_url)

    with socketserver.TCPServer(("", 8000), Handler) as httpd:
        httpd.handle_request()  # serves exactly one request, then stops

    code = auth_code.get("code")
    assert code, "No code received. Re-run and complete the authorize screen."

    r = requests.post("https://www.linkedin.com/oauth/v2/accessToken", data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
        "client_id": cid, "client_secret": csecret,
    })
    r.raise_for_status()
    tok = r.json()
    set_env("LINKEDIN_ACCESS_TOKEN", tok["access_token"])
    if tok.get("refresh_token"):
        set_env("LINKEDIN_REFRESH_TOKEN", tok["refresh_token"])
        print("Saved access + refresh token.")
    else:
        print("Saved access token. (No refresh token issued — you'll re-auth in ~60 days.)")
    print("Expires in (sec):", tok.get("expires_in"))

if __name__ == "__main__":
    main()