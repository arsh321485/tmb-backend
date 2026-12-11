import time

import requests
from django.core.management.base import BaseCommand

from chatbot.models import ChatbotInstall
from workspaces.models import Workspace


class Command(BaseCommand):
    """
    Fully resets a workspace so the next person to connect Slack is treated
    as a brand-new install (gets a fresh Command Center channel + the
    chained TestMyPlan Assistant install). Unlike just deleting the
    `workspaces`/`chatbot_installs` records by hand in MongoDB, this also
    cleans up the Slack side first (archives the old Command Center
    channel) while the bot token is still known -- once the `workspaces`
    record is deleted there is no way to act on that workspace's Slack
    channels again.
    """

    help = "Archive a workspace's Command Center channel and delete its install records."

    def add_arguments(self, parser):
        parser.add_argument("team_id", help="Slack team id, e.g. T0BS9K6MT6G")
        parser.add_argument(
            "--yes", action="store_true", help="Actually perform the reset (otherwise dry-run only)."
        )

    def handle(self, *args, **options):
        team_id = options["team_id"]
        dry_run = not options["yes"]

        workspace = Workspace.objects(team_id=team_id).first()
        if not workspace:
            self.stdout.write(self.style.WARNING(f"No workspace found for team_id={team_id}; nothing to do."))
            return

        self.stdout.write(f"Workspace: {workspace.team_name} ({team_id})")
        self.stdout.write(f"Installed by: {workspace.installed_by_slack_user_id}")

        # Both the real Command Center channel and the paywall/pricing
        # channel use cached, fixed names (testmyplan-command-center /
        # testmyplan-get-started) -- either one left merely archived
        # blocks that exact name forever, so a later reinstall's
        # conversations.create would hit "name_taken".
        channel_ids = {
            "command-center": workspace.new_design_preview_channel_id,
            "paywall": getattr(workspace, "paywall_channel_id", None),
        }
        for label, channel_id in channel_ids.items():
            if not channel_id:
                continue
            if dry_run:
                self.stdout.write(
                    f"[dry-run] Would rename {label} channel {channel_id} out of the way, then archive it"
                )
                continue

            headers = {"Authorization": f"Bearer {workspace.bot_token}"}
            rename_resp = requests.post(
                "https://slack.com/api/conversations.rename",
                headers=headers,
                json={"channel": channel_id, "name": f"testmyplan-{label}-old-{int(time.time())}"},
                timeout=10,
            ).json()
            if not rename_resp.get("ok"):
                self.stdout.write(
                    self.style.WARNING(f"Could not rename {channel_id}: {rename_resp.get('error')}")
                )

            resp = requests.post(
                "https://slack.com/api/conversations.archive",
                headers=headers,
                json={"channel": channel_id},
                timeout=10,
            ).json()
            if resp.get("ok") or resp.get("error") == "already_archived":
                self.stdout.write(self.style.SUCCESS(f"Renamed and archived {label} channel {channel_id}"))
            else:
                self.stdout.write(self.style.WARNING(f"Could not archive {channel_id}: {resp.get('error')}"))

        chatbot_install = ChatbotInstall.objects(team_id=team_id).first()

        if dry_run:
            self.stdout.write("[dry-run] Would delete the `workspaces` record.")
            self.stdout.write("[dry-run] Re-run with --yes to actually perform this reset.")
            return

        workspace.delete()
        self.stdout.write(self.style.SUCCESS("Deleted the `workspaces` record."))

        if chatbot_install:
            self.stdout.write(
                "Note: `chatbot_installs` record left in place -- TestMyPlan Assistant is "
                "shared workspace-wide and does not need reinstalling."
            )
