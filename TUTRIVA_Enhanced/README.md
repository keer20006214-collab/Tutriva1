
# TUTRIVA – Find. Connect. Learn.

A tutor-booking web app (college mini-project): students find tutors (online/offline, one-on-one or small group), book, pay (demo) and track history; tutors manage requests, teaching history and earnings; an admin manages the platform.

**Stack:** HTML5, CSS + Bootstrap 5, JavaScript, Python Flask, MySQL, Leaflet + OpenStreetMap.

## 1. Open in VS Code
Extract `TUTRIVA_Project.zip` → VS Code → **File > Open Folder…** → choose the `TUTRIVA` folder. Open the terminal with **Ctrl+`**.

## 2. Install dependencies
```bash
python -m venv venv
venv\Scripts\activate          # Windows      (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
```

## 3. Configure MySQL and .env
1. Install MySQL Server and make sure it is running.
2. Copy `.env.example` to `.env` and set `DB_USER`, `DB_PASSWORD` (your MySQL login) and a random `SECRET_KEY`.

## 4. Create the database and demo data
```bash
mysql -u root -p < database/schema.sql      # creates database "tutriva" + all tables
python database/seed.py                     # loads demo admin, tutors, students, bookings
```
(Or open `database/schema.sql` in MySQL Workbench and run it.) Re-run `seed.py` any time to reset the demo data.

## 5. Upgrade an existing database (important)
If you already have TUTRIVA data, **do not rerun `database/schema.sql`** because that development bootstrap script drops and recreates the tables. Run the additive upgrade once instead:
```bash
mysql -u root -p tutriva < database/upgrade_features.sql
```
For a brand-new database, `schema.sql` includes the new tables and fields.

## 6. Run
```bash
python app.py
```
Open http://localhost:5000

## New improvements in this version
* **Cancellation reasons:** student, tutor and admin cancellations retain a reason on the booking record; the other party receives an in-app notification.
* **Favourite tutors:** students can save/remove tutors from search cards and revisit them in their dashboard.
* **In-app notifications:** booking requests, accept/reject, payment, cancellation and class-completion events create a private notification for the relevant user.
* **Safer defaults:** generated fallback session secret, no bundled database password, debug mode off by default, and optional secure session cookies for HTTPS.
* **Search:** qualification searches degrees, specialization, college and certifications; minimum experience remains optional.

## Demo logins
| Role | Login | Password |
|---|---|---|
| Admin (`/admin/login`) | admin@tutriva.com | Admin@123 |
| Tutor | ananya@demo.tutriva.test (also rahul@, priya@, karthik@, sneha@, faisal@, arjun@, divya@ …same domain) | Tutor@123 |
| Student | aarav@demo.tutriva.test or mobile 9100000001 (also diya@, rohan@, ishita@, kabir@, meera@) | OTP – shown on screen in demo mode |

## OTP and payments (demo mode)
* `OTP_MODE=demo` (default): **no SMS/email is sent**. The OTP is generated, stored hashed, verified, and shown on screen in a clearly labelled DEMO box.
* `OTP_MODE=email` + `SMTP_*` values in `.env` sends real email OTPs. SMS: add your provider in `services/otp_sender.py`.
* Payments are **records only** (Demo UPI, Demo online, Cash). No real money moves; no PIN/card is collected.

## Test the project
```bash
python -m unittest tests.test_workflow -v
```
The test suite requires a running MySQL server and creates a separate `tutriva_test` database. Database integration tests have not been executed as part of this ZIP preparation.

Creates a separate `tutriva_test` database and checks: booking → accept → pay → complete, double-booking, group capacity + last-seat race, commission exactly once (10%), privacy between users, OTP rules, featured expiry, admin totals, location search, qualification search, favourites, notifications and cancellation reasons.

Manual demo path: Home → Get Started → Student → register → OTP → Find Tutors → View Profile → pick date/slot → "How would you like to learn?" → request. Log in as the tutor → Requests → Accept. Student → Pay now. Tutor → Classes & Groups → Mark completed. Check Teaching History, Earnings, and the Admin dashboard.

## How frontend, backend and database work together
1. **Browser (templates + JS):** Flask serves HTML from `templates/`. Pages are mostly empty shells; JavaScript in `static/js/` calls the JSON API with `fetch()` (`api()` in `main.js`) and draws the results (cards, tables, charts, maps).
2. **Flask (backend):** `routes/*.py` are the API endpoints. They check who is logged in (session cookie) and their role, validate input, then call `db.py` helpers. Booking rules live in `services/booking_service.py`.
3. **MySQL (database):** `database/schema.sql` defines the tables. Every dashboard number is a SQL query (COUNT/SUM) over real rows, nothing hard-coded.

Example – booking: JS `POST /api/bookings` → `routes/student.py` → `create_booking()` opens a **transaction**, locks the tutor row (`SELECT … FOR UPDATE`), checks slot/seat availability, inserts into `bookings` (+ `group_sessions`/`group_participants`), commits → JS shows a toast and the tutor's Requests list shows it on next load.

Key safety rules: fee/date/time are **copied into each booking**, so later tutor edits never change history; `payments.booking_id` and `commission_records.booking_id` are UNIQUE (no duplicates); admin/tutor/student APIs are role-protected and filtered by the logged-in user's id; passwords are hashed; OTPs are hashed and expire; tutors' home addresses are never stored or shown (only public teaching areas).

## Project structure
```
TUTRIVA/
├── app.py  config.py  db.py  utils.py     Flask app, settings, MySQL helper, shared helpers
├── routes/        auth, public (search), student, tutor, admin APIs + pages
├── services/      booking_service (rules), tutor_profile, otp_sender
├── templates/     HTML (base, index, dashboards, forms)
├── static/        css/style.css, js/*.js, uploads/ (profile photos)
├── database/      schema.sql, seed.py
├── tests/         test_workflow.py
└── requirements.txt  .env.example  .gitignore  README.md
```
Internet is needed in the browser for Bootstrap, Leaflet, map tiles and fonts (loaded from CDNs).

## GitHub
Create an empty repository on github.com first, then (you log in through Git/VS Code yourself; never share passwords or tokens):
```bash
git init
git add .
git commit -m "Initial TUTRIVA project"
git branch -M main
git remote add origin YOUR_GITHUB_REPOSITORY_URL
git push -u origin main
```
Future updates:
```bash
git add .
git commit -m "Describe your changes"
git push
```
`.env` is in `.gitignore`, so your password never gets uploaded.

## Business rules summary
* Statuses: pending → accepted (tutor) → confirmed (paid) → completed; or rejected / cancelled.
* Commission 10% (admin-configurable) recorded once per completed + paid booking; per student for groups.
* Featured packages 7/15/30 days = ₹99/179/299 (admin-editable); expire automatically by `end_at`.
* Group classes: only if the tutor enabled them; student must choose them; seats = pending+approved requests; never exceeds capacity.


