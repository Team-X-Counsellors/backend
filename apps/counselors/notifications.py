"""
Email about counsellor applications. Sent after the database commit and never allowed to
break the request: a mail outage must not lose an application or block a review.

Applicant emails carry no applicant-typed text, so the public form can't be used to send
someone else a message of the sender's choosing.
"""
import logging
import threading

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q

from apps.users.models import CustomUser

log = logging.getLogger(__name__)


def _deliver(subject, body, recipient):
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [recipient])
    except Exception:
        log.exception('Could not send "%s"', subject)


def _queue(subject, body, recipients):
    def send():
        for recipient in recipients:  # one message each: reviewers don't see each other
            if settings.EMAIL_SEND_ASYNC:
                threading.Thread(target=_deliver, args=(subject, body, recipient), daemon=True).start()
            else:
                _deliver(subject, body, recipient)
    transaction.on_commit(send)


def _reviewers():
    if settings.COUNSELLOR_REVIEW_EMAILS:
        return list(settings.COUNSELLOR_REVIEW_EMAILS)
    admins = Q(role__in=('admin', 'superadmin')) | Q(is_superuser=True)
    return list(CustomUser.objects.filter(admins, is_active=True).exclude(email='')
                .values_list('email', flat=True))


def application_received(application):
    if application.user.email:
        _queue('We received your JaliMind counsellor application',
               'Thank you. We will check your licence and email you with the result.\n\n'
               f'You can also see the status here: {settings.FRONTEND_URL}/counsellors/join\n',
               [application.user.email])
    _queue('New counsellor application to review',
           f'Licensing body: {application.licensing_body}\n'
           f'Licence number: {application.license_number}\n\n'
           'Open the JaliMind admin and go to Counselor applications.\n',
           _reviewers())


def application_decided(application):
    if not application.user.email:
        return
    if application.status == application.Status.APPROVED:
        subject = 'Your JaliMind counsellor application was approved'
        body = (f'Your counsellor account is open. Sign in here: {settings.FRONTEND_URL}/auth/login\n\n'
                'Then add your weekly hours under Schedule so students can book you.\n')
    else:
        subject = 'Your JaliMind counsellor application was not approved'
        note = f'Reviewer note: {application.review_note}\n\n' if application.review_note else ''
        body = f'{note}You can correct your details and apply again: {settings.FRONTEND_URL}/counsellors/join\n'
    _queue(subject, body, [application.user.email])
