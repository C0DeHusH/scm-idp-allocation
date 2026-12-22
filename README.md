# MUTI | MC allocation portal

Python 3.12, Flask, Gunicorn and SQLite. One shared installation for all destinations. All users need HTTPS access to the same server. GitHub stores the source and runs the checks. The included Render Blueprint runs the Python server with a persistent disk. GitHub Pages cannot run this application.

## Deploy from GitHub

1. Extract the ZIP. Create an empty private GitHub repository. Upload the extracted project contents with app.py, Dockerfile and render.yaml at repository root. Include the hidden .github directory and ignore files. Keep the private JSON, spreadsheets, passwords and database off GitHub.
2. In Render, connect the GitHub account, create a Blueprint from the repository and review render.yaml. This configuration uses a paid web service and a 1 GB persistent disk. Review charges before deploying. Keep a single instance with the disk mounted at /data. Do not set LOCAL in production.
3. Supply ADMIN_PASSWORD with a unique random password of at least 14 characters. Save it in the company password manager. SECRET_KEY is generated automatically. After deployment open the service HTTPS URL and sign in as admin. Use separate named accounts for daily work.
4. Before issuing access, check that /data/portal.db persists across a restart. Configure regular separate encrypted backups using SQLite's backup API, restrict access to the database and test a restore on an isolated copy. Review the host's access controls, logs and recovery arrangements with MIS. Prefer a company access gateway with MFA. This application uses local passwords and has no built-in MFA or email recovery.
5. On an empty database choose either the private snapshot import or a fresh allocation. Test with a separate database if you intend to import. Share the HTTPS URL and each account privately. Check GitHub Actions after pushing.

## First use

- Admin can import the supplied Private_W4.json once. It contains 426 lines across 49 destination names from DISTRI DEC 4TH WEEK in alloc.xlsx. The 1,068 units are treated as the starting plan on 21 December 2026. Two units with an Actual Transfer are recorded as dispatched, leaving 1,066 pending. Both share STS MMBL/INT/01479 with a source delivery date of 17 December. Confirm receipt before logging Delivered. Original dates appear in history. Earlier weekly snapshots are excluded to avoid duplicates. Check missing prior orders, branch spelling and changes since export before relying on these figures. The importer is specific to this snapshot. Only upload the trusted file.
- For a fresh start select New allocation. Use a consistent destination name, warehouse, brand, model, quantity and note. Select Reset after adding an order outside the current filters.
- Under Manage access create a unique username with a 14+ character password. Select Branch and the exact destination, or Logistics for all destinations, or Admin for planning and account management. Destinations come from existing allocations. Use a named account per employee. Revoke access immediately when needed. To replace a password revoke and recreate the account for the same employee. The bootstrap admin cannot be revoked in the web UI. Changing ADMIN_PASSWORD after initialization does not reset it.
- Branch users have read-only access to their assigned destination. Search by model, reference or line ID. Select a date to view its Monday–Sunday week in Philippine time. Totals follow filters. Scroll horizontally on small screens. Expand History to see notes. All notes are visible to that destination.
- Admin can Add units or Cancel outstanding units with a reason. For an incorrect destination cancel the unsent quantity and create a corrected line. Never copy pending rows to the next week.
- Logistics records Preparing or Delay with a note, Dispatch with units and STS, and Delivered with units and receipt reference. Enter incremental quantities only. Dispatch reduces pending immediately. Delivery reduces in-transit only. Preparing and Delay do not move units. Check numeric columns for split shipments. The system checks quantities per line, not individual engine numbers or matching STS references. Review before saving. Posted movements have no web undo. Escalate incorrect dispatches or receipts to MIS for controlled reconciliation.
- Opening equals prior pending. To forward equals opening plus new plans and additions less cancellations and dispatches. In transit carries separately. No weekly job is needed. Closed lines remain in their last active week. Entries post at server time with no backdating. If another person saves first, refresh and review before resubmitting.

## Local trial on a trusted computer

Use a separate working directory with Python 3.12. In PowerShell run the following. Enter a test password when prompted. Use localhost only.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m unittest -v
$env:LOCAL="1"
$env:SECRET_KEY=(.venv\Scripts\python -c "import secrets;print(secrets.token_hex())")
$env:ADMIN_PASSWORD=Read-Host "Local test password (14+ characters)"
.venv\Scripts\python -m flask --app app run
```

Open http://127.0.0.1:5000 and sign in as admin. Local data stays in portal.db. Never commit this file. For Linux use python3 -m venv .venv, activate it, install requirements and export the same variables. Run python -m unittest -v for the isolated workflow test.

## Release checklist

Verify the GitHub Docker build, deployment health, restart persistence and backup restoration. Verify each branch mapping using a test login before distribution. The app is designed for one server and modest concurrent use. Monitor database size and response time. Schedule dependency updates and access reviews.
