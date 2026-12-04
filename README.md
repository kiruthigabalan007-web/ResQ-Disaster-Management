# ResQ – Disaster Management and Emergency Resource Allocation Platform

A student-friendly full-stack academic prototype built with Python Flask, SQLite, HTML, CSS and JavaScript.

## Features
- Public emergency incident reporting
- Severity classification and priority scoring
- Admin dashboard and incident queue
- Disaster-prone area directory
- Rescue team registration, dispatch and release
- Shelter capacity tracking
- Relief inventory management
- Resource allocation with automatic stock deduction
- Rescue operation history / audit timeline
- Incident summary and CSV report export
- Responsive interface and seeded demonstration records

## Requirements
- Python 3.10 or newer
- pip
- A modern browser

## Run on Windows
1. Extract the ZIP file.
2. Open Command Prompt or the VS Code terminal inside the `ResQ_Disaster_Management` folder.
3. Create a virtual environment:
   ```bash
   py -m venv venv
   ```
4. Activate it:
   ```bash
   venv\Scripts\activate
   ```
5. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
6. Start the app:
   ```bash
   python app.py
   ```
7. Open `http://127.0.0.1:5000` in your browser.

## Run on macOS / Linux
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```
Then open `http://127.0.0.1:5000`.

## Demo administrator login
- Username: `admin`
- Password: `ResQ@123`

The database `resq.db` is created automatically on first run and seeded with sample disaster areas, teams, shelters and inventory. The first run creates the admin login.

## Suggested demonstration
1. Open the home dashboard.
2. Submit a public incident report using **Report incident**.
3. Sign in as admin.
4. Open Incidents and inspect the priority score.
5. Open Allocation Center and allocate supplies to the incident.
6. Dispatch an available rescue team.
7. Open the incident details and show the operation timeline.
8. Release the deployed team from the Rescue Teams page.
9. Mark the incident as Resolved.
10. Open Reports and download the CSV file.

## Priority score
The prototype calculates:
`Priority = Severity points + min(people trapped, 20) + min(people affected // 10, 15)`

Severity points:
- Critical: 100
- High: 75
- Medium: 50
- Low: 25

The final score is capped at 100. Severity is the dominant factor. The queue sorts Critical, High, Medium, Low and then by score.

## Important notes
- This is a simulated academic project, not a real emergency dispatch service.
- Seeded resource quantities and sample locations are fictional demonstration data.
- The application does not contact emergency services or verify reports.
- Do not use it for real-life emergency decisions.
- Before deploying publicly, change `RESQ_SECRET_KEY`, add secure user management and password-reset workflows, validate and protect all administrative actions, add audit controls, and use a production database/server.
- The starter build uses SQLite so it can run without installing a database server.
