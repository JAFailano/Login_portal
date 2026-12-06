# Failano University BSIT Student Portal

Student interface built with Python and Django.

## Run it in VS Code

DEBUG now defaults to off, so local development needs `DEBUG=1` set in your
terminal (`set DEBUG=1` on Command Prompt, or `$env:DEBUG=1` on PowerShell)
before the steps below. (No `.env` file is read automatically.)

1. Unzip, then **File > Open Folder** and choose `student_portal`.
2. Open **Terminal > New Terminal**.
3. Create and activate a virtual environment.
   - Windows (PowerShell): `python -m venv .venv` then `.venv\Scripts\Activate.ps1`
   - If PowerShell blocks the script, use a Command Prompt terminal: `.venv\Scripts\activate.bat`
   - macOS or Linux: `python3 -m venv .venv` then `source .venv/bin/activate`
4. `pip install -r requirements.txt`
5. `python manage.py makemigrations portal`
6. `python manage.py migrate`
7. `python manage.py seed`
8. `python manage.py test portal`
9. `python manage.py runserver`
10. Open http://127.0.0.1:8000/

Needs Python 3.10 or newer.

## Test accounts (development only)

| Role | Username | Password |
| --- | --- | --- |
| Student | john.delacruz2025 | Student@123 |
| Student | maria.santos2025 | Student@123 |
| Admin (http://127.0.0.1:8000/manage/login/) | admin or ADM-2025-001 | Admin@123 |

Registration test: **Jose Rizal**, student ID **2026-00045**.

Password reset codes and grade alerts print in the terminal; no real email is sent.

## Differences from the Figma design

- Added: Email field on registration, **Send code** button on reset, Edit Profile page.
- GWA is calculated: the sample grades give 1.46, not 1.45.
- Class times follow the Subjects screen on both Subjects and Schedule.
- A subject with a final grade shows **Completed** instead of Ongoing.
- Dashboard shows the real current day's classes.
- Evaluation percentage and "Top %" are calculated, so they differ from the sample.
- Icons and illustrations are redrawn and are close to, not identical to, Figma.

## Known limits

- SMS, Profile Visibility and Adviser Access switches are saved but have no effect yet.
- English is the only language.
- No lock-out after repeated wrong login attempts, and no limit on how often a code can be sent.
- The admin overlap check does not compare two new meetings added in the same save.
- For local use only. Before hosting: set `SECRET_KEY`, `DEBUG=0`, real hosts and email.

## Admin screens, part 1

Login, forgot password, dashboard, students, faculty and courses are built.
See part 3 below for announcements, reports and settings.

- Admin password reset links print in the terminal.
- Setting `BOOTSTRAP_ADMIN_USERNAME`, `BOOTSTRAP_ADMIN_ID` and `BOOTSTRAP_ADMIN_PASSWORD` as
  environment variables and running `python manage.py bootstrap_admin` creates (or updates the
  password of) one specific admin account, with no `DEBUG` gate — useful on a host with no shell
  access, by adding it to the build command (see `Procfile`). It must run *after* `migrate`, since
  it needs the user and admin profile tables to already exist; the Render build command should
  end with `... && python manage.py migrate && python manage.py bootstrap_admin`. Because Render's
  free-tier SQLite database does not persist across redeploys, leave these env vars set
  permanently rather than removing them after first use, so the account is recreated on every
  deploy, unless or until the project moves to a persistent database. Because the command runs on
  every build and resets the account to the env var values, a password change made through the
  app's own UI is overwritten back to `BOOTSTRAP_ADMIN_PASSWORD` on the next redeploy, and
  `is_staff`/`is_active` are likewise reset to enabled every deploy — that is intended for this one
  bootstrap account, not a bug, so a deliberately disabled account would come back too. The only
  durable way to change this account's password is to change `BOOTSTRAP_ADMIN_PASSWORD` and
  redeploy; an in-app password change or an admin forgot-password reset is only temporary. Do not
  enable two-factor on this account: it has no email address configured, so a login code would
  never be delivered and there is no shell access to turn two-factor back off.
- Student and faculty IDs are generated automatically.
- Added to the design: program, curriculum, statuses and guardian relationship on the
  student form; status on the faculty form; Edit buttons for subjects.
- Dashboard numbers count real records. Alerts are the latest URGENT or NOTICE announcements.
- Records are not deleted; set them to Inactive instead.
- Uploaded photos are kept in the media folder.

## Admin screens, part 2

- Enrollment: students apply from their Subjects page; approving enrolls them in their
  section's classes. Subjects with unmet prerequisites are not added.
- Classes & Grades (added to the design): set the current term, create classes, add meeting
  times, enter grades and add or remove students.
- A section, instructor or room cannot be booked twice at the same time.
- Grades are 1.00 to 3.00, or 5.00. One invalid row means nothing is saved.
- A student with grades in a class cannot be removed from it.
- Switching the current term changes what every student sees under Subjects and Schedule.

## Admin screens, part 3

- Announcements: draft, publish or schedule; priority, audience and one attachment
  (PNG, JPG, PDF or DOCX up to 10MB). Format text with **bold**, *italic*, __underline__
  and "- " lists.
- Reports: six CSV reports. A report keeps the data as it was when generated.
  Graduation rate shows N/A because no graduation records exist.
- Settings: two-factor codes and alert emails print in the VS Code terminal.
  The SMS switch is saved only; no SMS service is connected.
- Admins are logged out after the Auto-Logout time of inactivity (default 30 minutes).
- Admins can no longer log in on the student login page. Use /manage/login/.
- If two-factor locks you out (no terminal access), run in `python manage.py shell`:
  `from portal.models import AdminProfile; AdminProfile.objects.update(two_factor=False, ip_restriction=False)`
- Attachments and photos are kept in the media folder. Back it up with db.sqlite3.

## In-system documentation

Open /about/ (also linked on both login pages and in the sidebars). The AI prompts shown
there are read from portal/prompts.txt. To add one, append a line "@@@ 48 | attachment note"
followed by the prompt exactly as you typed it.
