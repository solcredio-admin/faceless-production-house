#!/usr/bin/env bash
# Security acceptance test for the dashboard route guard. Run on emeruth against a dashboard URL:
#   bash tests/auth_security.sh http://127.0.0.1:3029
# Creates throwaway users + sessions directly in the DB (no passwords involved) and removes them afterwards.
set -uo pipefail
cd ~/compose/fphouse
U=${1:-http://127.0.0.1:3029}
pass=0; fail=0
ok() { echo "PASS $1"; pass=$((pass+1)); }
bad() { echo "FAIL $1 (got $2)"; fail=$((fail+1)); }
expect() { [ "$2" = "$3" ] && ok "$1" || bad "$1" "$2"; }

read -r RTOK ATOK < <(docker compose exec -T worker python - <<'EOF'
import os, secrets, psycopg, auth
with psycopg.connect(os.environ["DATABASE_URL"]) as c:
    out = []
    for name, role in (("zz-test-reviewer", "reviewer"), ("zz-test-admin", "admin")):
        uid = c.execute("INSERT INTO users (username, password_hash, role, must_change) VALUES (%s,%s,%s,false) RETURNING id",
                        (name, auth.hash_password(secrets.token_urlsafe(24)), role)).fetchone()[0]
        t = secrets.token_urlsafe(32)
        c.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s,%s,now() + interval '1 hour')", (auth.token_hash(t), uid))
        out.append(t)
print(*out)
EOF
)
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
loc() { curl -s -o /dev/null -w '%{redirect_url}' "$@"; }

# not signed in
expect "anonymous / redirects to sign-in" "$(code $U/)" 307
expect "anonymous /review redirects to sign-in" "$(code $U/review)" 307
expect "anonymous video is refused" "$(code $U/media/P-2026-11-0014/renders/final-v1.mp4)" 401
expect "anonymous API is refused" "$(code $U/api/workers)" 401
expect "sign-in page is open" "$(code $U/login)" 200
expect "forged identity header is ignored" "$(code -H 'x-fph-user: {"id":1,"username":"don","role":"admin"}' $U/office)" 307

# reviewer
R=(-H "Cookie: fph_session=$RTOK")
expect "reviewer sees the review queue" "$(code "${R[@]}" $U/review)" 200
expect "reviewer can't see Build progress" "$(loc "${R[@]}" $U/ | sed 's#.*//[^/]*##')" "/review"
expect "reviewer can't see Worker office" "$(loc "${R[@]}" $U/office | sed 's#.*//[^/]*##')" "/review"
expect "reviewer can't see Users" "$(loc "${R[@]}" $U/users | sed 's#.*//[^/]*##')" "/review"
expect "reviewer can't call admin APIs" "$(code "${R[@]}" $U/api/workers)" 403
expect "reviewer can't list users" "$(code "${R[@]}" $U/api/users)" 403
expect "reviewer can stream review videos" "$(code "${R[@]}" -H 'Range: bytes=0-1023' $U/media/P-2026-11-0014/renders/final-v4.mp4)" 206
expect "media path allowlist holds" "$(code "${R[@]}" $U/media/P-2026-11-0014/script/factsheet-v1.json)" 404

# admin on tailnet vs public host
A=(-H "Cookie: fph_session=$ATOK")
expect "admin sees Build progress (tailnet)" "$(code "${A[@]}" $U/)" 200
expect "admin sees Users (tailnet)" "$(code "${A[@]}" $U/users)" 200
P=(-H "X-FPH-Public: 1")
expect "public host: Build progress does not exist" "$(code "${A[@]}" "${P[@]}" $U/)" 404
expect "public host: Office does not exist" "$(code "${A[@]}" "${P[@]}" $U/office)" 404
expect "public host: admin API does not exist" "$(code "${A[@]}" "${P[@]}" $U/api/workers)" 404
expect "public host: review works for admin" "$(code "${A[@]}" "${P[@]}" $U/review)" 200
expect "public host: sign-in page exists" "$(code "${P[@]}" $U/login)" 200

# writes need our own origin
expect "cross-site review POST is refused" "$(code "${R[@]}" -X POST -H 'Origin: https://evil.example' -H 'Content-Type: application/json' -d '{"decision":"approve","notes":"x"}' $U/api/review/P-2026-11-0014)" 403

# login rate limiting (unknown user, garbage passwords)
for i in 1 2 3 4 5; do code -X POST -H "Origin: $U" -H "Host: ${U#http://}" -H 'Content-Type: application/json' -d '{"username":"zz-nobody","password":"wrong-password-123"}' $U/api/auth/login >/dev/null; done
expect "login locks out after 5 failures" "$(code -X POST -H "Origin: $U" -H "Host: ${U#http://}" -H 'Content-Type: application/json' -d '{"username":"zz-nobody","password":"wrong-password-123"}' $U/api/auth/login)" 429

# security headers
H=$(curl -s -D - -o /dev/null $U/login)
echo "$H" | grep -qi '^x-frame-options: DENY' && ok "X-Frame-Options DENY" || bad "X-Frame-Options" "missing"
echo "$H" | grep -qi '^strict-transport-security' && ok "HSTS header" || bad "HSTS" "missing"

docker compose exec -T db psql -U fphouse -tAc "DELETE FROM users WHERE username LIKE 'zz-test-%'; DELETE FROM login_attempts WHERE username='zz-nobody'" >/dev/null
echo "== $pass passed, $fail failed"
[ $fail = 0 ]
