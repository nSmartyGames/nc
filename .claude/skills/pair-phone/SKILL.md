---
name: pair-phone
description: Pair the current OpenCode session with the phone app via ngrok. Use when the user asks to "pair with phone", "connect my phone", "phone pairing", or open the current session on mobile.
---

# Pair Phone — expose the current OpenCode session to the phone app

Exposes the local OpenCode background server through the stable ngrok URL,
then prints a one-time pairing link + QR for the phone app.

Stable public URL: `https://payphone-elm-reversal.ngrok-free.dev`
(ngrok authtoken lives in the ngrok config; project `ngrok.yml` records the endpoint.)

## Workflow — follow in order

### 1. Ensure the background server is running
```
opencode service status
```
Must print `http://127.0.0.1:49374`. If not, start it:
```
opencode service start
```
Verify the listener:
```
lsof -iTCP -sTCP:LISTEN -P | grep 49374
```

### 2. Start the ngrok tunnel (port 49374 → public URL)
Kill any stale tunnel first, then start a fresh one in the background:
```
pkill -f "ngrok http 49374" 2>/dev/null; true
nohup ngrok http 49374 --url https://payphone-elm-reversal.ngrok-free.dev >/tmp/ngrok-pair.log 2>&1 &
sleep 3
curl -s -o /dev/null -w "%{http_code}\n" https://payphone-elm-reversal.ngrok-free.dev/
```
Expect `200`/`302`/`401` (tunnel up). If it hangs, check `cat /tmp/ngrok-pair.log` and `ps aux | grep ngrok`.

### 3. Print the one-time pairing link
```
opencode pair --url https://payphone-elm-reversal.ngrok-free.dev
```
Output is a single-use `https://payphone-elm-reversal.ngrok-free.dev/auth/connect/<token>` link + QR, expiring in 5 minutes. Show both to the user. If expired, just re-run this command (tunnel stays up).

Without `--url`, `opencode pair` prints a `127.0.0.1` link — desktop-only, useless for the phone. Always pass `--url`.

### 4. Phone side
Open the link (or scan the QR) in the phone browser/app and approve. This pairs the **current session's directory** — run the command from the project root so the phone lands in the right session.

### 5. Cleanup (only when done with the phone)
```
pkill -f "ngrok http 49374"
```
Leave the tunnel running while phone access is still needed; each new phone needs a fresh `opencode pair --url ...` link.

## Notes
- One link = one pairing, 5-minute expiry. Re-run step 3 for extra devices.
- If ngrok reports the URL is already in use by another tunnel, kill old `ngrok` processes (`pkill ngrok`) and retry.
- `ngrok.yml` in the project root documents the endpoint; the working command is the explicit `ngrok http 49374 --url ...` in step 2, not `ngrok start --all`.
