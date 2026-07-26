from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ["SCHEDULER_ENABLED"] = "false"

from fastapi.testclient import TestClient

from backend.app.main import app


def _require_success(response, *, step: str) -> dict | list:
    if response.is_success:
        return response.json()

    try:
        detail = response.json().get("detail", response.text)
    except ValueError:
        detail = response.text

    raise RuntimeError(
        f"{step} failed with HTTP {response.status_code}: {detail}"
    )


def _masked_address(value: str) -> str:
    local_part, separator, domain = value.partition("@")
    if not separator:
        return "***"
    return f"{local_part[:3]}***@{domain}"


def _gmail_link_is_valid(value: str | None) -> bool:
    if not value:
        return False

    parsed = urlparse(value)
    return (
        parsed.scheme == "https"
        and parsed.netloc == "mail.google.com"
        and parsed.fragment.startswith("inbox/")
    )


def _email_section(briefing: dict) -> dict:
    for section in briefing.get("sections", []):
        if section.get("section_type") == "emails":
            return section
    raise RuntimeError("Generated briefing did not contain an email section.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify the real Gmail-to-daily-briefing flow."
    )
    parser.add_argument("--account-id", type=int)
    parser.add_argument("--page-size", type=int, default=25)
    parser.add_argument("--max-pages", type=int, default=2)
    args = parser.parse_args()

    briefing_date = datetime.now(ZoneInfo("Asia/Kolkata")).date()

    with TestClient(app) as client:
        token_payload = _require_success(
            client.post("/auth/development-token"),
            step="Development authentication",
        )
        headers = {
            "Authorization": f"Bearer {token_payload['access_token']}"
        }

        accounts = _require_success(
            client.get(
                "/emails/accounts",
                params={"provider": "gmail", "status": "active"},
                headers=headers,
            ),
            step="Gmail account lookup",
        )
        account = next(
            (
                item
                for item in accounts
                if args.account_id is None
                or item["id"] == args.account_id
            ),
            None,
        )
        if account is None:
            raise RuntimeError("No matching active Gmail account was found.")

        preference = _require_success(
            client.get("/opportunity-preferences", headers=headers),
            step="Opportunity preference lookup",
        )
        interests = preference.get("interests", [])
        if not preference.get("enabled") or not interests:
            raise RuntimeError(
                "Enable at least one opportunity preference before testing."
            )

        sync_result = _require_success(
            client.post(
                f"/emails/accounts/{account['id']}/sync",
                json={
                    "page_size": args.page_size,
                    "max_pages": args.max_pages,
                    "max_retries": 2,
                    "force_full_sync": False,
                },
                headers=headers,
            ),
            step="Incremental Gmail synchronization",
        )

        selected_messages = _require_success(
            client.get(
                "/emails/messages/daily-briefing",
                params={"limit": 10},
                headers=headers,
            ),
            step="Preference-aware email selection",
        )

        run_result = _require_success(
            client.post(
                "/daily-briefings/generate",
                json={
                    "briefing_date": briefing_date.isoformat(),
                    "timezone": "Asia/Kolkata",
                    "force_regenerate": True,
                },
                headers=headers,
            ),
            step="Daily briefing generation",
        )
        briefing = run_result["briefing"]
        if briefing["status"] != "generated":
            raise RuntimeError(
                "Briefing generation failed: "
                f"{briefing.get('error_message') or 'unknown error'}"
            )

        email_section = _email_section(briefing)
        email_items = email_section.get("items", [])
        invalid_link_ids = [
            item.get("source_id")
            for item in email_items
            if not _gmail_link_is_valid(item.get("url"))
        ]
        missing_reason_ids = [
            item.get("source_id")
            for item in email_items
            if not item.get("metadata", {}).get("selection_reason")
        ]
        if invalid_link_ids:
            raise RuntimeError(
                f"Briefing emails have invalid Gmail links: {invalid_link_ids}"
            )
        if missing_reason_ids:
            raise RuntimeError(
                "Briefing emails have no selection reason: "
                f"{missing_reason_ids}"
            )

        print("Gmail-to-briefing verification passed.")
        print(
            {
                "account_id": account["id"],
                "account": _masked_address(account["email_address"]),
                "interests": interests,
                "sync": {
                    "messages_seen": sync_result["total_messages"],
                    "inserted": sync_result["inserted_count"],
                    "updated": sync_result["updated_count"],
                    "failed": sync_result["failed_count"],
                    "pages": sync_result["page_count"],
                },
                "selected_message_count": len(selected_messages),
                "briefing_email_count": len(email_items),
                "all_briefing_email_links_valid": True,
                "all_briefing_emails_explain_selection": True,
                "briefing_id": briefing["id"],
                "briefing_date": briefing["briefing_date"],
                "notification_id": run_result["notification_id"],
                "generated_text_characters": len(
                    briefing.get("generated_text") or ""
                ),
            }
        )


if __name__ == "__main__":
    main()
