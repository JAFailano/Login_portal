# Render build command should be:
# pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate && python manage.py bootstrap_admin
# bootstrap_admin must run after migrate: it needs the portal_adminprofile and auth_user tables.
web: gunicorn config.wsgi:application
