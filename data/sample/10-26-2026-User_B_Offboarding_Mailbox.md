# User B Offboarding and Mailbox Handling

*Completed October 26, 2026*

| Ticket | Status | Location | System |
|---|---|---|---|
| Employee offboarding | Completed | Corporate | Microsoft 365 |

## Ticket Summary
HR requested offboarding for User B, effective end of day. HR asked that the mailbox stay available to the manager and be kept for records.

## Findings
- User B held a Microsoft 365 Business Premium license.
- A shared mailbox under 50 GB needs no license, and User B's mailbox was 11 GB.
- HR wanted the data kept, so a litigation hold was required before any license change.

## Actions Completed
- Blocked sign-in and revoked sessions: Revoke-MgUserSignInSession -UserId userb@company-a.example.
- Reset the password and removed MFA methods.
- Placed the mailbox on litigation hold: Set-Mailbox userb@company-a.example -LitigationHoldEnabled $true.
- Converted the mailbox to shared: Set-Mailbox userb@company-a.example -Type Shared. Confirmed with Get-Mailbox (RecipientTypeDetails: SharedMailbox).
- Granted the manager Full Access to the shared mailbox.
- Only after the conversion was confirmed, removed the license.
- Gave the manager access to the OneDrive and set a 30 day retention window.

## Final State
Account disabled, mailbox shared and on hold, manager has access, license freed.

## User Communication
Told HR offboarding was done and the manager can open the mailbox in Outlook.

## Operational Notes
- Always convert the mailbox to shared before removing the license. Removing the license first starts the 30 day deletion clock on the mailbox.
- Put the litigation hold on before the conversion when HR wants records kept.
