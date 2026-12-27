import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "fee_management_project.settings")

application = get_wsgi_application()

if os.getenv("FEEFLOW_DB_HOST"):
    from threading import Thread
    from users.mailqueue import worker
    Thread(target=worker, name="feeflow-mail", daemon=True).start()
