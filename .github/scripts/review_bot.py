import os, json, requests, textwrap

# Configs
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL   = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
GITHUB_TOKEN   = os.getenv("GITHUB_TOKEN")
REPO           = os.getenv("GITHUB_REPOSITORY")
EVENT_PATH     = os.getenv("GITHUB_EVENT_PATH", "")

assert GEMINI_API_KEY, "GEMINI_API_KEY missing"
assert GITHUB_TOKEN, "GITHUB_TOKEN missing"
assert REPO, "GITHUB_REPOSITORY missing"
assert EVENT_PATH and os.path.exists(EVENT_PATH), "GITHUB_EVENT_PATH not found"

with open(EVENT_PATH, "r", encoding="utf-8") as f:
    event = json.load(f)

pr_number = event["pull_request"]["number"]

diff_path = "diff.patch"
if not os.path.exists(diff_path):
    open(diff_path, "w").close()

with open(diff_path, "r", encoding="utf-8", errors="replace") as f:
    diff_text = f.read().strip()

if not diff_text:
    requests.post(
        f"https://api.github.com/repos/{REPO}/issues/{pr_number}/comments",
        headers={
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json"
        },
        json={"body": "🤖 No changes detected in diff. Skipping AI review."},
        timeout=60
    )
    raise SystemExit(0)

MAX_CHARS = 120_000
truncated = False
if len(diff_text) > MAX_CHARS:
    diff_text = diff_text[:MAX_CHARS] + "\n... [truncated]"
    truncated = True

import google.generativeai as genai
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel(GEMINI_MODEL)

prompt = textwrap.dedent(f"""
You are a senior software engineer performing a pull-request code review.

INPUT:
- Unified git diff with 0 context lines (U=0). Files may be truncated.

TASK:
- Provide specific, actionable review comments grouped by filename.
- Focus on: correctness/bugs, security, performance, readability, API misuse, test coverage, docs.
- Suggest concrete fixes or improved code snippets where helpful.
- Be concise. Prefer bullet points. Use fenced code blocks for examples.
- If truncated, note what else you would check.

DIFF START
{diff_text}
DIFF END
""").strip()

try:
    resp = model.generate_content(prompt)
    ai_feedback = resp.text.strip() if hasattr(resp, "text") else str(resp)
except Exception as e:
    ai_feedback = f"Failed to get review from Gemini: `{e}`"

body_lines = [
    "🤖 **Automated AI Code Review (Gemini)**",
    "",
    ai_feedback or "_No feedback produced._"
]
if truncated:
    body_lines.append(
        "\n> Note: Diff was truncated due to size limits; consider smaller PRs or file-by-file reviews."
    )

comment_body = "\n".join(body_lines)

if os.getenv("DRY_RUN") == "1":
    print(comment_body)
    raise SystemExit(0)

r = requests.post(
    f"https://api.github.com/repos/{REPO}/issues/{pr_number}/comments",
    headers={
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    },
    json={"body": comment_body},
    timeout=120
)

if r.status_code >= 300:
    raise RuntimeError(f"GitHub comment failed: {r.status_code} {r.text}")
