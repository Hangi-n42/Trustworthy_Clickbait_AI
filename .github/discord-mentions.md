# GitHub 멘션 Discord 알림

[`Hangi-n42/Trustworthy_Clickbait_AI`](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI)에서 등록된 팀원이 등록된 계정을 멘션하면 [지정된 Discord 채널](https://discord.com/channels/1550368301337673820/1570317114114576544)에 실제 멤버 멘션, GitHub 작성자 또는 수정자, 원문 링크가 표시됩니다.

- 이슈·PR의 제목, 본문, 일반 댓글, PR 리뷰 본문과 코드 리뷰 댓글, Discussion 제목·본문·댓글, 게시된 릴리스 제목·본문을 확인합니다. 수정 이벤트에서는 기존에 없던 멘션만 보냅니다.
- `main`에 푸시된 커밋 메시지는 푸시당 한 메시지로 묶어 비교 링크를 보냅니다.
- 계정 목록은 알림을 보낼 수 있는 GitHub 계정과 멘션을 받을 Discord 멤버를 함께 정의합니다. 알림은 GitHub가 사용자 멘션으로 렌더링한 등록 계정에만 발송됩니다. 동일한 이벤트에서 같은 멤버는 한 번 멘션됩니다.

## 설정과 확인

1. 저장소의 **Settings → Secrets and variables → Actions → Variables**에서 `DISCORD_MENTION_USERS`를 설정합니다. 값은 `{"github-login":"discord-user-id"}` 형식의 JSON입니다. Discord ID는 문자열로 입력합니다.
2. 대상 Discord 채널의 **채널 편집 → 연동 → 웹후크**에서 새 웹훅을 만듭니다. URL은 같은 GitHub 설정의 **Secrets** 탭에서 `DISCORD_WEBHOOK_URL`로 저장합니다.
3. 워크플로가 `main`에 병합되면 **Actions → Discord mention notifications → Run workflow**로 웹훅의 채널과 계정 설정을 확인할 수 있습니다. 이 확인은 Discord 메시지를 보내지 않습니다.
4. 실제 발송은 등록된 GitHub 계정에서 새 이슈 댓글에 본인 GitHub 계정을 멘션해 확인할 수 있습니다. [워크플로 실행 기록](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/actions/workflows/discord-mentions.yml)과 Discord 메시지를 확인합니다.

포크의 PR 리뷰와 코드 리뷰 댓글은 GitHub가 해당 실행에 저장소 Secret을 제공하는 경우에만 발송할 수 있습니다. 개별 커밋 페이지의 댓글은 GitHub Actions에서 직접 감지할 수 없습니다. 워크플로 수동 재실행은 이미 보낸 메시지를 다시 발송할 수 있습니다.
