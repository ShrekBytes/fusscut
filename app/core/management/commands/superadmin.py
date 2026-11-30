"""Server-side setup: create the first super admin, or reset a lost super admin password.

    manage.py superadmin create --email it@company.example --name "Walid Hasan"
    manage.py superadmin reset

Both print a temporary password; the super admin chooses their own at first sign-in.
"""
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import workspace
from core.models import User


class Command(BaseCommand):
    help = "Create the first super admin, or give the super admin a new temporary password."

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest="action", required=True)
        c = sub.add_parser("create", help="Create the first super admin")
        c.add_argument("--email", required=True)
        c.add_argument("--name", required=True)
        sub.add_parser("reset", help="Reset the super admin's password")

    @transaction.atomic
    def handle(self, *args, action, **opts):
        su = User.objects.filter(role=User.SUPER).first()
        if action == "create":
            if su:
                raise CommandError(f"There is already a super admin ({su.email}). Use `superadmin reset` "
                                   "for a lost password, or hand the role over in Workspace.")
            name = opts["name"].strip()
            try:
                email = workspace.clean_email(opts["email"])
            except ValidationError as e:
                raise CommandError(e.messages[0])
            if not name:
                raise CommandError("Give a name.")
            su = User(email=email, name=name, role=User.SUPER, is_superuser=True)
        elif not su:
            raise CommandError("There is no super admin yet. Run `superadmin create`.")
        su.is_active = True
        pw = workspace.issue_temp_password(su)
        su.save()
        self.stdout.write(f"Super admin: {su.name} <{su.email}>\nTemporary password: {pw}\n"
                          "They choose their own password when they sign in.")
