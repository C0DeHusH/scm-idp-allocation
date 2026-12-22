# Brilliant 4 SCM | Weekly allocation and delivery

## Windows quick start

1. Install Python 3.12 with the Windows Python launcher. Extract the entire ZIP to a writable folder.
2. Double-click Start_Local.bat. The first installation requires internet access. Enter a new admin password twice in the console. Characters stay hidden while typing.
3. Sign in as admin at http://127.0.0.1:5050. Keep the console open. Close with Ctrl+C. Subsequent sessions use the same local tower.db. Restarting signs everyone out.

On Linux or macOS run these commands from the extracted directory.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python local.py
```

Local mode is for a single machine. The database starts empty. No reference dashboard passwords or transaction records are included.

## Set up and operate

1. In Master data create an area, its branches, models with unique codes, colors and optional warehouses and suppliers. Create adjacent seven-day periods with unique names such as 2026-W51. The selected start date determines the end date.
2. In Users create Warehouse and Branch accounts. Assign each Branch account to one branch. Create a second Admin for password resets. Existing sessions expire when the account is changed.
3. In Excel import download the template or use the included workbook. Keep row 1 intact. Enter one row per week, branch, model code and color. Match master data exactly. Store codes with leading zeros as Excel text. Enter only new whole units. Remarks may be blank. Preview, correct errors and confirm. Limit each workbook to 5,000 rows and under 4 MB. Existing rows are rejected. Edit existing carry-forward drafts in Weekly allocation or import new quantities before forwarding.
4. In Weekly allocation select the week and approve each draft. Approved quantity changes require an admin reason. Only unapproved drafts without previous balances can be deleted.
5. Warehouse staff use Delivery monitoring. Enter incremental dispatch and receipt quantities. A dispatch requires DR, transporter and dispatch date. For later receipts use the same DR, zero additional dispatch, original dispatch details and actual receipt date. Enter zero for both quantities on status-only updates. Cancellation does not reverse posted movements. Check quantities before posting. The shipment history is append-only.
6. Carry-forward requires approved rows and zero in transit. Select consecutive periods. Review every row, reduce the proposed balance if necessary and explain each reduction. Confirm once. Source records lock permanently. Destination rows are drafts. Existing destination drafts retain their new quantities. Approved destination conflicts stop the whole operation. Approve destination rows after review.
7. Select one week for operating totals. All-week views count each period separately. Report filters use allocation periods and current allocation status. Weekly delivery lists events for the selected allocation week. File exports include matching detail rows and selected columns across pages. Print covers the current page. Use Excel for full Unicode remarks.

## PostgreSQL and Vercel staging

Use a separate managed PostgreSQL database with TLS and a pooled connection URL. Use separate staging and production databases. Install requirements in a Python 3.12 environment. Set DATABASE_URL, SECRET_KEY and a temporary ADMIN_PASSWORD in the environment of a trusted terminal. Generate SECRET_KEY with python -c "import secrets; print(secrets.token_hex(32))". Use a random password of at least 12 characters. The example environment file is a checklist. The app reads process variables directly.

Run python app.py once against the empty database to apply schema.sql and initialize admin. Remove ADMIN_PASSWORD afterward. This initial migration creates missing tables and indexes only. It does not transfer local SQLite records or upgrade existing column definitions. Run future versioned SQL changes on a restored staging copy first.

Push the extracted project contents to a private GitHub repository. Keep app.py at the project root. Exclude credentials, local databases and virtual environments. Import the repository into Vercel with the Flask framework, set DATABASE_URL and SECRET_KEY as private environment variables, and create a preview. Use HTTPS. VERCEL enables secure cookies and requires PostgreSQL. Test login, branch isolation, Excel import, exports, concurrent submissions and week closure on staging before production. Never run local.py on the server.

Enable encrypted daily backups and point-in-time recovery at the database provider. Before upgrades, restore a backup into a separate database and compare week counts, balances, shipment history and audit records. For local backups stop the server before copying tower.db.

## Tests and limits

Run python test_flow.py for a disposable SQLite test. To test PostgreSQL, set TEST_DATABASE_URL to a dedicated empty test database. The test writes example transactions and random credentials. Never point tests at production.

The included test covers login, CSRF, workbook preview/import, duplicate checks, permissions, stale delivery submissions, over-dispatch, three export formats, closing and the 12-unit carry-forward into a 35-unit second week. Browser checks covered desktop navigation and mobile dashboard width. Windows launcher and Vercel deployment were not tested here.

This pilot loads role-visible data into the browser and serializes business writes. Load-test realistic volumes before rollout. Master data is add-only. Roles have fixed permissions. Closed-week corrections, shipment reversals, file attachments and password recovery by email are not implemented. Delivery events double as the status history. Audit timestamps are UTC. Alerts use current records on refresh.
