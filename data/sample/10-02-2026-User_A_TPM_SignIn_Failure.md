# User A TPM Sign-In Failure

*Completed October 2, 2026*

| Ticket | Status | Location | Device |
|---|---|---|---|
| Microsoft 365 sign-in failure | Resolved | Venue 1 | LAPTOP-001 |

## Ticket Summary
User A could not sign in to Outlook, Teams, or OneDrive on a company laptop. Every Microsoft app showed error 0x80090030 ("The device that is required by this cryptographic provider is not ready for use"). Web sign-in in a browser worked, which pointed at the device, not the account.

## Findings
- dsregcmd /status showed AzureAdJoined: YES but AzureAdPrt: NO, so the device had no Primary Refresh Token.
- tpm.msc reported "The TPM is ready for use, with reduced functionality."
- Event Viewer, under Microsoft-Windows-AAD/Operational, logged repeated TPM key errors at sign-in.
- The laptop had taken a firmware update the night before, which reset the TPM state.

## Actions Completed
- Located the BitLocker recovery key in Entra ID (Devices, the device, BitLocker keys) and confirmed it matched the key ID on the device with manage-bde -protectors -get C:. This was done before touching the TPM.
- Suspended BitLocker for one reboot: manage-bde -protectors -disable C: -RebootCount 1.
- Cleared the TPM from Windows Security (Device security, Security processor details, Security processor troubleshooting, Clear TPM) and rebooted.
- Ran dsregcmd /leave, rebooted, then rejoined through Settings, Accounts, Access work or school.
- Signed User A back in to Office apps and confirmed the PRT with dsregcmd /status (AzureAdPrt: YES).

## Final State
User A signs in to all Microsoft 365 apps with no errors. BitLocker is back on and the protector is active. Device is compliant in Intune.

## User Communication
Told User A the sign-in problem was a security chip on the laptop that lost its settings after an update, and that it is fixed. Asked them to restart once more in the morning and report any prompts.

## Operational Notes
- Always find and verify the BitLocker recovery key before clearing a TPM. Clearing the TPM without the key can lock the drive.
- RMM encryption status is not reliable. Check the key in Entra ID or with manage-bde directly.
- 0x80090030 with AzureAdPrt: NO is the signature for this fault.
