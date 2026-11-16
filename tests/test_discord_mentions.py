from unittest.mock import Mock

import pytest

from tools import notify_discord_mentions as notifier


MEMBERS = {
    "team-member": "100000000000000000",
    "another-member": "200000000000000000",
    "third-member": "300000000000000000",
}
ISSUE_URL = notifier.REPOSITORY_URL + "/issues/123"


@pytest.fixture
def issue_event():
    return {
        "action": "edited",
        "repository": {"full_name": notifier.REPOSITORY},
        "sender": {"login": "Team-Member"},
        "issue": {
            "title": "@another-member",
            "body": "@another-member @third-member",
            "html_url": ISSUE_URL,
        },
        "changes": {"body": {"from": "original body"}},
    }


def test_github_html_uses_only_rendered_user_mentions():
    parser = notifier.GitHubMentions()
    parser.feed(
        '<a class="user-mention notranslate" href="https://github.com/Third-Member">@Third-Member</a>'
        '<code>@another-member</code>'
        '<a href="mailto:test@team-member.com">test@team-member.com</a>'
        '<a href="https://github.com/another-member">profile link</a>'
        '<a class="team-mention" href="https://github.com/orgs/team-member/teams/test">team</a>'
    )
    assert parser.logins == {"third-member"}


def test_edit_pings_only_accounts_new_to_the_content(issue_event):
    render = Mock(side_effect=lambda text: {word[1:] for word in text.split() if word.startswith("@")})

    payload = notifier.build_notification("issues", issue_event, MEMBERS, render=render)

    assert payload["allowed_mentions"] == {"parse": [], "users": [MEMBERS["third-member"]]}
    assert payload["content"].splitlines() == [
        f"<@{MEMBERS['third-member']}>",
        "**@Team-Member** 님이 멘션했습니다.",
        f"[이슈 열기]({ISSUE_URL}) · **#123**",
    ]
    assert payload["flags"] == 4


def test_duplicate_mentions_in_one_comment_ping_once(issue_event):
    url = notifier.REPOSITORY_URL + "/pull/123#issuecomment-1"
    issue_event.update(
        action="created",
        issue={"pull_request": {"url": "unused"}},
        comment={"body": "@third-member @third-member @unmapped", "html_url": url},
    )

    payload = notifier.build_notification(
        "issue_comment", issue_event, MEMBERS, render=Mock(return_value={"third-member", "unmapped"})
    )

    assert payload["allowed_mentions"]["users"] == [MEMBERS["third-member"]]
    assert payload["content"].splitlines()[-1] == f"[PR 댓글 열기]({url}) · **#123**"


def test_release_link_handles_parentheses_and_has_no_number(issue_event):
    release_url = notifier.REPOSITORY_URL + "/releases/tag/v1(beta)"
    issue_event.update(
        action="published",
        release={"body": "@third-member", "html_url": release_url},
    )

    payload = notifier.build_notification(
        "release", issue_event, MEMBERS, render=Mock(return_value={"third-member"})
    )

    assert payload["content"].splitlines()[-1] == (
        f"[릴리스 열기]({notifier.REPOSITORY_URL}/releases/tag/v1%28beta%29)"
    )


def test_external_author_cannot_trigger_a_notification(issue_event):
    issue_event["sender"]["login"] = "external"
    render = Mock()

    assert notifier.build_notification("issues", issue_event, MEMBERS, render=render) is None
    render.assert_not_called()


def test_webhook_cannot_send_to_another_channel(monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/12345/test-token")
    monkeypatch.setattr(
        notifier, "request", Mock(return_value='{"guild_id":"1550368301337673820","channel_id":"999"}')
    )

    with pytest.raises(RuntimeError, match="different Discord server or channel"):
        notifier.verified_webhook()
