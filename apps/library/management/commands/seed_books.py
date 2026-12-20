"""
Add the starter book list to the library.

    python manage.py seed_books

Books are added unpublished: students see one only after someone has reviewed it and ticked
"Is published" in the admin. Safe to re-run; it never changes a book that is already there.
--publish shows them straight away, for local previews.

Links go to the publisher; nothing is copied or hosted here. OpenStax books are licensed
CC BY-NC-SA (non-commercial).
"""
from django.core.management.base import BaseCommand

from apps.library.models import Resource

OPENSTAX = 'https://openstax.org'
PSYCH = f'{OPENSTAX}/books/psychology-2e/pages'
OPENLIBRARY = 'https://openlibrary.org/works'

BOOKS = [
    ('Stress and health (Psychology 2e, chapter 14)', f'{PSYCH}/14-introduction', ['stress'],
     'What stress does to you and ways to cope with it. Free chapter from OpenStax.'),
    ('Sleep and states of consciousness (Psychology 2e, chapter 4)', f'{PSYCH}/4-introduction', ['sleep'],
     'How sleep works and what gets in its way. Free chapter from OpenStax.'),
    ('Friendship, attraction and love (Psychology 2e, section 12.7)', f'{PSYCH}/12-7-prosocial-behavior',
     ['relationships'], 'How relationships form and last. Free section from OpenStax.'),
    ('Psychology 2e', f'{OPENSTAX}/details/books/psychology-2e', ['psychology'],
     'The whole introductory textbook, free from OpenStax.'),
    ('College Success', f'{OPENSTAX}/details/books/college-success', ['study skills'],
     'Time management, studying, exams and looking after yourself. Free from OpenStax.'),
    ('College Success Concise', f'{OPENSTAX}/details/books/college-success-concise', ['study skills'],
     'A shorter version of College Success. Free from OpenStax.'),
    ('Meditations, by Marcus Aurelius', f'{OPENLIBRARY}/OL1317211W', ['resilience'],
     'A very old book of short notes on staying steady. Free to read on Open Library.'),
    ('How to Live on 24 Hours a Day, by Arnold Bennett', f'{OPENLIBRARY}/OL109213W', ['time'],
     'A short classic on making time for yourself. Written in 1908. Free on Open Library.'),
]


class Command(BaseCommand):
    help = 'Add the starter book list to the library (unpublished until reviewed).'

    def add_arguments(self, parser):
        parser.add_argument('--publish', action='store_true', help='Show the new books to students at once')

    def handle(self, *args, **opts):
        added = 0
        for title, url, tags, description in BOOKS:
            _, new = Resource.objects.get_or_create(content_url=url, defaults=dict(
                title=title, description=description, resource_type=Resource.ResourceType.BOOK,
                tags=tags, is_published=opts['publish']))
            added += new
        state = 'published' if opts['publish'] else 'waiting for review'
        self.stdout.write(self.style.SUCCESS(f'Added {added} books ({state}).'))
