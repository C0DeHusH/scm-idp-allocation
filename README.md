# MUTI Allocation Monitoring

This standalone Flask edition replaces the old dashboard interface. It uses the active branches and models from delivery_master.json and accepts the existing Delivery Allocation sheet. It starts empty with separate accounts. Original login credentials, historical transactions and Vercel Blob data are not migrated.

## Windows setup on one host

Install Python 3.11 or later. Extract the ZIP and open PowerShell inside Allocation. Run each command below. Keep the generated secret private and reuse it when restarting.

    python -m venv .venv
    .\.venv\Scripts\python -m pip install -r requirements.txt
    .\.venv\Scripts\python -c "import secrets,pathlib; pathlib.Path('.secret').open('x').write(secrets.token_hex(32))"
    $env:SECRET_KEY = Get-Content .secret -Raw
    .\.venv\Scripts\python -m flask --app app init
    .\.venv\Scripts\python -m flask --app app account planner admin
    .\.venv\Scripts\python -m flask --app app account dispatcher warehouse
    .\.venv\Scripts\python -m flask --app app account banga branch --branch "MUTI BANGA"
    .\.venv\Scripts\waitress-serve --listen=127.0.0.1:8080 app:app

Enter a distinct password of at least 12 characters at each prompt. Visit http://127.0.0.1:8080 on the host. For restarts run only the Get-Content and waitress commands. Repeat account commands with unique usernames for staff. Reusing a username resets its password and role and invalidates earlier sessions. Check catalog.json for exact branch names. Add any missing branches in uppercase before creating accounts, then restart. Do not rename branches with existing records.

## Workflow

* Admin sees all units and adds a single model/branch batch or imports an XLSX file. Use Allocation.xlsx or download a fresh copy in Import Excel. Keep the first sheet headers. Model, Branch and whole Quantity are required. CLASS and Remarks are optional. Each submission requires a unique reference and allocation date. Reusing a reference is blocked. The same file with a different reference creates another batch. Limits are 5 MB, 10,000 rows and 10,000 units. A rejected row cancels the batch.
* Warehouse sees all units. Search by batch or model and select Update beside the unit. Use Allocated, Preparing, In transit, Delivered or On hold. Put the engine number or STS in the branch-visible delivery note. Retain that identifier on later updates. Unit numbers are internal IDs assigned at import. The history table records each change, operator and Philippine time.
* Branch sees only its assigned allocations. Search by ID, model, reference or delivery note. Combine with status and inclusive allocation dates. Counts reflect filters. Refresh to see changes.

## Shared operation

Use one central instance for all users. For an internal rollout put the loopback service behind an HTTPS reverse proxy with login rate limiting, set HTTPS_ONLY=1 and back up monitor.sqlite using SQLite backup tools. Keep .secret and the database out of source control. Never serve the project directory as static files.

For Vercel or multiple instances use a separate persistent PostgreSQL database. Set DATABASE_URL and SECRET_KEY in both the deployment and a trusted setup shell before running init and account commands against that database. Deploy app.py as the Flask entry point. Do not upload local secrets or SQLite files. Test this configuration in staging before rollout. PostgreSQL and hosting were not exercised in the local tests.

Run python test_monitor.py with dependencies installed to check the local workflow in a temporary database.
