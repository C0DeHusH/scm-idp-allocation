# SCM Control Tower
Weekly motorcycle allocation, dispatch and branch delivery. Python 3.12, Flask, SQLAlchemy, PostgreSQL or local SQLite. Frontend scripts and licenses are bundled. No Node build needed.

## Start locally
Extract the archive. Open a terminal in the folder containing app.py. Install Python 3.12 and run the following commands on Windows.

    py -3.12 -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    .venv\Scripts\python app.py init
    .venv\Scripts\python app.py

On macOS or Linux use the following.

    python3.12 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    python app.py init
    python app.py

Choose an initial password of 12–128 characters at the hidden prompt. Open http://127.0.0.1:5000 and sign in as admin. No default password or sample business records ship with the app. The development server binds locally. SQLite uses local.db. Without a fixed SECRET_KEY local sessions expire at restart. Use Refresh to reload changes by other operators. After a stale-data warning, close the form and refresh before retrying.

## First planning cycle
1. Under Master data create area then branch, supplier then motorcycle model with code, color and warehouse. Names must be unique within each list. Use distinct model names for variants. Referenced allocation masters are locked to protect history.
2. Create warehouse and branch accounts under User management. Assign exactly one branch to each branch account. Choose the matching role. Accounts can be disabled or have their password reset. Usernames are permanent. Changes revoke existing sessions on the next request.
3. Under Weekly allocation create two consecutive non-overlapping seven-day periods. Use the same weekday for each start. Create draft lines manually or download the Excel template. For import use one warehouse per file, week start YYYY-MM-DD, exact master names and code as text, positive whole units and optional remarks. Up to 1,000 rows and 3.5 MB per request. Preview, correct any errors and confirm. A duplicate week/branch/model/color rejects the batch including duplicates across warehouses.
4. Approve under Allocation management. Only approved records appear to warehouse and branch accounts. Existing drafts can receive balances. Keep next-week lines in draft until closing the prior week. For an existing carried line edit its new allocation separately. Approved new quantities require a reason to change and cannot fall below dispatched commitments after adding prior balance.
5. Use Delivery monitoring → Update. Enter increments, never cumulative amounts. For a dispatch enter a new DR per line, provider and dispatch date. Enter zero received and choose Dispatched. For later receipts enter zero dispatched, the same DR, actual date and units received now. Use Partially Delivered until complete. For a status-only event enter two zeroes. All events remain in History. A cancellation does not release an allocation. Delay is a manual status. Confirm DR quantities carefully. Posted movements have no reversal screen.
6. Under Carry-forward select the source and the following week. Resolve in-transit shipments, approve or remove independent drafts and review each outstanding line. The oldest populated open period must close first. A reduction, including zero, requires a reason. Unforwarded units stay visible in historical remaining and expire from the next plan. Confirm once. The destination must remain a draft, even when its new units were already entered. Close is final. Use a documented open-week adjustment for subsequent planning corrections. Never edit closed records directly.
7. Filter Dashboard by week for current commitments. Available = previous + new. Remaining = available − received. Pending and delayed cards count open lines. Completion uses total received divided by total available. Multiweek totals count recurring commitments each week. Reports use allocation week, including for shipment events. Exports cover all filtered pages and visible columns. Branch views never receive other branches' rows. Dates are business dates. Audit timestamps are UTC.

## PostgreSQL and migration
The app reads the process environment directly. .env.example documents names and is not loaded automatically. Use a private shell or secret manager. Use a separate database for each environment. Set DATABASE_URL to a postgresql:// URL with TLS from your provider, including percent-encoded credentials. Prefer a provider pooler for serverless traffic. Generate SECRET_KEY with python -c "import secrets; print(secrets.token_hex(32))". For HTTPS outside Vercel set PRODUCTION=1. Never commit credentials.

For a fresh database run python app.py init once from a trusted workstation pointed at the intended database using a schema owner. This is the initial migration and role bootstrap. Repeating init creates missing tables but does not reset passwords or alter columns. Use a restricted runtime user with schema usage, table DML and sequence usage. Restrict updates/deletes on audit, movement and carry tables. Future schema changes require versioned ALTER migrations reviewed on a restored staging copy before release. Do not point init at unrelated existing tables.

## GitHub and Vercel
1. Run python test_flow.py in the virtual environment. It uses a temporary SQLite database. For PostgreSQL set EMPTY_TEST_DATABASE_URL to an empty disposable database accessible only to the test runner. The tests write data. Never use an operational database for tests.
2. Initialize Git in the extracted folder, inspect git status, then commit the source, public folder and dotfiles. Push to a private GitHub repository. Keep databases, credentials and real reports out of Git.
3. Import the repository in Vercel, select the folder containing app.py as root and Flask as framework. Leave build/output defaults. Python version is in .python-version. Assets are under public/static. Set DATABASE_URL and SECRET_KEY separately in Preview and Production. VERCEL triggers secure cookies and requires PostgreSQL and a secret of at least 32 characters. Run the initial migration outside the serverless process for each database.
4. Deploy a protected preview first. Check build logs, static assets, login, session persistence, access with all three roles, draft, approval, import, split DR, duplicate close, export and audit. Verify another deployment retains records. Configure login rate limits, origin protection, HTTPS, monitoring and backups. Promote only after acceptance testing. No live deployment was performed.
5. Enable managed daily backups and point-in-time recovery. Before schema releases take an encrypted off-site pg_dump -Fc snapshot. Restore with pg_restore into an isolated empty database, check row counts and validate source/target balances and DR totals before switching credentials. Rehearse recovery quarterly.

## Verification and boundaries
Local API workflow tested with SQLite and PostgreSQL 16. Browser smoke checks covered login, rendering all modules, creating a draft and downloading all three formats. No hosted load or Vercel build test. Global revision checks serialize writes to reject stale screens. The UI loads the full authorized history and paginates locally. Benchmark realistic data and concurrent users before rollout. Large datasets need server-side filtering, pagination and batch exports. Delivery document uploads are disabled. Permissions are fixed by role. Closed weeks cannot be reopened. The app does not integrate with Odoo.

Reference documents
- https://vercel.com/docs/frameworks/backend/flask
- https://vercel.com/docs/functions/runtimes/python
