# Venue 3 Phishing Email Investigation

*Completed August 19, 2026*

| Ticket | Status | Location | System |
|---|---|---|---|
| Suspicious email reported | Resolved | Venue 3 | Defender for Office 365 |

## Ticket Summary
A manager at Venue 3 reported an email claiming to be a voicemail notification with an attached HTML file. They opened the attachment but did not enter a password.

## Findings
- Threat Explorer showed the same message delivered to 6 mailboxes across the tenant.
- The HTML attachment loaded a fake Microsoft sign-in page.
- Sign-in logs showed no successful sign-ins from unfamiliar locations for the reporting user.
- Advanced Hunting (EmailEvents joined with UrlClickEvents) showed no clicks through to the credential page.

## Actions Completed
- Soft deleted the message from all 6 mailboxes with a Threat Explorer remediation action.
- Blocked the sender domain in the Tenant Allow/Block List.
- Revoked the reporting user's sessions as a precaution and required a password change.
- Confirmed no inbox rules had been created on the user's mailbox.

## Final State
Message removed tenant-wide, sender blocked, no sign of compromise.

## User Communication
Thanked the manager for reporting it and explained that opening it was low risk because no password was entered.

## Operational Notes
- Check for inbox rules on any user who interacted with a phishing message. Forwarding rules are the most common sign of a compromise.
