"""Send Discord pings for rendered GitHub mentions in repository events."""

import json
import os
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


REPOSITORY = "Hangi-n42/Trustworthy_Clickbait_AI"
REPOSITORY_URL = f"https://github.com/{REPOSITORY}"
DISCORD_GUILD_ID = "1550368301337673820"
DISCORD_CHANNEL_ID = "1570317114114576544"
SUPPRESS_EMBEDS = 1 << 2
LOGIN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?", re.IGNORECASE | re.ASCII)
WEBHOOK_URL = re.compile(r"https://discord\.com/api/(?:v[0-9]+/)?webhooks/[0-9]+/[\w.-]+", re.ASCII)

SUBJECTS = {
    "issues": ("issue", "이슈", ("title", "body")),
    "issue_comment": ("comment", "이슈 댓글", ("body",)),
    "pull_request_target": ("pull_request", "PR", ("title", "body")),
    "pull_request_review": ("review", "PR 리뷰", ("body",)),
    "pull_request_review_comment": ("comment", "PR 코드 리뷰 댓글", ("body",)),
    "discussion": ("discussion", "Discussion", ("title", "body")),
    "discussion_comment": ("comment", "Discussion 댓글", ("body",)),
    "release": ("release", "릴리스", ("name", "body")),
}


class GitHubMentions(HTMLParser):
    def __init__(self):
        super().__init__()
        self.logins = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag != "a" or "user-mention" not in (attrs.get("class") or "").split():
            return
        match = re.fullmatch(
            r"https://github\.com/([^/]+)", attrs.get("href") or "", re.IGNORECASE
        )
        if match and LOGIN.fullmatch(match[1]):
            self.logins.add(match[1].lower())


def request(service, url, *, data=None, headers=None):
    headers = {"User-Agent": "Clue Discord mention notifier", **(headers or {})}
    if data is not None:
        data = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"

    req = Request(url, data=data, headers=headers)
    for attempt in range(4):
        try:
            with urlopen(req, timeout=15) as response:
                return response.read().decode("utf-8")
        except HTTPError as error:
            with error:
                delay = error.headers.get("Retry-After", "1")
            if service == "Discord" and error.code == 429 and attempt < 3:
                try:
                    delay = float(delay)
                except ValueError:
                    delay = 1
                if 0 <= delay <= 30:
                    time.sleep(delay)
                    continue
            # Error bodies and URLs can contain private content or the webhook token.
            raise RuntimeError(f"{service} returned HTTP {error.code}.") from None
        except (URLError, OSError):
            raise RuntimeError(f"Could not reach {service}.") from None


def render_mentions(text):
    rendered = request(
        "GitHub Markdown",
        "https://api.github.com/markdown",
        data={"text": text, "mode": "gfm", "context": REPOSITORY},
        headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}"},
    )
    mentions = GitHubMentions()
    mentions.feed(rendered)
    return mentions.logins


def mentions_in(fields, members, render):
    found = set()
    for field in fields:
        if field and any(f"@{login}" in field.lower() for login in members):
            found.update(render(field) & members.keys())
    return found


def build_notification(event_name, event, members, render=render_mentions):
    if event.get("repository", {}).get("full_name", "").lower() != REPOSITORY.lower():
        return None

    actor = event.get("sender", {}).get("login", "")
    if actor.lower() not in members:
        return None

    action = event.get("action")
    previous = []
    if event_name == "push":
        if event.get("ref") != "refs/heads/main" or event.get("created") or event.get("deleted"):
            return None
        label, url = "main 커밋", event.get("compare")
        current = [commit.get("message") for commit in event.get("commits", [])]
    else:
        subject_key, label, fields = SUBJECTS[event_name]
        subject = event.get(subject_key) or {}
        url = subject.get("html_url")
        if event_name == "issue_comment" and event.get("issue", {}).get("pull_request"):
            label = "PR 댓글"
        if subject.get("draft") and event_name == "release":
            return None
        current = [subject.get(field) for field in fields]
        if action == "edited":
            changes = event.get("changes") or {}
            if not any("from" in (changes.get(field) or {}) for field in fields):
                return None
            previous = [(changes.get(field) or {}).get("from", subject.get(field)) for field in fields]

    new_mentions = mentions_in(current, members, render) - mentions_in(previous, members, render)
    if not new_mentions:
        return None
    if not url or not url.lower().startswith(REPOSITORY_URL.lower() + "/") or re.search(r"[\s<>]", url):
        raise RuntimeError("The event does not contain a valid source link for this repository.")

    ids = sorted({members[login] for login in new_mentions})
    tags = " ".join(f"<@{member_id}>" for member_id in ids)
    reference = re.match(
        r"/(?:issues|pull|discussions)/([0-9]+)(?:[/?#]|$)", url[len(REPOSITORY_URL):]
    )
    number = f" · **#{reference[1]}**" if reference else ""
    link_url = url.replace("(", "%28").replace(")", "%29")
    return {
        "content": f"{tags}\n**@{actor}** 님이 멘션했습니다.\n[{label} 열기]({link_url}){number}",
        "allowed_mentions": {"parse": [], "users": ids},
        "flags": SUPPRESS_EMBEDS,
    }


def load_members():
    try:
        values = json.loads(os.environ.get("DISCORD_MENTION_USERS") or "{}")
    except ValueError:
        values = {}
    if not isinstance(values, dict) or not values or not all(
        LOGIN.fullmatch(login) and isinstance(user_id, str)
        and re.fullmatch(r"[0-9]{17,20}", user_id)
        for login, user_id in values.items()
    ):
        raise RuntimeError("Set DISCORD_MENTION_USERS to a JSON object of GitHub logins and Discord user IDs.")
    return {login.lower(): user_id for login, user_id in values.items()}


def verified_webhook():
    url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not WEBHOOK_URL.fullmatch(url):
        raise RuntimeError("Set DISCORD_WEBHOOK_URL to the Discord channel's incoming webhook URL.")
    webhook = json.loads(request("Discord", url))
    if (webhook.get("guild_id"), webhook.get("channel_id")) != (DISCORD_GUILD_ID, DISCORD_CHANNEL_ID):
        raise RuntimeError("The webhook points to a different Discord server or channel.")
    return url


def main():
    event_name = os.environ["GITHUB_EVENT_NAME"]
    members = load_members()
    if event_name == "workflow_dispatch":
        verified_webhook()
        print(f"Webhook channel verified. {len(members)} mapped account(s).")
        return

    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    message = build_notification(event_name, event, members)
    if message:
        request("Discord", verified_webhook() + "?wait=true", data=message)
        print("Discord confirmed the notification.")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.exit(str(error))
