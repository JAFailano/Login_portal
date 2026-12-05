# Render build command should be:
# pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate
web: gunicorn config.wsgi:application
